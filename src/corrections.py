"""
Correction loop.

Reads `data/corrections.jsonl` (one JSON object per line):

    {"sample_id": "<id>", "action": "drop",          "reason": "..."}
    {"sample_id": "<id>", "action": "edit",          "fix_response": "<new assistant text>"}
    {"sample_id": "<id>", "action": "flip_to_dpo",   "fix_response": "<chosen>",  "reason": "..."}

`drop`         — removes the sample from the SFT output.
`edit`         — replaces the assistant response before quality scoring.
`flip_to_dpo`  — keeps the SFT sample as-is AND emits a DPOPair where the
                 ORIGINAL assistant text is rejected and `fix_response` is chosen.

Borrows dot-skill's correction-handler idea but routes fixes into training
data (SFT/DPO JSONL) instead of a runtime persona.md.
"""

from __future__ import annotations
import json
from pathlib import Path
from typing import Optional

from .schema import SFTSample, DPOPair, Message, make_id


def load_corrections(path: Optional[Path]) -> dict[str, dict]:
    """Return {sample_id: correction_record}. Missing file → empty dict."""
    if path is None or not path.exists():
        return {}
    out: dict[str, dict] = {}
    with open(path, "r", encoding="utf-8") as f:
        for i, line in enumerate(f, 1):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            rec = json.loads(line)
            if "sample_id" not in rec or "action" not in rec:
                raise ValueError(f"corrections line {i} missing sample_id/action: {rec}")
            if rec["action"] not in {"drop", "edit", "flip_to_dpo"}:
                raise ValueError(f"corrections line {i} unknown action: {rec['action']}")
            out[rec["sample_id"]] = rec
    return out


def apply_corrections(
    samples: list[SFTSample],
    corrections: dict[str, dict],
) -> tuple[list[SFTSample], list[DPOPair], dict]:
    """Apply corrections to a list of SFT samples.

    Returns (kept_samples, dpo_pairs, stats).
    Stats reports how many corrections fired and how many referenced unknown ids.
    """
    kept: list[SFTSample] = []
    dpo_pairs: list[DPOPair] = []
    dropped = 0
    edited = 0
    flipped = 0
    applied_ids: set[str] = set()

    for s in samples:
        rec = corrections.get(s.id)
        if rec is None:
            kept.append(s)
            continue
        applied_ids.add(s.id)
        action = rec["action"]

        if action == "drop":
            dropped += 1
            continue

        if action == "edit":
            new_text = rec.get("fix_response")
            if not new_text:
                raise ValueError(f"edit correction for {s.id} missing fix_response")
            # Replace assistant message; clear skeleton since it no longer matches rendered text.
            s.messages[-1] = Message(role="assistant", content=new_text)
            s.metadata = {**s.metadata, "corrected": True, "correction_reason": rec.get("reason", "")}
            edited += 1
            kept.append(s)
            continue

        if action == "flip_to_dpo":
            chosen_text = rec.get("fix_response")
            if not chosen_text:
                raise ValueError(f"flip_to_dpo correction for {s.id} missing fix_response")
            rejected_text = s.messages[-1].content
            pair = DPOPair(
                id=make_id(f"dpo_from:{s.id}"),
                task_domain=s.task_domain,
                system_prompt=s.system_prompt,
                prompt_messages=[s.messages[0]],
                chosen=[Message(role="assistant", content=chosen_text)],
                rejected=[Message(role="assistant", content=rejected_text)],
                provenance=s.provenance,
                preference_reason=rec.get("reason", ""),
                metadata={"derived_from_sft": s.id},
            )
            dpo_pairs.append(pair)
            flipped += 1
            kept.append(s)
            continue

    unknown_ids = [cid for cid in corrections if cid not in applied_ids]
    stats = {
        "dropped": dropped,
        "edited": edited,
        "flipped_to_dpo": flipped,
        "unknown_ids": unknown_ids,
        "total_applied": dropped + edited + flipped,
    }
    return kept, dpo_pairs, stats
