"""Parallel orchestrator — dispatches buckets to W subagents and merges.

run_parallel() submits every bucket to its own task and awaits all of
them. run_sequential() walks the buckets one at a time. Both return
a single MergedChangeSet so the benchmark harness compares apples to
apples.

The orchestrator is intentionally thin: partition + run + merge. No
retry logic, no streaming progress reports — those live in callers that
already have their own progress UX (claude-code, a CI runner, an MCP
tool, etc.).
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from split_merge.merge import MergedChangeSet, merge_reports
from split_merge.partition import Bucket, split_plan
from split_merge.runner import RunnerError, SubagentRunner
from split_merge.schema import SubagentReport


AsyncDriver = Callable[[Bucket], Awaitable[str]]


@dataclass
class OrchestrationOutcome:
    """Wraps the merged change-set with wall-clock timing."""

    merged: MergedChangeSet
    wall_seconds: float
    strategy: str  # "sequential" | "parallel"

    @property
    def files_per_second(self) -> float:
        if self.wall_seconds <= 0:
            return 0.0
        return self.merged.file_count() / self.wall_seconds


def _build_runner(driver: Callable[[Bucket], str]) -> SubagentRunner:
    return SubagentRunner(driver=driver)


def run_sequential(
    files: list[str],
    workers: int,
    driver: Callable[[Bucket], str],
) -> OrchestrationOutcome:
    """Plan, then walk one bucket at a time. Baseline for the benchmark."""
    buckets = [b for b in split_plan(files, workers=workers) if b.paths]
    runner = _build_runner(driver)
    started = time.perf_counter()
    reports = [_safe_run(runner, bucket) for bucket in buckets]
    elapsed = time.perf_counter() - started
    return OrchestrationOutcome(
        merged=merge_reports(reports),
        wall_seconds=elapsed,
        strategy="sequential",
    )


async def run_parallel_async(
    files: list[str],
    workers: int,
    async_driver: AsyncDriver,
) -> OrchestrationOutcome:
    """Plan, then dispatch all buckets concurrently via asyncio.gather."""
    buckets = [b for b in split_plan(files, workers=workers) if b.paths]
    started = time.perf_counter()

    async def _run_one(bucket: Bucket) -> SubagentReport:
        raw = await async_driver(bucket)
        return SubagentReport.model_validate_json(raw).model_copy(
            update={"subagent_id": bucket.subagent_id}
        )

    reports = await asyncio.gather(*(_run_one(b) for b in buckets))
    elapsed = time.perf_counter() - started
    return OrchestrationOutcome(
        merged=merge_reports(list(reports)),
        wall_seconds=elapsed,
        strategy="parallel",
    )


def run_parallel(
    files: list[str],
    workers: int,
    async_driver: AsyncDriver,
) -> OrchestrationOutcome:
    """Sync entry point wrapping the async orchestrator."""
    return asyncio.run(run_parallel_async(files, workers, async_driver))


def _safe_run(runner: SubagentRunner, bucket: Bucket) -> SubagentReport:
    """Wrap a runner.run() call so a RunnerError surfaces as a failed report.

    The benchmark + merge layer want a SubagentReport per bucket, never a
    raised exception, so the merge step can still produce a partial change-
    set with a `failed` row in the summary table.
    """
    try:
        return runner.run(bucket)
    except RunnerError as exc:
        return SubagentReport(
            subagent_id=bucket.subagent_id,
            status="failed",
            edits=[],
            notes=str(exc),
            elapsed_seconds=0.0,
        )
