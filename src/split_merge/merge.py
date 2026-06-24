"""Merge N SubagentReports into one auditable change set.

merge_reports() is the second-and-final check on the disjoint-set
invariant — even if the partitioner produced clean buckets, a subagent
that misbehaves and edits a file outside its bucket would still collide
with another report. The merger catches that here and rejects.

The merged output is intentionally flat: a list of FileEdit records plus
a per-subagent summary. Downstream tooling (a PR-description writer, an
audit logger) consumes this without re-parsing each subagent's envelope.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from .schema import FileEdit, SubagentReport


@dataclass(frozen=True)
class SubagentSummary:
    """Per-subagent slice of the merged report."""

    subagent_id: str
    status: Literal["ok", "partial", "failed"]
    files_touched: int
    elapsed_seconds: float
    notes: str


@dataclass(frozen=True)
class MergedChangeSet:
    """The flat result of merging N SubagentReports.

    `all_edits` is the union of every subagent's edits, sorted by path
    for deterministic diffing across runs. `summaries` is one row per
    subagent for the human-readable PR description.
    """

    all_edits: tuple[FileEdit, ...]
    summaries: tuple[SubagentSummary, ...]
    total_elapsed_seconds: float
    overall_status: Literal["ok", "partial", "failed"]

    def file_count(self) -> int:
        return len(self.all_edits)

    def failed_subagents(self) -> tuple[str, ...]:
        return tuple(s.subagent_id for s in self.summaries if s.status == "failed")


class MergeConflict(ValueError):
    """Two subagents edited the same file path."""


def _check_disjoint(reports: list[SubagentReport]) -> None:
    seen: dict[str, str] = {}
    for report in reports:
        for path in report.touched_paths():
            owner = seen.get(path)
            if owner is not None:
                raise MergeConflict(
                    f"path {path!r} edited by both {owner!r} and "
                    f"{report.subagent_id!r}"
                )
            seen[path] = report.subagent_id


def _overall_status(reports: list[SubagentReport]) -> Literal["ok", "partial", "failed"]:
    statuses = {r.status for r in reports}
    if "failed" in statuses:
        return "failed"
    if "partial" in statuses:
        return "partial"
    return "ok"


def merge_reports(reports: list[SubagentReport]) -> MergedChangeSet:
    """Combine subagent reports into one MergedChangeSet.

    Raises:
        MergeConflict: any path appears in two different reports.
    """
    if not reports:
        return MergedChangeSet(
            all_edits=(),
            summaries=(),
            total_elapsed_seconds=0.0,
            overall_status="ok",
        )

    _check_disjoint(reports)

    flat_edits = [edit for report in reports for edit in report.edits]
    flat_edits.sort(key=lambda e: e.path)

    summaries = tuple(
        SubagentSummary(
            subagent_id=r.subagent_id,
            status=r.status,
            files_touched=len(r.edits),
            elapsed_seconds=r.elapsed_seconds,
            notes=r.notes,
        )
        for r in reports
    )

    return MergedChangeSet(
        all_edits=tuple(flat_edits),
        summaries=summaries,
        total_elapsed_seconds=sum(r.elapsed_seconds for r in reports),
        overall_status=_overall_status(reports),
    )


def render_changelog_markdown(merged: MergedChangeSet) -> str:
    """Render a paste-into-PR-description markdown summary."""
    header = (
        f"## Refactor summary\n\n"
        f"- Files touched: **{merged.file_count()}**\n"
        f"- Status: **{merged.overall_status}**\n"
        f"- Total subagent time: **{merged.total_elapsed_seconds:.2f}s**\n"
    )
    if merged.failed_subagents():
        header += f"- Failed: {', '.join(merged.failed_subagents())}\n"

    table_rows = "\n".join(
        f"| {s.subagent_id} | {s.status} | {s.files_touched} | {s.elapsed_seconds:.2f}s |"
        for s in merged.summaries
    )
    table = (
        "\n| Subagent | Status | Files | Time |\n"
        "|---|---|---|---|\n" + table_rows + "\n"
    )
    return header + table
