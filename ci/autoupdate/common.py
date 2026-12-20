"""Shared helpers: autoupdate.toml loading, APKBUILD var access, HTTP with retry."""
import json
import os
import re
import subprocess
import sys
import time
import tomllib
import urllib.error
import urllib.request

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
PRERELEASE_RE = re.compile(r"(?i)(^|[-_.])(rc|alpha|beta|pre|devel|dev|git|snapshot)")


def pkg_dir(pkg):
    return os.path.join(ROOT, "leandros", pkg)


def packages():
    out = []
    for p in sorted(os.listdir(os.path.join(ROOT, "leandros"))):
        if os.path.exists(os.path.join(pkg_dir(p), "autoupdate.toml")):
            out.append(p)
    return out


def load_cfg(pkg):
    with open(os.path.join(pkg_dir(pkg), "autoupdate.toml"), "rb") as f:
        return tomllib.load(f)


def apkbuild_path(pkg):
    return os.path.join(pkg_dir(pkg), "APKBUILD")


def get_var(text, name):
    m = re.search(r"(?m)^%s=(?:\"([^\"\n]*)\"|'([^'\n]*)'|([^\s#]*))" % re.escape(name), text)
    if not m:
        return None
    return next(g for g in m.groups() if g is not None)


def set_var(text, name, value):
    pat = re.compile(r"(?m)^(%s=)(?:\"[^\"\n]*\"|'[^'\n]*'|[^\s#]*)" % re.escape(name))
    if not pat.search(text):
        raise KeyError("APKBUILD has no %s=" % name)
    return pat.sub(lambda m: "%s%s" % (m.group(1), value), text, count=1)


def http(url, headers=None, accept_json=True, tries=5):
    hdr = {"User-Agent": "leandros-apk-autoupdate", "Accept": "application/json" if accept_json else "*/*"}
    tok = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if tok and url.startswith("https://api.github.com/"):
        hdr["Authorization"] = "Bearer " + tok
    hdr.update(headers or {})
    delay = 1
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=hdr), timeout=60) as r:
                body = r.read().decode()
                return json.loads(body) if accept_json else body
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504) or i == tries - 1:
                raise
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if i == tries - 1:
                raise
        time.sleep(delay)
        delay = min(delay * 2, 8)


def gh(*args, check=True, input=None):
    r = subprocess.run(["gh", *args], capture_output=True, text=True, input=input)
    if check and r.returncode:
        sys.stderr.write("gh %s failed: %s\n" % (" ".join(args[:3]), r.stderr.strip()))
        raise SystemExit(1)
    return r


def alpine_apkbuild(aport, ref="master"):
    return http("https://raw.githubusercontent.com/alpinelinux/aports/%s/%s/APKBUILD" % (ref, aport), accept_json=False)


def pr_title(pkg, to):
    return "%s: upgrade to %s" % (pkg, to)


# ---- Alpine revision helpers (shared by detect.py, bump.py and ci/check-alpine-match.py) ----

def variables(text):
    """Top-level NAME=value assignments of an APKBUILD (strings only, no shell evaluation)."""
    out = {}
    for m in re.finditer(r"(?m)^(\w+)=(?:\"([^\"\n]*)\"|'([^'\n]*)'|([^\s#\"']*))\s*(?:#.*)?$", text):
        out[m.group(1)] = next(g for g in m.groups()[1:] if g is not None)
    return out


def expand(s, env):
    for _ in range(6):
        n = re.sub(r"\$\{(\w+)\}|\$(\w+)", lambda m: env.get(m.group(1) or m.group(2), m.group(0)), s)
        if n == s:
            break
        s = n
    return s


def provides(text, env):
    """name -> version of every resolvable `provides="name=version"` token (top level and subpackages)."""
    out = {}
    for m in re.finditer(r"(?m)^[ \t]*provides=\"([^\"\n]*)\"", text):
        for tok in expand(m.group(1), env).split():
            if "$" in tok or "=" not in tok:
                continue
            n, v = tok.split("=", 1)
            out[n] = v
    return out


def split_ver(v):
    """'1.2-r3' -> ('1.2', '3'); no revision -> (v, None)."""
    m = re.match(r"^(.*)-r(\d+)$", v)
    return (m.group(1), m.group(2)) if m else (v, None)


def alpine_text(aport, ref="master"):
    return alpine_apkbuild(aport, ref)


def alpine_aport(cfg):
    """The Alpine aport a recipe tracks: upstream.aport (alpine kinds) or recipe.alpine (version cross-check)."""
    return cfg.get("upstream", {}).get("aport") or cfg.get("recipe", {}).get("alpine")


def alpine_history(aport, n=40):
    """aports commits touching the aport, newest first."""
    d = http("https://api.github.com/repos/alpinelinux/aports/commits?path=%s&per_page=%d" % (aport, n))
    return [c["sha"] for c in d]
