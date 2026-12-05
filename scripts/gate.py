"""Run on this computer what CI runs, before anything is pushed.

    python scripts/gate.py --title "docs(usb): ..." --body pr-body.md
    python scripts/gate.py                  # once the pull request exists

It looks at what the branch changes against origin/main and runs the checks
those changes need: text hygiene and the pull request's title and description
always; host tests, the Flipper app build and the screens for app/, tests/ and
sim/; format, lint and tests for desktop/. A check it cannot run here fails
with the reason, never skips. At the end it prints "Gate passed on <commit>":
put that line in the pull request.

After pushing, look at the first CI run once. If a check fails or can't start,
stop pushing and fix that first: every run that fails sends the maintainer a
notification and an email.
"""

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIRMWARE = "https://github.com/flipperdevices/flipperzero-firmware.git"
FIRMWARE_TAG = "1.5.1"  # the u8g2 that CI's Screens job renders with


class Failed(Exception):
    pass


def run(cmd, cwd=ROOT, **kw):
    print(f"  $ {' '.join(str(c) for c in cmd)}", flush=True)
    result = subprocess.run(cmd, cwd=cwd, **kw)
    if result.returncode != 0:
        raise Failed(f"{cmd[0]} exited with {result.returncode}")
    return result


def output(cmd, check=True):
    result = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    if check and result.returncode != 0:
        raise Failed(f"`{' '.join(cmd)}` failed: {result.stderr.strip()}")
    return result.stdout.strip()


def need(tool):
    if shutil.which(tool) is None:
        raise Failed(f"`{tool}` is not installed here, so this check can't run")


def changed_files(base):
    run(["git", "fetch", "-q", "origin", "main"])
    names = output(["git", "diff", "--name-only", f"{base}...HEAD"]).splitlines()
    return sorted(set(n for n in names if n))


def check_text():
    run([sys.executable, "scripts/check_text.py"])


def check_pr(title, body_file):
    need("node")
    if title is None:
        need("gh")
        pr = output(["gh", "pr", "view", "--json", "title,body,labels,author"], check=False)
        if not pr:
            raise Failed("no pull request for this branch yet: pass --title and --body (a file with the description)")
        data = json.loads(pr)
        pr = {"title": data["title"], "body": data["body"], "labels": data["labels"], "user": {"login": data["author"]["login"]}}
    else:
        if body_file is None:
            raise Failed("--title needs --body too")
        pr = {"title": title, "body": Path(body_file).read_text(encoding="utf-8"), "labels": [], "user": {"login": "arudaev"}}
    # CI runs the default branch's copy of the check, so this does too.
    copy = Path(tempfile.gettempdir()) / "duckwalk-pr-conventions.cjs"
    copy.write_text(output(["git", "show", "origin/main:.github/scripts/pr-conventions.cjs"]), encoding="utf-8")
    script = (
        f"const {{evaluate}}=require({json.dumps(str(copy))});"
        "const pr=JSON.parse(require('fs').readFileSync(0,'utf8'));"
        "const {problems}=evaluate(pr,'arudaev','duckwalk');"
        "problems.forEach(p=>console.log('  - '+p));process.exit(problems.length?1:0);"
    )
    print("  $ node (the PR conventions check)", flush=True)
    result = subprocess.run(["node", "-e", script], cwd=ROOT, input=json.dumps(pr), text=True, encoding="utf-8")
    if result.returncode != 0:
        raise Failed("the pull request's title or description doesn't follow the conventions")


def host_tests():
    need("cmake")
    run(["cmake", "-S", "tests", "-B", "build/gate-tests"])
    run(["cmake", "--build", "build/gate-tests", "--config", "Debug"])
    run(["ctest", "--test-dir", "build/gate-tests", "-C", "Debug", "--output-on-failure"])


def flipper_build():
    need("ufbt")
    run(["ufbt"], cwd=ROOT / "app")


def screens():
    need("cmake")
    u8g2 = ROOT / "fw" / "lib" / "u8g2"
    if not u8g2.is_dir():
        need("git")
        run(["git", "clone", "-q", "--depth", "1", "--branch", FIRMWARE_TAG, "--filter=blob:none", "--sparse", FIRMWARE, "fw"])
        run(["git", "-C", "fw", "sparse-checkout", "set", "lib/u8g2"])
    # On Windows on ARM the default clang targets arm64, but the zlib the
    # simulator links is x64 (MinGW); gcc from the same MinGW matches it.
    compiler = ["-DCMAKE_C_COMPILER=gcc"] if sys.platform == "win32" and shutil.which("gcc") else []
    run(["cmake", "-S", "sim", "-B", "build/gate-sim", f"-DU8G2_DIR={u8g2.as_posix()}", *compiler])
    run(["cmake", "--build", "build/gate-sim", "--config", "Debug"])
    out = ROOT / "build" / "gate-screens"
    out.mkdir(parents=True, exist_ok=True)
    name = "duckwalk_sim.exe" if sys.platform == "win32" else "duckwalk_sim"
    found = [s for s in (ROOT / "build" / "gate-sim" / name, ROOT / "build" / "gate-sim" / "Debug" / name) if s.exists()]
    if not found:
        raise Failed("the simulator built, but its program isn't where the gate looks")
    run([str(found[0]), str(out)])


def desktop():
    need("cargo")
    app = ROOT / "desktop" / "app"
    run(["cargo", "fmt", "--check"], cwd=app)
    run(["cargo", "clippy", "--all-targets", "--", "-D", "warnings"], cwd=app)
    run(["cargo", "test"], cwd=app)
    run(["cargo", "build", "--release"], cwd=app)


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--title", help="the pull request's title, before it exists")
    p.add_argument("--body", help="a file with the pull request's description, before it exists")
    p.add_argument("--base", default="origin/main", help="what the branch is compared with (a stacked branch: its parent)")
    args = p.parse_args()

    try:
        if output(["git", "status", "--porcelain"]):
            raise Failed("there are uncommitted or untracked files: commit or stash them, so the gate checks what you push")
        files = changed_files(args.base)
    except Failed as e:
        print(f"Gate failed: {e}")
        return 1
    # A changed workflow can change any check, so then they all run.
    everything = any(f.startswith(".github/workflows/") for f in files)
    touches = lambda *dirs: everything or any(f.startswith(dirs) for f in files)
    checks = [("Text hygiene", check_text), ("PR conventions", lambda: check_pr(args.title, args.body))]
    if touches("app/", "tests/"):
        checks.append(("Host tests", host_tests))
    if touches("app/"):
        checks.append(("Flipper app build", flipper_build))
    if touches("app/", "sim/", "tests/"):
        checks.append(("Screens", screens))
    if touches("desktop/"):
        checks.append(("Desktop app: format, lint, tests", desktop))

    print(f"{len(files)} changed file(s) against {args.base}")
    failed = []
    for name, check in checks:
        print(f"\n== {name}", flush=True)
        try:
            check()
            print("  ok")
        except Failed as e:
            print(f"  FAILED: {e}")
            failed.append(name)

    not_here = []
    if touches("app/"):
        not_here.append("the Flipper build against the other SDK channel (this used the one `ufbt` has installed)")
    if touches("desktop/", "scripts/efficiency/"):
        not_here.append("the desktop app on the other two systems, and the efficiency measurement")
    if everything:
        not_here.append("whether GitHub starts the changed workflows at all: after pushing, check that every check started")
    if output(["git", "rev-list", "--count", f"HEAD..{args.base}"], check=False) not in ("", "0"):
        not_here.append(f"the merge with {args.base}: this branch is behind it, and CI tests the merge")
    if not_here:
        print("\nNot covered here, CI still checks:\n" + "\n".join(f"- {n}" for n in not_here))
    if failed:
        print(f"\nGate failed: {', '.join(failed)}. Fix these before pushing.")
        return 1
    dirty = " plus uncommitted changes: commit, then run it again" if output(["git", "status", "--porcelain"]) else ""
    print(f"\nGate passed on {output(['git', 'rev-parse', '--short', 'HEAD'])}{dirty}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
