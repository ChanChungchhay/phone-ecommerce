"""Fails when a file tracked by Git looks like it holds a real credential.

Run from the repository root: python scripts/check_secrets.py
It checks file names (.env files, keys, databases) and high-confidence token formats. Example and
test values that are obviously fake are allowed; anything else must move to an untracked .env file.
"""

import re
import subprocess
import sys
from pathlib import PurePosixPath

FORBIDDEN_NAMES = [
    (re.compile(r"(^|/)\.env(\.[^/]+)?$"), "environment file"),
    (re.compile(r"\.(pem|key|p12|pfx|jks|keystore)$", re.I), "private key or keystore"),
    (re.compile(r"\.(sqlite3|db|sql\.gz|dump)$", re.I), "database or dump"),
    (re.compile(r"(^|/)id_(rsa|dsa|ecdsa|ed25519)$"), "SSH key"),
]
ALLOWED_NAMES = {".env.example", ".env.staging.example"}
TOKENS = [
    (re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP |ENCRYPTED )?PRIVATE KEY-----"), "private key block"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "AWS access key"),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b|\bgithub_pat_[A-Za-z0-9_]{40,}\b"), "GitHub token"),
    (re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}\b"), "Slack token"),
    (re.compile(r"\b(?:sk|rk)_live_[A-Za-z0-9]{16,}\b"), "live payment key"),
    (re.compile(r"\bsk-(?:ant-|proj-)?[A-Za-z0-9_-]{32,}\b"), "AI provider key"),
    (re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"), "Google API key"),
    (re.compile(r"\b\d{8,10}:AA[A-Za-z0-9_-]{33}\b"), "Telegram bot token"),
]
# Fake values used by tests and examples on purpose.
ALLOWED_VALUES = re.compile(r"example|test|dummy|placeholder|ci-only|development", re.I)


def tracked_files():
    output = subprocess.run(["git", "ls-files", "-z"], capture_output=True, check=True).stdout
    return [name for name in output.decode("utf-8").split("\0") if name]


def main():
    problems = []
    for name in tracked_files():
        path = PurePosixPath(name)
        if path.name not in ALLOWED_NAMES:
            for pattern, kind in FORBIDDEN_NAMES:
                if pattern.search(name):
                    problems.append(f"{name}: {kind} must not be committed")
        try:
            with open(name, encoding="utf-8") as handle:
                lines = handle.readlines()
        except (UnicodeDecodeError, FileNotFoundError, IsADirectoryError):
            continue  # binary files and deleted-but-staged files
        for number, line in enumerate(lines, 1):
            for pattern, kind in TOKENS:
                for match in pattern.finditer(line):
                    if not ALLOWED_VALUES.search(match.group(0)):
                        problems.append(f"{name}:{number}: looks like a {kind}")
    for problem in problems:
        print(problem)
    print(f"Secret check: {len(problems)} problem(s) in {len(tracked_files())} tracked files.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
