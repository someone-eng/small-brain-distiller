"""
Data schema definitions for Small-Brain Distiller.

Three output formats:
1. SFT (Supervised Fine-Tuning) samples - instruction/context/response
2. DPO (Direct Preference Optimization) pairs - chosen/rejected with shared prompt
3. Trajectory records - full agent action sequences for process supervision
"""

from __future__ import annotations
from dataclasses import dataclass, field, asdict
from enum import Enum
from typing import Optional
import json
import hashlib


class SourceType(Enum):
    SESSION_TRANSCRIPT = "session_transcript"
    SKILL_DOC = "skill_doc"
    MEMORY_CARD = "memory_card"
    TASK_TRACE = "task_trace"


class TaskDomain(Enum):
    TASK_DECOMPOSITION = "task_decomposition"
    MEMORY_WRITE_DECISION = "memory_write_decision"
    RETRIEVAL_ROUTING = "retrieval_routing"
    CONTEXT_PACKING = "context_packing"


class SampleFormat(Enum):
    SFT = "sft"
    DPO = "dpo"
    TRAJECTORY = "trajectory"


@dataclass
class Provenance:
    """Track where a sample came from."""
    source_type: SourceType
    source_path: str
    timestamp: Optional[str] = None
    agent_id: Optional[str] = None
    session_id: Optional[str] = None

    def to_dict(self) -> dict:
        d = asdict(self)
        d["source_type"] = self.source_type.value
        return d


@dataclass
class Message:
    """A single turn in a conversation."""
    role: str  # "system" | "user" | "assistant" | "tool"
    content: str
    tool_calls: Optional[list[dict]] = None
    tool_result: Optional[str] = None

    def to_dict(self) -> dict:
        d = {"role": self.role, "content": self.content}
        if self.tool_calls:
            d["tool_calls"] = self.tool_calls
        if self.tool_result:
            d["tool_result"] = self.tool_result
        return d


@dataclass
class SFTSample:
    """Supervised fine-tuning sample in ShareGPT-compatible format."""
    id: str
    task_domain: TaskDomain
    system_prompt: str
    messages: list[Message]
    provenance: Provenance
    metadata: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "task_domain": self.task_domain.value,
            "format": "sft",
            "system_prompt": self.system_prompt,
            "messages": [m.to_dict() for m in self.messages],
            "provenance": self.provenance.to_dict(),
            "metadata": self.metadata,
        }

    def to_jsonl(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False)

    def to_sharegpt(self) -> dict:
        """ShareGPT-format view used by axolotl / LLaMA-Factory.
        Role map: system→system, user→human, assistant→gpt, tool→tool.
        """
        role_map = {"system": "system", "user": "human", "assistant": "gpt", "tool": "tool"}
        convs = [{"from": "system", "value": self.system_prompt}]
        for m in self.messages:
            convs.append({"from": role_map.get(m.role, m.role), "value": m.content})
        return {
            "id": self.id,
            "conversations": convs,
            "metadata": {"task_domain": self.task_domain.value, "source": self.provenance.source_path},
        }


@dataclass
class DPOPair:
    """Direct Preference Optimization pair."""
    id: str
    task_domain: TaskDomain
    system_prompt: str
    prompt_messages: list[Message]  # shared context up to the decision point
    chosen: list[Message]           # preferred continuation
    rejected: list[Message]         # non-preferred continuation
    provenance: Provenance
    preference_reason: str = ""
    metadata: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "task_domain": self.task_domain.value,
            "format": "dpo",
            "system_prompt": self.system_prompt,
            "prompt": [m.to_dict() for m in self.prompt_messages],
            "chosen": [m.to_dict() for m in self.chosen],
            "rejected": [m.to_dict() for m in self.rejected],
            "preference_reason": self.preference_reason,
            "provenance": self.provenance.to_dict(),
            "metadata": self.metadata,
        }

    def to_jsonl(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False)


@dataclass
class TrajectoryStep:
    """A single step in an agent trajectory."""
    step_index: int
    thought: str
    action: str
    action_input: dict
    observation: str
    reward_signal: Optional[float] = None

    def to_dict(self) -> dict:
        d = asdict(self)
        return d


@dataclass
class TrajectoryRecord:
    """Full agent trajectory for process supervision training."""
    id: str
    task_domain: TaskDomain
    task_description: str
    steps: list[TrajectoryStep]
    outcome: str  # "success" | "failure" | "partial"
    provenance: Provenance
    metadata: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "task_domain": self.task_domain.value,
            "format": "trajectory",
            "task_description": self.task_description,
            "steps": [s.to_dict() for s in self.steps],
            "outcome": self.outcome,
            "provenance": self.provenance.to_dict(),
            "metadata": self.metadata,
        }

    def to_jsonl(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False)


def make_id(content: str) -> str:
    """Generate deterministic ID from content."""
    return hashlib.sha256(content.encode()).hexdigest()[:16]
