"""Run a single subagent on one Bucket and parse the JSON envelope.

SubagentRunner takes a driver — `Callable[[Bucket], str]` — so production
code injects a real subprocess call (e.g. `claude` CLI) while tests inject
a fake driver returning canned JSON. Same shape, swappable transport.

The runner enforces three things:
1. Driver output MUST parse as JSON. Non-JSON → RunnerError("bad_json").
2. JSON MUST validate against SubagentReport. ValidationError → wrapped
   as RunnerError("bad_envelope").
3. Reported subagent_id MUST equal the bucket's subagent_id. Mismatch →
   RunnerError("id_mismatch") — protects against drift between plan and
   reported result.

The runner times itself with `time.perf_counter()` and overrides the
elapsed_seconds the driver reported — readers trust runner timing over
self-reported timing because subagents are not always honest about time.
"""

from __future__ import annotations

import json
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from pydantic import ValidationError

from .partition import Bucket
from .schema import SubagentReport

Driver = Callable[[Bucket], str]


@dataclass
class RunnerError(Exception):
    """A subagent run failed in a way the orchestrator must surface."""

    kind: str  # "bad_json" | "bad_envelope" | "id_mismatch" | "driver_failed"
    subagent_id: str
    detail: str = ""

    def __str__(self) -> str:
        return f"[{self.kind}] {self.subagent_id}: {self.detail}"


@dataclass
class SubagentRunner:
    """Run one Bucket via the injected driver and return a SubagentReport."""

    driver: Driver
    timeout_seconds: float = 600.0
    _timer: Callable[[], float] = field(default=time.perf_counter)

    def run(self, bucket: Bucket) -> SubagentReport:
        started = self._timer()
        raw = self._call_driver(bucket)
        elapsed = self._timer() - started
        report = self._parse(bucket, raw)
        return report.model_copy(update={"elapsed_seconds": elapsed})

    def _call_driver(self, bucket: Bucket) -> str:
        try:
            return self.driver(bucket)
        except RunnerError:
            raise
        except Exception as exc:  # driver may raise anything
            raise RunnerError(
                kind="driver_failed",
                subagent_id=bucket.subagent_id,
                detail=f"{type(exc).__name__}: {exc}",
            ) from exc

    def _parse(self, bucket: Bucket, raw: str) -> SubagentReport:
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise RunnerError(
                kind="bad_json",
                subagent_id=bucket.subagent_id,
                detail=f"line {exc.lineno} col {exc.colno}",
            ) from exc

        try:
            report = SubagentReport.model_validate(payload)
        except ValidationError as exc:
            raise RunnerError(
                kind="bad_envelope",
                subagent_id=bucket.subagent_id,
                detail=str(exc.errors()[:1]),
            ) from exc

        if report.subagent_id != bucket.subagent_id:
            raise RunnerError(
                kind="id_mismatch",
                subagent_id=bucket.subagent_id,
                detail=f"report said {report.subagent_id!r}",
            )
        return report


def claude_cli_driver(
    cmd_template: list[str],
    *,
    timeout_seconds: float = 600.0,
) -> Driver:
    """Build a Driver that invokes the `claude` CLI as a subprocess.

    cmd_template is a list of args; the literal string "{bucket_json}"
    is replaced with the bucket payload at call time. Example:

        claude_cli_driver([
            "claude", "code", "--no-confirm", "--input", "{bucket_json}"
        ])

    The driver returns the subprocess's stdout verbatim. Non-zero exit
    propagates as subprocess.CalledProcessError, which the runner wraps
    as RunnerError("driver_failed").
    """

    def _driver(bucket: Bucket) -> str:
        payload = json.dumps(
            {"subagent_id": bucket.subagent_id, "paths": list(bucket.paths)}
        )
        cmd = [arg.replace("{bucket_json}", payload) for arg in cmd_template]
        completed = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=True,
        )
        return completed.stdout

    return _driver
