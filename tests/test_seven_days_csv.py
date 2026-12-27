"""Штучныя табліцы для праверкі ўсталёўкі, абнаўлення і адкату."""
import codecs
import csv
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))

from belloc import engines, tables  # noqa: E402
from belloc.install import target  # noqa: E402

engine = engines.get("seven-days-csv")


class Interrupted(BaseException):
    """Спыненне працэсу без апрацоўкі памылкі запісу."""


def sample(first="First", eol="\r\n", bom=True, extra=None):
    rows = [["Key", "russian", "NoTranslate", "english", "extra"],
            ["a", "падказка", "", first, 'a "quote", a comma'],
            ["b", "", "false", "Next", ""],
            ["c", "", "x", "Internal", ""],
            ["d", "", "0", "Last", ""]]
    f = io.StringIO(newline="")
    csv.writer(f, lineterminator=eol).writerows(rows + (extra or []))
    return (codecs.BOM_UTF8 if bom else b"") + f.getvalue().encode()


class SevenDays(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.game = Path(tmp.name) / "Гульня"
        self.path = self.game / engine.check_path({})
        self.path.parent.mkdir(parents=True)
        self.path.write_bytes(sample())
        self.orig = Path(str(self.path) + ".orig")
        self.mark = Path(str(self.path) + ".bel")
        self.p = {"strings": {"strings": {"a": 'Раз, "два"', "b": "Другі"}},
                  "src_hash": {"strings": {"a": tables.src_hash("First"), "b": tables.src_hash("Next")}}}
        self.loc = SimpleNamespace(game_dir=str(self.game), source=str(self.game.parent / "source"),
                                   steam_buildid=lambda: "123")

    def apply(self, out=None):
        return engine.apply(str(self.game), self.p, out=out, log=lambda *_: None)

    def restore(self):
        engine.restore(str(self.game), self.p, log=lambda *_: None)

    def snapshot(self):
        return {p.name: p.read_bytes() for p in self.path.parent.iterdir()}

    def test_lifecycle(self):
        for bom, newline in [(True, "\r\n"), (False, "\n")]:
            raw = sample(bom=bom, eol=newline)
            self.path.write_bytes(raw)
            self.assertFalse(engine.installed(self.game, {}))
            self.assertEqual(self.apply(), {"strings": 2, "stale": 0})
            self.assertTrue(engine.installed(self.game, {}))
            out = self.path.read_bytes()
            self.assertEqual(out, raw.replace(b"First", '"Раз, ""два"""'.encode())
                             .replace(b"Next", "Другі".encode()))
            self.assertEqual(self.orig.read_bytes(), raw)
            self.apply()
            self.assertEqual(self.path.read_bytes(), out)
            self.restore()
            self.restore()
            self.assertEqual(self.snapshot(), {self.path.name: raw})

    def test_extract_from_original(self):
        self.apply()
        engine.extract(self.loc)
        d = Path(self.loc.source)
        for name in ["en", "ru", "meta"]:
            self.assertNotIn(b"\r", (d / f"{name}.json").read_bytes())
        self.assertEqual(json.loads((d / "en.json").read_bytes())["strings"],
                         {"a": "First", "b": "Next", "d": "Last"})
        self.assertEqual(json.loads((d / "ru.json").read_bytes())["strings"]["a"], "падказка")

    def test_preview_and_untrusted_paths(self):
        before = self.snapshot()
        self.p[engine.SECTION] = {"path": "../../other"}
        out = self.game.parent / "preview"
        self.apply(str(out))
        self.assertIn("Другі", (out / engine.check_path(self.p)).read_text(encoding="utf-8-sig"))
        self.assertEqual(self.snapshot(), before)
        with self.assertRaises(SystemExit):
            self.apply(str(self.game))

    def test_updated_and_missing_rows(self):
        self.apply()
        raw = sample(first="Changed")
        self.path.write_bytes(raw)
        self.assertFalse(engine.installed(self.game, {}))
        self.p["strings"]["strings"].update({"c": "Ён", "missing": "Я", "d": "Без адбітка"})
        self.p["src_hash"]["strings"]["c"] = tables.src_hash("Internal")
        self.assertEqual(self.apply(), {"strings": 1, "stale": 4})
        self.assertEqual(self.path.read_bytes(), raw.replace(b"Next", "Другі".encode()))
        self.restore()
        self.assertEqual(self.path.read_bytes(), raw)

    def test_steam_update_then_restore(self):
        self.apply()
        self.path.write_bytes(sample("New"))
        self.restore()
        self.assertEqual(self.snapshot(), {self.path.name: sample("New")})

    def test_no_matches(self):
        self.p["src_hash"]["strings"].clear()
        with self.assertRaises(SystemExit):
            self.apply()
        self.assertEqual(self.snapshot(), {self.path.name: sample()})

    def test_invalid_csv(self):
        for data in [b"", b"\xff", b"Key,english\nx,y", sample(extra=[["bad"]]),
                     sample(extra=[["a", "", "", "Duplicate", ""]]), sample() + b'"bad']:
            self.path.write_bytes(data)
            with self.assertRaises(SystemExit):
                self.apply()
            self.assertEqual(self.snapshot(), {self.path.name: data})

    def test_protect_foreign_backup(self):
        self.orig.write_bytes(b"unrelated")
        before = self.snapshot()
        for operation in (self.apply, self.restore):
            with self.assertRaises(SystemExit):
                operation()
            self.assertEqual(self.snapshot(), before)

    def test_readback_failure(self):
        before = self.snapshot()
        with patch.object(engine, "_encode", return_value=sample("Invalid")):
            with self.assertRaises(SystemExit):
                self.apply()
        self.assertEqual(self.snapshot(), before)

    def test_steam_changes_file_during_render(self):
        render = engine._render

        def change(raw, p):
            self.path.write_bytes(sample("Patched"))
            return render(raw, p)

        with patch.object(engine, "_render", change), self.assertRaises(SystemExit):
            self.apply()
        self.assertEqual(self.snapshot(), {self.path.name: sample("Patched")})

    def test_steam_changes_file_during_readback(self):
        read = engine._read
        calls = 0

        def change(raw):
            nonlocal calls
            calls += 1
            if calls == 2:
                self.path.write_bytes(sample("Updated"))
            return read(raw)

        with patch.object(engine, "_read", change), self.assertRaises(SystemExit):
            self.apply()
        self.assertEqual(self.snapshot(), {self.path.name: sample("Updated")})

    def test_damaged_table(self):
        for data in (None, b"", bytes(1024)):
            for reinstall in (False, True):
                with self.subTest(damage=None if data is None else len(data), reinstall=reinstall):
                    self.apply()
                    if data is None:
                        self.path.unlink()
                    else:
                        self.path.write_bytes(data)
                    if reinstall:
                        self.apply()
                        self.assertTrue(engine.installed(self.game, {}))
                        self.assertEqual(self.orig.read_bytes(), sample())
                    self.restore()
                    self.assertEqual(self.snapshot(), {self.path.name: sample()})

    def test_invalid_table_keeps_backup(self):
        self.apply()
        self.path.write_bytes(b"Key,english,NoTranslate\ntruncated")
        before = self.snapshot()
        for op in (self.apply, self.restore):
            with self.assertRaises(SystemExit):
                op()
            self.assertEqual(self.snapshot(), before)

    def test_invalid_mark_and_missing_backup(self):
        self.apply()
        mark = self.mark.read_bytes()
        for invalid in (b"bad", b"\n".join([mark] * 3), None):
            self.mark.write_bytes(invalid or mark)
            if invalid is None:
                self.orig.unlink()
            before = self.snapshot()
            self.assertFalse(engine.installed(self.game, {}))
            for op in (self.apply, self.restore):
                with self.assertRaises(SystemExit):
                    op()
                self.assertEqual(self.snapshot(), before)

    def test_interrupted_install_and_reinstall(self):
        replace = os.replace
        for reinstall in (False, True):
            for retry in (False, True):
                # Перад і пасля падмены CSV, у тым ліку пакуль .bel мае два адбіткі.
                for step in range(1, 7):
                    self.p["strings"]["strings"]["b"] = "Другі"
                    if reinstall:
                        self.apply()
                        self.p["strings"]["strings"]["b"] = "Новы"
                    calls = 0

                    def stop(src, dst):
                        nonlocal calls
                        replace(src, dst)
                        calls += 1
                        if calls == step:
                            raise Interrupted

                    try:
                        with patch.object(os, "replace", stop):
                            self.apply()
                    except Interrupted:
                        pass
                    else:
                        self.restore()
                        break
                    with self.subTest(reinstall=reinstall, retry=retry, step=step):
                        if retry:
                            self.apply()
                            self.assertTrue(engine.installed(self.game, {}))
                            self.assertEqual(self.orig.read_bytes(), sample())
                        self.restore()
                        self.assertEqual(self.snapshot(), {self.path.name: sample()})
                self.assertGreaterEqual(calls, 3)

    def test_protect_columns_and_no_final_newline(self):
        self.path.write_bytes(sample().rstrip(b"\r\n"))
        self.apply()
        self.assertFalse(self.path.read_bytes().endswith(b"\n"))
        before = self.snapshot()
        for bad in ("", "a\r\nb", "a\0b", 7):
            self.p["strings"]["strings"]["a"] = bad
            with self.assertRaises(SystemExit):
                self.apply()
            self.assertEqual(self.snapshot(), before)

    def test_write_failure(self):
        replace = os.replace
        for reinstall in (False, True):
            if reinstall:
                self.apply()
                self.p["strings"]["strings"]["b"] = "Новы"
            for fail in (self.path, self.mark):
                before = self.snapshot()

                def locked(src, dst):
                    if Path(dst) == fail:
                        raise PermissionError("locked")
                    replace(src, dst)
                with patch.object(target, "RETRIES", 1), patch.object(os, "replace", locked):
                    with self.assertRaises(SystemExit):
                        self.apply()
                if reinstall and fail == self.path:
                    self.assertTrue(engine.installed(self.game, {}))
                    self.assertEqual(self.path.read_bytes(), before[self.path.name])
                    self.assertEqual(self.orig.read_bytes(), sample())
                else:
                    self.assertEqual(self.snapshot(), before)
        self.restore()
        self.assertEqual(self.snapshot(), {self.path.name: sample()})

    def test_restore_failure(self):
        self.apply()
        before = self.snapshot()
        replace = os.replace

        def locked(src, dst):
            if Path(dst) == self.path:
                raise PermissionError("locked")
            return replace(src, dst)

        with patch.object(target, "RETRIES", 1), patch.object(os, "replace", locked), self.assertRaises(SystemExit):
            self.restore()
        self.assertEqual(self.snapshot(), before)

    def test_interrupted_cleanup(self):
        self.apply()
        remove = os.remove

        def locked(path):
            if Path(path) == self.mark:
                raise PermissionError("locked")
            return remove(path)

        with patch.object(target, "RETRIES", 1), patch.object(os, "remove", locked), self.assertRaises(SystemExit):
            self.restore()
        self.assertEqual(self.path.read_bytes(), sample())
        self.assertFalse(self.orig.exists())
        self.assertTrue(self.mark.exists())
        self.restore()
        self.assertEqual(self.snapshot(), {self.path.name: sample()})
