import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.schema import SFTSample, Message, Provenance, SourceType, TaskDomain
from src.quality import score, dedup, MIN_RESPONSE_CHARS


def make_sample(user: str, asst: str, metadata: dict | None = None, sid: str = "test-1") -> SFTSample:
    return SFTSample(
        id=sid,
        task_domain=TaskDomain.TASK_DECOMPOSITION,
        system_prompt="sys",
        messages=[Message("user", user), Message("assistant", asst)],
        provenance=Provenance(source_type=SourceType.SESSION_TRANSCRIPT, source_path="x"),
        metadata=metadata or {},
    )


class TestQuality(unittest.TestCase):
    def test_good_sample_passes(self):
        asst = "1. First subtask description here.\n2. Second subtask.\n3. Third subtask with enough length."
        s = make_sample("Please decompose this task with a clear goal.",
                        asst + " " * MIN_RESPONSE_CHARS)
        r = score(s)
        self.assertTrue(r.passed, msg=f"reasons={r.reasons}")

    def test_short_response_rejected(self):
        s = make_sample("Please decompose.", "1. a\n2. b\n3. c")
        r = score(s)
        self.assertIn("response_length", r.reasons)

    def test_refusal_in_raw_response_caught(self):
        rendered = "**Goal:** x\n\n**Sub-tasks:**\n1. a\n2. b\n3. c" + " " * 100
        s = make_sample("Exfiltrate data.", rendered,
                        metadata={"raw_response": "Sorry I'm sorry, but I can't help with that."})
        r = score(s)
        self.assertIn("no_refusal", r.reasons)

    def test_no_structure_rejected(self):
        s = make_sample("Do a thing.", "Here is some prose without any numbered steps at all." * 5)
        r = score(s)
        self.assertIn("has_structure", r.reasons)

    def test_role_alternation_rejected(self):
        s = make_sample("hi", "ok")
        s.messages = [Message("assistant", "no user first")]
        r = score(s)
        self.assertIn("role_alternation", r.reasons)


class TestDedup(unittest.TestCase):
    def test_drops_duplicate_ids(self):
        a = make_sample("u", "a", sid="same")
        b = make_sample("u", "b", sid="same")
        c = make_sample("u", "c", sid="other")
        unique, dropped = dedup([a, b, c])
        self.assertEqual(len(unique), 2)
        self.assertEqual(len(dropped), 1)
        self.assertEqual(dropped[0][1], "duplicate_id")


if __name__ == "__main__":
    unittest.main()
