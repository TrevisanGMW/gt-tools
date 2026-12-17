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
                self.assertRegex(content, r'(?:!\[.*?\]\(|<img src=")\.\./media/')

    def test_tool_heading_icons(self):
        """Checks each heading against its direct index entry, excluding section links."""
        index = INDEX.read_text(encoding="utf-8")
        entries = re.findall(
            r'<img src="\.\./gt/ui/resources/icons/([^"/]+\.svg)" alt="" align="absmiddle" width="20" height="20"> '
            r'\[([^\]]+)\]\(tools/([^/)]+)\)',
            index,
        )
        self.assertEqual(index.count("](tools/"), len(entries))
        by_page = {link: (icon, title) for icon, title, link in entries if "#" not in link}
        for page in (DOCS / "tools").glob("*.md"):
            with self.subTest(page=page.name):
                self.assertIn(page.name, by_page)
                icon, title = by_page[page.name]
                expected = (
                    f'# <img src="../../gt/ui/resources/icons/{icon}" alt="" '
                    f'align="absmiddle" width="36" height="36"> {title}'
                )
                content = page.read_text(encoding="utf-8")
                self.assertEqual([expected], re.findall(r"^# .+$", content, re.MULTILINE))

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
                        headings = re.findall(r"^#+ (?:<img [^>]+> )?(.+)$", text, re.MULTILINE)
                        anchors = {heading.lower().replace(" ", "-") for heading in headings}
                        anchors.update(re.findall(r'<a name="([^"]+)"', text))
                        self.assertIn(url.fragment, anchors)
