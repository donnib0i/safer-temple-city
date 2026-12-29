"""Stop hook: runs this project's checks when Claude tries to finish.

If one fails, Claude gets the output and is sent back to fix it (once, so it
can't loop forever). Skips when nothing changed since the last pass.
Set CHECKS to the real commands for this repo.
"""
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path


def git(cwd, *args):
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    return r.stdout.strip()


def venv_python():
    """This checkout's .venv, else the main checkout's (worktrees don't get a .venv)."""
    here = Path(__file__).resolve().parents[2]
    common = git(here, "rev-parse", "--path-format=absolute", "--git-common-dir")
    sub = ("Scripts", "python.exe") if os.name == "nt" else ("bin", "python")
    for base in (here, Path(common).parent if common else here):
        p = base.joinpath(".venv", *sub)
        if p.exists():
            return str(p)
    return "python"


CHECKS = [
    f'"{venv_python()}" -m pytest -q -p no:cacheprovider tests',  # ~5s, synthetic data only
]


def fingerprint(root):
    h = hashlib.sha256("\n".join(CHECKS).encode())
    for args in (["rev-parse", "HEAD"], ["diff"], ["diff", "--cached"]):
        h.update(git(root, *args).encode())
    for name in git(root, "ls-files", "--others", "--exclude-standard").splitlines():
        p = Path(root, name)
        if p.is_file():
            h.update(f"{name}{p.stat().st_mtime_ns}".encode())
    return h.hexdigest()


def main():
    data = json.load(sys.stdin)
    root = git(data.get("cwd") or ".", "rev-parse", "--show-toplevel")
    if not CHECKS or not root or data.get("stop_hook_active"):
        return
    marker = Path(git(root, "rev-parse", "--absolute-git-dir"), "claude-checks-passed")
    if marker.exists() and marker.read_text() == fingerprint(root):
        return
    for cmd in CHECKS:
        try:
            r = subprocess.run(cmd, shell=True, cwd=root, capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=240)
        except subprocess.TimeoutExpired:
            print(f"Check timed out: {cmd}", file=sys.stderr)
            sys.exit(2)
        if r.returncode != 0:
            print(f"Check failed: {cmd}\n{(r.stdout + r.stderr)[-4000:]}", file=sys.stderr)
            sys.exit(2)
    marker.write_text(fingerprint(root))


if __name__ == "__main__":
    main()
