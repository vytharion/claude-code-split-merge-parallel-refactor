"""Tests for SubagentRunner with a fake driver."""

from __future__ import annotations

import json

import pytest

from split_merge.partition import Bucket
from split_merge.runner import RunnerError, SubagentRunner

GOOD_SHA = "f" * 64


def _bucket(sid: str = "worker-0", *paths: str) -> Bucket:
    return Bucket(subagent_id=sid, paths=paths or ("src/foo.py",))


def _fake_report_json(sid: str, *, edits: int = 1, status: str = "ok") -> str:
    edits_payload = [
        {
            "path": f"src/file_{i}.py",
            "line_start": 1,
            "line_end": 10,
            "sha256_after": GOOD_SHA,
        }
        for i in range(edits)
    ]
    return json.dumps(
        {
            "subagent_id": sid,
            "status": status,
            "edits": edits_payload,
            "elapsed_seconds": 999.0,  # runner must override
        }
    )


def test_happy_path_returns_report() -> None:
    runner = SubagentRunner(driver=lambda b: _fake_report_json(b.subagent_id))
    report = runner.run(_bucket("worker-3"))
    assert report.subagent_id == "worker-3"
    assert report.status == "ok"
    assert len(report.edits) == 1


def test_runner_overrides_self_reported_elapsed() -> None:
    # Inject a deterministic timer: 100.0 then 100.7 = 0.7s.
    ticks = iter([100.0, 100.7])
    runner = SubagentRunner(
        driver=lambda b: _fake_report_json(b.subagent_id),
        _timer=lambda: next(ticks),
    )
    report = runner.run(_bucket())
    assert report.elapsed_seconds == pytest.approx(0.7, abs=1e-6)
    assert report.elapsed_seconds != 999.0


def test_bad_json_raises_typed_error() -> None:
    runner = SubagentRunner(driver=lambda _b: "not json {{")
    with pytest.raises(RunnerError) as exc:
        runner.run(_bucket())
    assert exc.value.kind == "bad_json"


def test_bad_envelope_raises_typed_error() -> None:
    # Status "ok" with zero edits → ValidationError at the model.
    runner = SubagentRunner(driver=lambda b: _fake_report_json(b.subagent_id, edits=0))
    with pytest.raises(RunnerError) as exc:
        runner.run(_bucket())
    assert exc.value.kind == "bad_envelope"


def test_id_mismatch_raises_typed_error() -> None:
    runner = SubagentRunner(driver=lambda _b: _fake_report_json("worker-99"))
    with pytest.raises(RunnerError) as exc:
        runner.run(_bucket("worker-0"))
    assert exc.value.kind == "id_mismatch"
    assert "worker-99" in exc.value.detail


def test_driver_exception_wrapped() -> None:
    def boom(_b: Bucket) -> str:
        raise RuntimeError("network down")

    runner = SubagentRunner(driver=boom)
    with pytest.raises(RunnerError) as exc:
        runner.run(_bucket("worker-0"))
    assert exc.value.kind == "driver_failed"
    assert "network down" in exc.value.detail


def test_runner_error_str_format() -> None:
    err = RunnerError(kind="bad_json", subagent_id="worker-0", detail="line 1 col 5")
    assert str(err) == "[bad_json] worker-0: line 1 col 5"
