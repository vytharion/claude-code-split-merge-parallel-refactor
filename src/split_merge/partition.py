"""Partition a refactor across W subagents using disjoint file ownership.

split_plan() groups files by their top-level directory first — keeping
related files together so a subagent sees coherent context — then assigns
groups to workers using a longest-processing-time (LPT) bin-pack so the
heaviest directory does not stack onto an already-heavy worker.

The disjoint-set invariant — no file belongs to two buckets — is the whole
reason this works downstream. merge_reports() (lesson 4) re-checks the
same invariant at runtime in case the partition is bypassed.
"""

from __future__ import annotations

import heapq
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass


@dataclass(frozen=True)
class Bucket:
    """One subagent's slice of the refactor.

    subagent_id is the literal id passed back in the SubagentReport when
    the subagent finishes, so the orchestrator can correlate plan to result.
    """

    subagent_id: str
    paths: tuple[str, ...]

    def __len__(self) -> int:
        return len(self.paths)


def _parent_dir(path: str) -> str:
    """Key files by their immediate parent directory.

    Using the immediate parent (not top-level dir) lets the bin-packer
    fan out 50 files across 10 workers cleanly when those files all live
    under one top-level dir like ``src/``. The top-level dir loses its
    signal as a partition key the moment a monorepo gets non-trivial.
    """
    parent, _, _ = path.rpartition("/")
    return parent or "."


def _group_by_parent(paths: Iterable[str]) -> dict[str, list[str]]:
    groups: dict[str, list[str]] = defaultdict(list)
    for path in paths:
        groups[_parent_dir(path)].append(path)
    for files in groups.values():
        files.sort()
    return dict(groups)


def split_plan(paths: Iterable[str], workers: int) -> list[Bucket]:
    """Split a flat list of paths into `workers` disjoint buckets.

    Strategy: group paths by top-level directory (coherent context per
    bucket), sort groups largest-first, drop each into the currently
    lightest bucket (LPT bin-pack). Buckets are returned in subagent_id
    order (worker-0, worker-1, ...).

    Raises:
        ValueError: workers < 1 or duplicate paths in input.
    """
    if workers < 1:
        raise ValueError(f"workers must be >= 1, got {workers}")

    materialised = list(paths)
    if len(set(materialised)) != len(materialised):
        raise ValueError("duplicate paths in input")

    groups = _group_by_parent(materialised)
    # Sort group keys largest-first; ties broken by name for determinism.
    ordered_keys = sorted(groups, key=lambda k: (-len(groups[k]), k))

    # Min-heap of (current_size, worker_index, paths_list).
    heap: list[tuple[int, int, list[str]]] = [(0, i, []) for i in range(workers)]
    heapq.heapify(heap)

    for key in ordered_keys:
        size, idx, files = heapq.heappop(heap)
        files.extend(groups[key])
        heapq.heappush(heap, (size + len(groups[key]), idx, files))

    # Re-sort by worker index for a stable output order.
    heap.sort(key=lambda triple: triple[1])
    return [
        Bucket(subagent_id=f"worker-{idx}", paths=tuple(files))
        for _, idx, files in heap
    ]


def verify_disjoint(buckets: Iterable[Bucket]) -> None:
    """Raise if any path appears in more than one bucket.

    Cheap runtime check called from merge_reports(); also useful as a
    standalone sanity guard if a caller is feeding hand-crafted buckets.
    """
    seen: dict[str, str] = {}
    for bucket in buckets:
        for path in bucket.paths:
            owner = seen.get(path)
            if owner is not None:
                raise ValueError(
                    f"path {path!r} claimed by both {owner!r} and "
                    f"{bucket.subagent_id!r}"
                )
            seen[path] = bucket.subagent_id
