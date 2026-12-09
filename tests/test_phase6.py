import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import privacy_audit  # noqa: E402


class TestPhase6(unittest.TestCase):
    def test_repo_passes_privacy_audit(self):
        findings = privacy_audit.audit_repo(ROOT)
        self.assertEqual(findings, [], f"Privacy audit failed: {findings[:10]}")

    def test_audit_catches_secrets_and_forbidden_files(self):
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
            (repo / ".env").write_text("OPENAI_API_KEY=sk-proj-" + "123456789012345678901234\n", encoding="utf-8")
            (repo / "notes.txt").write_text("call 0912-" + "345-678 or 192.168." + "1.50\n", encoding="utf-8")
            subprocess.run(["git", "add", ".env", "notes.txt"], cwd=repo, check=True)
            findings = privacy_audit.audit_repo(repo)
            joined = "\n".join(findings)
            self.assertIn("[forbidden-file] .env", joined)
            self.assertIn("[tw_phone]", joined)
            self.assertIn("[lan_ip]", joined)
