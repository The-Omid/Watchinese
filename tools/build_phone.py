#!/usr/bin/env python3
"""Build the zero-dependency single-file console for phones.

The artifact is a Python zipapp: one executable file containing the
``arrowwatch`` package and the CLI. It imports only the standard library (no
Textual, no bleak, no pip packages), so it runs in Termux with the ``python``
package alone. Run it on the PC that has the checkout:

    python tools/build_phone.py
    npm run build

Output:
    dist/watchinese       single-file executable (shebang + zip)
    dist/connect.jsonl    small synthetic demo capture (unless --no-demo)

Copy both to the phone and follow docs/12-android-tmux.md. The build is
verified by running the artifact itself: ``--version``, ``capabilities --json``
and a real SQLite migration through ``store prune``.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import zipapp
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
DEMO = ROOT / "tests" / "data" / "connect.jsonl"
INTERPRETER = "/usr/bin/env python3"


def _ignore(directory: str, names: list[str]) -> set[str]:
    skip = set()
    for name in names:
        if name == "__pycache__" or name.endswith((".pyc", ".pyo")):
            skip.add(name)
    return skip


def build(out: Path, *, demo: bool = True) -> list[Path]:
    """Create the zipapp; returns every artifact written."""
    out.parent.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    with tempfile.TemporaryDirectory(prefix="watchinese-build-") as tmp:
        stage = Path(tmp)
        package = ROOT / "arrowwatch"
        if not (package / "njy.py").is_file():
            raise SystemExit(f"not a Watchinese checkout: {ROOT}")
        shutil.copytree(package, stage / "arrowwatch", ignore=_ignore)
        entry = ROOT / "scripts" / "watchinese.py"
        shutil.copyfile(entry, stage / "__main__.py")
        if out.exists():
            out.unlink()
        zipapp.create_archive(stage, target=out, interpreter=INTERPRETER,
                              compressed=True)
    if os.name == "posix":
        mode = out.stat().st_mode
        out.chmod(mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    written.append(out)
    if demo and DEMO.is_file():
        target = out.parent / "connect.jsonl"
        shutil.copyfile(DEMO, target)
        written.append(target)
    return written


def _run(command: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(command, capture_output=True, text=True)


def verify(out: Path) -> None:
    """Run the artifact itself; a broken zip/import/migration fails the build."""
    python = sys.executable
    version = _run([python, str(out), "--version"])
    if version.returncode != 0 or "watchinese" not in version.stdout:
        raise SystemExit(f"verify failed (--version):\n{version.stdout}"
                         f"{version.stderr}")
    expected = json.loads(
        (ROOT / "package.json").read_text(encoding="utf-8"))["version"]
    if version.stdout.strip() != f"watchinese {expected}":
        raise SystemExit(f"verify failed: unexpected version {version.stdout!r}")

    capabilities = _run([python, str(out), "capabilities", "--json"])
    if capabilities.returncode != 0:
        raise SystemExit(f"verify failed (capabilities):\n{capabilities.stderr}")
    try:
        rows = json.loads(capabilities.stdout)
    except json.JSONDecodeError as exc:
        raise SystemExit(f"verify failed: capabilities is not JSON: {exc}")
    if not rows or "cmd" not in rows[0]:
        raise SystemExit("verify failed: empty command registry")

    with tempfile.TemporaryDirectory(prefix="watchinese-db-") as tmp:
        db = Path(tmp) / "verify.db"
        migrate = _run([python, str(out), "store", "prune", "--db", str(db),
                        "--json"])
        if migrate.returncode != 0 or not db.is_file():
            raise SystemExit("verify failed (store migration in zipapp):\n"
                             f"{migrate.stdout}{migrate.stderr}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Build the zero-dependency single-file watchinese console.")
    parser.add_argument("--out", default=str(DIST / "watchinese"),
                        help="Output file (default: dist/watchinese).")
    parser.add_argument("--no-demo", action="store_true",
                        help="Do not copy tests/data/connect.jsonl next to it.")
    parser.add_argument("--no-verify", action="store_true",
                        help="Skip running the artifact.")
    args = parser.parse_args(argv)

    out = Path(args.out)
    written = build(out, demo=not args.no_demo)
    if not args.no_verify:
        verify(out)
    size = out.stat().st_size
    print(f"built {out} ({size / 1024:.0f} KiB)")
    for path in written[1:]:
        print(f"copied {path}")
    print("\nPhone quick start (Termux + tmux):")
    print("  pkg install python tmux")
    print(f"  # copy {out.name} and connect.jsonl to ~/watchinese/ on the phone")
    print("  chmod +x watchinese && tmux new -s watch ./watchinese tui --lite")
    print("  ./watchinese tui --lite --simulate connect.jsonl")
    print("\nFull setup: docs/12-android-tmux.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())