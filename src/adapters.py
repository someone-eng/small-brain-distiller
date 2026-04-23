"""
Source adapters: parse raw data sources into intermediate representations.

Each adapter takes a file path or raw content and yields structured records
that can be fed into sample constructors.
"""

from __future__ import annotations
import json
import re
from pathlib import Path
from typing import Iterator
from .schema import (
    Message, Provenance, SourceType, TrajectoryStep,
)


# ── Session Transcript Adapter ──────────────────────────────────────────

def parse_session_transcript(path: Path) -> dict:
    """Parse a Claude Code / agent session transcript (JSON or JSONL).

    Expected format: list of message objects with role/content fields,
    or a wrapper object with a "messages" key.
    """
    raw = path.read_text(encoding="utf-8")

    # Try JSON array or object first
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        # Try JSONL
        data = [json.loads(line) for line in raw.strip().splitlines() if line.strip()]

    # Normalize to list of messages
    if isinstance(data, dict):
        messages_raw = data.get("messages", data.get("turns", []))
        meta = {k: v for k, v in data.items() if k not in ("messages", "turns")}
    elif isinstance(data, list):
        messages_raw = data
        meta = {}
    else:
        raise ValueError(f"Unexpected format in {path}")

    messages = []
    for m in messages_raw:
        role = m.get("role", "unknown")
        content = m.get("content", "")
        if isinstance(content, list):
            # Handle content blocks (anthropic format)
            content = "\n".join(
                block.get("text", str(block))
                for block in content
                if isinstance(block, dict)
            )
        messages.append(Message(
            role=role,
            content=content,
            tool_calls=m.get("tool_calls"),
            tool_result=m.get("tool_result"),
        ))

    provenance = Provenance(
        source_type=SourceType.SESSION_TRANSCRIPT,
        source_path=str(path),
        session_id=meta.get("session_id", path.stem),
        agent_id=meta.get("agent_id"),
        timestamp=meta.get("timestamp"),
    )

    return {"messages": messages, "provenance": provenance, "metadata": meta}


# ── Skill Doc Adapter ────────────────────────────────────────────────────

def parse_skill_doc(path: Path) -> dict:
    """Parse a skill markdown file into structured instruction data."""
    raw = path.read_text(encoding="utf-8")

    # Extract frontmatter
    frontmatter = {}
    body = raw
    fm_match = re.match(r"^---\n(.*?)\n---\n(.*)$", raw, re.DOTALL)
    if fm_match:
        for line in fm_match.group(1).splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                frontmatter[k.strip()] = v.strip()
        body = fm_match.group(2).strip()

    # Extract sections
    sections = {}
    current_heading = "preamble"
    current_lines = []
    for line in body.splitlines():
        if line.startswith("# "):
            if current_lines:
                sections[current_heading] = "\n".join(current_lines).strip()
            current_heading = line.lstrip("# ").strip()
            current_lines = []
        else:
            current_lines.append(line)
    if current_lines:
        sections[current_heading] = "\n".join(current_lines).strip()

    provenance = Provenance(
        source_type=SourceType.SKILL_DOC,
        source_path=str(path),
    )

    return {
        "name": frontmatter.get("name", path.stem),
        "description": frontmatter.get("description", ""),
        "body": body,
        "sections": sections,
        "frontmatter": frontmatter,
        "provenance": provenance,
    }


# ── Memory Card Adapter ─────────────────────────────────────────────────

def parse_memory_card(path: Path) -> dict:
    """Parse a memory card markdown file (with frontmatter)."""
    raw = path.read_text(encoding="utf-8")

    frontmatter = {}
    body = raw
    fm_match = re.match(r"^---\n(.*?)\n---\n(.*)$", raw, re.DOTALL)
    if fm_match:
        for line in fm_match.group(1).splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                frontmatter[k.strip()] = v.strip()
        body = fm_match.group(2).strip()

    provenance = Provenance(
        source_type=SourceType.MEMORY_CARD,
        source_path=str(path),
    )

    return {
        "name": frontmatter.get("name", path.stem),
        "type": frontmatter.get("type", "unknown"),
        "description": frontmatter.get("description", ""),
        "body": body,
        "frontmatter": frontmatter,
        "provenance": provenance,
    }


# ── Task Trace Adapter ──────────────────────────────────────────────────

def parse_task_trace(path: Path) -> dict:
    """Parse a task trace JSON file into trajectory steps."""
    raw = path.read_text(encoding="utf-8")
    data = json.loads(raw)

    steps = []
    for i, step in enumerate(data.get("steps", [])):
        steps.append(TrajectoryStep(
            step_index=i,
            thought=step.get("thought", ""),
            action=step.get("action", ""),
            action_input=step.get("action_input", {}),
            observation=step.get("observation", ""),
            reward_signal=step.get("reward", None),
        ))

    provenance = Provenance(
        source_type=SourceType.TASK_TRACE,
        source_path=str(path),
        session_id=data.get("session_id"),
        agent_id=data.get("agent_id"),
        timestamp=data.get("timestamp"),
    )

    return {
        "task": data.get("task", ""),
        "outcome": data.get("outcome", "unknown"),
        "steps": steps,
        "provenance": provenance,
        "metadata": {k: v for k, v in data.items()
                     if k not in ("steps", "task", "outcome", "session_id",
                                  "agent_id", "timestamp")},
    }


# ── Unified loader ──────────────────────────────────────────────────────

ADAPTER_MAP = {
    SourceType.SESSION_TRANSCRIPT: parse_session_transcript,
    SourceType.SKILL_DOC: parse_skill_doc,
    SourceType.MEMORY_CARD: parse_memory_card,
    SourceType.TASK_TRACE: parse_task_trace,
}


def load_source(path: Path, source_type: SourceType) -> dict:
    """Load a source file using the appropriate adapter."""
    adapter = ADAPTER_MAP[source_type]
    return adapter(path)


def auto_detect_type(path: Path) -> SourceType:
    """Heuristic source type detection."""
    name = path.name.lower()
    suffix = path.suffix.lower()

    if suffix == ".json" and ("session" in name or "transcript" in name):
        return SourceType.SESSION_TRANSCRIPT
    if suffix == ".json" and ("trace" in name or "task" in name):
        return SourceType.TASK_TRACE
    if suffix == ".md":
        content = path.read_text(encoding="utf-8", errors="ignore")[:500]
        if "type:" in content and ("user" in content or "feedback" in content
                                   or "project" in content or "reference" in content):
            return SourceType.MEMORY_CARD
        return SourceType.SKILL_DOC

    # Default
    if suffix == ".json":
        return SourceType.SESSION_TRANSCRIPT
    return SourceType.SKILL_DOC
