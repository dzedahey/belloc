"""Зборка асобнага ZIP шрыфтоў Esoteric Ebb з падрыхтаваных файлаў выпуску."""
import argparse
import json
import zipfile
from pathlib import Path

import ebb_fonts as fonts
from belloc import catalog


def build(folder: Path, version: str, dest: Path):
    if not fonts.valid_version(version):
        raise SystemExit("Няправільная версія шрыфтоў.")
    sources = {key: fonts.target(folder, key) for key in sorted(fonts.FILES | {fonts.LOADER})}
    for key, path in sources.items():
        if not path.is_file() or not path.stat().st_size:
            raise SystemExit(f"Няма файла або ён пусты: {key}")
    if catalog.sha256(sources[fonts.LOADER]) != fonts.LOADER_SHA:
        raise SystemExit("Праверце зборку BepInEx.")
    url = fonts.package_url(version)
    dest.mkdir(parents=True, exist_ok=True)
    path = dest / url.rsplit("/", 1)[1]
    with zipfile.ZipFile(path, "x") as archive:
        for key, source in sources.items():
            archive.writestr(zipfile.ZipInfo(key), source.read_bytes(), compress_type=zipfile.ZIP_DEFLATED)
    entry = {"fonts": {"version": version, "package": {
        "url": url, "size": path.stat().st_size, "sha256": catalog.sha256(path)}}}
    if not fonts.offer(entry):
        raise SystemExit("Завялікі пакет шрыфтоў.")
    return entry


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("version")
    parser.add_argument("dest", type=Path)
    args = parser.parse_args()
    print(json.dumps(build(args.folder, args.version, args.dest), indent=2))
