"""Checks the documentation index and its local links in a repository checkout."""

from pathlib import Path
import re
import unittest
from urllib.parse import urlsplit


DOCS = Path(__file__).resolve().parents[3] / "docs"
INDEX = DOCS / "README.md"


@unittest.skipUnless(INDEX.is_file(), "Documentation is only available in the repository checkout.")
class TestDocumentation(unittest.TestCase):
    """Checks that readers can reach each tool and return to the index."""

    def test_tool_index(self):
        """Checks that the index lists every tool page and every page links back."""
        index = INDEX.read_text(encoding="utf-8")
        pages = sorted((DOCS / "tools").glob("*.md"))
        self.assertTrue(pages)
        for page in pages:
            with self.subTest(page=page.name):
                self.assertIn(f"](tools/{page.name})", index)
                content = page.read_text(encoding="utf-8")
                self.assertIn("](../README.md#tool-documentation)", content)
                self.assertRegex(content, r'!\[.*?\]\(|<img\s')

    def test_local_links(self):
        """Checks Markdown and HTML links, images, and section references."""
        for page in [INDEX, *sorted((DOCS / "tools").glob("*.md"))]:
            content = page.read_text(encoding="utf-8")
            for link in re.findall(r'(?:\]\(|(?:src|href)=")([^")]+)', content):
                url = urlsplit(link)
                if url.scheme or url.netloc:
                    continue
                with self.subTest(page=page.name, link=link):
                    target = page.parent / url.path if url.path else page
                    self.assertTrue(target.is_file(), f"Missing file {target}")
                    if url.fragment:
                        text = target.read_text(encoding="utf-8")
                        headings = re.findall(r"^#+ (.+)$", text, re.MULTILINE)
                        anchors = {heading.lower().replace(" ", "-") for heading in headings}
                        anchors.update(re.findall(r'<a name="([^"]+)"', text))
                        self.assertIn(url.fragment, anchors)
