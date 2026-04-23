"""
Structured skeletons for task-domain samples.

A skeleton is the "shape" we want every sample of a given task domain to fit.
Inspired by dot-skill's 5-layer persona template: instead of storing whatever
the teacher happened to produce, parse it into a canonical structure so
downstream training sees a uniform schema.

Each domain defines:
- a dataclass skeleton with required/optional fields
- a deterministic `parse_*` function that maps raw text → skeleton or None
- a `render` method that serializes skeleton → normalized response text
"""

from __future__ import annotations
from dataclasses import dataclass, field, asdict
from typing import Optional
import re


# ── Task-decomposition skeleton ────────────────────────────────────────────

@dataclass
class Subtask:
    id: str
    desc: str
    depends_on: list[str] = field(default_factory=list)
    parallelizable: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class TaskDecompositionSkeleton:
    goal: str
    subtasks: list[Subtask]
    critical_path: list[str] = field(default_factory=list)
    risks: list[str] = field(default_factory=list)

    def is_complete(self) -> bool:
        return bool(self.goal) and len(self.subtasks) >= 3

    def to_dict(self) -> dict:
        return {
            "goal": self.goal,
            "subtasks": [s.to_dict() for s in self.subtasks],
            "critical_path": self.critical_path,
            "risks": self.risks,
        }

    def render(self) -> str:
        """Render skeleton back to normalized markdown response."""
        lines = [f"**Goal:** {self.goal}", "", "**Sub-tasks:**"]
        for s in self.subtasks:
            deps = f" (depends on: {', '.join(s.depends_on)})" if s.depends_on else ""
            par = " [parallelizable]" if s.parallelizable else ""
            lines.append(f"{s.id}. {s.desc}{deps}{par}")
        if self.critical_path:
            lines += ["", f"**Critical path:** {' → '.join(self.critical_path)}"]
        if self.risks:
            lines += ["", "**Risks:**"]
            lines += [f"- {r}" for r in self.risks]
        return "\n".join(lines)


# ── Memory-write-decision skeleton ─────────────────────────────────────────

_VALID_MEMORY_TYPES = {"user", "feedback", "project", "reference"}


@dataclass
class MemoryWriteSkeleton:
    """Decision about whether an observation should be committed to memory,
    and if so as what type / name / content."""
    observation: str
    decision: str          # "write" | "skip"
    memory_type: str = ""  # empty when decision == "skip"
    name: str = ""
    why: str = ""
    how_to_apply: str = ""

    def is_complete(self) -> bool:
        if not self.observation or self.decision not in {"write", "skip"}:
            return False
        if self.decision == "write":
            return bool(self.memory_type) and self.memory_type in _VALID_MEMORY_TYPES and bool(self.name)
        return True

    def to_dict(self) -> dict:
        return asdict(self)

    def render(self) -> str:
        lines = [f"**Decision:** {self.decision}"]
        if self.decision == "write":
            lines += [
                f"**Type:** {self.memory_type}",
                f"**Name:** {self.name}",
            ]
            if self.why:
                lines.append(f"**Why:** {self.why}")
            if self.how_to_apply:
                lines.append(f"**How to apply:** {self.how_to_apply}")
        return "\n".join(lines)


_MEM_WHY_RE = re.compile(r"\*\*Why:\*\*\s*(.+?)(?=\n\s*\*\*|\Z)", re.S)
_MEM_HOW_RE = re.compile(r"\*\*How to apply:\*\*\s*(.+?)(?=\n\s*\*\*|\Z)", re.S)


def parse_memory_write_decision(
    observation: str,
    body: str,
    memory_type: str,
    name: str,
) -> Optional[MemoryWriteSkeleton]:
    """Deterministic extractor. `body` is the memory-card body (post-frontmatter);
    `observation` is the first paragraph that triggered the decision."""
    if not observation or not memory_type:
        return None
    why_m = _MEM_WHY_RE.search(body)
    how_m = _MEM_HOW_RE.search(body)
    skeleton = MemoryWriteSkeleton(
        observation=observation.strip(),
        decision="write",
        memory_type=memory_type.strip(),
        name=name.strip(),
        why=why_m.group(1).strip() if why_m else "",
        how_to_apply=how_m.group(1).strip() if how_m else "",
    )
    return skeleton if skeleton.is_complete() else None


# ── Parser ─────────────────────────────────────────────────────────────────

_STEP_LINE_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\.\s+(.+?)\s*$", re.MULTILINE)
_BOLD_NAME_RE = re.compile(r"\*\*([^*]+?)\*\*")
_DEP_HINTS = [
    (re.compile(r"\b(?:depends on|after)\s+step[s]?\s+([\d.,\s&and]+)", re.I),
     lambda m: _parse_step_ids(m.group(1))),
    (re.compile(r"\bonly after\s+(?:all\s+)?(?:tests?\s+pass|step[s]?\s+([\d.,\s&and]+))", re.I),
     lambda m: _parse_step_ids(m.group(1) or "")),
]
_PARALLEL_RE = re.compile(r"\b(?:in parallel|can run in parallel|parallelizable)\b", re.I)
_PARALLEL_SPAN_RE = re.compile(
    r"steps?\s+(\d+)\s*[-–to]{1,3}\s*(\d+)\s+can\s+run\s+in\s+parallel", re.I
)
_RISK_RE = re.compile(r"^[\s\-*]*(?:risk|warning|caveat|gotcha)[:：]\s*(.+)$", re.I | re.MULTILINE)


def _parse_step_ids(s: str) -> list[str]:
    """'2, 3 and 4.' → ['2', '3', '4']. Trailing punctuation stripped."""
    if not s:
        return []
    out = []
    for t in re.split(r"[,\s&]+|\band\b", s):
        t = t.strip().rstrip(".")
        if t and all(c.isdigit() or c == "." for c in t) and t[0].isdigit():
            out.append(t)
    return out


def _extract_goal(user_content: str) -> str:
    """First non-empty sentence or line, trimmed to 200 chars."""
    for line in user_content.splitlines():
        line = line.strip()
        if line:
            # cut at first sentence terminator if reasonably long
            m = re.search(r"^(.+?[.?!])\s", line + " ")
            goal = m.group(1) if m else line
            return goal[:200]
    return user_content[:200].strip()


def parse_task_decomposition(user_content: str, asst_content: str) -> Optional[TaskDecompositionSkeleton]:
    """Deterministic extractor. Returns None if not enough structure found."""
    subtasks: list[Subtask] = []
    for m in _STEP_LINE_RE.finditer(asst_content):
        step_id, body = m.group(1), m.group(2).strip()
        bold = _BOLD_NAME_RE.search(body)
        if bold:
            name = bold.group(1).strip()
            rest = _BOLD_NAME_RE.sub("", body).lstrip(" —-:").strip()
            desc = f"{name} — {rest}" if rest else name
        else:
            desc = body
        # collect dependency ids
        deps: list[str] = []
        for rx, extractor in _DEP_HINTS:
            for dm in rx.finditer(body):
                deps.extend(extractor(dm))
        # parallel flag
        par = bool(_PARALLEL_RE.search(body))
        subtasks.append(Subtask(id=step_id, desc=desc, depends_on=sorted(set(deps)), parallelizable=par))

    if len(subtasks) < 3:
        return None

    # Span-level parallel hints ("Steps 1-3 can run in parallel")
    for m in _PARALLEL_SPAN_RE.finditer(asst_content):
        lo, hi = int(m.group(1)), int(m.group(2))
        for s in subtasks:
            base = s.id.split(".")[0]
            if base.isdigit() and lo <= int(base) <= hi:
                s.parallelizable = True

    risks = [m.group(1).strip() for m in _RISK_RE.finditer(asst_content)]

    # Critical path: ids of non-parallelizable subtasks in order
    critical_path = [s.id for s in subtasks if not s.parallelizable]

    return TaskDecompositionSkeleton(
        goal=_extract_goal(user_content),
        subtasks=subtasks,
        critical_path=critical_path,
        risks=risks,
    )
