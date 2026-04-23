"""
Constructor: task_decomposition

Extracts SFT samples from session transcripts where the assistant
decomposes a user request into ordered, dependency-aware sub-tasks.

Skeleton-guided: raw text goes through `parse_task_decomposition` so the
emitted sample's assistant response is a canonical rendering. The original
text is kept in metadata.raw_response for debugging / DPO flipping.
"""

from __future__ import annotations
import re
from typing import Iterator

from ..schema import (
    SFTSample, Message, Provenance,
    TaskDomain, make_id,
)
from ..skeleton import parse_task_decomposition, TaskDecompositionSkeleton, Subtask

SYSTEM_PROMPT = (
    "You are a task-decomposition assistant. Given a user request, "
    "break it into discrete, dependency-ordered sub-tasks. "
    "For each sub-task, state what it does and what it depends on. "
    "Identify which sub-tasks can run in parallel."
)

_NUMBERED_STEP_RE = re.compile(r"^\s*\d+\.\s+", re.MULTILINE)


def extract_sft_from_session(parsed: dict) -> Iterator[SFTSample]:
    """Yield SFT samples from a parsed session transcript."""
    messages: list[Message] = parsed["messages"]
    provenance: Provenance = parsed["provenance"]

    for i in range(len(messages) - 1):
        user_msg = messages[i]
        asst_msg = messages[i + 1]

        if user_msg.role != "user" or asst_msg.role != "assistant":
            continue
        if len(_NUMBERED_STEP_RE.findall(asst_msg.content)) < 3:
            continue

        skeleton = parse_task_decomposition(user_msg.content, asst_msg.content)
        if skeleton is None or not skeleton.is_complete():
            continue

        sample_id = make_id(f"task_decomp:{provenance.source_path}:{i}")
        yield SFTSample(
            id=sample_id,
            task_domain=TaskDomain.TASK_DECOMPOSITION,
            system_prompt=SYSTEM_PROMPT,
            messages=[
                Message(role="user", content=user_msg.content),
                Message(role="assistant", content=skeleton.render()),
            ],
            provenance=provenance,
            metadata={
                "turn_index": i,
                "step_count": len(skeleton.subtasks),
                "skeleton": skeleton.to_dict(),
                "raw_response": asst_msg.content,
                "source": "session",
            },
        )


def extract_sft_from_trace(parsed: dict) -> Iterator[SFTSample]:
    """Yield one SFT sample from a task trace by synthesizing a skeleton
    directly from the trajectory steps."""
    steps = parsed.get("steps", [])
    task = parsed.get("task", "")
    if len(steps) < 3 or not task:
        return

    subtasks = []
    for i, step in enumerate(steps, 1):
        action = getattr(step, "action", "")
        thought = getattr(step, "thought", str(step))
        desc = f"**{action}** — {thought}" if action else thought
        subtasks.append(Subtask(
            id=str(i),
            desc=desc,
            depends_on=[str(i - 1)] if i > 1 else [],
            parallelizable=False,
        ))
    skeleton = TaskDecompositionSkeleton(
        goal=task,
        subtasks=subtasks,
        critical_path=[s.id for s in subtasks],
        risks=[],
    )

    provenance: Provenance = parsed["provenance"]
    sample_id = make_id(f"task_decomp_trace:{provenance.source_path}")

    yield SFTSample(
        id=sample_id,
        task_domain=TaskDomain.TASK_DECOMPOSITION,
        system_prompt=SYSTEM_PROMPT,
        messages=[
            Message(role="user", content=task),
            Message(role="assistant", content=skeleton.render()),
        ],
        provenance=provenance,
        metadata={
            "source": "task_trace",
            "step_count": len(steps),
            "outcome": parsed.get("outcome", "unknown"),
            "skeleton": skeleton.to_dict(),
        },
    )
