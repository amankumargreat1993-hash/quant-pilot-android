"""Tests for the install-time staged-whitespace normalizer."""
from pathlib import Path
import importlib.util
import tempfile
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "qp_git_whitespace_normalizer", ROOT / "scripts" / "normalize_git_whitespace.py"
)
NORMALIZER = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(NORMALIZER)


class GitWhitespaceNormalizerTests(unittest.TestCase):
    def test_markdown_hardbreaks_become_html_breaks_and_code_whitespace_is_trimmed(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            markdown = root / "README.md"
            markdown.write_bytes(b"**Owner:** Aman Kumar  \r\nnormal line \r\n\r\n")
            python = root / "main.py"
            python.write_bytes(b"value = 1  \n    \n")
            self.assertTrue(NORMALIZER.normalize_text_file(markdown))
            self.assertTrue(NORMALIZER.normalize_text_file(python))
            self.assertEqual(markdown.read_bytes(), b"**Owner:** Aman Kumar<br>\r\nnormal line\r\n\r\n")
            self.assertEqual(python.read_bytes(), b"value = 1\n\n")

    def test_private_and_binary_files_are_never_modified(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            secret = root / ".env"
            secret.write_bytes(b"TOKEN=x  \n")
            binary = root / "model.gguf"
            binary.write_bytes(b"\x00binary  \n")
            self.assertFalse(NORMALIZER.normalize_text_file(secret))
            self.assertFalse(NORMALIZER.normalize_text_file(binary))
            self.assertEqual(secret.read_bytes(), b"TOKEN=x  \n")
            self.assertEqual(binary.read_bytes(), b"\x00binary  \n")

    def test_gitattributes_pins_python_sources_to_lf(self):
        attrs = (ROOT / ".gitattributes").read_text(encoding="utf-8")
        self.assertIn("*.py text eol=lf", attrs)

    def test_changed_repo_files_normalize_and_pass_strict_git_diff_check(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            subprocess.run(["git", "config", "user.name", "Test"], cwd=root, check=True)
            subprocess.run(["git", "config", "user.email", "test@example.invalid"], cwd=root, check=True)
            (root / ".gitignore").write_text(".env\n", encoding="utf-8")
            (root / ".gitattributes").write_text("*.py text eol=lf\n", encoding="utf-8")
            (root / "README.md").write_text("clean base\n", encoding="utf-8")
            subprocess.run(["git", "add", "-A"], cwd=root, check=True)
            subprocess.run(["git", "commit", "-qm", "base"], cwd=root, check=True)

            (root / "README.md").write_text("**Owner:** Aman Kumar  \n", encoding="utf-8")
            (root / "changed.py").write_text("value = 1  \n", encoding="utf-8")
            (root / ".env").write_text("SECRET=do-not-touch  \n", encoding="utf-8")

            changed = NORMALIZER.normalize_changed_files(root)
            self.assertEqual(set(changed), {"README.md", "changed.py"})
            self.assertEqual((root / "README.md").read_text(encoding="utf-8"), "**Owner:** Aman Kumar<br>\n")
            self.assertEqual((root / "changed.py").read_text(encoding="utf-8"), "value = 1\n")
            self.assertEqual((root / ".env").read_text(encoding="utf-8"), "SECRET=do-not-touch  \n")
            subprocess.run(["git", "add", "-A"], cwd=root, check=True)
            check = subprocess.run(["git", "diff", "--cached", "--check"], cwd=root, capture_output=True, text=True)
            self.assertEqual(check.returncode, 0, check.stdout + check.stderr)


if __name__ == "__main__":
    unittest.main()
