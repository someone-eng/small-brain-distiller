import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.schema import SFTSample, Message, Provenance, SourceType, TaskDomain
from src.corrections import load_corrections, apply_corrections


def mk(sid: str, asst: str = "1. a\n2. b\n3. c") -> SFTSample:
    return SFTSample(
        id=sid,
        task_domain=TaskDomain.TASK_DECOMPOSITION,
        system_prompt="sys",
        messages=[Message("user", "q"), Message("assistant", asst)],
        provenance=Provenance(source_type=SourceType.SESSION_TRANSCRIPT, source_path="x"),
    )


class TestCorrections(unittest.TestCase):
    def test_load_valid(self):
        with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False) as f:
            f.write(json.dumps({"sample_id": "a1", "action": "drop"}) + "\n")
            f.write("# a comment line\n")
            f.write(json.dumps({"sample_id": "a2", "action": "edit", "fix_response": "new"}) + "\n")
            path = Path(f.name)
        c = load_corrections(path)
        self.assertEqual(set(c.keys()), {"a1", "a2"})

    def test_missing_file_returns_empty(self):
        self.assertEqual(load_corrections(Path("/nonexistent/file.jsonl")), {})

    def test_invalid_action_raises(self):
        with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False) as f:
            f.write(json.dumps({"sample_id": "x", "action": "explode"}) + "\n")
            path = Path(f.name)
        with self.assertRaises(ValueError):
            load_corrections(path)

    def test_drop_removes_sample(self):
        samples = [mk("keep"), mk("remove")]
        corrections = {"remove": {"sample_id": "remove", "action": "drop"}}
        kept, dpo, stats = apply_corrections(samples, corrections)
        self.assertEqual([s.id for s in kept], ["keep"])
        self.assertEqual(stats["dropped"], 1)
        self.assertEqual(dpo, [])

    def test_edit_rewrites_response(self):
        samples = [mk("a1")]
        corrections = {"a1": {"sample_id": "a1", "action": "edit",
                              "fix_response": "NEW BODY", "reason": "cleaner"}}
        kept, _, stats = apply_corrections(samples, corrections)
        self.assertEqual(kept[0].messages[-1].content, "NEW BODY")
        self.assertTrue(kept[0].metadata["corrected"])
        self.assertEqual(stats["edited"], 1)

    def test_flip_to_dpo_emits_pair(self):
        samples = [mk("a1", asst="original bad response")]
        corrections = {"a1": {"sample_id": "a1", "action": "flip_to_dpo",
                              "fix_response": "better response", "reason": "tone"}}
        kept, dpo, stats = apply_corrections(samples, corrections)
        self.assertEqual(len(kept), 1)
        self.assertEqual(len(dpo), 1)
        p = dpo[0]
        self.assertEqual(p.chosen[0].content, "better response")
        self.assertEqual(p.rejected[0].content, "original bad response")
        self.assertEqual(p.metadata["derived_from_sft"], "a1")
        self.assertEqual(stats["flipped_to_dpo"], 1)

    def test_unknown_id_reported(self):
        samples = [mk("a1")]
        corrections = {"ghost": {"sample_id": "ghost", "action": "drop"}}
        _, _, stats = apply_corrections(samples, corrections)
        self.assertEqual(stats["unknown_ids"], ["ghost"])

    def test_edit_missing_fix_raises(self):
        samples = [mk("a1")]
        corrections = {"a1": {"sample_id": "a1", "action": "edit"}}
        with self.assertRaises(ValueError):
            apply_corrections(samples, corrections)


if __name__ == "__main__":
    unittest.main()
