"""Phase 03 consistency checks: repository, development environment and CI foundation.

Usage:
    python -I docs/phase-status/checks/check_phase03.py [repo_root]

Read-only. Prints one line per check (PASS / FAIL) and exits 1 if any check fails.
Standard library only, plus PyYAML (installed with drf-spectacular) to read CI and Compose files.
It checks that the foundation pieces exist and are wired up; the test suites prove they work.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import yaml

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parents[3]
results: list[tuple[bool, str, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    results.append((bool(ok), name, detail))


def text(relative: str) -> str:
    path = ROOT / relative
    return path.read_text(encoding="utf-8") if path.exists() else ""


# Git
git = subprocess.run(["git", "-C", str(ROOT), "log", "--format=%s", "main"], capture_output=True, text=True)
check("git: main has the baseline commit", git.returncode == 0 and "Baseline: existing SMCS build before Phase 03" in git.stdout, git.stderr.strip())
ignore = text(".gitignore")
for entry in [".env", ".venv/", "backend/venv/", ".runtime/", "*.sqlite3", "/backend/media/", "/frontend/node_modules/", ".claude/settings.local.json"]:
    check(f".gitignore: {entry}", entry in ignore.splitlines())
attributes = text(".gitattributes")
check(".gitattributes: LF for shell scripts and Dockerfiles", "*.sh text eol=lf" in attributes and "*.Dockerfile text eol=lf" in attributes)

# Backend settings and foundation
settings = text("backend/smcs/settings.py")
check("settings: debug defaults to off", 'DEBUG = env_flag("DJANGO_DEBUG", False)' in settings)
check("manage.py: local commands default to debug on", 'os.environ.setdefault("DJANGO_DEBUG", "1")' in text("backend/manage.py"))
check("Dockerfile: image sets DJANGO_DEBUG=0", re.search(r"^ENV .*DJANGO_DEBUG=0", text("deploy/backend.Dockerfile"), re.M) is not None)
check("settings: request ID middleware runs first", re.search(r'MIDDLEWARE = \[\s*"smcs\.observability\.RequestIdMiddleware"', settings) is not None)
check("settings: MySQL uses utf8mb4 and strict mode", '"charset": "utf8mb4"' in settings and "STRICT_TRANS_TABLES" in settings and '"TEST": {"CHARSET": "utf8mb4"}' in settings)
check("settings: UTC storage with business time zone", "USE_TZ = True" in settings and 'TIME_ZONE = "Asia/Phnom_Penh"' in settings)
check("settings: structured logging configured", "LOGGING = logging_config(" in settings)
urls = text("backend/smcs/urls.py")
check("urls: health and readiness routes", 'path("health/", health' in urls and 'path("health/ready/", ready' in urls)
check("urls: JSON handler500 for the API", 'handler500 = "smcs.observability.server_error"' in urls)
check("logs.py imports no Django module", "import django" not in text("backend/smcs/logs.py") and "from django" not in text("backend/smcs/logs.py"))
tests = text("backend/smcs/tests.py")
for name in ["RequestIdTests", "ServerErrorTests", "HealthTests", "RedactionTests", "SettingsDefaultTests"]:
    check(f"backend tests: {name}", f"class {name}(" in tests)

# Pins and tool configuration
dev = text("backend/requirements-dev.txt")
check("requirements-dev: ruff and pip-audit pinned", re.search(r"^ruff==\d", dev, re.M) and re.search(r"^pip-audit==\d", dev, re.M))
runtime = text("backend/requirements.txt").splitlines()
check("requirements: every runtime line pinned with ==", all("==" in line for line in runtime if line.strip() and not line.startswith("#")))
check("ruff.toml: lint rules set", 'select = ["E", "W", "F"]' in text("ruff.toml"))
package = json.loads(text("frontend/package.json") or "{}")
scripts = package.get("scripts", {})
for script in ["typecheck", "lint", "test", "format", "format:check", "tools:install", "build"]:
    check(f"package.json: script {script}", script in scripts)
pins = re.findall(r"(@?[\w./-]+)@(\d+\.\d+\.\d+)", scripts.get("tools:install", ""))
check("tools:install: exact versions for 7 tools", len(pins) == 7, str(pins))
check("tsconfig: strict and tests excluded", '"strict": true' in text("frontend/tsconfig.json") and "src/**/*.test.ts" in text("frontend/tsconfig.json"))
for config in ["frontend/eslint.config.js", "frontend/.prettierrc.json", "frontend/vitest.config.ts"]:
    check(f"config exists: {config}", (ROOT / config).exists())
check("frontend unit tests exist", len(list((ROOT / "frontend/src").glob("*.test.ts"))) >= 2)

# CI
ci = yaml.safe_load(text(".github/workflows/ci.yml") or "{}") or {}
jobs = ci.get("jobs", {})
check("ci: secrets, frontend and backend jobs", {"secrets", "frontend", "backend"} <= set(jobs))
frontend_runs = [step.get("run", "") for step in jobs.get("frontend", {}).get("steps", [])]
for command in ["npm ci", "npm run typecheck", "npm run lint", "npm test", "npm run build", "npm audit --omit=dev --audit-level=high"]:
    check(f"ci frontend: {command}", command in frontend_runs)
backend_runs = " ".join(step.get("run", "") for step in jobs.get("backend", {}).get("steps", []))
for command in ["ruff check", "pip-audit", "makemigrations --check", "migrate --noinput", "manage.py test", "spectacular --validate", "unittest discover -s ../deploy"]:
    check(f"ci backend: {command}", command in backend_runs)
check("ci backend: MySQL 8.4 service", jobs.get("backend", {}).get("services", {}).get("mysql", {}).get("image") == "mysql:8.4")
check("ci secrets: runs scripts/check_secrets.py", any("scripts/check_secrets.py" in step.get("run", "") for step in jobs.get("secrets", {}).get("steps", [])))

# Compose
compose = yaml.safe_load(text("compose.yaml") or "{}") or {}
services = compose.get("services", {})
for service in ["db", "backend", "web"]:
    check(f"compose: {service} has a health check", "healthcheck" in services.get(service, {}))
check("compose: web waits for a healthy backend", services.get("web", {}).get("depends_on", {}).get("backend", {}).get("condition") == "service_healthy")
check("compose: port bound to loopback", "127.0.0.1:8080:8080" in services.get("web", {}).get("ports", []))
env_example = text(".env.example")
check(".env.example: development-only values, no live keys", "Development-only" in env_example and "sk_live" not in env_example)

# Documentation and decisions
development = text("docs/development.md")
for heading in ["## 1 Prerequisites", "### Low-resource option", "## 3 Ports", "## 4 Configuration by environment", "## 5 Request IDs, logs and errors", "## 6 Checks", "### API schema", "## 7 Git workflow", "## 8 Troubleshooting"]:
    check(f"development.md: {heading}", heading in development)
check("README links the development guide", "docs/development.md" in text("README.md"))
check("ADR-0010 accepted", "**Status:** Accepted" in text("docs/architecture/adr/ADR-0010-evolve-existing-build.md"))
check("ADR-0009 marked superseded in part", "Superseded in part by [ADR-0010]" in text("docs/architecture/adr/ADR-0009-frontend-workspace.md"))
register = text("docs/business/decision-register.md")
for decision in ["D-46", "D-47"]:
    row = re.search(rf"^\| {decision} \|.*$", register, re.M)
    check(f"decision register: {decision} approved with date and evidence", bool(row) and "| Approved |" in row.group(0) and "2026-12-14" in row.group(0))
report = text("docs/phase-status/phase-03.md")
check("phase-03.md exists with acceptance checklist", "## 5 Acceptance checklist" in report)
check("technology.md: Phase 03 pins recorded", "## 1a Pinned in Phase 03" in text("docs/architecture/technology.md"))

failed = [entry for entry in results if not entry[0]]
for ok, name, detail in results:
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  ({detail})" if detail and not ok else ""))
print(f"{len(results) - len(failed)} passed, {len(failed)} failed")
sys.exit(1 if failed else 0)
