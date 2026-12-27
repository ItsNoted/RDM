"""Regression coverage for cataloged direct publisher archives."""
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, Mock

from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import publisher_profiles


class ProfileTests(unittest.TestCase):
    def parse(self, url, body, nested=None):
        issue = Mock()
        fetch = MagicMock(side_effect=AssertionError("unexpected page fetch"))
        html = Mock()
        if nested:
            response = Mock(url=nested[0])
            fetch.side_effect = None
            fetch.return_value.__enter__.return_value = response
            html.return_value = BeautifulSoup("<body>" + nested[1] + "</body>", "html.parser")
        count = publisher_profiles.scan(
            url, BeautifulSoup("<body>" + body + "</body>", "html.parser"), url, fetch, html, issue,
            lambda title: title, 1, publisher_profiles.SOURCES[url]["name"],
        )
        self.assertEqual(count, issue.call_count)
        return [call.args for call in issue.call_args_list], fetch

    def test_outdoor_adds_only_the_linked_current_archive_and_trims_pdf_spaces(self):
        url = "https://iwla.org/outdoor-america-archives/"
        next_url = "https://iwla.org/outdoor-america-magazine/"
        rows, fetch = self.parse(url, f"""
            <a href="/wp-content/uploads/2024/12/IWLA_2023_3_9.27_v3_low-FINAL.pdf%20">
                Outdoor America 2023 – Issue 3</a>
            <a href="{next_url}">Current issues</a><a href="/whatever/">Other page</a>
            <a href="/wp-content/uploads/advertising.pdf">Read more</a>
            <a href="//other.example/wp-content/uploads/issue.pdf">Outdoor America 2023 - Issue 4</a>
            """, (next_url, """<a href="/wp-content/uploads/IWLA_2026_OA_Issue4_web.pdf">
            Outdoor America 2026 - Issue 4</a>"""))
        fetch.assert_called_once_with(next_url)
        self.assertEqual([row[2] for row in rows], ["2023 Issue 3", "2026 Issue 4"])
        self.assertTrue(rows[0][4].endswith("9.27_v3_low-FINAL.pdf"))

    def test_loc_includes_exact_nonstandard_issue(self):
        rows, fetch = self.parse("https://www.loc.gov/lcm/", """
            <a href="pdf/LCM_MayJune_2023_web.pdf">Download print edition</a>
            <a href="pdf/LCM_Junk_2023_web.pdf">Download print edition</a>
            """)
        fetch.assert_not_called()
        self.assertEqual([row[2] for row in rows], ["May/June 2023"])

    def test_adventure_uses_exact_direct_archive_and_preserves_partial_dates(self):
        rows, fetch = self.parse("https://www.pulpmags.org/content/view/issues/adventure.html", """
            <a href="../../../collections/pdf/adv19110200.pdf">PDF</a>
            <a href="../../../collections/pdf/adv19180403.pdf">PDF</a>
            <a href="/elsewhere/adv19180404.pdf">PDF</a>
            <a href="//other.example/collections/pdf/adv19180405.pdf">PDF</a>
            """)
        fetch.assert_not_called()
        self.assertEqual([row[2] for row in rows], ["1911-02", "1918-04-03"])

    def test_turning_journal_rollover_follows_linked_year_and_uses_archive_year(self):
        url = "https://montgomerycountywoodturners.org/newsletters/"
        archive = "https://montgomerycountywoodturners.org/2026-newsletters/"
        rows, fetch = self.parse(url, '<a href="/2026-newsletters/">2026</a><a href="/members/">Members only</a>',
            (archive, '<a href="/wp-content/uploads/2027/01/December-2026.pdf">Dec</a>'
                      '<a href="https://example.com/2026-12.pdf">Dec</a>'))
        fetch.assert_called_once_with(archive)
        self.assertEqual([r[2] for r in rows], ["December 2026"])
