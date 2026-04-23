# Small-Brain Distiller

Turn raw agent artifacts — session transcripts, task traces, memory cards, skill docs — into **structured, quality-gated training data** (SFT / DPO / ShareGPT JSONL) ready to fine-tune a smaller model.

The "small brain" framing: **let a big agent (Claude, Codex, etc.) do the hard work once, then distill its real behavior into training data so a cheap 3-7B model can take over the repetitive subtasks.**

## What this is NOT

This is **not** a runtime "skill" or persona-clone tool like [`titanwings/colleague-skill`](https://github.com/titanwings/colleague-skill). Those tools externalize knowledge into markdown that a strong model reads at inference time. This project goes the other direction: it produces **training data that updates model weights**. Complementary tools, different stages of the pipeline.

| | `colleague-skill` | `small-brain-distiller` |
|---|---|---|
| Produces | `persona.md` + `work.md` | `*.jsonl` training files |
| Consumed by | Big model at **runtime** (prompt injection) | Trainer at **offline training time** (weight update) |
| Knowledge lives in | The prompt | The model itself |
| "Turn it off" | Disable the skill → effect vanishes | Trained checkpoint keeps it forever |

## Quick start

Zero third-party deps. Python 3.10+.

```bash
# 1. Drop raw artifacts into data/raw/
#    Supported: *session*.json | *trace*.json | *.md (with/without frontmatter)
cp ~/.claude/projects/<proj>/*.jsonl data/raw/

# 2. Run the pipeline
python3 scripts/run_pipeline.py --domain task_decomposition

# 3. Inspect outputs
ls data/processed/
#   task_decomposition_sft.jsonl        ← native format
#   task_decomposition_sharegpt.jsonl   ← axolotl / LLaMA-Factory-ready
#   task_decomposition_dpo.jsonl        ← DPO pairs (from corrections)
#   task_decomposition_rejected.jsonl   ← with failure reason codes
#   task_decomposition_manifest.json    ← run stats

# 4. Check quality
python3 eval/run_eval.py --domain task_decomposition
#   → eval/reports/task_decomposition_<ts>.md

# 5. Run tests
python3 -m unittest discover -s tests
```

## Supported task domains

| Domain | Status | Raw sources |
|---|---|---|
| `task_decomposition`      | ✅ wired | session transcripts, task traces |
| `memory_write_decision`   | ✅ wired | memory-card markdown (frontmatter with `type:`) |
| `retrieval_routing`       | scaffold only | — |
| `context_packing`         | scaffold only | — |

Per `AGENTS.md` rule 3: one domain well before many. Adding a domain is a single file under `src/constructors/` plus a dispatch branch in `src/pipeline.py`.

## Corrections loop

When you read a rejected or low-quality sample, write a line in `data/corrections.jsonl` and re-run:

```jsonl
{"sample_id": "<id>", "action": "drop",        "reason": "..."}
{"sample_id": "<id>", "action": "edit",        "fix_response": "<new text>"}
{"sample_id": "<id>", "action": "flip_to_dpo", "fix_response": "<chosen>"}
```

- `drop`        — removes from the SFT output.
- `edit`        — rewrites the assistant message; re-scored by the quality gate.
- `flip_to_dpo` — keeps the SFT sample **and** emits a DPO pair where the fix is `chosen` and the original becomes `rejected`. This is how free SFT data turns into DPO data.

## Design notes

Three ideas borrowed from `colleague-skill` — each verified with a test:

1. **Structured skeleton extraction** (their "5-layer persona template").
   Every constructor defines a `Skeleton` dataclass with `is_complete()`. Raw text is parsed into a canonical structure so downstream training sees a uniform schema. See `src/skeleton.py`.
2. **Correction loop as first-class input** (their `correction_handler.md`).
   Human fixes flow back into training data, not a runtime prompt. See `src/corrections.py`.
3. **Explicit quality gate with reason codes** (their `quality_check.py`).
   Bad samples are rejected loudly into `*_rejected.jsonl` with a reason code, never silently dropped. See `src/quality.py`.

Explicitly avoided: LLM-in-the-loop (everything deterministic, reproducible, free), runtime prompt injection (we update weights, not prompts), and their lack of quantitative eval (see `eval/run_eval.py`).

## Architecture

```
data/raw/
   │                                     ┌── skeleton check (is_complete)
   ▼                                     ▼
adapters ──► constructor (per-domain) ──► dedup ──► apply_corrections ──► quality gate
                                                         │                     │
                                                         ▼                     ▼
                                                   *_dpo.jsonl           *_sft.jsonl
                                                                         *_sharegpt.jsonl
                                                                         *_rejected.jsonl
                                                                         *_manifest.json
```

| Module | Role |
|---|---|
| `src/schema.py`         | `SFTSample` / `DPOPair` / `TrajectoryRecord` + enums, `to_sharegpt()` |
| `src/adapters.py`       | Per-source-type parsers (session, trace, memory card, skill doc) |
| `src/skeleton.py`       | Domain skeleton dataclasses + deterministic parsers |
| `src/constructors/`     | Per-domain sample constructors |
| `src/quality.py`        | Rule-based gate with reason codes |
| `src/corrections.py`    | drop / edit / flip_to_dpo |
| `src/pipeline.py`       | Glue — dispatches domain → constructor → gate → writers |
| `eval/run_eval.py`      | Deterministic report (schema, dedup, skeleton coverage, length stats) |

## How agents actually use this

This is a **CLI / batch tool**, not an MCP server or agent skill. Five ways to wire it up:

| Agent | Wire-up |
|---|---|
| Claude Code  | `cp ~/.claude/projects/<proj>/*.jsonl data/raw/` → run pipeline |
| Codex        | `cp ~/.codex/sessions/*.json data/raw/` → run pipeline |
| OpenCode     | Export transcript → drop into `data/raw/` |
| OpenClaw     | `cp ~/.openclaw/workspace/state/*.json data/raw/` → run pipeline |
| Hermes       | Dump state → feed as session transcript |

The intended loop: run the pipeline periodically → fine-tune a small model on `*_sharegpt.jsonl` using axolotl/LLaMA-Factory → deploy the small model as an MCP server → route the big agent's high-frequency subtasks to it.

## Project completion checklist (from `AGENTS.md`)

- [x] Runnable pipeline — `scripts/run_pipeline.py`
- [x] Generated structured outputs — 4 JSONL files + manifest per run
- [x] Evaluation result — `eval/reports/*.md`, reproducible
- [x] README — this file
- [x] `STRUCTURED_RESULT.md` — before/after metrics per optimization

## License

MIT
