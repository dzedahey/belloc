"""Пакет і загрузчык у тэстах сінтэтычныя, без файлаў гульні."""
import hashlib
import io
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "launcher"))

import ebb_fonts as fonts
import package_fonts
from belloc import catalog


def archive(files):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return stream.getvalue()


class Net:
    """Падробная сетка для catalog.download: аддае return_value, лічыць запыты."""
    def __init__(self):
        self.return_value, self.calls = b"", 0

    def open(self, req, timeout=None):
        self.calls += 1
        r = io.BytesIO(self.return_value)
        r.status, r.headers = 200, {"Content-Length": str(len(self.return_value))}
        return r


def offer(version, data=b""):
    return {"version": version, "package": {"url": fonts.package_url(version),
            "sha256": hashlib.sha256(data).hexdigest(), "size": len(data) or 1}}


class FontsTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for key in (fonts.EXE, "GameAssembly.dll", "belloc.json"):
            (self.root / key).write_bytes(b"demo")
        self.loader = archive({"BepInEx/core/lib": b"a", "dotnet/test": b"b", "winhttp.dll": b"c",
                               "doorstop_config.ini": b"d", "changelog.txt": b"e"})
        self.enterContext(patch.object(fonts, "WINDOWS", True))
        self.enterContext(patch.object(fonts, "LOADER_SHA", hashlib.sha256(self.loader).hexdigest()))
        self.running = self.enterContext(patch.object(fonts.games, "game_running", return_value=False))
        self.fetch = self.enterContext(patch.object(catalog, "_opener", Net()))
        self.row = dict(id=fonts.GAME, dir=str(self.root), entry={}, appid=1)
        self.folder = self.root / fonts.PLUGIN
        self.package()

    def package(self, version="1", extra=None):
        data = archive({**{k: version.encode() for k in fonts.FILES}, fonts.LOADER: self.loader, **(extra or {})})
        self.fetch.return_value = data
        self.row["entry"]["fonts"] = offer(version, data)

    def run_action(self, what=fonts.INSTALL):
        fonts.apply(self.row, what, lambda *args: None)

    def test_release_package(self):
        source = self.root / "source"
        (source / "fonts").mkdir(parents=True)
        for key in fonts.FILES:
            (source / key).write_bytes(b"demo")
        (source / "other.dll").touch()
        (source / fonts.LOADER).write_bytes(self.loader)
        self.row["entry"] = package_fonts.build(source, "1.2.2", self.root)
        self.fetch.return_value = next(self.root.glob("*.zip")).read_bytes()
        self.run_action()
        self.assertEqual(fonts.status(self.row).installed, "1.2.2")
        self.assertFalse((self.folder / "other.dll").exists())

    def test_linked_folder(self):
        outside = self.root / "other"
        outside.mkdir()
        try:
            (self.root / "BepInEx").symlink_to(outside, target_is_directory=True)
        except OSError:
            self.skipTest("Няма права на сімвалічныя спасылкі")
        self.assertTrue(fonts.status(self.row).problem)
        with self.assertRaises(SystemExit):
            self.run_action()
        self.assertFalse(list(outside.iterdir()))

    def test_independent_lifecycle(self):
        self.run_action()
        self.assertFalse(fonts.status(self.row).can_install)
        self.assertFalse((self.root / "changelog.txt").exists())
        other = self.folder.parent / "other.dll"
        other.write_bytes(b"mod")
        self.package("2")
        self.assertTrue(fonts.status(self.row).can_install)
        self.run_action()
        self.assertEqual(fonts.status(self.row).installed, "2")
        self.assertEqual((self.folder / "fonts/Jost-Regular.ttf").read_bytes(), b"2")
        self.row["entry"].clear()
        self.run_action(fonts.REMOVE)
        self.assertFalse(self.folder.exists())
        self.assertEqual((self.root / "winhttp.dll").read_bytes(), b"c")
        self.assertEqual((self.root / "belloc.json").read_bytes(), b"demo")
        self.assertEqual(other.read_bytes(), b"mod")
        self.package()
        self.run_action()

    def test_only_supported_game_and_signed_release_format(self):
        self.assertIsNone(fonts.status({**self.row, "id": "other"}))
        self.assertIsNone(fonts.status({**self.row, "entry": {}}))
        with patch.object(fonts, "WINDOWS", False):
            self.assertIsNone(fonts.status(self.row))
        for bad in (None, {}, "1", offer("../1"), offer("1" * 100)):
            self.assertIsNone(fonts.offer({"fonts": bad}))
        for key, bad in (("url", "file:///test.zip"), ("sha256", None), ("size", True), ("size", 1 << 30)):
            info = offer("1")
            info["package"][key] = bad
            self.assertIsNone(fonts.offer({"fonts": info}))

    def test_refuse_busy_or_bad_package(self):
        self.running.return_value = True
        with self.assertRaises(fonts.games.Busy):
            self.run_action()
        self.assertEqual(self.fetch.calls, 0)
        self.running.return_value = False
        self.fetch.return_value = b"bad"
        with self.assertRaisesRegex(SystemExit, "не цалкам"):
            self.run_action()
        for extra in ({"../bad": b"x"}, {fonts.LOADER: b"bad"}):
            self.package(extra=extra)
            with self.assertRaises(SystemExit):
                self.run_action()
            self.assertFalse((self.root / "BepInEx").exists())

    def test_leave_manual_or_changed_files(self):
        foreign = self.root / "winhttp.dll"
        foreign.write_bytes(b"mod")
        with self.assertRaises(SystemExit):
            self.run_action()
        self.assertEqual(foreign.read_bytes(), b"mod")
        foreign.unlink()
        self.run_action()
        self.package("2")
        extra = self.folder / "local.txt"
        extra.touch()
        with self.assertRaises(SystemExit):
            self.run_action(fonts.REMOVE)
        extra.unlink()
        (self.folder / "fonts/Jost-Regular.ttf").write_bytes(b"custom")
        with self.assertRaises(SystemExit):
            self.run_action()
        (self.folder / fonts.MARK).unlink()
        self.assertTrue(fonts.status(self.row).problem)
        with self.assertRaises(SystemExit):
            self.run_action(fonts.REMOVE)
        self.assertTrue(self.folder.exists())

    def test_rollback(self):
        rename = Path.rename

        def fail(path, dest):
            if dest == self.root / "winhttp.dll" or (dest == self.folder and path.name == "BelarusianFonts"):
                raise PermissionError
            return rename(path, dest)

        with patch.object(Path, "rename", fail), self.assertRaises(PermissionError):
            self.run_action()
        self.assertFalse(any((self.root / key).exists() for key in fonts.ROOTS))
        self.run_action()
        self.package("2")
        with patch.object(Path, "rename", fail), self.assertRaises(PermissionError):
            self.run_action()
        self.assertEqual(fonts.status(self.row).installed, "1")
