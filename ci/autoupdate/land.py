#!/usr/bin/env python3
"""Per package: gate a bump on CI, fast-forward main to it, publish. No pull requests.

  land.py PKG BUMPS_DIR

env: GH_REPO, GH_TOKEN, BASE (branch to advance), RUN_ID, RUN_URL, DRY_RUN (true|false), MAX_TRIES, WAIT_MIN

Per package:
 1. the bump commit sits on autoupdate/<pkg> (pushed by the bump job); if main moved, it is rebased onto main
 2. build.yml is dispatched on that branch (workflow_dispatch is allowed for GITHUB_TOKEN); its required `ci-ok`
    check run attaches to the branch head sha
 3. only if ci-ok on exactly that sha is success: `git push origin <sha>:main` (fast-forward, never forced). If main
    moved meanwhile the push is rejected -> rebase onto the new main and go back to 2 (bounded retries)
 4. dispatch build.yml with publish=true on main (a push by GITHUB_TOKEN triggers no workflow) and delete the branch
On CI failure: main is untouched, an issue is opened/refreshed and the branch is deleted.
"""
import calendar
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C

REPO = os.environ.get("GH_REPO", "")
BASE = os.environ.get("BASE", "main")
RUN_URL = os.environ.get("RUN_URL", "")
DRY = os.environ.get("DRY_RUN", "false") == "true"
TOKEN = os.environ.get("GH_TOKEN", "")
MAX_TRIES = int(os.environ.get("MAX_TRIES", "4"))
WAIT_MIN = int(os.environ.get("WAIT_MIN", "170"))
REMOTE = "https://x-access-token:%s@github.com/%s.git" % (TOKEN, REPO)
REPO_URL = "https://github.com/%s" % REPO


def summary(line):
    print(line)
    p = os.environ.get("GITHUB_STEP_SUMMARY")
    if p:
        open(p, "a").write(line + "\n")


def git(*args, check=True):
    r = subprocess.run(["git", *args], capture_output=True, text=True)
    if check and r.returncode:
        sys.stderr.write("git %s failed: %s\n" % (args[0], r.stderr.replace(TOKEN, "***").strip() if TOKEN else r.stderr))
        raise SystemExit(1)
    return r


def ensure_label():
    C.gh("label", "create", "autoupdate", "--color", "0e8a16", "--force", check=False)


def open_issue_for(pkg):
    r = C.gh("issue", "list", "--state", "open", "--label", "autoupdate", "--json", "number,title", "--limit", "100")
    return [i for i in json.loads(r.stdout or "[]") if i["title"].startswith("autoupdate: %s: " % pkg)]


def upsert_issue(pkg, title, body):
    ensure_label()
    body += "\n\nRun: %s\n" % RUN_URL
    ex = open_issue_for(pkg)
    if ex:
        C.gh("issue", "edit", str(ex[0]["number"]), "--title", title, "--body", body)
        summary("- %s: refreshed issue #%d" % (pkg, ex[0]["number"]))
    else:
        r = C.gh("issue", "create", "--title", title, "--body", body, "--label", "autoupdate")
        summary("- %s: opened issue %s" % (pkg, r.stdout.strip()))


def close_issues(pkg, to):
    for i in open_issue_for(pkg):
        C.gh("issue", "close", str(i["number"]), "--comment", "Resolved by the %s bump (%s)." % (to, RUN_URL), check=False)


def delete_branch(pkg):
    git("push", "-q", REMOTE, ":refs/heads/autoupdate/" + pkg, check=False)


def rebase_onto_base(pkg):
    """Make autoupdate/<pkg> = origin/BASE + the bump commit(s). Returns the new head sha."""
    git("fetch", "-q", REMOTE, "+refs/heads/%s:refs/remotes/origin/%s" % (BASE, BASE),
        "+refs/heads/autoupdate/%s:refs/remotes/origin/autoupdate/%s" % (pkg, pkg))
    br = "origin/autoupdate/" + pkg
    if git("merge-base", "--is-ancestor", "origin/" + BASE, br, check=False).returncode == 0:
        return git("rev-parse", br).stdout.strip()
    git("checkout", "-q", "-B", "au-work", br)
    if git("rebase", "origin/" + BASE, check=False).returncode:
        git("rebase", "--abort", check=False)
        return None
    git("push", "-q", "--force", REMOTE, "HEAD:refs/heads/autoupdate/" + pkg)
    return git("rev-parse", "HEAD").stdout.strip()


def dispatch_ci(pkg, sha, pkgs=None):
    t0 = time.time() - 5
    C.gh("workflow", "run", "build.yml", "--ref", "autoupdate/" + pkg, "-f", "pkgs=" + (pkgs or pkg))
    for _ in range(30):
        time.sleep(10)
        r = C.gh("run", "list", "--workflow", "build.yml", "--branch", "autoupdate/" + pkg, "--event", "workflow_dispatch",
                 "--json", "databaseId,headSha,createdAt", "--limit", "10", check=False)
        for x in json.loads(r.stdout or "[]"):
            if x["headSha"] == sha and calendar.timegm(time.strptime(x["createdAt"], "%Y-%m-%dT%H:%M:%SZ")) >= t0:
                return str(x["databaseId"])
    return None


def wait_run(run):
    deadline = time.time() + WAIT_MIN * 60
    while time.time() < deadline:
        st = json.loads(C.gh("run", "view", run, "--json", "status,conclusion").stdout)
        if st["status"] == "completed":
            return st["conclusion"]
        time.sleep(30)
    return "timed_out"


def ci_ok_on(sha, run):
    """Strict gate: `ci-ok` of exactly this run on exactly this sha must be completed+success, and the run's build
    job(s) must really have succeeded (ci-ok alone also passes when build was skipped). Anything else -> None."""
    r = C.gh("api", "repos/%s/commits/%s/check-runs?check_name=ci-ok&per_page=100" % (REPO, sha), check=False)
    try:
        crs = json.loads(r.stdout or "{}").get("check_runs", [])
    except ValueError:
        return None
    mine = [c for c in crs if c.get("head_sha") == sha and c.get("app", {}).get("slug") == "github-actions"
            and "/actions/runs/%s/" % run in (c.get("details_url") or "")]
    if len(mine) != 1 or mine[0].get("status") != "completed" or mine[0].get("conclusion") != "success":
        return (mine[0].get("conclusion") or mine[0].get("status")) if len(mine) == 1 else None
    j = C.gh("api", "repos/%s/actions/runs/%s/jobs?per_page=100" % (REPO, run), "--jq",
             "[.jobs[]|select(.head_sha==\"%s\" and (.name|startswith(\"build\")))|.conclusion]" % sha, check=False)
    try:
        builds = json.loads(j.stdout or "[]")
    except ValueError:
        return None
    if not builds or any(x != "success" for x in builds):
        return "build-not-success"
    return "success"


def main():
    pkg, bumps = sys.argv[1], sys.argv[2]
    found = [os.path.join(d, f) for d, _, fs in os.walk(bumps) for f in fs if f == "bump-%s.json" % pkg]
    b = json.load(open(found[0]))
    to = b["to"]
    if b["status"] == "issue":
        upsert_issue(pkg, "autoupdate: %s: %s available (manual rebase)" % (pkg, to),
                     "Upstream moved: `%s` -> `%s`. The recipe is rebased by hand (see mkpatch.sh / the recipe header); "
                     "it is not bumped automatically." % (b["from"], to))
        return 0
    if b["status"] == "failed":
        upsert_issue(pkg, "autoupdate: %s: bump to %s failed" % (pkg, to),
                     "The automatic bump `%s` -> `%s` could not be applied and was not proposed. Close this issue to "
                     "make the next run retry.\n\n```\n%s\n```" % (b["from"], to, b["error"][-6000:]))
        return 0
    if DRY:
        summary("- %s: dry run, %s -> %s not landed" % (pkg, b["from"], to))
        return 0
    git("config", "user.name", "leandros-apk autoupdate")
    git("config", "user.email", "forain@users.noreply.github.com")
    for attempt in range(1, MAX_TRIES + 1):
        sha = rebase_onto_base(pkg)
        if not sha:
            upsert_issue(pkg, "autoupdate: %s: bump to %s does not rebase" % (pkg, to),
                         "main moved and the bump `%s` -> `%s` no longer rebases onto it; not landed." % (b["from"], to))
            delete_branch(pkg)
            return 0
        run = dispatch_ci(pkg, sha, " ".join(b.get("build_pkgs") or [pkg]))
        if not run:
            summary("- %s: CI run for %s NOT FOUND" % (pkg, sha[:8]))
            return 1
        url = "%s/actions/runs/%s" % (REPO_URL, run)
        summary("- %s: attempt %d, CI %s on %s" % (pkg, attempt, url, sha[:8]))
        concl = wait_run(run)
        ok = ci_ok_on(sha, run) if concl == "success" else None
        if ok != "success":
            upsert_issue(pkg, "autoupdate: %s: bump to %s failed CI" % (pkg, to),
                         "CI (build + package tests) failed for `%s` -> `%s` (run conclusion %s, ci-ok %s): %s\n\n"
                         "main was not touched. Close this issue to make the next run retry." % (b["from"], to, concl, ok, url))
            summary("- %s: CI FAILED (%s), main untouched" % (pkg, concl))
            delete_branch(pkg)
            return 0
        if ok != "success" or git("ls-remote", REMOTE, "refs/heads/autoupdate/" + pkg).stdout.split()[:1] != [sha]:
            summary("- %s: branch moved or gate not green, not landing" % pkg)
            return 1
        p = git("push", "-q", REMOTE, "%s:refs/heads/%s" % (sha, BASE), check=False)
        if p.returncode == 0:
            summary("- %s: main fast-forwarded to %s" % (pkg, sha[:8]))
            close_issues(pkg, to)
            d = C.gh("workflow", "run", "build.yml", "--ref", BASE, "-f", "publish=true", check=False)
            summary("- %s: publish dispatched on %s: %s" % (pkg, BASE, "ok" if d.returncode == 0 else d.stderr.strip()))
            delete_branch(pkg)
            return 0 if d.returncode == 0 else 1
        summary("- %s: push to %s rejected (%s); retrying" % (pkg, BASE, p.stderr.replace(TOKEN, "***").strip()[-200:]))
    summary("- %s: gave up after %d tries; branch autoupdate/%s kept" % (pkg, MAX_TRIES, pkg))
    return 1


if __name__ == "__main__":
    sys.exit(main())
