#!/usr/bin/env python3
"""公開前隱私與機密稽核腳本（檢查 Git 追蹤檔案與歷史紀錄）。"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

FORBIDDEN_PATHS = (
    ".env",
    "config.yaml",
    "identity_v2.json",
    "corpus_v2.db",
    "life_mcp_index.db",
)
FORBIDDEN_PREFIXES = ("data/", "demo_data/", "bridge_jobs/")
FORBIDDEN_EXTS = (".db", ".sqlite", ".sqlite3", ".pem", ".key")

BUILTIN_RULES: list[tuple[str, str]] = [
    ("api_key", r"sk-(?:proj-)?[A-Za-z0-9_-]{20,}"),
    ("google_key", r"AIza[0-9A-Za-z_-]{35}"),
    ("github_token", r"gh[po]_[A-Za-z0-9]{30,}"),
    ("slack_token", r"xox[baprs]-[A-Za-z0-9-]{10,}"),
    ("private_key", r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    ("lan_ip", r"\b192\.168\.\d{1,3}\.\d{1,3}\b"),
    ("tailscale_ip", r"\b100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d{1,3}\.\d{1,3}\b"),
    ("tw_phone", r"\b09\d{2}[-\s]?\d{3}[-\s]?\d{3}\b"),
    ("hardcoded_home", r"/home/ubuntu\b|/Users/[A-Za-z0-9_.-]+/|C:[/\\]Users[/\\][A-Za-z0-9_.-]+"),
    ("legacy_repo", r"personal-data-inventory|friend_chat|friend_quiz|life_friends|blindtest"),
]

EMAIL_RX = re.compile(r"[A-Za-z0-9._%+-]+@([A-Za-z0-9.-]+\.[A-Za-z]{2,})")
SAFE_EMAIL_DOMAINS = {"example.com", "example.org", "example.net", "localhost", "users.noreply.github.com"}


def _git_tracked_files(repo_root: Path) -> list[Path]:
    res = subprocess.run(
        ["git", "-C", str(repo_root), "ls-files"],
        capture_output=True, text=True, check=True,
    )
    return [repo_root / line for line in res.stdout.splitlines() if line.strip()]


def _load_extra_rules(extra: str) -> list[tuple[str, str]]:
    rules: list[tuple[str, str]] = []
    for idx, raw in enumerate(re.split(r"[\n,]+", extra or ""), 1):
        pat = raw.strip()
        if pat:
            rules.append((f"extra_{idx}", pat))
    return rules


def audit_repo(repo_root: Path, extra_patterns: str = "", check_history: bool = False) -> list[str]:
    findings: list[str] = []
    files = _git_tracked_files(repo_root)
    compiled = [(name, re.compile(rx)) for name, rx in BUILTIN_RULES + _load_extra_rules(extra_patterns)]
    self_rel = Path("scripts/privacy_audit.py")

    for path in files:
        rel = path.relative_to(repo_root)
        rel_posix = rel.as_posix()
        if rel_posix in FORBIDDEN_PATHS or rel_posix.startswith(FORBIDDEN_PREFIXES) or path.suffix.lower() in FORBIDDEN_EXTS:
            findings.append(f"[forbidden-file] {rel_posix}")
            continue
        if not path.is_file() or rel == self_rel:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for lineno, line in enumerate(text.splitlines(), 1):
            for name, rx in compiled:
                m = rx.search(line)
                if m:
                    if name == "tw_phone" and rel_posix.startswith("tests/") and m.group(0) == "0912-345-678":
                        continue
                    findings.append(f"[{name}] {rel_posix}:{lineno}: {m.group(0)}")
            for em in EMAIL_RX.finditer(line):
                domain = em.group(1).lower()
                if domain not in SAFE_EMAIL_DOMAINS:
                    findings.append(f"[email] {rel_posix}:{lineno}: {em.group(0)}")

    if check_history:
        res = subprocess.run(
            ["git", "-C", str(repo_root), "log", "-p", "--no-color"],
            capture_output=True, text=True, check=True,
        )
        cur_file = ""
        for lineno, line in enumerate(res.stdout.splitlines(), 1):
            if line.startswith("+++ b/"):
                cur_file = line[6:].strip()
                continue
            if cur_file == "scripts/privacy_audit.py" or not line.startswith("+") or line.startswith("+++"):
                continue
            for name, rx in compiled:
                m = rx.search(line)
                if m:
                    if name == "tw_phone" and m.group(0) == "0912-345-678":
                        continue
                    findings.append(f"[history:{name}] diff_line:{lineno}: {m.group(0)}")
    return findings


def main() -> int:
    ap = argparse.ArgumentParser(description="公開前隱私與機密稽核")
    ap.add_argument("--root", default=".", help="專案根目錄")
    ap.add_argument("--extra", default="", help="額外敏感詞（逗號分隔）")
    ap.add_argument("--history", action="store_true", help="一併檢查 Git 提交歷史")
    args = ap.parse_args()
    extra = args.extra or os.environ.get("PDI_AUDIT_EXTRA", "")
    findings = audit_repo(Path(args.root).resolve(), extra_patterns=extra, check_history=args.history)
    if findings:
        print(f"AUDIT FAILED: {len(findings)} finding(s)")
        for f in findings[:50]:
            print(" ", f)
        return 1
    print("AUDIT PASSED: 0 findings")
    return 0


if __name__ == "__main__":
    sys.exit(main())
