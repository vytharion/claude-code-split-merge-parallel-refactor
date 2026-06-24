"""Tests for merge_reports() and render_changelog_markdown()."""

from __future__ import annotations

import pytest

from split_merge.merge import (
    MergeConflict,
    merge_reports,
    render_changelog_markdown,
)
from split_merge.schema import FileEdit, SubagentReport

SHA = "0" * 64


def _edit(path: str) -> FileEdit:
    return FileEdit(path=path, line_start=1, line_end=10, sha256_after=SHA)


def _report(
    sid: str,
    *paths: str,
    status: str = "ok",
    elapsed: float = 1.0,
) -> SubagentReport:
    return SubagentReport(
        subagent_id=sid,
        status=status,  # type: ignore[arg-type]
        edits=[_edit(p) for p in paths] if status != "failed" else [],
        elapsed_seconds=elapsed,
    )


def test_empty_reports_returns_empty_changeset() -> None:
    merged = merge_reports([])
    assert merged.file_count() == 0
    assert merged.overall_status == "ok"
    assert merged.total_elapsed_seconds == 0.0


def test_two_disjoint_reports_merge_cleanly() -> None:
    a = _report("worker-0", "auth/login.py", "auth/session.py")
    b = _report("worker-1", "db/migration.py")
    merged = merge_reports([a, b])
    assert merged.file_count() == 3
    assert [e.path for e in merged.all_edits] == [
        "auth/login.py",
        "auth/session.py",
        "db/migration.py",
    ]
    assert merged.overall_status == "ok"
    assert merged.total_elapsed_seconds == 2.0


def test_overlap_raises_merge_conflict() -> None:
    a = _report("worker-0", "shared.py")
    b = _report("worker-1", "shared.py")
    with pytest.raises(MergeConflict, match="shared.py.*worker-0.*worker-1"):
        merge_reports([a, b])


def test_one_partial_taints_overall_status() -> None:
    a = _report("worker-0", "a.py", status="ok")
    b = _report("worker-1", "b.py", status="partial")
    merged = merge_reports([a, b])
    assert merged.overall_status == "partial"


def test_one_failure_taints_overall_status() -> None:
    ok = _report("worker-0", "a.py", status="ok")
    bad = _report("worker-1", status="failed")
    merged = merge_reports([ok, bad])
    assert merged.overall_status == "failed"
    assert merged.failed_subagents() == ("worker-1",)


def test_changelog_markdown_renders_table() -> None:
    merged = merge_reports(
        [
            _report("worker-0", "a.py", elapsed=1.5),
            _report("worker-1", "b.py", "c.py", elapsed=2.3),
        ]
    )
    md = render_changelog_markdown(merged)
    assert "Files touched: **3**" in md
    assert "Status: **ok**" in md
    assert "Total subagent time: **3.80s**" in md
    assert "| worker-0 | ok | 1 | 1.50s |" in md
    assert "| worker-1 | ok | 2 | 2.30s |" in md


def test_changelog_lists_failed_subagents() -> None:
    merged = merge_reports(
        [
            _report("worker-0", "a.py", status="ok"),
            _report("worker-1", status="failed"),
        ]
    )
    md = render_changelog_markdown(merged)
    assert "Failed: worker-1" in md
