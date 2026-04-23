# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

Small-Brain Distiller: a data pipeline that converts raw agent artifacts (session transcripts, skill docs, memory cards, task traces) into structured training assets (SFT / DPO / trajectory JSONL). The deliverable is the **data pipeline and its outputs**, not model training — see `AGENTS.md` for the completion contract.

## Commands

Pure-stdlib Python (no `pyproject.toml`, no third-party deps). Requires Python 3.10+ (uses `list[...]`, `from __future__ import annotations`, union `|`).

Run the pipeline:
```bash
python scripts/run_pipeline.py \
    --raw-dir data/raw \
    --output-dir data/processed \
    --domain task_decomposition
```

Valid `--domain` values are the members of `TaskDomain` in `src/schema.py`: `task_decomposition`, `memory_write_decision`, `retrieval_routing`, `context_packing`. Only `task_decomposition` has a constructor wired up today; other domains will report all files as skipped.

Outputs:
- `data/processed/<domain>_sft.jsonl` — one JSON-encoded `SFTSample` per line.
- `data/processed/<domain>_manifest.json` — run stats (files scanned, samples produced, skipped, errors, output path).

There is no test runner, lint, or build configured. The `tests/`, `configs/`, `eval/`, `outputs/` directories are currently empty scaffolding. Do not claim tests pass unless a test suite has actually been added.

## Architecture

Four-stage flow, one module per stage:

1. **`src/adapters.py`** — source-type-specific parsers. Each `parse_*` returns a dict containing a normalized payload plus a `Provenance` record. `auto_detect_type(path)` picks the parser from filename heuristics (e.g. `*session*.json` → `SESSION_TRANSCRIPT`, `.md` with a `type:` frontmatter field → `MEMORY_CARD`). `load_source(path, source_type)` dispatches via `ADAPTER_MAP`.

2. **`src/constructors/<domain>.py`** — per-task-domain sample constructors. Each constructor takes an adapter's parsed dict and **yields** samples (`SFTSample`, `DPOPair`, or `TrajectoryRecord`). Current implementation: `task_decomposition.py` with `extract_sft_from_session` (numbered-step heuristic: ≥3 `N. ` lines in the assistant turn) and `extract_sft_from_trace` (synthesizes a decomposition from trajectory steps). To add a new domain: create a new module under `src/constructors/`, then route it inside `run_pipeline` in `src/pipeline.py` — the pipeline dispatches on `(source_type, domain)`, it does not auto-discover constructors.

3. **`src/schema.py`** — dataclasses and enums for all output formats (`SFTSample`, `DPOPair`, `TrajectoryRecord`, `Message`, `TrajectoryStep`, `Provenance`) plus `SourceType`, `TaskDomain`, `SampleFormat` enums. All records serialize via `to_dict()` / `to_jsonl()`. Stable sample IDs come from `make_id(content)` (SHA-256 prefix) — keep the ID-key string deterministic so reruns produce matching IDs.

4. **`src/pipeline.py`** — `run_pipeline(raw_dir, output_dir, domain)` scans `raw_dir` for `.json` / `.md`, auto-detects each file's `SourceType`, invokes the right constructor for the requested `domain`, writes JSONL + manifest. Parse failures are captured in `manifest["errors"]`, not raised.

The CLI in `scripts/run_pipeline.py` prepends the project root to `sys.path` then imports `src.pipeline` — run from anywhere, but the module layout assumes it stays in `scripts/`.

## Working Rules (from AGENTS.md)

- **The pipeline must close end-to-end**: raw input → parsed → constructed samples → JSONL + manifest. Schemas and adapters alone are not completion.
- **Scaffolding ≠ completion**: a task is done only when there is a runnable pipeline, real JSONL outputs in `data/processed/`, an evaluation result, a README, and `STRUCTURED_RESULT.md`.
- **One domain well before many**: prefer a narrow, complete MVP over broad unfinished coverage. Don't add new `TaskDomain` values without wiring a constructor for them in `run_pipeline`.
- **No fake outputs**: generated assets must be real files in a structured format (jsonl preferred). Eval results must be reproducible.
- **Don't chase training**: the deliverable is the distillation pipeline and assets. LoRA/QLoRA configs can be realistic drafts only.
- **Stay in scope**: don't refactor unrelated parts of the repo or touch other workspace projects.
- **If blocked, be explicit**: state the exact blocker and the smallest next step instead of announcing that you are "now building core modules".
