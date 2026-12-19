import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, "src")

from usf.coding_agent import CodingAgent, ToolRegistry, assemble_context


class TestToolRegistry(unittest.TestCase):
    def test_allowlist_blocks_unknown_tool(self):
        reg = ToolRegistry()
        reg.register("upper", str.upper)
        self.assertEqual(reg.call("upper", "a"), "A")
        with self.assertRaises(PermissionError):
            reg.call("delete_everything", "x")

    def test_describe_lists_tools(self):
        reg = ToolRegistry()
        reg.register("upper", str.upper)
        self.assertEqual(reg.describe()[0]["name"], "upper")


class TestContext(unittest.TestCase):
    def test_context_ranks_relevant_files_within_budget(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "rag.py").write_text('"""retrieval augmented generation citations"""')
            (root / "other.py").write_text('"""unrelated cooking recipes"""')
            ctx = assemble_context(root, "retrieval citations", budget_chars=500)
            self.assertEqual([c["path"] for c in ctx], ["rag.py"])


class TestCodingAgentLoop(unittest.TestCase):
    def test_self_repair_fixes_structure_then_verifies(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "broken-app"
            root.mkdir()
            (root / "main.py").write_text('"""App."""\nprint("hi")\n')
            result = CodingAgent().run(root, task="fix the app structure")
            self.assertTrue(result["verification"]["passed"], result)
            self.assertTrue(result["repairs"])
            self.assertTrue((root / "README.md").exists())
            roles = {c["role"] for c in result["critiques"]}
            self.assertEqual(roles, {"reviewer", "security", "verifier"})

    def test_clean_project_needs_no_repairs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "clean-app"
            (root / "tests").mkdir(parents=True)
            (root / "README.md").write_text("# clean-app\n")
            (root / "main.py").write_text('"""App."""\n')
            result = CodingAgent().run(root)
            self.assertTrue(result["verification"]["passed"])
            self.assertEqual(result["repairs"], [])


if __name__ == "__main__":
    unittest.main()
