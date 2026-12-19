import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import bump, common as C, detect

APK = '''pkgver=1.0
_x="2.0"
source="a-$pkgver.tar.gz::https://x/y
\tone.patch
\ttwo.patch
\t"
'''


class T(unittest.TestCase):
    def test_vars(self):
        self.assertEqual(C.get_var(APK, "_x"), "2.0")
        self.assertEqual(C.get_var(APK, "pkgver"), "1.0")
        self.assertIn('_x="3.0"', C.set_var(APK, "_x", '"3.0"'))
        self.assertIn("pkgver=1.1\n", C.set_var(APK, "pkgver", "1.1"))

    def test_drop(self):
        t = bump.drop_source_entry(APK, "one.patch")
        self.assertEqual(bump.source_tokens(t), ["a-$pkgver.tar.gz::https://x/y", "two.patch"])

    def test_pick(self):
        up = {"regex": r"^v(\d+\.\d+\.\d+)$"}
        items = [("v1.2.4", False), ("v1.3.0-rc1", False), ("v1.2.5", True), ("v1.2.3", False), ("x", False)]
        self.assertEqual(detect.pick(items, up, "1.2.3", {}), "1.2.4")
        self.assertEqual(detect.pick(items, up, "1.2.4", {}), None)
        self.assertEqual(detect.pick(items, up, "1.2.0", {"skip": ["1.2.4"]}), "1.2.3")
        self.assertEqual(detect.pick([("v1.3.0", False), ("v1.4.1", False)], up, "1.2.0", {"max": "1.3"}), "1.3.0")
        self.assertEqual(detect.pick([("v1.3.0", False), ("v1.4.1", False)], dict(up, stable="even-minor"), "1.2.0", {}), "1.4.1")



class FollowT(unittest.TestCase):
    def test_transform(self):
        import follow
        alp = 'pkgname=foo\npkgver=1.2\npkgrel=3\nsource="$pkgname-$pkgver.tar.gz::https://x/y"\nbuilddir="$srcdir/$pkgname-$pkgver"\nsha512sums="\n%s  foo-1.2.tar.gz\n"\n' % ("a" * 128)
        os.makedirs(os.path.join(C.ROOT, "leandros", "foo-leandros"), exist_ok=True)
        try:
            out = follow.transform("foo-leandros", alp.replace("\\\n", "\n"), "c" * 40, "community/foo", "0")
        finally:
            os.rmdir(os.path.join(C.ROOT, "leandros", "foo-leandros"))
        self.assertIn("pkgname=foo-leandros", out)
        self.assertIn("_pkgname=foo\n", out)
        self.assertIn('provides="foo=$pkgver-r$_alpine_pkgrel"', out)
        self.assertIn("_alpine_pkgrel=3\n", out)
        self.assertIn("$_pkgname-$pkgver.tar.gz", out)
        self.assertEqual(C.get_var(out, "pkgver"), "1.2")

if __name__ == "__main__":
    unittest.main()
