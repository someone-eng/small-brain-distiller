"""
Distillation pipeline.

Flow: raw files → adapter → constructor → quality gate → JSONL outputs

Outputs in `output_dir/`:
  {domain}_sft.jsonl         - passed SFT samples (canonical)
  {domain}_rejected.jsonl    - samples that failed quality rules (with reasons)
  {domain}_manifest.json     - run stats and quality metrics
"""

from __future__ import annotations
import json
from pathlib import Path

from .schema import SFTSample, DPOPair, SourceType, TaskDomain
from .adapters import auto_detect_type, load_source
from .quality import score, dedup, RULES
from .corrections import load_corrections, apply_corrections
from .constructors.task_decomposition import (
    extract_sft_from_session,
    extract_sft_from_trace,
)
from .constructors.memory_write_decision import extract_sft_from_memory_card


def discover_raw_files(raw_dir: Path) -> list[Path]:
    extensions = {".json", ".md"}
    return sorted(p for p in raw_dir.iterdir() if p.suffix.lower() in extensions)


def _construct_samples(
    raw_files: list[Path],
    domain: TaskDomain,
) -> tuple[list[SFTSample], int, list[dict]]:
    samples: list[SFTSample] = []
    skipped = 0
    errors: list[dict] = []

    for path in raw_files:
        source_type = auto_detect_type(path)
        try:
            parsed = load_source(path, source_type)
        except Exception as e:
            errors.append({"file": str(path), "error": str(e)})
            continue

        if domain == TaskDomain.TASK_DECOMPOSITION:
            if source_type == SourceType.SESSION_TRANSCRIPT:
                samples.extend(extract_sft_from_session(parsed))
            elif source_type == SourceType.TASK_TRACE:
                samples.extend(extract_sft_from_trace(parsed))
            else:
                skipped += 1
        elif domain == TaskDomain.MEMORY_WRITE_DECISION:
            if source_type == SourceType.MEMORY_CARD:
                samples.extend(extract_sft_from_memory_card(parsed))
            else:
                skipped += 1
        else:
            skipped += 1

    return samples, skipped, errors


def run_pipeline(
    raw_dir: Path,
    output_dir: Path,
    domain: TaskDomain = TaskDomain.TASK_DECOMPOSITION,
    corrections_path: Path | None = None,
) -> dict:
    output_dir.mkdir(parents=True, exist_ok=True)
    raw_files = discover_raw_files(raw_dir)

    samples, skipped, errors = _construct_samples(raw_files, domain)
    samples, dup_dropped = dedup(samples)

    corrections = load_corrections(corrections_path)
    samples, dpo_pairs, correction_stats = apply_corrections(samples, corrections)

    passed: list[SFTSample] = []
    rejected: list[dict] = []
    reason_counts: dict[str, int] = {name: 0 for name, _ in RULES}
    reason_counts["duplicate_id"] = len(dup_dropped)
    for s, reason in dup_dropped:
        rejected.append({
            "id": s.id,
            "reasons": ["duplicate_id"],
            "source": s.provenance.source_path,
            "sample": s.to_dict(),
        })

    for s in samples:
        r = score(s)
        if r.passed:
            passed.append(s)
        else:
            rejected.append({
                "id": s.id,
                "reasons": r.reasons,
                "signals": r.signals,
                "source": s.provenance.source_path,
                "sample": s.to_dict(),
            })
            for reason in r.reasons:
                reason_counts[reason] = reason_counts.get(reason, 0) + 1

    sft_path = output_dir / f"{domain.value}_sft.jsonl"
    with open(sft_path, "w", encoding="utf-8") as f:
        for s in passed:
            f.write(s.to_jsonl() + "\n")

    sharegpt_path = output_dir / f"{domain.value}_sharegpt.jsonl"
    with open(sharegpt_path, "w", encoding="utf-8") as f:
        for s in passed:
            f.write(json.dumps(s.to_sharegpt(), ensure_ascii=False) + "\n")

    rejected_path = output_dir / f"{domain.value}_rejected.jsonl"
    with open(rejected_path, "w", encoding="utf-8") as f:
        for r in rejected:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    dpo_path = output_dir / f"{domain.value}_dpo.jsonl"
    with open(dpo_path, "w", encoding="utf-8") as f:
        for p in dpo_pairs:
            f.write(p.to_jsonl() + "\n")

    total_considered = len(passed) + len(rejected)
    manifest = {
        "domain": domain.value,
        "total_raw_files": len(raw_files),
        "samples_constructed": total_considered,
        "samples_passed": len(passed),
        "samples_rejected": len(rejected),
        "pass_rate": round(len(passed) / total_considered, 3) if total_considered else 0.0,
        "rejection_reasons": {k: v for k, v in reason_counts.items() if v},
        "corrections": correction_stats,
        "dpo_pairs_emitted": len(dpo_pairs),
        "skipped_files": skipped,
        "errors": errors,
        "outputs": {
            "sft": str(sft_path),
            "sharegpt": str(sharegpt_path),
            "rejected": str(rejected_path),
            "dpo": str(dpo_path),
        },
    }
    manifest_path = output_dir / f"{domain.value}_manifest.json"
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, ensure_ascii=False)

    return manifest
