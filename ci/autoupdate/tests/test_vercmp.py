import os, shutil, subprocess, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import vercmp

# (a, b, expected sign of compare(a, b)); the same table is checked against `apk version -t` when apk exists.
CASES = [
    ("1.2", "1.10", -1), ("1.22.2", "1.22.1", 1), ("26.3.1", "26.3.1", 0), ("26.4.0_rc1", "26.4.0", -1),
    ("26.4.0_rc1", "26.3.9", 1), ("1.0", "1.0.0", -1), ("1.0a", "1.0", 1), ("1.0a", "1.0b", -1),
    ("1.0_alpha", "1.0_beta", -1), ("1.0_pre1", "1.0_rc1", -1), ("1.0_p1", "1.0", 1), ("1.0_git20260101", "1.0", 1),
    ("8.1_git20260512", "8.1_git20260601", -1), ("8.1_git20260512", "8.1", 1), ("1.0-r1", "1.0-r2", -1),
    ("1.0-r0", "1.0", 0), ("1.0_rc1", "1.0_rc2", -1), ("1.0_alpha1", "1.0", -1), ("2.0", "10.0", -1),
]


class T(unittest.TestCase):
    def test_table(self):
        for a, b, want in CASES:
            self.assertEqual(vercmp.vercmp(a, b), want, (a, b))
            self.assertEqual(vercmp.vercmp(b, a), -want, (b, a))

    def test_level(self):
        self.assertEqual(vercmp.level("26.3.1", "26.3.2"), "patch")
        self.assertEqual(vercmp.level("1.22.1", "1.24.0"), "minor")
        self.assertEqual(vercmp.level("1.22.1", "2.0.0"), "major")

    @unittest.skipUnless(shutil.which("apk"), "apk not installed")
    def test_against_apk(self):
        for a, b, want in CASES:
            out = subprocess.run(["apk", "version", "-t", a, b], capture_output=True, text=True).stdout.strip()
            self.assertEqual({"<": -1, "=": 0, ">": 1}[out], want, (a, b, out))


if __name__ == "__main__":
    unittest.main()
