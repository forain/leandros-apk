#!/usr/bin/env python3
"""Per package: report a bump as PR / issue, gate on the build, merge (auto policy) and publish.

  pr.py PKG BUMPS_DIR

env: GH_REPO, GH_TOKEN, BASE (branch the PR targets), RUN_ID, RUN_URL, DRY_RUN (true|false),
     AU_MODE (token | app), REQUIRE_BUILD (true|false)

token mode (no GitHub App): PRs made with GITHUB_TOKEN do not trigger CI, so build.yml is dispatched on the branch
(workflow_dispatch is allowed); its `ci-ok` check run is the required check on the PR head. Auto packages get
`gh pr merge --auto --squash`: GitHub merges only when the required checks are green. This run waits for the merge and
dispatches the publish (a merge by GITHUB_TOKEN does not trigger the push workflow).
app mode (vars.AUTOUPDATE_APP_ID set): the App token's PRs/merges trigger the normal CI + push publish, so this only
creates the PR and arms `gh pr merge --auto`.
"""
import json
import os
import calendar
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C

REPO = os.environ.get("GH_REPO", "")
BASE = os.environ.get("BASE", "main")
RUN_ID = os.environ.get("RUN_ID", "")
RUN_URL = os.environ.get("RUN_URL", "")
DRY = os.environ.get("DRY_RUN", "false") == "true"
APP = os.environ.get("AU_MODE", "token") == "app"


def summary(line):
    print(line)
    p = os.environ.get("GITHUB_STEP_SUMMARY")
    if p:
        open(p, "a").write(line + "\n")


def ensure_labels():
    for name, color in (("autoupdate", "0e8a16"), ("autoupdate:auto", "1d76db"), ("autoupdate:manual", "fbca04")):
        C.gh("label", "create", name, "--color", color, "--force", check=False)


def open_issue_for(pkg):
    r = C.gh("issue", "list", "--state", "open", "--label", "autoupdate", "--json", "number,title", "--limit", "100")
    return [i for i in json.loads(r.stdout or "[]") if i["title"].startswith("autoupdate: %s: " % pkg)]


def upsert_issue(pkg, title, body):
    ensure_labels()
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


def branch_sha(pkg):
    r = C.gh("api", "repos/%s/git/ref/heads/autoupdate/%s" % (REPO, pkg), "--jq", ".object.sha")
    return r.stdout.strip()


def dispatch_ci(pkg, sha):
    """Run the repo's real CI (build.yml: build + package tests + ci-ok) on the PR branch; its check runs attach to
    the PR head. workflow_dispatch is the one event GITHUB_TOKEN may trigger."""
    t0 = time.time() - 5
    C.gh("workflow", "run", "build.yml", "--ref", "autoupdate/" + pkg, "-f", "pkgs=" + pkg)
    for _ in range(30):
        time.sleep(10)
        r = C.gh("run", "list", "--workflow", "build.yml", "--branch", "autoupdate/" + pkg, "--event", "workflow_dispatch",
                 "--json", "databaseId,headSha,createdAt", "--limit", "5", check=False)
        for x in json.loads(r.stdout or "[]"):
            if x["headSha"] == sha and calendar.timegm(time.strptime(x["createdAt"], "%Y-%m-%dT%H:%M:%SZ")) >= t0:
                return str(x["databaseId"])
    return None


def pr_body(b, ok):
    rows = "\n".join("- %s" % x for x in b["reasons"]) or "- none"
    dropped = "\n".join("- dropped (already upstream): `%s`" % p for p in b["dropped_patches"])
    return ("Automatic bump of `%s` from `%s` to `%s` (%s).\n\n- decision: **%s**\n- build + tests in the autoupdate run: %s\n"
            "- run: %s\n\n%s\n%s\n" % (b["pkg"], b["from"], b["to"], b["level"], b["decision"],
                                       {True: "passed", False: "FAILED", None: "left to the PR checks"}[ok], RUN_URL, rows, dropped))


def main():
    pkg, bumps = sys.argv[1], sys.argv[2]
    found = [os.path.join(d, f) for d, _, fs in os.walk(bumps) for f in fs if f == "bump-%s.json" % pkg]
    b = json.load(open(found[0]))
    to = b["to"]
    if b["status"] == "issue":
        upsert_issue(pkg, "autoupdate: %s: %s available (manual rebase)" % (pkg, to),
                     "Upstream moved: `%s` -> `%s`. The recipe is rebased by hand (see mkpatch.sh / the recipe header); "
                     "no PR is opened for this package." % (b["from"], to))
        return 0
    if b["status"] == "failed":
        upsert_issue(pkg, "autoupdate: %s: bump to %s failed" % (pkg, to),
                     "The automatic bump `%s` -> `%s` could not be applied and was not proposed. Close this issue to "
                     "make the next run retry.\n\n```\n%s\n```" % (b["from"], to, b["error"][-6000:]))
        return 0
    ensure_labels()
    sha = branch_sha(pkg)
    title = C.pr_title(pkg, to)
    lab = "autoupdate:%s" % b["decision"]
    body = pr_body(b, None)
    r = C.gh("pr", "list", "--state", "open", "--head", "autoupdate/" + pkg, "--json", "number", check=False)
    prs = json.loads(r.stdout or "[]")
    if prs:
        num = str(prs[0]["number"])
        C.gh("pr", "edit", num, "--title", title, "--body", body, "--base", BASE, "--add-label", "autoupdate", "--add-label", lab)
    else:
        out = C.gh("pr", "create", "--base", BASE, "--head", "autoupdate/" + pkg, "--title", title, "--body", body,
                   "--label", "autoupdate", "--label", lab).stdout.strip()
        num = out.rsplit("/", 1)[-1]
    summary("- %s: PR #%s `%s` (%s)" % (pkg, num, title, b["decision"]))
    close_issues(pkg, to)
    if APP:  # App-made PRs run the normal PR CI themselves
        if b["decision"] == "auto":
            C.gh("pr", "merge", num, "--auto", "--squash")
        return 0
    run = dispatch_ci(pkg, sha)
    summary("- %s: CI run %s" % (pkg, ("%s/actions/runs/%s" % (RUN_URL.rsplit("/actions/", 1)[0], run)) if run else "NOT FOUND"))
    if b["decision"] != "auto" or DRY or not run:
        return 0 if run or DRY or b["decision"] != "auto" else 1
    # GitHub itself merges once the required checks (ci-ok on this head) are green; nothing here merges directly
    C.gh("pr", "merge", num, "--auto", "--squash", check=False)
    return wait_merge(pkg, num, sha, run, to, b)


def wait_merge(pkg, num, sha, run, to, b):
    deadline = time.time() + int(os.environ.get("WAIT_MIN", "170")) * 60
    while time.time() < deadline:
        time.sleep(30)
        pr = json.loads(C.gh("pr", "view", num, "--json", "state,mergeStateStatus,mergeCommit").stdout)
        if pr["state"] == "MERGED":
            merge_sha = (pr.get("mergeCommit") or {}).get("oid", "")
            summary("- %s: PR #%s merged by GitHub after CI passed (%s)" % (pkg, num, merge_sha[:8]))
            time.sleep(30)  # a push-triggered publish run (if the merge fired one) must not be duplicated
            r = C.gh("run", "list", "--event", "push", "--commit", merge_sha, "--json", "databaseId", check=False)
            if json.loads(r.stdout or "[]"):
                summary("- %s: push-triggered publish run already exists" % pkg)
                return 0
            d = C.gh("workflow", "run", "build.yml", "--ref", BASE, "-f", "publish=true", check=False)
            summary("- %s: publish dispatched on %s: %s" % (pkg, BASE, "ok" if d.returncode == 0 else d.stderr.strip()))
            return 0 if d.returncode == 0 else 1
        if pr["state"] == "CLOSED":
            summary("- %s: PR #%s was closed unmerged" % (pkg, num))
            return 0
        st = json.loads(C.gh("run", "view", run, "--json", "status,conclusion").stdout)
        if st["status"] == "completed" and st["conclusion"] != "success":
            C.gh("pr", "merge", num, "--disable-auto", check=False)
            C.gh("pr", "comment", num, "--body", "CI failed (%s); not merging: %s/actions/runs/%s"
                 % (st["conclusion"], RUN_URL.rsplit("/actions/", 1)[0], run), check=False)
            upsert_issue(pkg, "autoupdate: %s: bump to %s failed CI" % (pkg, to),
                         "CI (build + package tests) failed for PR #%s (`%s` -> `%s`); it was not merged." % (num, b["from"], to))
            summary("- %s: CI FAILED, PR #%s left open" % (pkg, num))
            return 0
        if pr["mergeStateStatus"] == "BEHIND":  # strict required check: main moved, refresh the branch and re-run CI
            C.gh("pr", "update-branch", num, check=False)
            sha = branch_sha(pkg)
            run = dispatch_ci(pkg, sha) or run
        elif st["status"] == "completed" and pr["mergeStateStatus"] == "CLEAN":
            C.gh("pr", "merge", num, "--squash", check=False)  # auto-merge was not armed; GitHub still enforces the checks
        elif pr["mergeStateStatus"] in ("BLOCKED", "UNSTABLE", "UNKNOWN", "HAS_HOOKS") and st["status"] == "completed":
            C.gh("pr", "merge", num, "--auto", "--squash", check=False)
    summary("- %s: timed out waiting for PR #%s" % (pkg, num))
    return 1


if __name__ == "__main__":
    sys.exit(main())
