"""Tests for split_plan() — disjoint-set invariant + LPT balancing."""

from __future__ import annotations

import pytest

from split_merge.partition import Bucket, split_plan, verify_disjoint


def test_empty_input_returns_empty_buckets() -> None:
    buckets = split_plan([], workers=3)
    assert len(buckets) == 3
    assert all(len(b) == 0 for b in buckets)


def test_zero_workers_rejected() -> None:
    with pytest.raises(ValueError, match="workers must be >= 1"):
        split_plan(["a.py"], workers=0)


def test_duplicate_paths_rejected() -> None:
    with pytest.raises(ValueError, match="duplicate paths"):
        split_plan(["a.py", "a.py"], workers=2)


def test_disjoint_invariant_under_uneven_split() -> None:
    paths = [f"src/mod_{i}/file_{j}.py" for i in range(7) for j in range(3)]
    buckets = split_plan(paths, workers=4)
    verify_disjoint(buckets)
    flat = [p for b in buckets for p in b.paths]
    assert sorted(flat) == sorted(paths)


def test_lpt_balances_across_many_top_dirs() -> None:
    # 12 top-level dirs × 3 files each = 36 files. LPT across 4 workers should
    # land each worker at 9 files — group cohesion still respected.
    paths = [f"mod_{d}/f{j}.py" for d in range(12) for j in range(3)]
    buckets = split_plan(paths, workers=4)
    sizes = sorted(len(b) for b in buckets)
    assert max(sizes) - min(sizes) <= 3
    flat = [p for b in buckets for p in b.paths]
    assert sorted(flat) == sorted(paths)


def test_top_dir_grouping_keeps_dirs_together() -> None:
    paths = ["auth/a.py", "auth/b.py", "db/c.py", "db/d.py", "api/e.py"]
    buckets = split_plan(paths, workers=3)
    for bucket in buckets:
        dirs = {p.split("/")[0] for p in bucket.paths}
        # Each bucket should mostly own one top-level dir (≤2 if LPT forced).
        assert len(dirs) <= 2


def test_verify_disjoint_catches_overlap() -> None:
    a = Bucket(subagent_id="worker-0", paths=("shared.py",))
    b = Bucket(subagent_id="worker-1", paths=("shared.py",))
    with pytest.raises(ValueError, match="claimed by both"):
        verify_disjoint([a, b])


def test_single_worker_takes_everything() -> None:
    paths = [f"f{i}.py" for i in range(20)]
    [bucket] = split_plan(paths, workers=1)
    assert bucket.subagent_id == "worker-0"
    assert sorted(bucket.paths) == sorted(paths)
