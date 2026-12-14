import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import quadratlader as q  # noqa: E402


class SafeName(unittest.TestCase):
    def test_forbidden_chars(self):
        self.assertEqual(q.safe_name('a<b>:c"d/e\\f|g?h*i'), "a_b_c_d_e_f_g_h_i")

    def test_trailing_dots_and_spaces(self):
        self.assertEqual(q.safe_name("Skript. . "), "Skript")

    def test_reserved(self):
        for n in ("CON", "nul", "COM1", "lpt9.txt", "aux.tar.gz"):
            self.assertEqual(q.safe_name(n), "_" + n)
        self.assertEqual(q.safe_name("CONSOLE"), "CONSOLE")
        self.assertEqual(q.safe_name("COM10"), "COM10")

    def test_empty_and_traversal(self):
        self.assertEqual(q.safe_name(""), "_")
        self.assertEqual(q.safe_name(".."), "_")

    def test_length_keeps_extension(self):
        n = q.safe_name("a" * 300 + ".pdf")
        self.assertEqual(len(n), 120)
        self.assertTrue(n.endswith(".pdf"))
        self.assertLessEqual(len(q.safe_name("b" * 300 + "." + "x" * 100)), 120)

    def test_umlauts_kept(self):
        self.assertEqual(q.safe_name("Übung 3 für Ä.pdf"), "Übung 3 für Ä.pdf")


class TokenPath(unittest.TestCase):
    home = Path("/home/u")

    def test_windows(self):
        p = q.token_path("Windows", {"APPDATA": "/AppData/Roaming"}, self.home)
        self.assertEqual(p, Path("/AppData/Roaming/quadratlader/token"))

    def test_windows_without_appdata(self):
        p = q.token_path("Windows", {}, self.home)
        self.assertEqual(p, self.home / "AppData/Roaming/quadratlader/token")

    def test_macos(self):
        p = q.token_path("Darwin", {}, self.home)
        self.assertEqual(p, self.home / "Library/Application Support/quadratlader/token")

    def test_linux_xdg_and_default(self):
        self.assertEqual(q.token_path("Linux", {"XDG_CONFIG_HOME": "/x"}, self.home),
                         Path("/x/quadratlader/token"))
        self.assertEqual(q.token_path("Linux", {}, self.home),
                         self.home / ".config/quadratlader/token")


class TokenFiles(unittest.TestCase):
    def test_roundtrip_and_fallback(self):
        with tempfile.TemporaryDirectory() as d:
            new, old = Path(d) / "sub" / "token", Path(d) / "old"
            self.assertIsNone(q.read_token(new, old))
            old.write_text("legacy\n")
            self.assertEqual(q.read_token(new, old), "legacy")
            q.save_token(new, "abc")
            self.assertEqual(q.read_token(new, old), "abc")
            if sys.platform != "win32":
                self.assertEqual(new.stat().st_mode & 0o777, 0o600)


class Courses(unittest.TestCase):
    courses = [{"id": 1, "shortname": "MA1"}, {"id": 22, "shortname": "PH-2"},
               {"id": 3, "shortname": "ma1-lab"}]

    def test_all(self):
        self.assertEqual(q.select_courses(self.courses, None), (self.courses, []))

    def test_by_id_and_substring_without_duplicates(self):
        chosen, unmatched = q.select_courses(self.courses, ["1", "ma1", "zzz"])
        self.assertEqual([c["id"] for c in chosen], [1, 3])
        self.assertEqual(unmatched, ["zzz"])

    def test_digits_also_match_shortname(self):
        chosen, _ = q.select_courses(self.courses, ["2"])
        self.assertEqual([c["id"] for c in chosen], [22])  # "2" is part of "PH-2"


class Paths(unittest.TestCase):
    def test_target_path(self):
        t = q.target_path(Path("out/MA1"), "Week 1: Intro", "/Folder/Sub/", "a?.pdf")
        self.assertEqual(t, Path("out/MA1/Week 1_ Intro/Folder/Sub/a_.pdf"))

    def test_no_traversal(self):
        t = q.target_path(Path("out"), "..", "/../../", "../x")
        self.assertEqual(t, Path("out/_/_/_/_x"))

    def test_skip_pattern(self):
        self.assertTrue(q.SKIP.search("Impressum.pdf"))
        self.assertTrue(q.SKIP.search("datenschutz.html"))
        self.assertTrue(q.SKIP.search("Privacy Policy.pdf"))
        self.assertFalse(q.SKIP.search("Skript.pdf"))


class Updates(unittest.TestCase):
    def test_updated_name(self):
        ts = 1797465600  # 2026-12-17 UTC
        self.assertEqual(q.updated_name(Path("a/Skript.pdf"), ts),
                         Path("a/Skript (updated 2026-12-17).pdf"))

    def test_changed_in_moodle(self):
        import os
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "x.pdf"
            f.write_bytes(b"12345")
            os.utime(f, (1000, 1000))
            self.assertFalse(q.changed_in_moodle(f, 5, 2000))     # same size
            self.assertTrue(q.changed_in_moodle(f, 9, 2000))      # bigger and newer
            self.assertFalse(q.changed_in_moodle(f, 9, 900))      # local copy is newer
            self.assertFalse(q.changed_in_moodle(f, None, 2000))  # Moodle gave no size


class Config(unittest.TestCase):
    def test_roundtrip_and_broken_file(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "c" / "config.json"
            self.assertEqual(q.load_config(p), {})
            q.save_config(p, {"out": "/x"})
            self.assertEqual(q.load_config(p), {"out": "/x"})
            p.write_text("not json")
            self.assertEqual(q.load_config(p), {})

    def test_resolve_out(self):
        class A:
            out = None
        self.assertEqual(q.resolve_out(A, {"out": "/saved"}), Path("/saved"))
        self.assertEqual(q.resolve_out(A, {}), Path("Moodle").resolve())
        A.out = Path("new")
        self.assertEqual(q.resolve_out(A, {"out": "/saved"}), Path("new").resolve())


class Cli(unittest.TestCase):
    def test_rejects_plain_http(self):
        with self.assertRaises(SystemExit):
            q.main(["--base-url", "http://moodle.example.org", "--list"])


if __name__ == "__main__":
    unittest.main()
