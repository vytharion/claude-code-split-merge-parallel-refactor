"""Tests for the SubagentReport JSON envelope."""

from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from split_merge.schema import FileEdit, SubagentReport

GOOD_SHA = "a" * 64


def _edit(path: str = "src/foo.py", start: int = 1, end: int = 10) -> FileEdit:
    return FileEdit(path=path, line_start=start, line_end=end, sha256_after=GOOD_SHA)


def test_minimal_ok_report_roundtrips() -> None:
    report = SubagentReport(
        subagent_id="worker-1",
        status="ok",
        edits=[_edit()],
        elapsed_seconds=4.2,
    )
    payload = report.model_dump_json()
    rebuilt = SubagentReport.model_validate_json(payload)
    assert rebuilt == report
    assert json.loads(payload)["status"] == "ok"


def test_ok_without_edits_rejected() -> None:
    with pytest.raises(ValidationError) as exc:
        SubagentReport(subagent_id="w-1", status="ok", edits=[], elapsed_seconds=0.5)
    assert "status=ok with zero edits" in str(exc.value)


def test_failed_with_edits_rejected() -> None:
    with pytest.raises(ValidationError) as exc:
        SubagentReport(
            subagent_id="w-1",
            status="failed",
            edits=[_edit()],
            elapsed_seconds=0.5,
        )
    assert "status=failed but emitted" in str(exc.value)


def test_line_range_inverted_rejected() -> None:
    with pytest.raises(ValidationError) as exc:
        FileEdit(path="src/foo.py", line_start=20, line_end=5, sha256_after=GOOD_SHA)
    assert "line_end" in str(exc.value)


def test_absolute_path_rejected() -> None:
    with pytest.raises(ValidationError):
        FileEdit(path="/etc/passwd", line_start=1, line_end=1, sha256_after=GOOD_SHA)


def test_bad_sha_rejected() -> None:
    with pytest.raises(ValidationError):
        FileEdit(path="src/foo.py", line_start=1, line_end=1, sha256_after="not-hex")


def test_touched_paths_returns_unique_set() -> None:
    report = SubagentReport(
        subagent_id="w-1",
        status="ok",
        edits=[_edit("a.py"), _edit("b.py")],
        elapsed_seconds=1.0,
    )
    assert report.touched_paths() == frozenset({"a.py", "b.py"})


def test_failed_with_zero_edits_allowed() -> None:
    report = SubagentReport(
        subagent_id="w-1",
        status="failed",
        edits=[],
        notes="claude exit code 2",
        elapsed_seconds=12.5,
    )
    assert report.touched_paths() == frozenset()
