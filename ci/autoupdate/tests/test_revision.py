"""Alpine revision handling: same pkgver with a new pkgrel, new pkgver with a lower pkgrel, pin.skip, takeover of what
Alpine changed, and the revision warning of ci/check-alpine-match.py. Network and GitHub are mocked."""
import io, os, subprocess, sys, tarfile, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import bump, common as C, detect

RECIPE = '''pkgname=foo
pkgver=9.1_git20261201
_alpver=9.1-r0
pkgrel=3
provides="foo=$_alpver"
makedepends="
\talsa-lib-dev
\tzlib-dev
\t"
source="https://x/foo-9.1.tar.xz
\talpine-one.patch
\tours.patch
\t"
build() {
\t./configure \\
\t\t--enable-aaa \\
\t\t--enable-ccc \\
\t\t--optflags="-O3"
}
sha512sums="
%s  foo-9.1.tar.xz
"
''' % ("a" * 128)


def alpine(rel, extra="", makedeps="alsa-lib-dev zlib-dev", opts="--enable-aaa --enable-ccc", sums=""):
    return '''pkgname=foo
pkgver=9.1
pkgrel=%s
makedepends="%s"
source="https://x/foo-9.1.tar.xz
\talpine-one.patch
%s"
build() {
\t./configure %s
%s}
sha512sums="
%s  foo-9.1.tar.xz
%s"
''' % (rel, makedeps, "", opts, extra, "a" * 128, sums)


class Mock:
    """Replace the network helpers by a table {ref: alpine APKBUILD text}."""
    def __init__(self, table, head="new"):
        self.table, self.head = table, head

    def __enter__(self):
        self.saved = (C.alpine_apkbuild, C.alpine_history, C.http)
        C.alpine_apkbuild = lambda aport, ref="master": self.table[self.head if ref == "master" else ref]
        C.alpine_history = lambda aport, n=40: ["new", "old", "older"][:n]
        return self

    def __exit__(self, *a):
        C.alpine_apkbuild, C.alpine_history, C.http = self.saved


CFG = {"upstream": {"kind": "alpine", "aport": "community/foo"}, "recipe": {"var": "_ffver", "alpine_rev_var": "_alpver"},
       "pin": {}}


class DetectRevision(unittest.TestCase):
    def table(self, new_pkgver="9.1", new_rel="1"):
        return {"new": alpine(new_rel).replace("pkgver=9.1", "pkgver=" + new_pkgver, 1), "old": alpine("0"), "older": alpine("0")}

    def test_same_version_new_revision(self):
        with Mock(self.table()):
            r = detect.detect_revision("foo", CFG, RECIPE)
        self.assertEqual((r["to"], r["from"], r["revision"]), ("9.1-r1", "9.1-r0", True))
        self.assertEqual((r["alpine_commit"], r["alpine_from_commit"]), ("new", "old"))

    def test_same_revision_is_up_to_date(self):
        with Mock(self.table(new_rel="0")):
            self.assertIsNone(detect.detect_revision("foo", CFG, RECIPE))

    def test_new_version_with_lower_revision_is_a_version_bump(self):
        # Alpine 9.2-r0 against our 9.1-r0: the version path proposes 9.2; the revision path must not (different pkgver)
        with Mock(self.table(new_pkgver="9.2", new_rel="0")):
            self.assertEqual(detect.detect_alpine({"upstream": {"aport": "community/foo"}}, "9.1"), {"to": "9.2"})
            self.assertIsNone(detect.detect_revision("foo", CFG, RECIPE))
        # even when our own revision is higher (9.1-r5 provided, Alpine 9.2-r0): 9.2 is newer by version
        rec = RECIPE.replace("_alpver=9.1-r0", "_alpver=9.1-r5")
        with Mock(self.table(new_pkgver="9.2", new_rel="0")):
            self.assertEqual(detect.detect_alpine({"upstream": {"aport": "community/foo"}}, "9.1"), {"to": "9.2"})
            self.assertIsNone(detect.detect_revision("foo", CFG, rec))

    def test_our_pkgver_ahead_is_left_alone(self):
        with Mock(self.table(new_pkgver="9.0", new_rel="7")):
            self.assertIsNone(detect.detect_revision("foo", CFG, RECIPE))

    def test_pin_skip_holds_revision_and_version(self):
        for skip in (["9.1-r1"], ["9.1"]):
            cfg = dict(CFG, pin={"skip": skip})
            with Mock(self.table()):
                self.assertIsNone(detect.detect_revision("foo", cfg, RECIPE))
        with Mock(self.table(new_pkgver="9.2", new_rel="0")):
            self.assertIsNone(detect.detect_alpine({"upstream": {"aport": "community/foo"}, "pin": {"skip": ["9.2"]}}, "9.1"))

    def test_provides_with_own_pkgrel(self):
        rec = 'pkgver=9.1\npkgrel=1\nprovides="foo=$pkgver-r$pkgrel"\n'
        cfg = {"upstream": {"kind": "github-tags"}, "recipe": {"alpine": "community/foo"}}
        with Mock(self.table(new_rel="4")):
            r = detect.detect_revision("foo", cfg, rec)
        self.assertEqual((r["from"], r["to"]), ("9.1-r1", "9.1-r4"))
        with Mock(self.table(new_rel="1")):
            self.assertIsNone(detect.detect_revision("foo", cfg, rec))


class Takeover(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.tmp, "foo"))
        self.saved = C.pkg_dir
        C.pkg_dir = lambda pkg: os.path.join(self.tmp, pkg)
        open(os.path.join(self.tmp, "foo", "APKBUILD"), "w").write(RECIPE)
        open(os.path.join(self.tmp, "foo", "alpine-one.patch"), "w").write("old patch\n")

    def tearDown(self):
        C.pkg_dir = self.saved

    def res(self):
        return {"reasons": [], "dropped_patches": []}

    def run_takeover(self, old, new, files=None):
        saved = C.http
        C.http = lambda url, accept_json=True, **k: (files or {}).get(url.rsplit("/", 1)[-1], "")
        try:
            with Mock({"new": new, "old": old}):
                res = self.res()
                ch = bump.takeover("foo", "community/foo", "old", "new", res)
        finally:
            C.http = saved
        return ch, res, open(os.path.join(self.tmp, "foo", "APKBUILD")).read()

    def test_rebuild_only(self):
        ch, res, text = self.run_takeover(alpine("0"), alpine("1"))
        self.assertFalse(ch)
        self.assertEqual(text, RECIPE)

    def test_makedepends_and_option(self):
        ch, res, text = self.run_takeover(alpine("0"), alpine("1", makedeps="alsa-lib-dev zlib-dev libfoo-dev",
                                                              opts="--enable-aaa --enable-bbb --enable-ccc"))
        self.assertTrue(ch)
        self.assertEqual(bump.list_var(text, "makedepends"), ["alsa-lib-dev", "libfoo-dev", "zlib-dev"])
        self.assertIn("\t\t--enable-aaa \\\n\t\t--enable-bbb \\\n\t\t--enable-ccc \\\n", text)

    def test_option_dropped(self):
        ch, res, text = self.run_takeover(alpine("0"), alpine("1", opts="--enable-aaa"))
        self.assertTrue(ch)
        self.assertNotIn("--enable-ccc", text)

    def test_patch_added(self):
        new = alpine("1").replace('\talpine-one.patch\n', '\talpine-one.patch\n\talpine-two.patch\n')
        new = new.replace("%s  foo-9.1.tar.xz" % ("a" * 128), "%s  foo-9.1.tar.xz\n%s  alpine-two.patch" % ("a" * 128, "b" * 128))
        ch, res, text = self.run_takeover(alpine("0"), new, {"alpine-two.patch": "new patch\n"})
        self.assertTrue(ch)
        self.assertEqual(bump.local_sources(text), ["alpine-one.patch", "alpine-two.patch", "ours.patch"])
        self.assertEqual(open(os.path.join(self.tmp, "foo", "alpine-two.patch")).read(), "new patch\n")

    def test_unhandled_change_raises(self):
        with self.assertRaises(bump.BumpError) as cm:
            self.run_takeover(alpine("0"), alpine("1", extra="\tmake -j1\n"))
        self.assertIn("make -j1", str(cm.exception))

    def test_pkgrel_and_rev_var(self):
        with Mock({"new": alpine("1"), "old": alpine("0")}):
            res = self.res()
            res["crosscheck"] = None
            bump.bump_revision("foo", {"to": "9.1-r1", "from": "9.1-r0", "alpine_rev": "1", "alpine_commit": "new",
                                       "alpine_from_commit": "old"}, CFG, res)
        text = open(os.path.join(self.tmp, "foo", "APKBUILD")).read()
        self.assertEqual(C.get_var(text, "_alpver"), "9.1-r1")
        self.assertEqual(C.get_var(text, "pkgrel"), "4")

    def test_pkgrel_provides_reaches_alpine_revision(self):
        open(os.path.join(self.tmp, "foo", "APKBUILD"), "w").write(
            'pkgver=9.1\npkgrel=1\nprovides="foo=$pkgver-r$pkgrel"\nmakedepends="a"\n')
        cfg = {"upstream": {"kind": "github-tags"}, "recipe": {"alpine": "community/foo"}}
        with Mock({"new": alpine("5", makedeps="a"), "old": alpine("0", makedeps="a")}):
            bump.bump_revision("foo", {"to": "9.1-r5", "from": "9.1-r1", "alpine_rev": "5", "alpine_commit": "new",
                                       "alpine_from_commit": "old"}, cfg, dict(self.res(), crosscheck=None))
        self.assertEqual(C.get_var(open(os.path.join(self.tmp, "foo", "APKBUILD")).read(), "pkgrel"), "5")


def apkindex(ver):
    ent = "P:ffmpeg\nV:%s\n\n" % ver if ver else "P:other\nV:1-r0\n\n"
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        data = ent.encode()
        ti = tarfile.TarInfo("APKINDEX")
        ti.size = len(data)
        t.addfile(ti, io.BytesIO(data))
    return buf.getvalue()


class MatchCheck(unittest.TestCase):
    def run_check(self, ver):
        d = tempfile.mkdtemp()
        for repo in ("main", "community", "testing"):
            for arch in ("x86_64", "aarch64"):
                open(os.path.join(d, "%s-%s.tar.gz" % (repo, arch)), "wb").write(apkindex(ver if repo == "community" else None))
        script = os.path.join(C.ROOT, "ci", "check-alpine-match.py")
        return subprocess.run([sys.executable, "-I", script, "--index-dir", d, "rpi-ffmpeg9"], capture_output=True, text=True)

    def test_revision_behind_warns_but_passes(self):
        ours = C.get_var(open(C.apkbuild_path("rpi-ffmpeg9")).read(), "_alpver")
        base, rel = C.split_ver(ours)
        r = self.run_check("%s-r%d" % (base, int(rel) + 1))
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("REVISION BEHIND", r.stdout)
        self.assertIn("::warning::", r.stdout)
        r = self.run_check(ours)
        self.assertEqual(r.returncode, 0)
        self.assertNotIn("REVISION BEHIND", r.stdout)

    def test_version_mismatch_still_fails(self):
        r = self.run_check("99.0-r0")
        self.assertEqual(r.returncode, 1, r.stdout)


if __name__ == "__main__":
    unittest.main()
