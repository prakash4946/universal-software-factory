import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, "src")

from usf.agents import Builder, run_factory
from usf.coding_agent import CodingAgent, assemble_context
from usf.harness import MAX_FILE_BYTES, verify
from usf.spec import ProjectSpec


def _gate(report, name):
    return [g for g in report.gates if g.name == name][0]


class TestCodingAgentConfinement(unittest.TestCase):
    def test_read_write_escape_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "ws"
            root.mkdir()
            outside = Path(tmp) / "outside.txt"
            outside.write_text("secret")
            agent = CodingAgent(root=root)
            with self.assertRaises(PermissionError):
                agent.tools.call("read_file", str(outside))
            with self.assertRaises(PermissionError):
                agent.tools.call("read_file", "../outside.txt")
            with self.assertRaises(PermissionError):
                agent.tools.call("write_file", str(Path(tmp) / "evil.txt"), "x")
            self.assertFalse((Path(tmp) / "evil.txt").exists())
            # Inside the root still works, relative and absolute.
            agent.tools.call("write_file", "note.txt", "hello")
            self.assertEqual(agent.tools.call("read_file", "note.txt"), "hello")

    def test_no_root_refuses_file_tools(self):
        agent = CodingAgent()
        with self.assertRaises(PermissionError):
            agent.tools.call("read_file", "README.md")

    def test_symlink_escape_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "ws"
            root.mkdir()
            outside = Path(tmp) / "outside.txt"
            outside.write_text("original")
            try:
                os.symlink(outside, root / "link.txt")
                os.symlink(Path(tmp), root / "linkdir")
            except (OSError, NotImplementedError):
                self.skipTest("symlinks unavailable")
            agent = CodingAgent(root=root)
            with self.assertRaises(PermissionError):
                agent.tools.call("read_file", "link.txt")
            with self.assertRaises(PermissionError):
                agent.tools.call("write_file", "link.txt", "clobbered")
            with self.assertRaises(PermissionError):
                agent.tools.call("write_file", "linkdir/evil.txt", "x")
            self.assertEqual(outside.read_text(), "original")
            self.assertFalse((Path(tmp) / "evil.txt").exists())

    def test_oversized_read_and_write_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "big.txt").write_bytes(b"a" * (MAX_FILE_BYTES + 1))
            agent = CodingAgent(root=root)
            with self.assertRaises(ValueError):
                agent.tools.call("read_file", "big.txt")
            with self.assertRaises(ValueError):
                agent.tools.call("write_file", "big2.txt",
                                 "a" * (MAX_FILE_BYTES + 1))
            self.assertFalse((root / "big2.txt").exists())


class TestBuilderRefusesOverwrite(unittest.TestCase):
    def test_existing_file_not_overwritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "app"
            out.mkdir()
            (out / "README.md").write_text("mine, do not touch")
            spec = ProjectSpec(name="demo-app", template="python-api")
            with self.assertRaises(FileExistsError):
                run_factory(spec, out)
            self.assertEqual((out / "README.md").read_text(),
                             "mine, do not touch")

    def test_symlinked_destination_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "app"
            out.mkdir()
            victim = Path(tmp) / "victim.txt"
            victim.write_text("original")
            try:
                os.symlink(victim, out / "README.md")
            except (OSError, NotImplementedError):
                self.skipTest("symlinks unavailable")
            spec = ProjectSpec(name="demo-app", template="rag-app")
            with self.assertRaises((FileExistsError, PermissionError)):
                Builder().run(spec, out)
            self.assertEqual(victim.read_text(), "original")

    def test_symlinked_output_root_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            real = Path(tmp) / "real"
            real.mkdir()
            try:
                os.symlink(real, Path(tmp) / "link")
            except (OSError, NotImplementedError):
                self.skipTest("symlinks unavailable")
            spec = ProjectSpec(name="demo-app", template="agent-app")
            with self.assertRaises(PermissionError):
                run_factory(spec, Path(tmp) / "link")
            self.assertEqual(list(real.iterdir()), [])


class TestSecretScanCoverage(unittest.TestCase):
    def _tree(self, tmp, filename, content):
        root = Path(tmp)
        (root / "README.md").write_text("# x\n")
        (root / "tests").mkdir(exist_ok=True)
        target = root / filename
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content)
        return root

    def test_env_file_secret_flagged(self):
        token = "ghp_" + "A" * 30
        with tempfile.TemporaryDirectory() as tmp:
            root = self._tree(tmp, ".env", f"GITHUB_TOKEN={token}\n")
            self.assertFalse(_gate(verify(root), "secrets").passed)

    def test_various_text_files_scanned(self):
        cases = {
            "key.pem": "-----BEGIN " + "PRIVATE KEY-----\nabc\n",
            "deploy.sh": "export HF_TOKEN=" + "hf_" + "B" * 30 + "\n",
            "config.ini": "password" + ": hunter2hunter2\n",
            "app.js": "const t = '" + "xoxb-" + "1234567890abcdef" + "';\n",
            "main.ts": "const k = '" + "AIza" + "C" * 35 + "';\n",
            "Dockerfile": "ENV API_KEY=" + "D" * 24 + "\n",
            "notes": "Authorization: " + "Bear" + "er " + "E" * 24 + "\n",
            "settings.yaml": "db_" + "password" + ": correcthorsebattery\n",
        }
        for filename, content in cases.items():
            with self.subTest(filename=filename):
                with tempfile.TemporaryDirectory() as tmp:
                    root = self._tree(tmp, filename, content)
                    self.assertFalse(_gate(verify(root), "secrets").passed,
                                     filename)

    def test_oversized_and_symlinked_files_skipped(self):
        token = "ghp_" + "A" * 30
        with tempfile.TemporaryDirectory() as tmp:
            root = self._tree(tmp, "big.txt",
                              token + "\n" + "a" * (MAX_FILE_BYTES + 1))
            self.assertTrue(_gate(verify(root), "secrets").passed)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "tree"
            root.mkdir()
            (root / "README.md").write_text("# x\n")
            (root / "tests").mkdir()
            outside = Path(tmp) / "outside.env"
            outside.write_text(f"TOKEN={token}\n")
            try:
                os.symlink(outside, root / ".env")
            except (OSError, NotImplementedError):
                self.skipTest("symlinks unavailable")
            self.assertTrue(_gate(verify(root), "secrets").passed)

    def test_compile_writes_no_pycache(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self._tree(tmp, "mod.py", '"""Mod."""\nX = 1\n')
            self.assertTrue(_gate(verify(root), "compile").passed)
            self.assertFalse((root / "__pycache__").exists())


class TestContextCaps(unittest.TestCase):
    def test_context_skips_symlink_and_oversized(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "ws"
            root.mkdir()
            (root / "real.py").write_text('"""retrieval citations"""')
            (root / "big.py").write_text(
                '"""retrieval citations"""' + "#" * (300 * 1024))
            outside = Path(tmp) / "outside.py"
            outside.write_text('"""retrieval citations"""')
            try:
                os.symlink(outside, root / "link.py")
            except (OSError, NotImplementedError):
                pass
            ctx = assemble_context(root, "retrieval citations",
                                   budget_chars=100_000)
            self.assertEqual([c["path"] for c in ctx], ["real.py"])


class TestSpecCaps(unittest.TestCase):
    def test_description_and_lists_capped(self):
        with self.assertRaises(ValueError):
            ProjectSpec(name="my-app", description="x" * 2001).validate()
        with self.assertRaises(ValueError):
            ProjectSpec(name="my-app", description=123).validate()
        with self.assertRaises(ValueError):
            ProjectSpec(name="my-app", features="not-a-list").validate()
        with self.assertRaises(ValueError):
            ProjectSpec(name="my-app", features=[123]).validate()
        with self.assertRaises(ValueError):
            ProjectSpec(name="my-app", features=["x"] * 51).validate()
        with self.assertRaises(ValueError):
            ProjectSpec(name="my-app", acceptance=["x" * 501]).validate()
        # Sane spec still validates.
        ProjectSpec(name="my-app", description="ok",
                    features=["a"], acceptance=["b"]).validate()


if __name__ == "__main__":
    unittest.main()
