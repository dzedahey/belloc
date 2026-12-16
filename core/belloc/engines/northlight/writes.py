# SPDX-License-Identifier: GPL-3.0-or-later
"""Здымкі стану і адкат групы файлаў Northlight."""
from contextlib import contextmanager
import os
import shutil
import tempfile


def file_state(targets):
    snapshot = {}
    for target in targets:
        for path in (target.path, target.orig, target.mark):
            try:
                info = os.stat(path)
                snapshot[path] = info.st_size, info.st_mtime_ns
            except FileNotFoundError:
                snapshot[path] = None
    return snapshot


@contextmanager
def transaction(targets):
    """Адкаціць збой запісу: файлы і службовыя меткі разам."""
    with tempfile.TemporaryDirectory(prefix="belloc-northlight-rollback-") as temp:
        snapshot = []
        for i, target in enumerate(targets):
            for j, path in enumerate((target.path, target.orig, target.mark)):
                backup = os.path.join(temp, f"{i}-{j}")
                exists = os.path.exists(path)
                if exists:
                    shutil.copyfile(path, backup)
                snapshot.append((path, backup, exists))
        try:
            yield
        except Exception:
            for path, backup, exists in snapshot:
                if exists:
                    shutil.copyfile(backup, path)
                elif os.path.exists(path):
                    os.remove(path)
            raise


def recover(pair, graphics=()):
    """Прыбраць сляды абарванай усталёўкі: .orig без .bel або blob заставак без .bel."""
    try:
        for group in (pair, graphics[:1]):
            kept = [t for t in group if os.path.exists(t.orig)]
            if all(os.path.exists(t.mark) for t in kept):
                continue
            for target in kept:
                shutil.copyfile(target.orig, target.path)
            for target in kept:
                if os.path.exists(target.mark):
                    os.remove(target.mark)
            for target in kept:
                os.remove(target.orig)
        if graphics:
            toc, overlay = graphics
            # blob пішацца апошнім, таму з меткай TOC і без сваёй ён дакладна наш
            if os.path.exists(toc.mark) and os.path.exists(overlay.path) and not os.path.exists(overlay.mark):
                os.remove(overlay.path)
    except OSError as exc:
        raise SystemExit(f"Northlight: не ўдалося вярнуць файлы пасля абарванай усталёўкі. {exc}") from exc
