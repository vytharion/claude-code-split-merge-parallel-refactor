"""Benchmark: sequential vs parallel run over a synthetic 50-file refactor.

Run via:

    uv run python benchmarks/bench_split_merge.py

The driver sleeps for `--per-bucket-ms` to simulate the wall-clock cost of
a single Claude Code invocation. Real `claude --print` calls land in the
3-15s range; the default 200ms here keeps the benchmark fast while still
showing the parallel speed-up.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import time

from split_merge.orchestrator import run_parallel, run_sequential
from split_merge.partition import Bucket

GOOD_SHA = "d" * 64


def _envelope_for(bucket: Bucket) -> str:
    return json.dumps(
        {
            "subagent_id": bucket.subagent_id,
            "status": "ok",
            "edits": [
                {
                    "path": p,
                    "line_start": 1,
                    "line_end": 10,
                    "sha256_after": GOOD_SHA,
                }
                for p in bucket.paths
            ],
            "elapsed_seconds": 0.0,
        }
    )


def _make_sync_driver(delay_seconds: float):
    def _drive(bucket: Bucket) -> str:
        time.sleep(delay_seconds)
        return _envelope_for(bucket)

    return _drive


def _make_async_driver(delay_seconds: float):
    async def _drive(bucket: Bucket) -> str:
        await asyncio.sleep(delay_seconds)
        return _envelope_for(bucket)

    return _drive


def _synthetic_files(count: int) -> list[str]:
    """Mix top-level dirs so the partitioner has something interesting to group."""
    dirs = ["auth", "db", "api", "models", "views", "tests", "utils", "core"]
    return [f"{dirs[i % len(dirs)]}/file_{i:03d}.py" for i in range(count)]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--files", type=int, default=50)
    parser.add_argument("--workers", type=int, default=10)
    parser.add_argument("--per-bucket-ms", type=int, default=200)
    args = parser.parse_args()

    files = _synthetic_files(args.files)
    delay = args.per_bucket_ms / 1000.0

    seq = run_sequential(files, workers=args.workers, driver=_make_sync_driver(delay))
    par = run_parallel(files, workers=args.workers, async_driver=_make_async_driver(delay))

    print(f"Files:                 {args.files}")
    print(f"Workers:               {args.workers}")
    print(f"Per-bucket delay:      {args.per_bucket_ms} ms\n")

    print("=== Sequential ===")
    print(f"  Wall clock:          {seq.wall_seconds*1000:.0f} ms")
    print(f"  Files / second:      {seq.files_per_second:.1f}")
    print(f"  Merge status:        {seq.merged.overall_status}\n")

    print("=== Parallel ===")
    print(f"  Wall clock:          {par.wall_seconds*1000:.0f} ms")
    print(f"  Files / second:      {par.files_per_second:.1f}")
    print(f"  Merge status:        {par.merged.overall_status}\n")

    if par.wall_seconds > 0:
        speedup = seq.wall_seconds / par.wall_seconds
        print(f"Parallel speed-up:     {speedup:.2f}x")


if __name__ == "__main__":
    main()
