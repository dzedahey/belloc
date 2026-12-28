"""Лакальныя спасылкі і прыватныя шляхі ў README рэпазіторыя. Без сеткі."""
import re
import subprocess
import unittest
from pathlib import Path
from urllib.parse import unquote, urlsplit

from test_games import LOCAL_PATH

ROOT = Path(__file__).resolve().parents[1]
# Спасылкі і выявы Markdown, азначэнні спасылак, а таксама href і src у HTML.
LINK = re.compile(r'''(?:\]\(|^\s{0,3}\[[^\]\n]+\]:)[ \t]*(?:<([^>\n]+)>|([^\s)]+))'''
                  r'''|(?:href|src)=["']([^"']+)["']''', re.MULTILINE | re.IGNORECASE)


def broken_links(root, readme, text):
    for match in LINK.finditer(text):
        url = next(value for value in match.groups() if value)
        parts = urlsplit(url)
        if parts.scheme == "file":
            yield url
            continue
        if parts.scheme or parts.netloc or not parts.path:
            continue
        # Правяраем файл або папку. Якар унутры старонкі і параметры не частка шляху.
        path = unquote(parts.path)
        if "\\" in path or ":" in path or "\0" in path:
            yield url
            continue
        base = root if path.startswith("/") else readme.parent
        target = (base / path.lstrip("/")).resolve()
        if not target.is_relative_to(root) or not target.exists():
            yield url


class ReadmeTest(unittest.TestCase):
    def test_readmes(self):
        # У local/ могуць быць іншыя працоўныя дрэвы з уласнымі README.
        files = subprocess.check_output(["git", "ls-files", "-z", "--", "README.md", "*/README.md"],
                                        cwd=ROOT).decode("utf-8").split("\0")[:-1]
        self.assertIn("README.md", files)
        for name in files:
            with self.subTest(path=name):
                readme = ROOT / name
                self.assertFalse(readme.is_symlink())
                text = readme.read_text(encoding="utf-8")
                self.assertIsNone(LOCAL_PATH.search(text), "Лакальны шлях у README")
                self.assertEqual(list(broken_links(ROOT, readme, text)), [])
