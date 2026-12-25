#!/usr/bin/env python3
"""Follow an Alpine aport: generate leandros/<pkg>/APKBUILD from Alpine's APKBUILD plus our delta.

  follow.py gen   <pkg> [--commit SHA|master]   fetch the aport at that aports commit, transform, write APKBUILD + alpine.ref
  follow.py check <pkg>                         regenerate from the pinned alpine.ref and fail if APKBUILD differs

Recipe dir leandros/<pkg>/ (pkg = <name>-leandros):
  alpine.ref   aport=<repo/dir> and commit=<aports sha>
  *.patch      our patches (those Alpine's source= does not name), appended to source= (their sha512 added to sha512sums)
  delta.sh     optional sh filter run on the already-renamed APKBUILD (stdin -> stdout); the small per-package delta
               (feature flags, arch, options)
Standard transform (the version-match rule: pkgver is Alpine's exactly):
  pkgname=<name> -> _pkgname=<name> + pkgname=<name>-leandros ($pkgname in the body becomes $_pkgname),
  pkgrel -> _alpine_pkgrel=<Alpine's> + our pkgrel (0 on a new pkgver, +1 when only the recipe changed),
  provides="<name>=$pkgver-r$_alpine_pkgrel" replaces="<name>" provider_priority=100,
  patches appended to source=/sha512sums. The upstream tarball checksum stays Alpine's. Alpine's own files named in
  source= are copied into the recipe dir.
"""
import hashlib
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C

RAW = "https://raw.githubusercontent.com/alpinelinux/aports/%s/%s/APKBUILD"
FILES = "https://raw.githubusercontent.com/alpinelinux/aports/%s/%s/%s"


def read_ref(pkg):
    ref = {}
    with open(os.path.join(C.pkg_dir(pkg), "alpine.ref")) as f:
        for line in f:
            line = line.split("#")[0].strip()
            if "=" in line:
                k, v = line.split("=", 1)
                ref[k.strip()] = v.strip()
    return ref


def sync_files(pkg, aport, commit):
    """The files next to Alpine's APKBUILD that the generated recipe still lists (pam.d files and the like), at that commit.
    Call it when the new APKBUILD is written; its checksums are Alpine's and decide."""
    text = open(C.apkbuild_path(pkg)).read()
    m = re.search(r'(?ms)^source="(.*?)"', text)
    local = {t for t in (m.group(1).split() if m else []) if "/" not in t and "$" not in t}
    theirs = {n: h for h, n in parse_sums(alpine_text(aport, commit))}
    for h, n in parse_sums(text):
        if n not in local or theirs.get(n) != h:
            continue
        p = os.path.join(C.pkg_dir(pkg), n)
        if os.path.exists(p) and hashlib.sha512(open(p, "rb").read()).hexdigest() == h:
            continue
        data = C.http(FILES % (commit, aport, n), accept_json=False).encode()
        if hashlib.sha512(data).hexdigest() != h:
            raise SystemExit("%s: %s at aports %s does not have the checksum of Alpine's APKBUILD" % (pkg, n, commit[:12]))
        open(p, "wb").write(data)


def write_ref(pkg, aport, commit):
    sync_files(pkg, aport, commit)
    with open(os.path.join(C.pkg_dir(pkg), "alpine.ref"), "w") as f:
        f.write("# Alpine aport this recipe follows (ci/autoupdate/follow.py); the APKBUILD is generated from it.\n")
        f.write("aport=%s\ncommit=%s\n" % (aport, commit))


def alpine_text(aport, commit):
    return C.http(RAW % (commit, aport), accept_json=False)


def head_commit(aport):
    d = C.http("https://api.github.com/repos/alpinelinux/aports/commits?path=%s&per_page=1" % aport)
    return d[0]["sha"]


def parse_sums(text):
    m = re.search(r'(?ms)^sha512sums="(.*?)"', text)
    return [(h, n) for h, n in re.findall(r"([0-9a-f]{128})\s+(\S+)", m.group(1))] if m else []


def transform(pkg, text, commit, aport, pkgrel):
    name = C.get_var(text, "pkgname")
    ours = pkg
    if ours != name + "-leandros":
        raise SystemExit("%s: directory name must be %s-leandros" % (pkg, name))
    delta_src = open(os.path.join(C.pkg_dir(pkg), "delta.sh")).read() if os.path.exists(os.path.join(C.pkg_dir(pkg), "delta.sh")) else ""
    for bad in ("provides", "replaces", "provider_priority", "subpackages", "install"):
        if C.get_var(text, bad) is not None and not (bad in ("subpackages", "install") and bad in delta_src):
            raise SystemExit("%s: Alpine APKBUILD sets %s=; extend follow.py before following this aport" % (pkg, bad))
    apkrel = C.get_var(text, "pkgrel")
    # body references to $pkgname mean the Alpine name
    text = re.sub(r"\$\{pkgname\}|\$pkgname\b", "$_pkgname", text)
    text = re.sub(r"(?m)^pkgname=.*$", "_pkgname=%s\npkgname=%s" % (name, ours), text, count=1)
    text = re.sub(r"(?m)^pkgrel=.*$",
                  'pkgrel=%s\n_alpine_pkgrel=%s\nprovides="%s=$pkgver-r$_alpine_pkgrel"\nreplaces="%s"\nprovider_priority=100'
                  % (pkgrel, apkrel, name, name), text, count=1)
    if C.get_var(text, "builddir") is None:  # abuild's default builddir uses $pkgname, which is renamed
        text = re.sub(r"(?m)^(source=\")", 'builddir="$srcdir/$_pkgname-$pkgver"\n\\1', text, count=1)
    # patches
    d = C.pkg_dir(pkg)
    m = re.search(r'(?ms)^source="(.*?)"', text)
    theirs = set(m.group(1).split())  # Alpine's own patches lie in the recipe dir too (sync_files): already listed
    patches = sorted(f for f in os.listdir(d) if f.endswith(".patch") and f not in theirs)
    toks = m.group(1).split() + patches
    text = text[:m.start()] + 'source="\n' + "".join("\t%s\n" % t for t in toks) + '"' + text[m.end():]
    sums = parse_sums(text)
    for p in patches:
        sums.append((hashlib.sha512(open(os.path.join(d, p), "rb").read()).hexdigest(), p))
    body = "sha512sums=\"\n" + "".join("%s  %s\n" % s for s in sums) + '"'
    text = re.sub(r'(?ms)^sha512sums=".*?"', lambda _: body, text, count=1)
    # header (before Alpine's contributor lines)
    hdr = ("# GENERATED by ci/autoupdate/follow.py from alpinelinux/aports %s %s (see alpine.ref); do not edit by hand.\n"
           "# Change delta.sh or the patches and run: python3 ci/autoupdate/follow.py gen %s\n" % (commit[:12], aport, pkg))
    text = hdr + text
    delta = os.path.join(d, "delta.sh")
    if os.path.exists(delta):
        r = subprocess.run(["sh", delta], input=text, capture_output=True, text=True,
                           env={**os.environ, "DELTA_LIB": os.path.join(os.path.dirname(os.path.abspath(__file__)), "delta-lib.sh")})
        if r.returncode:
            raise SystemExit("%s: delta.sh failed:\n%s" % (pkg, r.stderr))
        text = r.stdout
    return text


def generate(pkg, commit, aport):
    """Return APKBUILD text for the aport at commit; our pkgrel is derived from the committed APKBUILD."""
    atext = alpine_text(aport, commit)
    cur = open(C.apkbuild_path(pkg)).read() if os.path.exists(C.apkbuild_path(pkg)) else ""
    new = transform(pkg, atext, commit, aport, "0")
    if cur:
        # a new Alpine pkgrel with the same pkgver changes what we provide, so our pkgrel must rise too (a published
        # name-version is immutable: an unchanged pkgrel would never be rebuilt)
        same_ver = C.get_var(cur, "pkgver") == C.get_var(new, "pkgver")
        if same_ver:
            old_rel = int(C.get_var(cur, "pkgrel") or "0")
            strip = lambda t: re.sub(r"(?m)^pkgrel=.*$|^# GENERATED.*$", "", t)
            same = strip(transform(pkg, atext, commit, aport, str(old_rel))) == strip(cur)
            new = transform(pkg, atext, commit, aport, str(old_rel if same else old_rel + 1))
    return new


def main():
    cmd, pkg = sys.argv[1], sys.argv[2]
    ref = read_ref(pkg) if os.path.exists(os.path.join(C.pkg_dir(pkg), "alpine.ref")) else {}
    aport = ref.get("aport") or C.load_cfg(pkg)["recipe"]["alpine"]
    if cmd == "gen":
        commit = "master"
        if "--commit" in sys.argv:
            commit = sys.argv[sys.argv.index("--commit") + 1]
        if commit == "master":
            commit = head_commit(aport)
        text = generate(pkg, commit, aport)
        open(C.apkbuild_path(pkg), "w").write(text)
        write_ref(pkg, aport, commit)
        print("%s: %s %s-r%s (aports %s)" % (pkg, C.get_var(text, "pkgname"), C.get_var(text, "pkgver"),
                                             C.get_var(text, "_alpine_pkgrel"), commit[:12]))
    elif cmd == "check":
        cur = open(C.apkbuild_path(pkg)).read()
        new = transform(pkg, alpine_text(aport, ref["commit"]), ref["commit"], aport, C.get_var(cur, "pkgrel"))
        if new != cur:
            sys.stderr.write("%s: APKBUILD differs from the generated one (aports %s); run follow.py gen\n" % (pkg, ref["commit"][:12]))
            return 1
        print("%s: generated APKBUILD matches" % pkg)
    else:
        raise SystemExit(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main())
