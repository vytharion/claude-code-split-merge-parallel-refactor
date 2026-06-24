"""Tests for the parallel orchestrator + sequential baseline."""

from __future__ import annotations

import asyncio
import json
import time

from split_merge.orchestrator import (
    OrchestrationOutcome,
    run_parallel,
    run_sequential,
)
from split_merge.partition import Bucket

GOOD_SHA = "c" * 64


def _canned_envelope(bucket: Bucket) -> str:
    return json.dumps(
        {
            "subagent_id": bucket.subagent_id,
            "status": "ok",
            "edits": [
                {
                    "path": path,
                    "line_start": 1,
                    "line_end": 5,
                    "sha256_after": GOOD_SHA,
                }
                for path in bucket.paths
            ],
            "elapsed_seconds": 0.0,
        }
    )


def _sleepy_sync_driver(seconds: float):
    def _drive(bucket: Bucket) -> str:
        time.sleep(seconds)
        return _canned_envelope(bucket)

    return _drive


def _sleepy_async_driver(seconds: float):
    async def _drive(bucket: Bucket) -> str:
        await asyncio.sleep(seconds)
        return _canned_envelope(bucket)

    return _drive


def test_sequential_runs_buckets_in_order() -> None:
    files = [f"src/m{i}/f{j}.py" for i in range(5) for j in range(2)]
    outcome = run_sequential(files, workers=3, driver=_sleepy_sync_driver(0.0))
    assert outcome.strategy == "sequential"
    assert outcome.merged.overall_status == "ok"
    assert outcome.merged.file_count() == len(files)


def test_parallel_is_faster_than_sequential() -> None:
    files = [f"src/dir_{i}/f.py" for i in range(8)]
    per_bucket_delay = 0.05  # 50ms each

    seq = run_sequential(files, workers=4, driver=_sleepy_sync_driver(per_bucket_delay))
    par = run_parallel(files, workers=4, async_driver=_sleepy_async_driver(per_bucket_delay))

    # Sequential: ~4 buckets × 50ms = ~200ms. Parallel: ~max(50ms) = ~50ms.
    # Allow generous slack for CI noise but parallel must still beat sequential.
    assert seq.wall_seconds > par.wall_seconds
    assert seq.merged.file_count() == par.merged.file_count()


def test_files_per_second_uses_wall_clock() -> None:
    outcome = OrchestrationOutcome(
        merged=type("M", (), {"file_count": lambda self: 50})(),  # type: ignore[arg-type]
        wall_seconds=0.5,
        strategy="parallel",
    )
    assert outcome.files_per_second == 100.0


def test_files_per_second_handles_zero_wall_clock() -> None:
    outcome = OrchestrationOutcome(
        merged=type("M", (), {"file_count": lambda self: 10})(),  # type: ignore[arg-type]
        wall_seconds=0.0,
        strategy="parallel",
    )
    assert outcome.files_per_second == 0.0
