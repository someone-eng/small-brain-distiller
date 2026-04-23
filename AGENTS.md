# AGENTS.md

## Purpose
This repo builds Small-Brain Distiller: a data-governance and distillation pipeline for converting agent traces, skill docs, memory cards, and similar sources into structured training assets.

## Working Rules

1. **The pipeline must close**
   - Input samples -> transformed structured assets -> validation output.
   - Schema and adapters alone are not enough.

2. **Do not confuse scaffolding with completion**
   - Constructors, pipeline, outputs, eval, README, and STRUCTURED_RESULT are all part of completion.

3. **Pick one task domain and do it well first**
   - Prefer a narrow but complete MVP over broad unfinished coverage.

4. **No fake outputs**
   - Generated assets should be real files, ideally jsonl or other structured format.
   - Eval output should be real and reproducible.

5. **No unnecessary expansion**
   - Do not spend time on full training runs if the task is about distillation pipeline and asset generation.
   - LoRA/QLoRA config can be a realistic draft, but the core deliverable is the data pipeline.

6. **Modify only in scope**
   - Do not refactor unrelated repo parts.
   - Do not touch unrelated workspace projects.

7. **If blocked, be explicit**
   - Report the exact blocker and smallest next step.
   - Do not stop after saying you are now building core modules.

8. **Completion standard**
   - A task is only done when there is:
     - runnable pipeline
     - generated structured outputs
     - some evaluation result
     - README
     - STRUCTURED_RESULT.md
