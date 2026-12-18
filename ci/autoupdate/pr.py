#!/usr/bin/env python3
"""Per package: report a bump as PR / issue, gate on the build, merge (auto policy) and publish.

  pr.py PKG BUMPS_DIR

env: GH_REPO, GH_TOKEN, BASE (branch the PR targets), RUN_ID, RUN_URL, DRY_RUN (true|false),
     AU_MODE (token | app), REQUIRE_BUILD (true|false)

token mode (no GitHub App): PRs made with GITHUB_TOKEN do not trigger CI, so this run's own build result for the
exact branch head is recorded as the required `ci-ok` check run (checks: write), auto packages are squash-merged
here and the publish workflow is dispatched (a merge by GITHUB_TOKEN does not trigger the push workflow).
app mode (vars.AUTOUPDATE_APP_ID set): the App token's PRs/merges trigger the normal CI + push publish, so this only
creates the PR and arms `gh pr merge --auto`.
"""
import json
import os
import re
import sys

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


def build_ok(pkg):
    """True when both arch legs of this run's build for pkg succeeded."""
    r = C.gh("api", "--paginate", "repos/%s/actions/runs/%s/jobs?per_page=100" % (REPO, RUN_ID), "--jq",
             '.jobs[] | [.name, (.conclusion // "none")] | @tsv')
    seen = {}
    for line in r.stdout.splitlines():
        name, concl = line.split("\t")
        m = re.search(r"\(%s, (x86_64|aarch64)\)$" % re.escape(pkg), name)
        if m:
            seen[m.group(1)] = concl
    print("build legs for %s: %s" % (pkg, seen))
    return len(seen) == 2 and all(v == "success" for v in seen.values())


def branch_sha(pkg):
    r = C.gh("api", "repos/%s/git/ref/heads/autoupdate/%s" % (REPO, pkg), "--jq", ".object.sha")
    return r.stdout.strip()


def pr_body(b, ok):
    rows = "\n".join("- %s" % x for x in b["reasons"]) or "- none"
    dropped = "\n".join("- dropped (already upstream): `%s`" % p for p in b["dropped_patches"])
    return ("Automatic bump of `%s` from `%s` to `%s` (%s).\n\n- decision: **%s**\n- build + tests in the autoupdate run: %s\n"
            "- run: %s\n\n%s\n%s\n" % (b["pkg"], b["from"], b["to"], b["level"], b["decision"],
                                       {True: "passed", False: "FAILED", None: "left to the PR checks"}[ok], RUN_URL, rows, dropped))


def main():
    pkg, bumps = sys.argv[1], sys.argv[2]
    b = json.load(open(os.path.join(bumps, "bump-%s" % pkg, "bump.json")))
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
    ok = None if APP else build_ok(pkg)
    title = C.pr_title(pkg, to)
    lab = "autoupdate:%s" % b["decision"]
    body = pr_body(b, ok)
    r = C.gh("pr", "list", "--state", "open", "--head", "autoupdate/" + pkg, "--json", "number", check=False)
    prs = json.loads(r.stdout or "[]")
    if prs:
        num = str(prs[0]["number"])
        C.gh("pr", "edit", num, "--title", title, "--body", body, "--base", BASE, "--add-label", "autoupdate", "--add-label", lab)
    else:
        out = C.gh("pr", "create", "--base", BASE, "--head", "autoupdate/" + pkg, "--title", title, "--body", body,
                   "--label", "autoupdate", "--label", lab).stdout.strip()
        num = out.rsplit("/", 1)[-1]
    summary("- %s: PR #%s `%s` (%s, build %s)" % (pkg, num, title, b["decision"], ok))
    close_issues(pkg, to)
    if APP:
        if b["decision"] == "auto":
            C.gh("pr", "merge", num, "--auto", "--squash")
        return 0
    C.gh("api", "repos/%s/check-runs" % REPO, "-f", "name=ci-ok", "-f", "head_sha=" + sha, "-f", "status=completed",
         "-f", "conclusion=" + ("success" if ok else "failure"), "-f", "output[title]=autoupdate run build",
         "-f", "output[summary]=Build and package tests for this exact head ran in " + RUN_URL)
    if not ok:
        C.gh("pr", "comment", num, "--body", "Build or tests failed in the autoupdate run: %s" % RUN_URL, check=False)
        upsert_issue(pkg, "autoupdate: %s: bump to %s failed to build" % (pkg, to),
                     "Build or package tests failed for PR #%s (`%s` -> `%s`); it was not merged." % (num, b["from"], to))
        return 0
    if b["decision"] != "auto" or DRY:
        return 0
    m = C.gh("pr", "merge", num, "--squash", "--delete-branch", check=False)
    if m.returncode:
        summary("- %s: merge FAILED: %s" % (pkg, m.stderr.strip()))
        return 1
    summary("- %s: merged PR #%s" % (pkg, num))
    d = C.gh("workflow", "run", "build.yml", "--ref", BASE, "-f", "publish=true", check=False)
    summary("- %s: publish dispatched on %s: %s" % (pkg, BASE, "ok" if d.returncode == 0 else d.stderr.strip()))
    return 0 if d.returncode == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
