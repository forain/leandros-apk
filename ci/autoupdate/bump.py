#!/usr/bin/env python3
"""Apply one candidate to leandros/<pkg> INSIDE alpine:edge (no GitHub token in this container).

  bump.py CAND_JSON OUT_JSON

Rewrites the version vars, syncs Alpine-derived vars, refreshes checksums from a real fetch, applies the patches
(already-upstream patches are dropped, a patch that no longer applies fails the bump) and writes bump.json.
"""
import json
import os
import re
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C
import vercmp


class BumpError(Exception):
    pass


def sh(cmd, cwd=None, check=True, env=None):
    r = subprocess.run(cmd, shell=isinstance(cmd, str), cwd=cwd, capture_output=True, text=True,
                       env={**os.environ, **(env or {})})
    if check and r.returncode:
        raise BumpError("%s failed (%d):\n%s" % (cmd if isinstance(cmd, str) else " ".join(cmd), r.returncode,
                                                 (r.stdout + r.stderr)[-4000:]))
    return r


def source_tokens(text):
    m = re.search(r'(?ms)^source="(.*?)"', text)
    return m.group(1).split() if m else []


def drop_source_entry(text, name):
    """Remove one entry from source=; entries sit on their own line or at the start of the first line."""
    new, n = re.subn(r"(?m)^[ \t]+%s[ \t]*\n" % re.escape(name), "", text, count=1)
    if n:
        return new
    new, n = re.subn(r'(?m)^(source=")%s[ \t]*\n[ \t]*' % re.escape(name), r"\1", text, count=1)
    if n:
        return new
    raise BumpError("cannot drop %s from source=" % name)


def parse_sums(text):
    m = re.search(r'(?ms)^sha512sums="(.*?)"', text)
    return {n: h for h, n in re.findall(r"([0-9a-f]{128})\s+(\S+)", m.group(1))} if m else {}


def next_pkgrel(text, old_pkgver, new_pkgver):
    return "0" if old_pkgver != new_pkgver else str(int(C.get_var(text, "pkgrel") or "0") + 1)


def builddir(pkg):
    d = C.pkg_dir(pkg)
    r = sh('srcdir="$PWD/src" startdir="$PWD" . ./APKBUILD >/dev/null 2>&1; echo "${builddir:-$srcdir/$pkgname-$pkgver}"', cwd=d)
    return r.stdout.strip()


def abuild(pkg, *targets):
    return sh(["abuild", "-F", *targets], cwd=C.pkg_dir(pkg), env={"SRCDEST": "/tmp/src"})


def check_patches(pkg, res):
    """Sequentially dry-run every local patch on the fresh tree. Already upstream -> drop it; else fail."""
    d = C.pkg_dir(pkg)
    text = open(C.apkbuild_path(pkg)).read()
    patches = [t for t in source_tokens(text) if "::" not in t and "://" not in t and t.endswith((".patch", ".diff"))]
    if not patches:
        return
    abuild(pkg, "unpack")
    bd = builddir(pkg)
    dropped = []
    for p in patches:
        f = os.path.join(d, p)
        if sh(["patch", "-p1", "-N", "--dry-run", "-d", bd, "-i", f], check=False).returncode == 0:
            sh(["patch", "-p1", "-N", "--no-backup-if-mismatch", "-d", bd, "-i", f])
            continue
        if sh(["patch", "-p1", "-R", "--dry-run", "-d", bd, "-i", f], check=False).returncode == 0:
            dropped.append(p)
            continue
        r = sh(["patch", "-p1", "-N", "--dry-run", "-d", bd, "-i", f], check=False)
        rej = ""
        for root, _, files in os.walk(bd):
            for fn in files:
                if fn.endswith(".rej"):
                    rej += open(os.path.join(root, fn), errors="replace").read()
        raise BumpError("patch %s no longer applies:\n%s\n%s" % (p, (r.stdout + r.stderr)[-1500:], rej[:3000]))
    shutil.rmtree(os.path.join(d, "src"), ignore_errors=True)
    shutil.rmtree(os.path.join(d, "pkg"), ignore_errors=True)
    if dropped:
        for p in dropped:
            text = drop_source_entry(text, p)
            os.remove(os.path.join(d, p))
        open(C.apkbuild_path(pkg), "w").write(text)
        abuild(pkg, "checksum")
    res["dropped_patches"] += dropped


def bump_mr(pkg, cand, cfg, res):
    ap = C.apkbuild_path(pkg)
    text = open(ap).read()
    d = C.pkg_dir(pkg)
    old_pkgver = C.get_var(text, "pkgver")
    sha = cand["mr_sha"]
    patches = [t for t in source_tokens(text) if re.match(r"validity-mr\d+-[0-9a-f]+\.patch$", t)]
    if cand["mr_state"] == "merged":
        text = C.set_var(text, cfg["recipe"]["base_var"], cand["merge_commit"])
        for p in patches:
            text = drop_source_entry(text, p)
            os.remove(os.path.join(d, p))
            res["dropped_patches"].append(p)
        for t in [t for t in source_tokens(text) if t.startswith("custom.pcapng")]:
            text = drop_source_entry(text, t)
        text = re.sub(r'(?m)^[ \t]*cp "\$srcdir"/custom\.pcapng[^\n]*\n', "", text)
        res["reasons"].append("MR !%d is merged upstream (merge commit %s): patch and pcapng source dropped, base moved "
                              "to the merge commit; retire this package once Alpine ships a libfprint with the driver"
                              % (cfg["upstream"]["iid"], cand["merge_commit"][:12]))
        tp = os.path.join(d, "autoupdate.toml")
        t = open(tp).read().replace('mode = "auto"', 'mode = "off"   # MR merged upstream; retire the package')
        open(tp, "w").write(t)
    else:
        sh("git clone -q --filter=blob:none --no-checkout https://%s/%s.git /tmp/lf" % (cfg["upstream"]["host"], cfg["upstream"]["project"]))
        sh("git fetch -q origin refs/merge-requests/%d/head" % cfg["upstream"]["iid"], cwd="/tmp/lf")
        head = sh("git rev-parse FETCH_HEAD", cwd="/tmp/lf").stdout.strip()
        if head != sha:
            raise BumpError("MR head moved while bumping (%s != %s)" % (head, sha))
        base = sh("git merge-base origin/HEAD %s" % sha, cwd="/tmp/lf").stdout.strip()
        diff = sh("git diff %s %s -- . ':!tests/validity/custom.pcapng'" % (base, sha), cwd="/tmp/lf").stdout
        name = "validity-mr%d-%s.patch" % (cfg["upstream"]["iid"], sha[:8])
        open(os.path.join(d, name), "w").write(diff)
        for p in patches:
            text = text.replace(p, name)
            if p != name:
                os.remove(os.path.join(d, p))
        text = C.set_var(text, "_mrcommit", sha)
        text = C.set_var(text, cfg["recipe"]["base_var"], base)
        res["reasons"].append("MR head moved to %s; patch regenerated against base %s" % (sha[:12], base[:12]))
    text = C.set_var(text, "pkgrel", next_pkgrel(text, old_pkgver, old_pkgver))
    open(ap, "w").write(text)
    abuild(pkg, "checksum")


def bump_follow(pkg, cand, cfg, res):
    """kind alpine-follow: regenerate the recipe from Alpine's APKBUILD at the new aports commit (follow.py), prove the
    tarball checksum with a real fetch, then dry-run our patches. Patches already upstream are removed and the recipe
    regenerated; a patch that no longer applies fails the bump (issue, nothing published)."""
    import follow
    ap = C.apkbuild_path(pkg)
    aport = cfg["upstream"]["aport"]
    commit = cand["commit"]
    text = follow.generate(pkg, commit, aport)
    open(ap, "w").write(text)
    follow.write_ref(pkg, aport, commit)
    follow.sync_files(pkg, aport, commit)  # Alpine's own patches: abuild checksum needs every local source
    res["reasons"].append("followed Alpine %s at aports %s: %s-r%s" % (aport, commit[:12], C.get_var(text, "pkgver"),
                                                                       C.get_var(text, "_alpine_pkgrel")))
    before = parse_sums(text)
    abuild(pkg, "checksum")
    after = parse_sums(open(ap).read())
    if before != after:
        raise BumpError("sha512sums differ after a real fetch (tarball differs from Alpine's checksum, or a patch changed): "
                        "refusing to bump")
    open(ap, "w").write(text)
    res["crosscheck"] = True
    n = len(res["dropped_patches"])
    check_patches(pkg, res)
    if len(res["dropped_patches"]) > n:
        # check_patches removed the files; regenerate (patch list = the *.patch files in the recipe dir)
        open(ap, "w").write(text)
        text = follow.generate(pkg, commit, aport)
        open(ap, "w").write(text)
        res["reasons"].append("regenerated without the patches that are upstream now")


def bump_group(pkg, cand, cfg, res):
    """kind alpine-group: every follow member of the set is bumped to the same aports commit (checksum cross-check + patch
    dry-run each), then the meta package is regenerated. Any member failing fails the whole group: one change, all or nothing."""
    import group
    commit = cand["commit"]
    for m in group.follow_members():
        mcfg = C.load_cfg(m)
        try:
            bump_follow(m, {"commit": commit}, mcfg, res)
        except BumpError as e:
            raise BumpError("%s: %s" % (m, e))
    text = group.generate_meta(commit)
    open(C.apkbuild_path(pkg), "w").write(text)
    group.write_commit(commit)
    res["reasons"].append("cosmic set regenerated at aports %s: %s-r%s" % (commit[:12], C.get_var(text, "pkgver"), C.get_var(text, "pkgrel")))
    res["build_pkgs"] = cand["build_pkgs"]
    res["crosscheck"] = True


# ---- Alpine revision bump: same pkgver, new Alpine pkgrel ----

RAWFILE = "https://raw.githubusercontent.com/alpinelinux/aports/%s/%s/%s"
OPT_RE = re.compile(r"(?<![\w-])(--[\w-]+(?:=[^\s\\]+)?)")


def list_var(text, name):
    m = re.search(r'(?ms)^%s="(.*?)"' % re.escape(name), text)
    return m.group(1).split() if m else []


def set_list_var(text, name, toks):
    """Rewrite a multi-line (one token per line, tab-indented) or one-line list var."""
    m = re.search(r'(?ms)^%s="(.*?)"' % re.escape(name), text)
    if m.group(1).startswith("\n"):
        body = "\n\t" + "\n\t".join(toks) + "\n\t"
    else:
        body = " ".join(toks)
    return text[:m.start(1)] + body + text[m.end(1):]


def build_block(text):
    m = re.search(r"(?ms)^build\(\) \{(.*?)^\}", text)
    return m.group(1) if m else ""


def local_sources(text):
    return [t for t in source_tokens(text) if "::" not in t and "://" not in t]


def normalized(text):
    """APKBUILD with everything the take-over handles (pkgrel, makedepends, source, sums, configure options) and comments
    removed: whatever still differs between two Alpine revisions is a change we cannot copy automatically."""
    text = re.sub(r"(?m)^pkgrel=.*\n", "", text)
    for v in ("makedepends", "source", "sha512sums"):
        text = re.sub(r'(?ms)^%s=".*?"\n?' % v, "", text)
    text = OPT_RE.sub("", text)
    lines = []
    for ln in text.splitlines():
        ln = re.sub(r"\s+", " ", ln.split("#")[0] if ln.lstrip().startswith("#") else ln).strip(" \\")
        if ln:
            lines.append(ln)
    return lines


def takeover(pkg, aport, old_commit, new_commit, res):
    """Copy what changed in Alpine's aport between two revisions as far as our recipe copies it: makedepends, configure
    options, local patch files and their source= entries. Returns False when nothing but the rebuild changed. Anything
    else that changed raises BumpError (the issue lists the diff)."""
    import difflib
    old = C.alpine_text(aport, old_commit)
    new = C.alpine_text(aport, new_commit)
    d = C.pkg_dir(pkg)
    ap = C.apkbuild_path(pkg)
    text = open(ap).read()
    left = list(difflib.unified_diff(normalized(old), normalized(new), "alpine-old", "alpine-new", lineterm="", n=0))
    if left:
        raise BumpError("Alpine changed more than the recipe copies automatically (%s..%s); take this over by hand:\n%s"
                        % (old_commit[:12], new_commit[:12], "\n".join(left)[:3000]))
    changed = False
    # makedepends
    om, nm = set(list_var(old, "makedepends")), set(list_var(new, "makedepends"))
    ours = list_var(text, "makedepends")
    if (nm - om) or (om - nm):
        toks = [t for t in ours if t not in (om - nm)] + [t for t in sorted(nm - om) if t not in ours]
        if ours == sorted(ours):
            toks = sorted(toks)
        if toks != ours:
            text = set_list_var(text, "makedepends", toks)
            changed = True
            res["reasons"].append("makedepends: +%s -%s (from Alpine)" % (sorted(nm - om) or "none", sorted(om - nm) or "none"))
    # configure options
    oo, no = set(OPT_RE.findall(build_block(old))), set(OPT_RE.findall(build_block(new)))
    for opt in sorted(oo - no):
        key = opt.split("=")[0]
        if key in {o.split("=")[0] for o in no}:
            continue  # value changed, handled as an addition below
        text, n = re.subn(r"(?m)^[ \t]*%s(?:[ \t]*\\)?[ \t]*\n" % re.escape(opt), "", text, count=1)
        if n:
            changed = True
            res["reasons"].append("configure: dropped %s (Alpine dropped it)" % opt)
    for opt in sorted(no - oo):
        key = opt.split("=")[0]
        pat = re.compile(r"(?m)^([ \t]*)%s(?:=[^\s\\]+)?([ \t]*\\?)$" % re.escape(key))
        if pat.search(text):
            if opt in build_block(text):
                continue
            text = pat.sub(lambda m: "%s%s%s" % (m.group(1), opt, m.group(2)), text, count=1)
        else:
            cand = [m for m in re.finditer(r"(?m)^([ \t]+)(--[\w-]+(?:=\S+)?) \\$", text) if m.group(2).split("=")[0] > key]
            if not cand:
                raise BumpError("cannot place new configure option %s from Alpine in our configure line" % opt)
            m = cand[0]
            text = text[:m.start()] + "%s%s \\\n" % (m.group(1), opt) + text[m.start():]
        changed = True
        res["reasons"].append("configure: %s (from Alpine)" % opt)
    # local patch files
    osrc, nsrc = set(local_sources(old)), set(local_sources(new))
    osum, nsum = parse_sums(old), parse_sums(new)
    ours_src = set(local_sources(text))
    for name in sorted(osrc - nsrc):
        if name in ours_src and name.endswith((".patch", ".diff")):
            text = drop_source_entry(text, name)
            os.remove(os.path.join(d, name))
            changed = True
            res["dropped_patches"].append(name)
            res["reasons"].append("patch %s dropped (Alpine dropped it)" % name)
    for name in sorted(n for n in nsrc if n in nsum and (n not in osrc or osum.get(n) != nsum[n])):
        fp = os.path.join(d, name)
        if name in osrc and os.path.exists(fp):
            if open(fp, "rb").read() != C.http(RAWFILE % (old_commit, aport, name), accept_json=False).encode():
                raise BumpError("%s was changed by Alpine, but our copy differs from Alpine's previous one; merge by hand" % name)
        elif os.path.exists(fp):
            raise BumpError("Alpine adds %s, which our recipe already has with other content" % name)
        open(fp, "w").write(C.http(RAWFILE % (new_commit, aport, name), accept_json=False))
        if name not in set(local_sources(text)):
            toks = source_tokens(text)
            idx = max([i for i, t in enumerate(toks) if t in nsrc] or [0])
            toks.insert(idx + 1, name)
            m = re.search(r'(?ms)^source="(.*?)"', text)
            text = text[:m.start(1)] + toks[0] + "\n\t" + "\n\t".join(toks[1:]) + "\n\t" + text[m.end(1):]
        changed = True
        res["reasons"].append("patch %s %s (from Alpine)" % (name, "updated" if name in osrc else "added"))
    open(ap, "w").write(text)
    return changed


def bump_revision(pkg, cand, cfg, res):
    """Same pkgver, higher Alpine pkgrel: rebuild with Alpine's revision. Takes over what Alpine changed between the two
    revisions (takeover), sets the revision our `provides` carries and raises our pkgrel."""
    ap = C.apkbuild_path(pkg)
    aport = C.alpine_aport(cfg)
    rv = cfg["recipe"].get("alpine_rev_var")
    if not cand.get("alpine_from_commit"):
        raise BumpError("cannot find %s's previous revision in the aports history; compare by hand" % aport)
    changed = takeover(pkg, aport, cand["alpine_from_commit"], cand["alpine_commit"], res)
    text = open(ap).read()
    old_rel = int(C.get_var(text, "pkgrel") or "0")
    new_rel = old_rel + 1
    if rv:
        text = C.set_var(text, rv, cand["to"])
    else:
        # provides=name=$pkgver-r$pkgrel: our pkgrel is the revision we provide, so it must reach Alpine's
        new_rel = max(new_rel, int(cand["alpine_rev"]))
    text = C.set_var(text, "pkgrel", str(new_rel))
    open(ap, "w").write(text)
    if changed:
        abuild(pkg, "checksum")
    res["reasons"].append("Alpine %s: %s -> %s%s; pkgrel %d -> %d" % (aport, cand["from"], cand["to"],
                          "" if changed else " (rebuild only, the aport did not change otherwise)", old_rel, new_rel))
    res["crosscheck"] = True


def bump_version(pkg, cand, cfg, res):
    ap = C.apkbuild_path(pkg)
    text = open(ap).read()
    rc = cfg["recipe"]
    old_pkgver = C.get_var(text, "pkgver")
    to = cand["to"]
    text = C.set_var(text, rc["var"], to)
    if cand["kind"] == "git-branch":
        text = C.set_var(text, rc["commit_var"], cand["commit"])
    text = C.set_var(text, "pkgrel", next_pkgrel(text, old_pkgver, C.get_var(text, "pkgver")))
    alpine_sums = None
    if rc.get("alpine"):
        atext = C.alpine_apkbuild(rc["alpine"])
        aver = C.get_var(atext, "pkgver")
        if aver and vercmp.valid(aver) and vercmp.vercmp(aver, to) == 0:
            for v in rc.get("alpine_vars", []):
                av = C.get_var(atext, v)
                if av is not None and C.get_var(text, v) is not None:
                    text = C.set_var(text, v, '"%s"' % av)
            alpine_sums = parse_sums(atext)
        else:
            res["crosscheck"] = False
            res["reasons"].append("alpine: not yet (edge %s has %s)" % (rc["alpine"], aver))
    if rc.get("alpine_rev_var") and C.alpine_aport(cfg):
        at = C.alpine_apkbuild(C.alpine_aport(cfg))
        av, ar = C.get_var(at, "pkgver"), C.get_var(at, "pkgrel")
        if av and vercmp.valid(av) and vercmp.vercmp(av, to) == 0:
            text = C.set_var(text, rc["alpine_rev_var"], "%s-r%s" % (av, ar))
    for s in rc.get("text_subs", []):
        fp = os.path.normpath(os.path.join(C.pkg_dir(pkg), s["file"])) if s["file"] != "APKBUILD" else None
        body = text if fp is None else (open(fp).read() if os.path.exists(fp) else None)
        old = s["from"].replace("{from}", cand["from"])
        new = s["to"].replace("{to}", to)
        if body is not None and old in body:
            body = body.replace(old, new)
            if fp is None:
                text = body
            else:
                open(fp, "w").write(body)
    open(ap, "w").write(text)
    abuild(pkg, "checksum")
    if alpine_sums is not None:
        ours = parse_sums(open(ap).read())
        common = {n for n in ours if n in alpine_sums}
        bad = sorted(n for n in common if ours[n] != alpine_sums[n])
        if bad:
            raise BumpError("sha512 of %s differs from Alpine's APKBUILD for the same version: possible tampered "
                            "source, refusing to bump" % ", ".join(bad))
        res["crosscheck"] = bool(common)
        res["reasons"].append("sha512 cross-check against Alpine edge: %s" % (", ".join(sorted(common)) or "no common source file"))


def main():
    cand = json.load(open(sys.argv[1]))
    pkg = cand["pkg"]
    cfg = C.load_cfg(pkg)
    res = {k: cand.get(k) for k in ("pkg", "from", "to", "level", "kind", "mode")}
    res.update(status="ok", dropped_patches=[], crosscheck=None, reasons=[], decision="manual", error="")
    try:
        if cand["mode"] == "issue":
            res["status"] = "issue"
        elif cand["kind"] == "alpine-follow":
            bump_follow(pkg, cand, cfg, res)
        elif cand["kind"] == "alpine-group":
            bump_group(pkg, cand, cfg, res)
        elif cand.get("revision"):
            bump_revision(pkg, cand, cfg, res)
            check_patches(pkg, res)
        elif cand["kind"] == "gitlab-mr":
            bump_mr(pkg, cand, cfg, res)
            check_patches(pkg, res)
        else:
            bump_version(pkg, cand, cfg, res)
            check_patches(pkg, res)
        if res["status"] == "ok":
            auto = cand["mode"] == "auto" and cand["level"] in cand["auto_levels"]
            if not auto:
                res["reasons"].append("policy: %s, level %s: PR only" % (cand["mode"], cand["level"]))
            if auto and cand["require_alpine_match"] and not res["crosscheck"]:
                auto = False
                res["reasons"].append("no Alpine cross-check: PR only")
            res["decision"] = "auto" if auto else "manual"
    except BumpError as e:
        res.update(status="failed", error=str(e))
    except Exception as e:  # keep the report even for unexpected breakage
        res.update(status="failed", error="%s: %s" % (type(e).__name__, e))
    json.dump(res, open(sys.argv[2], "w"), indent=1)
    print(json.dumps(res, indent=1))
    uid = os.environ.get("HOST_UID")
    if uid:
        sh("chown -R %s:%s /w" % (uid, os.environ.get("HOST_GID", uid)), check=False)


if __name__ == "__main__":
    main()
