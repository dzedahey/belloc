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
