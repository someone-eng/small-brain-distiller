"""
Constructor: memory_write_decision

Given an observation, teach the model to decide whether to save it to
memory, what type, what name, and what content.

Source: memory-card markdown files. Each card is treated as the answer to
a (synthesized) observation: "given the first paragraph of the card body,
the teacher decided to write this memory as {type}/{name}".

Negative examples (skip decisions) are not synthesized here — we only
distill real writes. Skip-decision coverage is a follow-up.
"""

from __future__ import annotations
import re
from typing import Iterator

from ..schema import (
    SFTSample, Message, Provenance,
    TaskDomain, make_id,
)
from ..skeleton import parse_memory_write_decision

SYSTEM_PROMPT = (
    "You are a memory-write gatekeeper. Given an observation, decide whether "
    "it belongs in persistent memory. If yes, output a structured write decision "
    "with memory type (user | feedback | project | reference), a stable name, "
    "the rationale, and a 'how to apply' rule."
)

_PARA_SPLIT_RE = re.compile(r"\n\s*\n")


def _first_paragraph(body: str) -> str:
    """First non-empty paragraph, stripped."""
    for chunk in _PARA_SPLIT_RE.split(body):
        chunk = chunk.strip()
        if chunk:
            return chunk
    return ""


def extract_sft_from_memory_card(parsed: dict) -> Iterator[SFTSample]:
    """Yield one SFT sample per memory card, treating the card as the
    teacher's structured write decision."""
    body = parsed.get("body", "")
    memory_type = parsed.get("type", "")
    name = parsed.get("name", "")
    description = parsed.get("description", "")
    provenance: Provenance = parsed["provenance"]

    observation = _first_paragraph(body) or description
    if not observation:
        return

    skeleton = parse_memory_write_decision(observation, body, memory_type, name)
    if skeleton is None:
        return

    user_prompt = (
        f"Observation: {observation}\n\n"
        f"Should this be saved to persistent memory? "
        f"If yes, give the memory type, name, rationale, and how-to-apply rule."
    )

    sample_id = make_id(f"mem_write:{provenance.source_path}")
    yield SFTSample(
        id=sample_id,
        task_domain=TaskDomain.MEMORY_WRITE_DECISION,
        system_prompt=SYSTEM_PROMPT,
        messages=[
            Message(role="user", content=user_prompt),
            Message(role="assistant", content=skeleton.render()),
        ],
        provenance=provenance,
        metadata={
            "source": "memory_card",
            "skeleton": skeleton.to_dict(),
            "card_description": description,
        },
    )
