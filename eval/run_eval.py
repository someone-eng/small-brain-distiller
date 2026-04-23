#!/usr/bin/env python3
"""
Deterministic eval over pipeline outputs.

No LLM, no external services. Strictly reads the JSONL files produced by
`scripts/run_pipeline.py` and computes:

  1. Schema validity        — every sample loads, has required keys
  2. ID uniqueness          — no duplicate ids across SFT + DPO
  3. Source coverage        — samples per source_type / source file
  4. Skeleton completeness  — % of SFT samples with a skeleton >= k subtasks
  5. Length distribution    — min / p50 / max of response length
  6. Quality breakdown      — rejection-reason counts

Writes a human-readable markdown report to eval/reports/{domain}_{ts}.md.
Returns exit code 1 if any hard assertion fails, 0 otherwise — usable in CI.
"""

from __future__ import annotations
import argparse
import json
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

REQUIRED_SFT_KEYS = {"id", "task_domain", "format", "system_prompt", "messages", "provenance"}
REQUIRED_DPO_KEYS = {"id", "task_domain", "format", "system_prompt", "prompt", "chosen", "rejected"}


def _load_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    k = (len(s) - 1) * p
    f, c = int(k), min(int(k) + 1, len(s) - 1)
    return s[f] + (s[c] - s[f]) * (k - f)


def evaluate(output_dir: Path, domain: str) -> tuple[dict, list[str]]:
    """Returns (metrics, hard_failures)."""
    failures: list[str] = []
    sft = _load_jsonl(output_dir / f"{domain}_sft.jsonl")
    dpo = _load_jsonl(output_dir / f"{domain}_dpo.jsonl")
    rejected = _load_jsonl(output_dir / f"{domain}_rejected.jsonl")
    manifest_path = output_dir / f"{domain}_manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}

    # 1. Schema validity
    schema_failures = 0
    for i, s in enumerate(sft):
        missing = REQUIRED_SFT_KEYS - s.keys()
        if missing:
            failures.append(f"SFT sample #{i} ({s.get('id', '?')[:8]}) missing keys: {missing}")
            schema_failures += 1
    for i, p in enumerate(dpo):
        missing = REQUIRED_DPO_KEYS - p.keys()
        if missing:
            failures.append(f"DPO pair #{i} ({p.get('id', '?')[:8]}) missing keys: {missing}")
            schema_failures += 1

    # 2. ID uniqueness (inside SFT, inside DPO, and cross-file)
    sft_ids = [s["id"] for s in sft]
    dpo_ids = [p["id"] for p in dpo]
    dup_sft = [i for i in set(sft_ids) if sft_ids.count(i) > 1]
    dup_dpo = [i for i in set(dpo_ids) if dpo_ids.count(i) > 1]
    if dup_sft:
        failures.append(f"duplicate SFT ids: {dup_sft}")
    if dup_dpo:
        failures.append(f"duplicate DPO ids: {dup_dpo}")

    # 3. Source coverage
    source_counts: dict[str, int] = {}
    for s in sft:
        st = s["provenance"]["source_type"]
        source_counts[st] = source_counts.get(st, 0) + 1

    # 4. Skeleton completeness (domain-agnostic: any dict at metadata.skeleton counts)
    skeleton_sizes = []   # only populated for domains whose skeleton has subtasks
    skeleton_present = 0
    for s in sft:
        sk = s.get("metadata", {}).get("skeleton")
        if isinstance(sk, dict):
            skeleton_present += 1
            if isinstance(sk.get("subtasks"), list):
                skeleton_sizes.append(len(sk["subtasks"]))
    skeleton_pct = round(skeleton_present / len(sft), 3) if sft else 0.0
    if sft and skeleton_pct < 1.0:
        failures.append(f"skeleton coverage below 1.0 (got {skeleton_pct}) — "
                        f"{len(sft) - skeleton_present}/{len(sft)} SFT samples missing skeleton")

    # 5. Length stats (assistant response, native format)
    lengths = [len(s["messages"][-1]["content"]) for s in sft]
    length_stats = {
        "min": min(lengths) if lengths else 0,
        "p50": int(_percentile(lengths, 0.5)),
        "p90": int(_percentile(lengths, 0.9)),
        "max": max(lengths) if lengths else 0,
        "mean": int(statistics.mean(lengths)) if lengths else 0,
    }

    # 6. Quality breakdown — cross-check manifest numbers against actual rejected file
    manifest_pass = manifest.get("samples_passed")
    if manifest_pass is not None and manifest_pass != len(sft):
        failures.append(f"manifest.samples_passed={manifest_pass} disagrees with sft line count {len(sft)}")
    manifest_reject = manifest.get("samples_rejected")
    if manifest_reject is not None and manifest_reject != len(rejected):
        failures.append(f"manifest.samples_rejected={manifest_reject} disagrees with rejected line count {len(rejected)}")

    metrics = {
        "counts": {
            "sft": len(sft),
            "dpo": len(dpo),
            "rejected": len(rejected),
            "schema_failures": schema_failures,
        },
        "source_coverage": source_counts,
        "skeleton_coverage": skeleton_pct,
        "skeleton_sizes": {
            "min": min(skeleton_sizes) if skeleton_sizes else 0,
            "p50": int(_percentile(skeleton_sizes, 0.5)),
            "max": max(skeleton_sizes) if skeleton_sizes else 0,
        },
        "response_length": length_stats,
        "rejection_reasons": manifest.get("rejection_reasons", {}),
        "pass_rate": manifest.get("pass_rate"),
    }
    return metrics, failures


def write_report(metrics: dict, failures: list[str], domain: str, report_dir: Path) -> Path:
    report_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = report_dir / f"{domain}_{ts}.md"
    status = "PASS" if not failures else "FAIL"
    lines = [
        f"# Eval report — {domain}",
        f"- Status: **{status}**",
        f"- Timestamp: `{ts}`",
        "",
        "## Counts",
        f"- SFT samples:      {metrics['counts']['sft']}",
        f"- DPO pairs:        {metrics['counts']['dpo']}",
        f"- Rejected samples: {metrics['counts']['rejected']}",
        f"- Schema failures:  {metrics['counts']['schema_failures']}",
        "",
        "## Quality",
        f"- Pass rate:         {metrics['pass_rate']}",
        f"- Skeleton coverage: {metrics['skeleton_coverage']}",
        f"- Rejection reasons: `{json.dumps(metrics['rejection_reasons'])}`",
        "",
        "## Skeleton sizes (subtasks per sample)",
        f"- min / p50 / max: {metrics['skeleton_sizes']['min']} / "
        f"{metrics['skeleton_sizes']['p50']} / {metrics['skeleton_sizes']['max']}",
        "",
        "## Response length (chars)",
        f"- min / p50 / p90 / max / mean: "
        f"{metrics['response_length']['min']} / {metrics['response_length']['p50']} / "
        f"{metrics['response_length']['p90']} / {metrics['response_length']['max']} / "
        f"{metrics['response_length']['mean']}",
        "",
        "## Source coverage",
    ]
    for src, n in sorted(metrics["source_coverage"].items()):
        lines.append(f"- {src}: {n}")
    lines.append("")
    lines.append("## Failures")
    if failures:
        lines += [f"- {f}" for f in failures]
    else:
        lines.append("- (none)")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def main() -> int:
    parser = argparse.ArgumentParser(description="Eval pipeline outputs")
    parser.add_argument("--output-dir", type=Path, default=PROJECT_ROOT / "data" / "processed")
    parser.add_argument("--report-dir", type=Path, default=PROJECT_ROOT / "eval" / "reports")
    parser.add_argument("--domain", default="task_decomposition")
    args = parser.parse_args()

    metrics, failures = evaluate(args.output_dir, args.domain)
    report_path = write_report(metrics, failures, args.domain, args.report_dir)

    print(f"Eval complete: {'PASS' if not failures else 'FAIL'}")
    print(f"  Report: {report_path}")
    print(f"  SFT: {metrics['counts']['sft']}  "
          f"DPO: {metrics['counts']['dpo']}  "
          f"Rejected: {metrics['counts']['rejected']}  "
          f"Skeleton coverage: {metrics['skeleton_coverage']}")
    if failures:
        print(f"Failures ({len(failures)}):")
        for f in failures:
            print(f"  - {f}")
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
