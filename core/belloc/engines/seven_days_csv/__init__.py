"""Шматмоўны Localization.csv гульні 7 Days to Die.

Гульня выкарыстоўвае адзін CSV у Data/Config. Мяняем толькі english, арыгінал
і іншыя мовы застаюцца ў гульца. У payload няма шляхоў для запісу.
"""
from __future__ import annotations

import codecs
import csv
import io
import json
import os
import re
import tempfile
from pathlib import Path

from ... import tables
from ...install.paths import inside
from ...install.target import TMP, Target, write_to

NAME = "seven-days-csv"
SECTION = "seven_days_csv"
TABLE = "strings"
FILE = ("Data", "Config", "Localization.csv")
VERIFY = "Праверце цэласнасць файлаў гульні ў Steam."
PYINSTALLER = ["--exclude-module", "UnityPy", "--exclude-module", "cv2", "--exclude-module", "spylls",
               "--exclude-module", "fontTools", "--exclude-module", "PIL", "--exclude-module", "numpy"]


def check_path(p):
    return os.path.join(*FILE)


def _target(root):
    path = Path(inside(root, *FILE))
    if not path.parent.resolve().is_relative_to(Path(root).resolve()):
        raise SystemExit("7 Days to Die: папка з тэкстам па-за гульнёй.")
    t = Target(str(path))
    for f in (t.path, t.orig, t.mark, t.tmp, t.orig + TMP, t.mark + TMP, t.orig + ".tmp"):
        if os.path.islink(f) or (os.path.exists(f) and not os.path.isfile(f)):
            raise SystemExit("7 Days to Die: нечаканы тып файла ў Data/Config.")
        if f.endswith(TMP) and os.path.exists(f) and os.stat(f).st_nlink > 1:
            raise SystemExit("7 Days to Die: часовы файл мае іншыя спасылкі.")
    return t


def _check_pair(t):
    """Асобны стары .orig без меткі можа належаць іншай праграме."""
    orig, mark = Path(t.orig), Path(t.mark)
    if not mark.exists():
        if orig.exists():
            raise ValueError("знойдзена .orig без меткі .bel. Праверце рэзервовую копію")
        return
    # Target пакідае пустую метку перад першай копіяй, а падчас замены — два адбіткі.
    text = mark.read_text(encoding="ascii")
    if not re.fullmatch(r"(?:[0-9a-f]{64}(?:\n[0-9a-f]{64})?\n?)?", text):
        raise ValueError("няправільная метка .bel")
    if not orig.exists() and (t.ours() or t.damaged()):
        raise ValueError("няма арыгінала .orig для аднаўлення")


def _read(raw):
    text = raw.decode("utf-8-sig")
    eol = "\r\n" if text.partition("\n")[0].endswith("\r") else "\n"
    rows = list(csv.reader(io.StringIO(text, newline=""), strict=True))
    if len(rows) < 2:
        raise ValueError("пустая табліца")
    header = rows[0]
    if len(set(header)) != len(header) or not {"Key", "english", "NoTranslate"} <= set(header):
        raise ValueError("невядомы загаловак Localization.csv")
    key, en, skip = map(header.index, ("Key", "english", "NoTranslate"))
    index, seen = {}, set()
    for n, row in enumerate(rows[1:], 2):
        if len(row) != len(header) or not row[key].strip() or row[key] in seen:
            raise ValueError(f"пашкоджаны радок або паўтор ключа ў радку {n}")
        seen.add(row[key])
        if row[skip].strip().lower() in ("", "false", "0") and row[en]:
            index[row[key]] = row
    return rows, index, en, eol


def _encode(raw, rows, eol):
    buf = io.StringIO(newline="")
    csv.writer(buf, lineterminator=eol).writerows(rows)
    text = buf.getvalue()
    if not raw.endswith(b"\n"):
        text = text.removesuffix(eol)
    return (codecs.BOM_UTF8 if raw.startswith(codecs.BOM_UTF8) else b"") + text.encode("utf-8")


def extract(loc, out=None):
    try:
        t = _target(loc.game_dir)
        _check_pair(t)
        rows, index, en, _ = _read(Path(t.source()).read_bytes())
        folder = Path(out or loc.source)
        folder.mkdir(parents=True, exist_ok=True)
        ru = rows[0].index("russian") if "russian" in rows[0] else None
        for name, col in (("en", en), ("ru", ru)):
            data = {k: row[col] for k, row in index.items()} if col is not None else {}
            with (folder / f"{name}.json").open("w", encoding="utf-8", newline="\n") as f:
                json.dump({TABLE: data}, f, ensure_ascii=False, indent=1)
        with (folder / "meta.json").open("w", encoding="utf-8", newline="\n") as f:
            json.dump({"steam_buildid": loc.steam_buildid(), "source": "game"}, f)
    except (OSError, ValueError, csv.Error) as exc:
        raise SystemExit(f"7 Days to Die: {exc}. {VERIFY}") from exc


def payload(loc):
    hashes = {r["key"]: r["src_hash"] for r in tables.load_repo(loc)[TABLE] if r["bel"]}
    return {SECTION: {}, "src_hash": {TABLE: hashes}}


def _render(raw, p):
    rows, index, en, eol = _read(raw)
    words = p["strings"][TABLE]
    hashes = p["src_hash"][TABLE]
    done = 0
    for key, value in words.items():
        row = index.get(key)
        if row is None or hashes.get(key) != tables.src_hash(row[en]):
            continue
        if not isinstance(value, str) or not value or any(c in value for c in "\0\r\n"):
            raise ValueError("недапушчальны тэкст у перакладзе")
        row[en] = value
        done += 1
    if not done:
        raise ValueError("ніводны радок не супаў. Выдаліце асобны пераклад, калі ён усталяваны")
    return _encode(raw, rows, eol), rows, {"strings": done, "stale": len(words) - done}


def _snapshot(t):
    """Заўважыць замену файла Steam падчас падрыхтоўкі перакладу."""
    result = {}
    for name in (t.path, t.orig, t.mark):
        path = Path(name)
        if path.exists():
            s = path.stat()
            result[path] = (s.st_ino, s.st_size, s.st_mtime_ns)
    return result


def _unchanged(t, before):
    if _snapshot(t) != before:
        raise ValueError("файлы змяніліся падчас падрыхтоўкі. Паўтарыце аперацыю")


def apply(game_dir, p, out=None, log=print):
    try:
        t = _target(game_dir)
        dest = _target(out) if out else t
        before = _snapshot(t)
        preview = _snapshot(dest) if out else None
        _check_pair(t)
        if out and Path(dest.path).resolve() == Path(t.path).resolve():
            raise ValueError("папка для праверкі супадае з гульнёй")
        raw = Path(t.source()).read_bytes()
        result, expected, stats = _render(raw, p)
        _unchanged(t, before)

        def write(base, tmp):
            # Да выкліку write ядро ўжо магло стварыць .orig і .bel.
            current = _snapshot(t)
            if current.get(Path(t.path)) != before.get(Path(t.path)) or Path(base).read_bytes() != raw:
                raise ValueError("змянілася зыходная табліца. Паўтарыце аперацыю")
            staged = Path(tmp)
            staged.write_bytes(result)
            data = staged.read_bytes()
            if data != result or _read(data)[0] != expected:
                raise ValueError("не супала кантрольнае чытанне CSV")
            _unchanged(t, current)

        if out:
            folder = Path(dest.path).parent
            folder.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=folder, prefix=".belloc-") as tmp:
                staged = Path(tmp, FILE[-1])
                write(t.source(), staged)
                _unchanged(dest, preview)
                os.replace(staged, dest.path)
        else:
            write_to(t, None, write)
        log(f"7 Days to Die: заменена {stats['strings']}, прапушчана {stats['stale']}.")
        return stats
    except (OSError, ValueError, KeyError, TypeError, csv.Error) as exc:
        raise SystemExit(f"7 Days to Die: {exc}. {VERIFY}") from exc


def installed(game_dir, p):
    try:
        t = _target(game_dir)
        _check_pair(t)
        return t.has_backup() and t.ours()
    except (OSError, ValueError):
        return False


def restore(game_dir, p, log=print):
    try:
        t = _target(game_dir)
        before = _snapshot(t)
        _check_pair(t)
        if not os.path.exists(t.mark):
            log("7 Days to Die: пераклад не ўсталяваны.")
            return
        # Не адкідаць копію, калі замест абнаўлення Steam застаўся абрэзаны CSV.
        _read(Path(t.source()).read_bytes())
        _unchanged(t, before)
        log(f"7 Days to Die: {t.restore()}.")
    except (OSError, ValueError, csv.Error) as exc:
        raise SystemExit(f"7 Days to Die: {exc}. {VERIFY}") from exc
