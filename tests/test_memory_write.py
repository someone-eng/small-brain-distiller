import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.skeleton import parse_memory_write_decision, MemoryWriteSkeleton
from src.constructors.memory_write_decision import extract_sft_from_memory_card, _first_paragraph
from src.schema import Provenance, SourceType
from src.pipeline import run_pipeline
from src.schema import TaskDomain


BODY = """Billing service migrated from PostgreSQL to CockroachDB (completed 2026-04-16).

**Why:** Performance and horizontal scaling requirements for billing at scale.

**How to apply:** Use CockroachDB-compatible SQL. Avoid advisory locks."""


class TestMemoryWriteSkeleton(unittest.TestCase):
    def test_parser_happy_path(self):
        sk = parse_memory_write_decision("obs", BODY, "project", "user_db_pref")
        self.assertIsNotNone(sk)
        self.assertEqual(sk.decision, "write")
        self.assertEqual(sk.memory_type, "project")
        self.assertIn("horizontal scaling", sk.why)
        self.assertIn("advisory locks", sk.how_to_apply)

    def test_parser_rejects_invalid_type(self):
        sk = parse_memory_write_decision("obs", BODY, "bogus", "x")
        self.assertIsNone(sk)

    def test_parser_rejects_empty_observation(self):
        self.assertIsNone(parse_memory_write_decision("", BODY, "project", "x"))

    def test_is_complete_skip(self):
        sk = MemoryWriteSkeleton(observation="x", decision="skip")
        self.assertTrue(sk.is_complete())

    def test_render_contains_all_fields(self):
        sk = parse_memory_write_decision("obs here", BODY, "project", "user_db_pref")
        rendered = sk.render()
        self.assertIn("**Decision:** write", rendered)
        self.assertIn("**Type:** project", rendered)
        self.assertIn("**Name:** user_db_pref", rendered)
        self.assertIn("**Why:**", rendered)
        self.assertIn("**How to apply:**", rendered)


class TestMemoryWriteConstructor(unittest.TestCase):
    def test_emits_sample(self):
        parsed = {
            "body": BODY,
            "type": "project",
            "name": "user_db_pref",
            "description": "desc",
            "provenance": Provenance(source_type=SourceType.MEMORY_CARD, source_path="x.md"),
        }
        samples = list(extract_sft_from_memory_card(parsed))
        self.assertEqual(len(samples), 1)
        s = samples[0]
        self.assertEqual(s.task_domain, TaskDomain.MEMORY_WRITE_DECISION)
        self.assertIn("Observation:", s.messages[0].content)
        self.assertIn("**Decision:** write", s.messages[1].content)
        self.assertEqual(s.metadata["skeleton"]["memory_type"], "project")

    def test_first_paragraph_handles_blank_lines(self):
        self.assertEqual(_first_paragraph("\n\nfirst\n\nsecond"), "first")


class TestMemoryWritePipelineE2E(unittest.TestCase):
    def test_pipeline_dispatches_memory_cards(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            raw = td / "raw"
            out = td / "out"
            raw.mkdir()
            (raw / "memory_card_x.md").write_text(
                "---\nname: test_mem\ndescription: test\ntype: feedback\n---\n\n"
                + BODY
            )
            manifest = run_pipeline(raw, out, TaskDomain.MEMORY_WRITE_DECISION)
            self.assertEqual(manifest["samples_passed"], 1)
            sft = Path(manifest["outputs"]["sft"]).read_text().strip().splitlines()
            s = json.loads(sft[0])
            self.assertEqual(s["task_domain"], "memory_write_decision")
            self.assertEqual(s["metadata"]["skeleton"]["memory_type"], "feedback")


if __name__ == "__main__":
    unittest.main()
