import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.skeleton import parse_task_decomposition, TaskDecompositionSkeleton


CI_RESPONSE = """I'll decompose this into discrete, dependency-ordered tasks:

1. **Lint & type-check** — Run ruff and mypy as the first gate.
2. **Unit tests** — Run pytest tests/unit/. Must pass before building.
3. **Integration tests** — Depends on step 2 passing.
4. **Build Docker image** — Only after all tests pass.
5. **Deploy to staging** — depends on step 4.

Steps 1-3 can run in parallel in CI. Steps 4-5 are sequential."""


class TestSkeletonParser(unittest.TestCase):
    def test_extracts_all_subtasks(self):
        sk = parse_task_decomposition("Set up CI pipeline", CI_RESPONSE)
        self.assertIsNotNone(sk)
        self.assertEqual(len(sk.subtasks), 5)
        self.assertEqual([s.id for s in sk.subtasks], ["1", "2", "3", "4", "5"])

    def test_parallel_span_applied(self):
        sk = parse_task_decomposition("Set up CI pipeline", CI_RESPONSE)
        self.assertTrue(sk.subtasks[0].parallelizable)
        self.assertTrue(sk.subtasks[2].parallelizable)
        self.assertFalse(sk.subtasks[3].parallelizable)

    def test_dependency_extraction(self):
        sk = parse_task_decomposition("Set up CI pipeline", CI_RESPONSE)
        self.assertIn("2", sk.subtasks[2].depends_on)
        self.assertIn("4", sk.subtasks[4].depends_on)

    def test_returns_none_for_too_few_steps(self):
        text = "1. One\n2. Two"
        self.assertIsNone(parse_task_decomposition("x", text))

    def test_render_is_stable(self):
        sk = parse_task_decomposition("Goal here.", CI_RESPONSE)
        rendered = sk.render()
        self.assertIn("**Goal:**", rendered)
        self.assertIn("1. Lint", rendered)
        self.assertIn("[parallelizable]", rendered)

    def test_is_complete(self):
        sk = parse_task_decomposition("Goal.", CI_RESPONSE)
        self.assertTrue(sk.is_complete())
        empty = TaskDecompositionSkeleton(goal="", subtasks=[])
        self.assertFalse(empty.is_complete())


if __name__ == "__main__":
    unittest.main()
