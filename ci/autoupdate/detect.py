#!/usr/bin/env python3
"""Detect newer upstream versions for every leandros/<pkg>/autoupdate.toml.

  detect.py [--pkgs "a b"] [--open-prs] [--force] [--out $GITHUB_OUTPUT] [--json]

Emits `matrix` ({"include":[candidate,...]}) and `any` to --out. Candidates already proposed (open or closed-unmerged
autoupdate PR with the same version, open issue for the same version) are dropped unless --force.
"""
import argparse
import json
import re
import sys
import os
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C
import vercmp


def norm(raw, regex):
    m = re.search(regex, raw)
    if not m:
        return None
    v = m.group(1).replace("-", "_")
    return v if vercmp.valid(v) else None


def pick(items, up, cur, pin):
    """items: [(raw_tag, is_prerelease_flag)] -> newest acceptable version strictly newer than cur, or None."""
    best = None
    for raw, pre in items:
        v = norm(raw, up["regex"])
        if v is None:
            continue
        if not up.get("prerelease", False) and (pre or C.PRERELEASE_RE.search(raw)):
            continue
        if up.get("stable") == "even-minor":
            parts = v.split(".")
            if len(parts) < 2 or int(re.match(r"\d+", parts[1]).group()) % 2:
                continue
        if v in pin.get("skip", []):
            continue
        if pin.get("max") and not (v == pin["max"] or v.startswith(pin["max"] + ".")):
            continue
        if not vercmp.newer(v, cur):
            continue
        if best is None or vercmp.newer(v, best):
            best = v
    return best


def gh_api(path):
    return C.http("https://api.github.com/" + path)


def gl_api(host, path):
    return C.http("https://%s/api/v4/%s" % (host, path))


def tags_gitlab(up):
    p = urllib.parse.quote(up["project"], safe="")
    out = []
    for page in (1, 2, 3):
        d = gl_api(up["host"], "projects/%s/repository/tags?per_page=100&page=%d&order_by=updated" % (p, page))
        out += [(t["name"], False) for t in d]
        if len(d) < 100:
            break
    return out


def detect_tags(cfg, cur):
    up, kind = cfg["upstream"], cfg["upstream"]["kind"]
    if kind == "github-releases":
        d = gh_api("repos/%s/releases?per_page=50" % up["repo"])
        items = [(r["tag_name"], r["prerelease"] or r["draft"]) for r in d]
    elif kind == "github-tags":
        d = gh_api("repos/%s/tags?per_page=100" % up["repo"])
        items = [(t["name"], False) for t in d]
    else:
        items = tags_gitlab(up)
    to = pick(items, up, cur, cfg.get("pin", {}))
    return {"to": to} if to else None


def detect_alpine(cfg, cur):
    text = C.alpine_apkbuild(cfg["upstream"]["aport"])
    v = C.get_var(text, "pkgver")
    if v and vercmp.valid(v) and vercmp.newer(v, cur) and v not in cfg.get("pin", {}).get("skip", []):
        return {"to": v}
    return None


def alpine_base_commit(aport, pkgver, rel):
    """Newest aports commit at which the aport was at pkgver with a revision <= rel (the state our recipe was last
    in step with), or None when it is older than the history window."""
    for sha in C.alpine_history(aport):
        t = C.alpine_text(aport, sha)
        v, r = C.get_var(t, "pkgver"), C.get_var(t, "pkgrel")
        if v == pkgver and r is not None and int(r) <= rel:
            return sha
    return None


def detect_revision(pkg, cfg, text):
    """Same pkgver as Alpine edge but Alpine's pkgrel is higher than the revision our recipe provides (`provides=name=VER-rN`,
    where N is `_alpver`'s rev or our own pkgrel): Alpine rebuilt or patched it. Applies to every kind that tracks an aport
    (kind alpine, or recipe.alpine for the tag kinds); alpine-follow/group compare the whole APKBUILD already."""
    aport = C.alpine_aport(cfg)
    if not aport:
        return None
    name = aport.rsplit("/", 1)[-1]
    atext = C.alpine_apkbuild(aport)
    av, ar = C.get_var(atext, "pkgver"), C.get_var(atext, "pkgrel")
    ours = C.provides(text, C.variables(text)).get(name)
    if not (av and ar is not None and ours and vercmp.valid(av)):
        return None
    ov, orl = C.split_ver(ours)
    if not vercmp.valid(ov) or vercmp.vercmp(ov, av) != 0 or int(ar) <= int(orl or 0):
        return None
    skip = cfg.get("pin", {}).get("skip", [])
    if av in skip or "%s-r%s" % (av, ar) in skip:
        return None
    base = alpine_base_commit(aport, av, int(orl or 0))
    return {"to": "%s-r%s" % (av, ar), "from": ours, "revision": True, "alpine_rev": ar,
            "alpine_commit": C.alpine_history(aport, 1)[0], "alpine_from_commit": base}


def detect_follow(pkg, cfg):
    """kind alpine-follow: the recipe is generated from an Alpine aport (follow.py). A candidate exists when Alpine's
    APKBUILD at master differs from the one at the pinned aports commit (pkgver, pkgrel, sources, anything)."""
    import follow
    aport = cfg["upstream"]["aport"]
    ref = follow.read_ref(pkg)
    new = follow.alpine_text(aport, "master")
    if new == follow.alpine_text(aport, ref["commit"]):
        return None
    nv, nr = C.get_var(new, "pkgver"), C.get_var(new, "pkgrel")
    cur = C.get_var(open(C.apkbuild_path(pkg)).read(), "pkgver")
    if nv in cfg.get("pin", {}).get("skip", []):
        return None
    return {"to": nv if nv != cur else "%s-r%s" % (nv, nr), "commit": follow.head_commit(aport)}


def detect_group(pkg, cfg):
    """kind alpine-group (leandros/cosmic-leandros): a candidate exists when ANY member aport changed in Alpine since the group's
    aports commit (follow recipes: the whole APKBUILD; others: pkgver-rN). The bump regenerates every follow member and the meta
    at one aports commit, so the set lands as one change."""
    import follow
    import group
    c0 = group.read_commit()
    head = C.http("https://api.github.com/repos/alpinelinux/aports/commits/master")["sha"]
    if head == c0:
        return None
    changed = []
    for m in group.members():
        path = "community/" + m
        if group.has_recipe(m):
            if follow.alpine_text(path, c0) != follow.alpine_text(path, head):
                changed.append(m)
        elif group.alpine_ver(m, c0) != group.alpine_ver(m, head):
            changed.append(m)
    if not changed:
        return None
    cur = C.get_var(open(C.apkbuild_path(pkg)).read(), "pkgver")
    nv, nr = group.alpine_ver(group.LEAD, head)
    if nv in cfg.get("pin", {}).get("skip", []):
        return None
    print("%s: changed in Alpine: %s" % (pkg, " ".join(changed)), file=sys.stderr)
    return {"to": nv if nv != cur else "%s-r%s" % (nv, nr), "commit": head,
            "build_pkgs": group.follow_members() + [group.META]}


def detect_branch(cfg, text):
    up, rc = cfg["upstream"], cfg["recipe"]
    cur = C.get_var(text, rc["commit_var"])
    head = gh_api("repos/%s/commits/%s" % (up["repo"], urllib.parse.quote(up["branch"], safe="")))
    sha = head["sha"]
    if sha == cur or sha in cfg.get("pin", {}).get("skip", []):
        return None
    try:
        st = gh_api("repos/%s/compare/%s...%s" % (up["repo"], cur, sha))["status"]
    except Exception as e:  # unknown base commit counts as diverged
        st = "unreachable (%s)" % e
    if st != "ahead":
        print("%s: branch head %s is %s the pinned commit, not proposing" % (up["repo"], sha[:12], st), file=sys.stderr)
        return None
    date = head["commit"]["committer"]["date"][:10].replace("-", "")
    return {"to": "%s_git%s" % (up["base_version"], date), "commit": sha}


def detect_mr(cfg, text):
    up, rc = cfg["upstream"], cfg["recipe"]
    cur = C.get_var(text, rc["var"])
    p = urllib.parse.quote(up["project"], safe="")
    mr = gl_api(up["host"], "projects/%s/merge_requests/%d" % (p, up["iid"]))
    if mr["state"] == "merged":
        return {"to": "mr%d-merged" % up["iid"], "mr_state": "merged", "mr_sha": mr["sha"],
                "merge_commit": mr["merge_commit_sha"]}
    if mr["state"] == "opened" and mr["sha"] != cur and mr["sha"] not in cfg.get("pin", {}).get("skip", []):
        return {"to": "mr%d-%s" % (up["iid"], mr["sha"][:8]), "mr_state": "opened", "mr_sha": mr["sha"]}
    if mr["state"] == "closed":
        print("%s: MR !%d was closed upstream, needs a human decision" % (up["project"], up["iid"]), file=sys.stderr)
    return None


def detect_one(pkg):
    cfg = C.load_cfg(pkg)
    pol, pin = cfg["policy"], cfg.get("pin", {})
    if cfg.get("group") and cfg["upstream"]["kind"] == "alpine-follow":
        return None  # moves only with its group (detect_group)
    if pol["mode"] == "off" or pin.get("hold"):
        return None
    text = open(C.apkbuild_path(pkg)).read()
    kind = cfg["upstream"]["kind"]
    var = cfg["recipe"]["var"]
    cur = C.get_var(text, var)
    if kind in ("github-releases", "github-tags", "gitlab-tags"):
        res = detect_tags(cfg, cur)
    elif kind == "alpine":
        res = detect_alpine(cfg, cur)
    elif kind == "alpine-follow":
        res = detect_follow(pkg, cfg)
    elif kind == "alpine-group":
        res = detect_group(pkg, cfg)
    elif kind == "git-branch":
        res = detect_branch(cfg, text)
        cur = C.get_var(text, "pkgver")
    elif kind == "gitlab-mr":
        res = detect_mr(cfg, text)
    else:
        raise SystemExit("%s: unknown upstream kind %s" % (pkg, kind))
    if not res and kind in ("alpine", "github-releases", "github-tags", "gitlab-tags"):
        res = detect_revision(pkg, cfg, text)
    if not res:
        return None
    lvl = "patch" if res.get("revision") or kind in ("git-branch", "gitlab-mr", "alpine-follow", "alpine-group") else vercmp.level(cur, res["to"])
    cand = {"pkg": pkg, "kind": kind, "from": cur, "level": lvl, "mode": pol["mode"],
            "auto_levels": pol.get("auto_levels", []), "require_alpine_match": pol.get("require_alpine_match", False)}
    cand.update(res)
    return cand


def already_proposed(c):
    pkg, to = c["pkg"], c["to"]
    r = C.gh("issue", "list", "--state", "open", "--label", "autoupdate", "--json", "title", check=False)
    if r.returncode == 0:
        for i in json.loads(r.stdout or "[]"):
            if i["title"].startswith("autoupdate: %s: " % pkg) and (to in i["title"]):
                return "issue already open"
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pkgs", default="")
    ap.add_argument("--open-prs", action="store_true", help="drop candidates with an open issue (needs gh)")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--out")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    want = a.pkgs.split()
    cands, errors = [], 0
    for pkg in C.packages():
        if want and pkg not in want:
            continue
        try:
            c = detect_one(pkg)
        except Exception as e:  # one bad upstream must not hide the others
            print("::warning::%s: detection failed: %s" % (pkg, e), file=sys.stderr)
            errors += 1
            continue
        if not c:
            print("%-30s up to date" % pkg)
            continue
        why = already_proposed(c) if a.open_prs and not a.force else None
        if why:
            print("%-30s %s -> %s (%s): %s, skipping" % (pkg, c["from"], c["to"], c["level"], why))
            continue
        print("%-30s %s -> %s (%s, %s)" % (pkg, c["from"], c["to"], c["level"], c["mode"]))
        cands.append(c)
    if a.json:
        print(json.dumps(cands, indent=1))
    if a.out:
        with open(a.out, "a") as f:
            f.write("matrix=%s\nany=%s\n" % (json.dumps({"include": cands}, separators=(",", ":")), "true" if cands else "false"))
    return 1 if errors and not cands and not want else 0


if __name__ == "__main__":
    sys.exit(main())
