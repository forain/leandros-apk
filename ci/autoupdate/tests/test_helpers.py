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


if __name__ == "__main__":
    unittest.main()
