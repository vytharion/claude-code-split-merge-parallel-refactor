# claude-code-split-merge-parallel-refactor

Companion repository for the article at https://aiagent.nicedx.com/claude-code-split-merge-parallel-refactor/.

A reference implementation of the split-and-merge subagent pattern: take one large refactor (50+ files), partition the files across N parallel Claude Code subagent invocations, and merge the results with a strict JSON contract that guarantees no two subagents touched the same file. The harness measures wall-clock time per strategy so you can compare sequential vs parallel throughput on your own machine.

## What this project demonstrates

1. **A strict JSON envelope** every subagent must emit when it finishes work — file paths, line ranges, a hash, and a status field. Validated with Pydantic v2 at the merge boundary.
2. **A partitioner** that splits an N-file refactor across W workers using file-ownership disjoint sets, so two subagents never claim the same path.
3. **A subprocess runner** that wraps `claude` CLI invocations, parses the JSON envelope from stdout, and surfaces non-zero exit codes as typed errors.
4. **A merge step** that walks every subagent report, asserts the disjoint-set invariant a second time at runtime, and emits a single merged change-log.
5. **A benchmark harness** that runs the same refactor twice — once sequentially, once with N parallel workers — and reports wall-clock time, files-per-second, and merge overhead.

## Tech stack

- Python 3.11+
- Pydantic v2 for the JSON contract
- AnyIO for structured concurrency (works on asyncio or trio)
- pytest + pytest-asyncio for tests
- `uv` as the env + build manager

## Prerequisites

- Python 3.11 or newer
- `uv` — install via `curl -LsSf https://astral.sh/uv/install.sh | sh` ([astral.sh/uv](https://github.com/astral-sh/uv))
- The `claude` CLI on your PATH (optional — the runner has a fake-driver mode for tests and benchmarks)

## Quick start

```bash
git clone https://github.com/vytharion/claude-code-split-merge-parallel-refactor.git
cd claude-code-split-merge-parallel-refactor
uv sync
uv run pytest -q
```

Expected output: `27 passed in 0.X seconds`.

## Commit walkthrough

The lessons land chronologically. Every commit leaves the tree in a runnable state — `uv run pytest -q` works at every commit after lesson 1.

| Step | Commit | Description |
|---|---|---|
| 0 | (init) | Project scaffold — README, pyproject, gitignore |
| 1 | (lesson 1) | `SubagentReport` Pydantic model + serialization tests |
| 2 | (lesson 2) | `split_plan()` partitioner with disjoint-set invariant |
| 3 | (lesson 3) | `SubagentRunner` subprocess wrapper with fake driver |
| 4 | (lesson 4) | `merge_reports()` with overlap detection + change-log |
| 5 | (lesson 5) | Parallel orchestrator + benchmark harness |

To replay a specific step:

```bash
git checkout <step-sha>
uv run pytest -q
```

## Repo layout

```
src/split_merge/
  schema.py        — Pydantic models for the JSON contract
  partition.py     — split_plan() — file-ownership partitioner
  runner.py        — SubagentRunner + fake driver
  merge.py         — merge_reports() with overlap detection
  orchestrator.py  — Parallel runner + benchmark
tests/             — 27 unit + property tests across all modules
benchmarks/        — bench_split_merge.py — sequential vs parallel timing
```

## License

MIT.
