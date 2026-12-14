#!/usr/bin/env python3
"""Glue for the TrapR vaults template. The real work is done by TrapR's own actions; this script only
fills the gaps between them, so the whole setup is one token and one click.

  ready    --for hunt|sync      Is there anything to do here? Skips quietly in the template itself, in a
                                repo that isn't private, and before the first protect.
  register                       After protect: add the project to trapr-sync.json, so the sync keeps
                                 new files marked.
  add-gate                       After protect: add the trapr-gate check to the protect pull request.
  doctor                         Weekly health check of every vault (fails on an expired token).

Standard library only. Never prints a token, a key or a vault's contents.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(os.environ.get("GITHUB_WORKSPACE") or ".").resolve()
CONFIG = ROOT / "trapr-sync.json"
VAULTS = ROOT / "vaults"
TOOL = Path(os.environ.get("TRAPR_TOOL") or ROOT / ".trapr-tool" / "trapr.py")
REPO_RE = re.compile(r"^[A-Za-z0-9-]+/[A-Za-z0-9._-]+$")
BRANCH_RE = re.compile(r"^[A-Za-z0-9._/-]+$")
BOT = ["-c", "user.name=trapr-bot", "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com"]
GATE_PATH = ".github/workflows/trapr-gate.yml"


def secrets() -> list[str]:
    return [v for k in ("TRAPR_TOKEN", "GITHUB_TOKEN", "GH_TOKEN") if (v := os.environ.get(k))]


def scrub(text: str) -> str:
    for s in secrets():
        text = text.replace(s, "***")
    return text


def sh(*cmd, cwd=None, check=True) -> subprocess.CompletedProcess:
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"{cmd[0]} {cmd[1] if len(cmd) > 1 else ''} failed: {scrub(r.stderr.strip())[-300:]}")
    return r


def output(**kv) -> None:
    path = os.environ.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a") as f:
            for k, v in kv.items():
                f.write(f"{k}={v}\n")


def summary(text: str) -> None:
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a") as f:
            f.write(text.rstrip() + "\n\n")
    else:
        print(text)


def api(path: str, token: str | None, method: str = "GET", body: dict | None = None) -> dict:
    base = os.environ.get("GITHUB_API_URL", "https://api.github.com")
    req = urllib.request.Request(f"{base}/{path.lstrip('/')}", method=method,
                                 data=json.dumps(body).encode() if body is not None else None)
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("X-GitHub-Api-Version", "2022-11-28")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read() or b"{}")


def remote(repo: str) -> str:
    base = os.environ.get("TRAPR_TEMPLATE_GIT_BASE")      # tests point this at local bare repos
    if base:
        return f"{base}/{repo}.git"
    tok = os.environ.get("TRAPR_TOKEN")
    if not tok:
        sys.exit("::error::TRAPR_TOKEN is empty. Add it as a repository secret (README, step 2).")
    return f"https://x-access-token:{tok}@github.com/{repo}.git"


def load_config() -> dict:
    if not CONFIG.exists():
        return {"projects": []}
    cfg = json.loads(CONFIG.read_text())
    if not isinstance(cfg.get("projects"), list):
        sys.exit("::error::trapr-sync.json needs a \"projects\" list.")
    return cfg


# ---------------------------------------------------------------- ready
def cmd_ready(args) -> int:
    def skip(why: str) -> int:
        print(f"::notice::Nothing to do: {why}")
        output(ready="false")
        return 0

    if os.environ.get("TRAPR_TEMPLATE_SKIP_API") != "1":
        repo = os.environ.get("GITHUB_REPOSITORY", "")
        try:
            meta = api(f"repos/{repo}", os.environ.get("GITHUB_TOKEN"))
        except Exception as e:
            print(f"::error::Couldn't read {repo}'s settings ({scrub(str(e))[:200]}), so nothing was run.")
            output(ready="false")
            return 1
        if meta.get("is_template"):
            return skip("this is the template itself. Click Use this template and pick Private.")
        if meta.get("private") is not True:
            print(f"::error::{repo} is not private. Vaults hold secret keys: make this repo private "
                  "(Settings, General, Danger Zone) before TrapR runs here.")
            output(ready="false")
            return 1
    if args.what == "hunt":
        if not sorted(VAULTS.glob("*.trapr-vault.md")):
            return skip("no vaults yet. Run the trapr protect workflow first (README, step 3).")
    else:
        if not load_config()["projects"]:
            return skip("no projects in trapr-sync.json yet. The trapr protect workflow adds them.")
    output(ready="true")
    return 0


# ---------------------------------------------------------------- register
def cmd_register(args) -> int:
    if not REPO_RE.match(args.repo) or not BRANCH_RE.match(args.branch):
        sys.exit(f"::error::Unexpected repo or branch: {args.repo!r} {args.branch!r}")
    vault = args.vault.removeprefix("./")
    if not (ROOT / vault).is_file():
        sys.exit(f"::error::{vault} isn't in this repo; protect may have failed.")
    cfg = load_config()
    if any(p.get("repo") == args.repo and p.get("vault") == vault for p in cfg["projects"]):
        print(f"{args.repo} ({vault}) is already in trapr-sync.json.")
        return 0
    proj = {"repo": args.repo, "vault": vault, "branches": [args.branch], "primary": args.branch}
    if args.owner:
        proj["owner"] = args.owner
    cfg["projects"].append(proj)
    CONFIG.write_text(json.dumps(cfg, indent=2) + "\n")
    sh("git", "add", "trapr-sync.json", cwd=ROOT)
    sh("git", *BOT, "commit", "-q", "-m", f"Sync: keep {args.repo} marked", cwd=ROOT)
    for _ in range(5):        # the vault commit, a hunt's ledger or a sync may have pushed meanwhile
        if sh("git", "push", "-q", cwd=ROOT, check=False).returncode == 0:
            print(f"Added {args.repo} ({args.branch}) to trapr-sync.json.")
            return 0
        sh("git", "pull", "-q", "--rebase", cwd=ROOT, check=False)
    sys.exit("::error::Couldn't push trapr-sync.json. Add the project to it by hand (README, Files).")


# ---------------------------------------------------------------- add-gate
def cmd_add_gate(args) -> int:
    if not REPO_RE.match(args.repo) or not BRANCH_RE.match(args.branch) or not BRANCH_RE.match(args.pr_branch):
        sys.exit(f"::error::Unexpected repo or branch: {args.repo!r} {args.branch!r} {args.pr_branch!r}")
    vaults_repo = os.environ.get("GITHUB_REPOSITORY", "")
    gate = sh(sys.executable, str(TOOL), "gate-workflow", "--vault", str(ROOT / args.vault),
              "--vaults-repo", vaults_repo, "--branch", args.branch).stdout
    if not gate.strip().startswith("#") or "trapr-gate" not in gate:
        sys.exit("::error::trapr gate-workflow printed something unexpected.")

    def by_hand(why: str) -> int:
        print(f"::warning::The trapr-gate check wasn't added to {args.repo}: {why}")
        summary("## trapr-gate: add it by hand\n\n"
                f"{why}\n\nAdd this file to {args.repo} as `{GATE_PATH}` (it holds no secret), "
                "or give the TRAPR_TOKEN **Workflows: Read and write** and run protect on a new repo next time.\n\n"
                f"```yaml\n{gate.rstrip()}\n```")
        output(gate="manual")
        return 0

    with tempfile.TemporaryDirectory(prefix="trapr-gate-") as tmp:
        d = Path(tmp) / "repo"
        r = sh("git", "clone", "-q", "--depth", "1", "--branch", args.pr_branch, remote(args.repo), str(d), check=False)
        if r.returncode != 0:
            return by_hand(f"couldn't fetch the `{args.pr_branch}` branch ({scrub(r.stderr.strip())[-200:]}).")
        target = d / GATE_PATH
        if target.exists():
            print(f"{args.repo} already has {GATE_PATH}; left as it is.")
            output(gate="exists")
            return 0
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(gate)
        sh("git", "add", GATE_PATH, cwd=d)
        sh("git", *BOT, "commit", "-q", "-m", "Add the trapr-gate check", cwd=d)
        r = sh("git", "push", "-q", "origin", f"HEAD:refs/heads/{args.pr_branch}", cwd=d, check=False)
        if r.returncode != 0:
            err = scrub(r.stderr.strip())[-300:]
            if "workflow" in err.lower():
                return by_hand("the token can't change workflow files (it needs Workflows: Read and write).")
            return by_hand(f"the push was refused ({err}).")
    print(f"Added {GATE_PATH} to the {args.pr_branch} pull request on {args.repo}.")
    output(gate="added")
    num = re.search(r"/pull/(\d+)$", args.pr_url or "")
    if num and os.environ.get("TRAPR_TEMPLATE_GIT_BASE") is None:
        note = ("TrapR also added the **trapr-gate** check to this pull request. After you merge, make it a "
                "required status check on `" + args.branch + "` (Settings, Rules), so files without a build "
                "reference can't merge. The private sync marks them for you.")
        try:
            api(f"repos/{args.repo}/issues/{num.group(1)}/comments", os.environ.get("TRAPR_TOKEN"), "POST", {"body": note})
        except Exception as e:  # the gate is in; the note is a nicety
            print(f"::warning::Couldn't comment on the pull request ({scrub(str(e))[:150]}).")
    return 0


# ---------------------------------------------------------------- doctor
def cmd_doctor(args) -> int:
    vaults = sorted(VAULTS.glob("*.trapr-vault.md"))
    if not vaults:
        print("No vaults yet.")
        return 0
    if not os.environ.get("TRAPR_TOKEN"):
        print("::error::The TRAPR_TOKEN secret is missing, so the hunt can't search. Add it (README, step 2).")
        return 1
    primary = {}
    for p in load_config()["projects"]:
        primary[(ROOT / p.get("vault", "")).resolve()] = p.get("primary") or (p.get("branches") or ["main"])[0]
    failed = []
    for v in vaults:
        branch = primary.get(v.resolve(), "main")
        print(f"::group::{v.name} ({branch})", flush=True)
        r = subprocess.run([sys.executable, str(TOOL), "doctor", "--vault", str(v),
                            "--vaults-repo", os.environ.get("GITHUB_REPOSITORY", ""), "--branch", branch])
        print("::endgroup::", flush=True)
        if r.returncode != 0:
            failed.append(v.name)
    if failed:
        print(f"::error::The health check found problems with {', '.join(failed)}. If it says the token can't read "
              "a repo, the TRAPR_TOKEN has probably expired: make a new one (README, step 2) and update the secret.")
        return 1
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("ready")
    p.add_argument("--for", dest="what", choices=("hunt", "sync"), required=True)
    p.set_defaults(fn=cmd_ready)
    p = sub.add_parser("register")
    p.add_argument("--repo", required=True)
    p.add_argument("--vault", required=True)
    p.add_argument("--branch", required=True)
    p.add_argument("--owner", default="")
    p.set_defaults(fn=cmd_register)
    p = sub.add_parser("add-gate")
    p.add_argument("--repo", required=True)
    p.add_argument("--vault", required=True)
    p.add_argument("--branch", required=True)
    p.add_argument("--pr-branch", default="trapr/protect")
    p.add_argument("--pr-url", default="")
    p.set_defaults(fn=cmd_add_gate)
    p = sub.add_parser("doctor")
    p.set_defaults(fn=cmd_doctor)
    args = ap.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
