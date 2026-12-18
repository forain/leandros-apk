"""apk-tools version comparison (port of apk_version_compare semantics).

Grammar: digits(.digits)* [letter] (_suffix[digits])* (-r digits)?
Suffix order: alpha < beta < pre < rc < (none) < cvs < svn < git < hg < p
"""
import re

SUFFIX_ORDER = {"alpha": -4, "beta": -3, "pre": -2, "rc": -1, "cvs": 1, "svn": 2, "git": 3, "hg": 4, "p": 5}
_VER = re.compile(
    r"^(?P<nums>\d+(?:\.\d+)*)(?P<letter>[a-z])?(?P<suf>(?:_(?:alpha|beta|pre|rc|cvs|svn|git|hg|p)\d*)*)(?:-r(?P<rev>\d+))?$"
)


def parse(v):
    m = _VER.match(v)
    if not m:
        raise ValueError("not an apk version: %r" % v)
    sufs = []
    for s in re.findall(r"_([a-z]+)(\d*)", m.group("suf") or ""):
        sufs.append((SUFFIX_ORDER[s[0]], int(s[1]) if s[1] else 0))
    return m.group("nums").split("."), m.group("letter") or "", sufs, int(m.group("rev") or 0)


def valid(v):
    return _VER.match(v) is not None


def _cmp(a, b):
    return (a > b) - (a < b)


def _cmp_num(x, y, first):
    # a leading zero after the first component means "fractional": compare as strings
    if not first and (x.startswith("0") or y.startswith("0")):
        return _cmp(x.rstrip("0") or "0", y.rstrip("0") or "0") if x != y else 0
    return _cmp(int(x), int(y))


def vercmp(a, b):
    na, la, sa, ra = parse(a)
    nb, lb, sb, rb = parse(b)
    for i in range(max(len(na), len(nb))):
        if i >= len(na):
            return -1
        if i >= len(nb):
            return 1
        c = _cmp_num(na[i], nb[i], i == 0)
        if c:
            return c
    c = _cmp(la, lb)
    if c:
        return c
    for i in range(max(len(sa), len(sb))):
        if i >= len(sa):
            return 1 if sb[i][0] < 0 else -1
        if i >= len(sb):
            return -1 if sa[i][0] < 0 else 1
        c = _cmp(sa[i][0], sb[i][0]) or _cmp(sa[i][1], sb[i][1])
        if c:
            return c
    return _cmp(ra, rb)


def newer(cand, cur):
    return vercmp(cand, cur) > 0


def level(cur, cand):
    """patch | minor | major from the first differing numeric component."""
    a, b = parse(cur)[0], parse(cand)[0]
    for i in range(max(len(a), len(b))):
        x = a[i] if i < len(a) else "0"
        y = b[i] if i < len(b) else "0"
        if x != y:
            return "major" if i == 0 else "minor" if i == 1 else "patch"
    return "patch"
