#!/usr/bin/env python3
"""CLI entry point for the distillation pipeline."""

import argparse
import json
import sys
from pathlib import Path

# Add project root to path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from src.pipeline import run_pipeline
from src.schema import TaskDomain


def main():
    parser = argparse.ArgumentParser(description="Small-Brain Distiller pipeline")
    parser.add_argument(
        "--raw-dir",
        type=Path,
        default=PROJECT_ROOT / "data" / "raw",
        help="Directory containing raw source files",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=PROJECT_ROOT / "data" / "processed",
        help="Directory for output JSONL files",
    )
    parser.add_argument(
        "--domain",
        choices=[d.value for d in TaskDomain],
        default="task_decomposition",
        help="Task domain to extract",
    )
    parser.add_argument(
        "--corrections",
        type=Path,
        default=PROJECT_ROOT / "data" / "corrections.jsonl",
        help="Path to corrections JSONL (ignored if missing)",
    )
    args = parser.parse_args()

    domain = TaskDomain(args.domain)
    print(f"Running pipeline: domain={domain.value}")
    print(f"  raw_dir:     {args.raw_dir}")
    print(f"  output_dir:  {args.output_dir}")
    print(f"  corrections: {args.corrections} "
          f"({'present' if args.corrections.exists() else 'absent'})")

    manifest = run_pipeline(args.raw_dir, args.output_dir, domain, args.corrections)

    print(f"\nDone.")
    print(f"  Raw files scanned:   {manifest['total_raw_files']}")
    print(f"  Samples constructed: {manifest['samples_constructed']}")
    print(f"  Passed:              {manifest['samples_passed']}")
    print(f"  Rejected:            {manifest['samples_rejected']}")
    print(f"  Pass rate:           {manifest['pass_rate']}")
    if manifest.get("rejection_reasons"):
        print(f"  Rejection reasons:   {manifest['rejection_reasons']}")
    if manifest.get("corrections", {}).get("total_applied"):
        print(f"  Corrections applied: {manifest['corrections']}")
    if manifest.get("dpo_pairs_emitted"):
        print(f"  DPO pairs emitted:   {manifest['dpo_pairs_emitted']}")
    print(f"  Skipped:             {manifest['skipped_files']}")
    if manifest["errors"]:
        print(f"  Errors:              {len(manifest['errors'])}")
        for e in manifest["errors"]:
            print(f"    - {e['file']}: {e['error']}")
    for name, path in manifest["outputs"].items():
        print(f"  Output [{name}]: {path}")


if __name__ == "__main__":
    main()
