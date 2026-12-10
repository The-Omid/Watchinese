#!/usr/bin/env python3
"""Repository self-check for Watchinese.

Enforces the rules in .kilo/skills/watchinese/SKILL.md:

  1. every Python file compiles
  2. the unit test suite passes
  3. required project files exist
  4. every docs/*.md is linked from README.md
  5. package.json version is recorded in CHANGELOG.md and the maintenance log
  6. the maintenance log has an entry for the current version
  7. no vendor APKs, decompiled output, or capture data are tracked by git
  8. .gitignore still excludes the local analysis artifacts
  9. the core package does not import Textual (the TUI is optional)
 10. the console entry point exists

Run from anywhere:
    npm run check
    python tools/check_repo.py
    python tools/check_repo.py --quiet -k tests

Exit code 0 means every gate passed.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

REQUIRED_FILES = [
    "README.md",
    "AGENTS.md",
    "CHANGELOG.md",
    "LICENSE",
    "package.json",
    "requirements.txt",
    ".gitignore",
    ".gitattributes",
    "docs/00-findings.md",
    "docs/05-roadmap-and-risks.md",
    "docs/06-njy-protocol.md",
    "docs/07-maintenance-log.md",
    "docs/08-developing.md",
    "docs/11-interface-hooks-and-pc-bridge.md",
    "docs/12-android-tmux.md",
    "docs/13-multi-watch.md",
    "arrowwatch/njy.py",
    "arrowwatch/fitpro.py",
    "arrowwatch/commands.py",
    "arrowwatch/decoders.py",
    "arrowwatch/session.py",
    "arrowwatch/bridge.py",
    "arrowwatch/cloud.py",
    "arrowwatch/group.py",
    "arrowwatch/probe.py",
    "arrowwatch/store.py",
    "arrowwatch/simulator.py",
    "arrowwatch/migrations/001_init.sql",
    "arrowwatch/config.py",
    "arrowwatch/events.py",
    "arrowwatch/tui/app.py",
    "arrowwatch/tui/theme.py",
    "arrowwatch/tui/lite.py",
    "arrowwatch/tui/text.py",
    "requirements-tui.txt",
    "arrowwatch/models.py",
    "arrowwatch/safety.py",
    "scripts/watchinese.py",
    "scripts/connect_test.py",
    "scripts/step1_identify.py",
    "scripts/step4_njy.py",
    "scripts/step4_client.py",
    "tools/decode_hex.py",
    "tools/probe_unknown_service.py",
    "tools/build_phone.py",
    "tools/check_repo.py",
    "skills/watchinese/SKILL.md",
]

REQUIRED_IGNORES = [
    "apk/",
    "jadx_*/",
    "tools/jadx/",
    "captures/*",
    "__pycache__/",
]

FORBIDDEN_TRACKED = (
    "apk/",
    "jadx_",
    "_jadx/",
    "tools/jadx/",
    ".pyc",
    ".apk",
    ".jsonl",
)

CAPTURES_ALLOWED = {"captures/README.md"}
# Tiny synthetic captures used by the golden/parser tests are allowed.
TEST_DATA_PREFIX = "tests/data/"

PY_TARGETS = ["arrowwatch", "scripts", "tools", "tests"]


class Result:
    def __init__(self, quiet: bool) -> None:
        self.quiet = quiet
        self.failures: list[str] = []
        self.passes = 0

    def ok(self, name: str, detail: str = "") -> None:
        self.passes += 1
        if not self.quiet:
            print(f"  PASS  {name}" + (f"  ({detail})" if detail else ""))

    def fail(self, name: str, detail: str) -> None:
        self.failures.append(f"{name}: {detail}")
        print(f"  FAIL  {name}  ({detail})")


def run(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)


def check_compile(result: Result) -> None:
    targets = [t for t in PY_TARGETS if (ROOT / t).exists()]
    proc = run([sys.executable, "-m", "compileall", "-q", *targets], ROOT)
    if proc.returncode == 0:
        result.ok("python compiles", ", ".join(targets))
    else:
        result.fail("python compiles", (proc.stderr or proc.stdout).strip()[:400])


def check_tests(result: Result) -> None:
    proc = run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-q"], ROOT)
    if proc.returncode != 0:
        result.fail("unit tests", (proc.stderr or proc.stdout).strip()[-600:])
        return
    match = re.search(r"Ran (\d+) test", proc.stderr or "")
    count = match.group(1) if match else "?"
    result.ok("unit tests", f"{count} tests")


def check_files(result: Result) -> None:
    missing = [f for f in REQUIRED_FILES if not (ROOT / f).is_file()]
    if missing:
        result.fail("required files", "missing " + ", ".join(missing))
    else:
        result.ok("required files", f"{len(REQUIRED_FILES)} present")


def check_doc_index(result: Result) -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    docs = sorted(p.name for p in (ROOT / "docs").glob("*.md"))
    unlinked = [d for d in docs if d not in readme]
    if unlinked:
        result.fail("docs indexed in README", "not linked: " + ", ".join(unlinked))
    else:
        result.ok("docs indexed in README", f"{len(docs)} docs")


def current_version(result: Result) -> str | None:
    try:
        data = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
        version = str(data.get("version", "")).strip()
    except Exception as exc:
        result.fail("package.json", f"unreadable: {exc}")
        return None
    if not version:
        result.fail("package.json", "missing version")
        return None
    if data.get("license") != "MIT":
        result.fail("package.json license", "expected MIT")
    if not data.get("author"):
        result.fail("package.json author", "missing author")
    result.ok("package.json", f"v{version}")
    return version


def check_version_sync(result: Result, version: str) -> None:
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    if f"[{version}]" not in changelog:
        result.fail("changelog has version", f"no [{version}] section")
    else:
        result.ok("changelog has version", version)

    log = (ROOT / "docs/07-maintenance-log.md").read_text(encoding="utf-8")
    pattern = re.compile(rf"^##\s+{re.escape(version)}\b", re.MULTILINE)
    if not pattern.search(log):
        result.fail("maintenance log has version", f"no '## {version}' entry")
    else:
        result.ok("maintenance log has version", version)


def check_git(result: Result) -> None:
    proc = run(["git", "ls-files"], ROOT)
    if proc.returncode != 0:
        result.ok("tracked files", "not a git repo, skipped")
        return
    tracked = [line.strip() for line in proc.stdout.splitlines() if line.strip()]
    bad = []
    for path in tracked:
        if path in CAPTURES_ALLOWED or path.startswith(TEST_DATA_PREFIX):
            continue
        if path.startswith("captures/") or any(tok in path for tok in FORBIDDEN_TRACKED):
            bad.append(path)
    if bad:
        result.fail("no artifacts tracked", ", ".join(bad[:5]))
    else:
        result.ok("no artifacts tracked", f"{len(tracked)} files")


def check_ignores(result: Result) -> None:
    text = (ROOT / ".gitignore").read_text(encoding="utf-8")
    missing = [rule for rule in REQUIRED_IGNORES if rule not in text]
    if missing:
        result.fail(".gitignore rules", "missing " + ", ".join(missing))
    else:
        result.ok(".gitignore rules", f"{len(REQUIRED_IGNORES)} rules")


def check_core_no_tui(result: Result) -> None:
    """The core must import without Textual; only arrowwatch/tui/ may use it."""
    core = ROOT / "arrowwatch"
    offenders = []
    pattern = re.compile(r"^\s*(?:from|import)\s+textual\b")
    for path in core.rglob("*.py"):
        rel = path.relative_to(core)
        if rel.parts and rel.parts[0] == "tui":
            continue
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if pattern.search(line):
                offenders.append(f"{path.relative_to(ROOT)}:{lineno}")
    if offenders:
        result.fail("core is TUI-free", "textual imported in " + ", ".join(offenders[:5]))
    else:
        result.ok("core is TUI-free", "arrowwatch (excluding tui/)")


def check_skill_referenced(result: Result) -> None:
    ref = "skills/watchinese/SKILL.md"
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    missing = []
    if ref not in readme and "watchinese skill" not in readme.lower():
        missing.append("README")
    if ref not in agents:
        missing.append("AGENTS.md")
    if missing:
        result.fail("skill referenced", "not referenced in " + ", ".join(missing))
    else:
        result.ok("skill referenced", "README + AGENTS.md")


def check_skill_contract(result: Result) -> None:
    skill = (ROOT / "skills/watchinese/SKILL.md").read_text(encoding="utf-8")
    agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    problems = []
    if "Step 6b" not in skill:
        problems.append("skill missing the Step 6b skill-update section")
    if "update this skill" not in skill.lower():
        problems.append("skill missing its self-update wording")
    if "skills/watchinese/SKILL.md" not in agents:
        problems.append("AGENTS.md does not name the skill path")
    if "Step 6" not in agents:
        problems.append("AGENTS.md run contract does not mention skill updates")
    if problems:
        result.fail("skill update contract", "; ".join(problems))
    else:
        result.ok("skill update contract")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Run Watchinese repository gates.")
    p.add_argument("--quiet", action="store_true", help="Print failures only.")
    p.add_argument("-k", "--only", action="append", default=None,
                   help="Run a subset: compile, tests, files, docs, version, git, "
                        "ignores, skill, tuifree.")
    args = p.parse_args(argv)

    result = Result(args.quiet)
    if not args.quiet:
        print(f"Watchinese repo check - {ROOT}\n")

    wanted = set(args.only) if args.only else None

    def want(name: str) -> bool:
        return wanted is None or name in wanted

    if want("compile"):
        check_compile(result)
    if want("tests"):
        check_tests(result)
    if want("files"):
        check_files(result)
    if want("docs"):
        check_doc_index(result)
    version = None
    if want("version"):
        version = current_version(result)
        if version:
            check_version_sync(result, version)
    if want("git"):
        check_git(result)
    if want("ignores"):
        check_ignores(result)
    if want("skill"):
        check_skill_referenced(result)
        check_skill_contract(result)
    if want("tuifree"):
        check_core_no_tui(result)

    if result.failures:
        print(f"\n{len(result.failures)} gate(s) failed:")
        for failure in result.failures:
            print(f"  - {failure}")
        return 1
    print(f"\nAll gates passed ({result.passes}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())