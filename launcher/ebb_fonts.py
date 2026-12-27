"""Дадатковы плагін Esoteric Ebb для Windows x64. Каталог задае версію
і хэш пакета. Шляхі, склад і версію загрузчыка вызначае толькі лаўнчар.
"""
from __future__ import annotations

import hashlib
import io
import json
import shutil
import sys
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path

from belloc import catalog
from belloc.install import paths

import games

GAME = "esoteric-ebb"
WINDOWS = sys.platform == "win32"
EXE = "Esoteric Ebb.exe"
PLUGIN = "BepInEx/plugins/BelarusianFonts"
MARK = "belloc-fonts.json"
FILES = {"EsotericEbb.BelarusianFonts.dll", "LICENSES.txt"} | {
    f"fonts/{family}-{style}.ttf" for family in ("Jost", "Literata")
    for style in ("Regular", "Bold", "Italic", "BoldItalic")}
LOADER = "BepInEx-794.zip"
LOADER_SHA = "0db23e255f957d8c8e1eb5fa4c3a02487b14b9440eb2864abf30e9ec76ca1f60"
ROOTS = ("dotnet", "BepInEx", "doorstop_config.ini", "winhttp.dll")
INSTALL, REMOVE = "install_fonts", "remove_fonts"
ACTIONS = (INSTALL, REMOVE)


@dataclass(frozen=True)
class Status:
    installed: str = ""
    available: str = ""
    problem: str = ""

    @property
    def can_install(self):
        return bool(self.available and not self.problem and catalog.newer(self.available, self.installed))

    def confirmation(self, action):
        if action == INSTALL and self.can_install:
            return (f"Усталяваць шрыфты {self.available} для Esoteric Ebb?\n\n"
                    "Плагін і загрузчык BepInEx 794 будуць запускацца разам з гульнёй. "
                    "Пасля выдалення шрыфтоў загрузчык застанецца ў гульні для іншых модаў.")
        if action == REMOVE and self.installed:
            return "Выдаліць плагін шрыфтоў з Esoteric Ebb? Пераклад і BepInEx застануцца ў гульні."
        return None


def valid_version(v):
    return isinstance(v, str) and len(v) <= 32 and bool(catalog.VERSION_RE.fullmatch(v))


def package_url(version):
    tag = f"{GAME}-fonts-v{version}"
    return f"{catalog.RELEASES}/download/{tag}/{tag}.zip"


def offer(entry):
    """Толькі асобны пакет нашага рэлізу з падпісанага каталога."""
    info = entry.get("fonts")
    if isinstance(info, dict) and valid_version(info.get("version")):
        pkg = info.get("package")
        if (isinstance(pkg, dict) and pkg.get("url") == package_url(info["version"])
                and isinstance(pkg.get("sha256"), str) and catalog.SHA_RE.fullmatch(pkg["sha256"])
                and type(pkg.get("size")) is int and 0 < pkg["size"] <= catalog.MAX_PACKAGE):
            return info
    return None


def target(root: Path, rel: str) -> Path:
    """Нават унутры гульні не ідзём праз сімвалічныя спасылкі і junction."""
    path = root
    for part in rel.split("/"):
        path = Path(paths.inside(str(path), paths.name(part)))
        if path.is_symlink() or path.is_junction():
            raise SystemExit("У папцы шрыфтоў або BepInEx ёсць спасылка. Файлы пакінутыя без змен.")
    return path


def installed_version(folder):
    try:
        mark = target(folder, MARK)
        if mark.stat().st_size <= 4096:
            version = json.loads(mark.read_text(encoding="utf-8"))["version"]
            if valid_version(version):
                return version
    except (OSError, ValueError, TypeError, KeyError):
        pass
    raise SystemExit("Плагін усталяваны ўручную або метка пашкоджана. Лаўнчар не будзе яго замяняць.")


def status(row: dict | None) -> Status | None:
    if not WINDOWS or not row or row["id"] != GAME:
        return None
    info = offer(row["entry"])
    try:
        folder = target(Path(row["dir"]), PLUGIN)
        installed = installed_version(folder) if folder.exists() else ""
    except (SystemExit, OSError) as exc:
        return Status(problem=str(exc)) if info else None
    # Без пакета ў каталогу блок шрыфтоў бачны толькі для выдалення ўжо ўсталяванага.
    if not info and not installed:
        return None
    return Status(installed, info["version"] if info else "")


def manifest(folder, version):
    return {"version": version, "files": {key: catalog.sha256(target(folder, key)) for key in sorted(FILES)}}


def check_owned(folder, version):
    """З меткі не бяром шляхоў. Пры любым староннім файле захоўваем усю папку."""
    try:
        fonts = target(folder, "fonts")
        keys = {p.name for p in folder.iterdir()} - {"fonts", MARK}
        keys.update("fonts/" + p.name for p in fonts.iterdir())
        if keys == FILES and json.loads(target(folder, MARK).read_text(encoding="utf-8")) == manifest(folder, version):
            return
    except (OSError, ValueError):
        pass
    raise SystemExit("Склад або змесціва папкі BelarusianFonts змяніліся. Праверце яе ўручную.")


def unpack(blob: bytes, stage: Path, version: str):
    """Запісваем толькі вядомыя файлы ў новую папку. Загрузчык правяраем асобна."""
    folder = target(stage, PLUGIN)
    (folder / "fonts").mkdir(parents=True)
    with zipfile.ZipFile(io.BytesIO(blob)) as archive:
        members = archive.infolist()
        if (len(members) != len(FILES) + 1 or set(archive.namelist()) != FILES | {LOADER}
                or sum(m.file_size for m in members) > catalog.MAX_PACKAGE):
            raise SystemExit("Няправільны склад пакета шрыфтоў.")
        runtime = archive.read(LOADER)
        if hashlib.sha256(runtime).hexdigest() != LOADER_SHA:
            raise SystemExit("Чакалася зборка 794 BepInEx для Windows x64.")
        for key in FILES:
            target(folder, key).write_bytes(archive.read(key))
    (folder / MARK).write_text(json.dumps(manifest(folder, version)), encoding="utf-8", newline="\n")
    (stage / "BepInEx/patchers").mkdir()
    with zipfile.ZipFile(io.BytesIO(runtime)) as loader:
        for member in loader.infolist():
            key = member.filename
            if member.is_dir() or key.split("/")[0] not in ROOTS:
                continue
            path = target(stage, key)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(loader.read(member))


def shared_loader(root, stage):
    """Або чыстая гульня, або ўжо ёсць усе файлы той самай зборкі."""
    if not any(target(root, key).exists() for key in ROOTS):
        return False
    for path in stage.rglob("*"):
        key = path.relative_to(stage).as_posix()
        if path.is_file() and not key.startswith(PLUGIN + "/"):
            existing = target(root, key)
            if not existing.is_file() or catalog.sha256(existing) != catalog.sha256(path):
                raise SystemExit("Знойдзены іншы або няпоўны BepInEx. Лаўнчар не будзе яго замяняць.")
    return True


def check_game(row):
    if games.game_running(EXE, row["dir"], row["appid"]):
        raise games.Busy("Зачыніце Esoteric Ebb і паспрабуйце нанова.")


def apply(row, operation, progress):
    """Асобная ад перакладу аперацыя. Агульны BepInEx не выдаляем."""
    current = status(row)
    if not current or current.problem or operation not in ACTIONS:
        raise SystemExit((current and current.problem) or "Шрыфты для гэтай гульні недаступныя.")
    root = Path(row["dir"])
    if not target(root, EXE).is_file() or not target(root, "GameAssembly.dll").is_file():
        raise SystemExit("Праверце папку Esoteric Ebb для Windows.")
    check_game(row)
    folder = target(root, PLUGIN)
    if operation == REMOVE:
        if not current.installed:
            raise SystemExit("Шрыфты не ўсталяваныя.")
        progress("Выдаленне шрыфтоў", None)
        check_owned(folder, current.installed)
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            folder.rename(Path(tmp) / "removed")
        return
    if not current.can_install:
        raise SystemExit("Няма новай версіі шрыфтоў.")
    info = offer(row["entry"])
    pkg = info["package"]
    last = -1

    def received(size):
        nonlocal last
        percent = min(100, size * 100 // pkg["size"])
        if percent != last:
            progress("Спампоўванне шрыфтоў", percent)
            last = percent

    received(0)
    with tempfile.TemporaryDirectory() as cache:
        archive = catalog.download(info, cache, progress=received)
        blob = Path(archive).read_bytes()
    if len(blob) != pkg["size"] or hashlib.sha256(blob).hexdigest() != pkg["sha256"]:
        raise SystemExit("Пакет шрыфтоў пашкоджаны.")
    progress("Праверка шрыфтоў", None)
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        stage = Path(tmp)
        unpack(blob, stage, current.available)
        shared = shared_loader(root, stage)
        check_game(row)
        progress("Усталёўка шрыфтоў", None)
        if current.installed:
            check_owned(folder, current.installed)
        if shared:
            replace_plugin(root, stage, folder, current.installed)
        else:
            install_clean(root, stage)


def replace_plugin(root, stage, folder, installed):
    """Рэзервовая копія па-за часовай папкай застанецца і пры памылцы адкату."""
    new = target(stage, PLUGIN)
    folder.parent.mkdir(exist_ok=True)
    old = target(root, ".belloc-fonts-backup")
    if old.exists():
        raise SystemExit("Засталася рэзервовая копія .belloc-fonts-backup. Праверце яе перад усталёўкай.")
    if installed:
        folder.rename(old)
    try:
        new.rename(folder)
    except OSError:
        if installed:
            old.rename(folder)
        raise
    if installed:
        shutil.rmtree(old)


def install_clean(root, stage):
    # На Windows rename не замяняе наяўны файл. Загрузчык актывуем апошнім.
    moved = []
    try:
        for key in ROOTS:
            (stage / key).rename(root / key)
            moved.append(key)
    except OSError:
        for key in reversed(moved):
            (root / key).rename(stage / key)
        raise
