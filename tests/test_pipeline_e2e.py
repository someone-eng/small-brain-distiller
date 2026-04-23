import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.pipeline import run_pipeline
from src.schema import TaskDomain


SESSION_GOOD = {
    "session_id": "t1",
    "messages": [
        {"role": "user", "content": "Break this into steps, please give a real decomposition."},
        {"role": "assistant", "content":
            "1. **First** — do the first thing clearly described.\n"
            "2. **Second** — do the second thing depends on step 1.\n"
            "3. **Third** — do the third thing also needed.\n"
            "4. **Fourth** — final step.\n\n"
            "Steps 1-2 can run in parallel."},
    ],
}


class TestPipelineE2E(unittest.TestCase):
    def test_end_to_end(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            raw = td / "raw"
            out = td / "out"
            raw.mkdir()
            (raw / "session_t1.json").write_text(json.dumps(SESSION_GOOD))

            manifest = run_pipeline(raw, out, TaskDomain.TASK_DECOMPOSITION, corrections_path=None)

            self.assertEqual(manifest["samples_passed"], 1)
            self.assertEqual(manifest["samples_rejected"], 0)
            self.assertEqual(manifest["pass_rate"], 1.0)

            for key in ("sft", "sharegpt", "rejected", "dpo"):
                self.assertTrue(Path(manifest["outputs"][key]).exists(), f"missing {key}")

            sft_lines = Path(manifest["outputs"]["sft"]).read_text().strip().splitlines()
            self.assertEqual(len(sft_lines), 1)
            s = json.loads(sft_lines[0])
            self.assertIn("skeleton", s["metadata"])
            self.assertEqual(len(s["metadata"]["skeleton"]["subtasks"]), 4)

    def test_corrections_change_outputs(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            raw = td / "raw"
            out = td / "out"
            raw.mkdir()
            (raw / "session_t1.json").write_text(json.dumps(SESSION_GOOD))

            # First pass to get the sample id
            m1 = run_pipeline(raw, out, TaskDomain.TASK_DECOMPOSITION)
            sample_id = json.loads(Path(m1["outputs"]["sft"]).read_text().strip())["id"]

            # Write a drop correction and re-run
            corr = td / "corrections.jsonl"
            corr.write_text(json.dumps({"sample_id": sample_id, "action": "drop"}) + "\n")
            m2 = run_pipeline(raw, out, TaskDomain.TASK_DECOMPOSITION, corrections_path=corr)

            self.assertEqual(m2["samples_passed"], 0)
            self.assertEqual(m2["corrections"]["dropped"], 1)


if __name__ == "__main__":
    unittest.main()
