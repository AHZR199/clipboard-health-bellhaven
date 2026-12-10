"""These tests use representative HTML in memory. No credentials or network."""
import unittest
import json
from pathlib import Path
from html import escape
from unittest.mock import patch, Mock

from scraper import (BASE, DIRECTORY, parse_detail, scrape, public_fetcher,
                     parse_directory, parse_home, ScrapeError)


def detail(name="Bellhaven of Maplewood", address="210 Orchard Lane<br>Maplewood, OH 44280"):
    return f"""<h1>{name}</h1><dl><dt>Address</dt><dd>{address}</dd>
    <dt>Care offerings</dt><dd>Short-Term Rehabilitation &amp; Nursing</dd>
    <dt>Administrator</dt><dd>Practice Administrator 1</dd>
    <dt>Phone</dt><dd><a href="tel:2025550100">(202) 555-0100</a></dd></dl>"""


def fixture():
    pages = {BASE + "/": """<p>Today we proudly serve 35 communities and growing.</p>
    <a href="/communities">Our Communities</a>
    <a href="/communities/findlay">Bellhaven Meadows of Findlay</a>
    <a href="/communities/loc-1#hero">Featured</a>
    <a href="//example.org/communities/other">Do not follow</a>""",
    DIRECTORY + "/findlay": detail("Bellhaven Meadows of Findlay", "15 Main St<br>Findlay, OH 45840")}
    for n in [1, 2, 3]:
        page = f"Page {n} of 3 · 34 communities listed"
        for i in range(12*(n-1), min(n*12, 34)):
            page += f'<h3><a href="/communities/loc-{i}">Bellhaven location {i}</a></h3>'
            pages[DIRECTORY + f"/loc-{i}"] = detail(f"Bellhaven location {i}")
        page += '<a href="?page=1">1</a><a href="?page=2">2</a><a href="?page=3">3</a>'
        pages[DIRECTORY + (f"?page={n}" if n != 1 else "")] = page
    return pages


class TestDirectory(unittest.TestCase):
    def test_union_homepage_directory_pagination_fragment_dedup(self):
        pages = fixture()
        read = Mock(side_effect=pages.__getitem__)
        rows = scrape(read)
        self.assertEqual(len(rows), 35)
        self.assertEqual(rows[-1]["name"], "Bellhaven Meadows of Findlay")
        self.assertEqual(len({r["url"] for r in rows}), 35)
        self.assertEqual(read.call_count, 39)
        self.assertEqual(rows, scrape(pages.__getitem__))

    def test_reconstructed_pages_round_trip_known_locations(self):
        # Regression using the transcribed public data. These are generated DOM
        # examples, not a claim to have retained the live HTML.
        path = Path(__file__).resolve().parents[1] / "fixtures" / "locations.json"
        rows = json.loads(path.read_text(encoding="utf-8"))
        featured = [r for r in rows if r["name"] == "Bellhaven Meadows of Findlay"]
        directory = [r for r in rows if r not in featured]
        self.assertEqual((len(featured), len(directory)), (1, 34))
        pages = {BASE + "/": f'35 communities <a href="{featured[0]["url"]}">Findlay</a>'}
        for n in [1, 2, 3]:
            key = DIRECTORY if n == 1 else DIRECTORY + f"?page={n}"
            page = f"Page {n} of 3 · 34 communities listed"
            if n > 1:
                page += f'<a href="/communities?page={n-1}">Previous</a>'
            if n < 3:
                page += f'<a href="/communities?page={n+1}">Next</a>'
            for r in directory[(n-1)*12:n*12]:
                page += f'<a href="{r["url"]}">{escape(r["name"])}</a>'
            pages[key] = page
        for r in rows:
            badges = "".join(f"<span>{escape(x)}</span>" for x in r["care"].split(", "))
            pages[r["url"]] = f"""<h1>{escape(r["name"])}</h1>
                <dl><dt>Address</dt><dd>{escape(r["street"])}<br>
                {escape(r["city"])}, {r["state"]} {r["zip"]}</dd>
                <dt>Care offerings</dt><dd>{badges}</dd>
                <dt>Administrator</dt><dd>{escape(r["administrator"])}</dd>
                <dt>Phone</dt><dd>{escape(r["phone"])}</dd></dl>"""
        fields = ("name", "street", "city", "state", "zip", "care", "phone", "administrator")
        def by_url(items):
            return {r["url"]: tuple(r[k] for k in fields) for r in items}
        self.assertEqual(by_url(scrape(pages.__getitem__)), by_url(rows))

    def test_missing_findlay_aborts(self):
        pages = fixture()
        pages[BASE + "/"] = "35 communities"
        with self.assertRaisesRegex(ScrapeError, "Found 34"):
            scrape(pages.__getitem__)

    def test_completeness_checks(self):
        for before, after in [
            ("?page=3", "?page=2"),
            ("/loc-1\"", "/loc-0\""),
            ("34 communities listed", "30 communities listed"),
            ("Page 1 of 3", "Page 4 of 3"),
        ]:
            with self.subTest(before=before):
                pages = fixture()
                for key in [DIRECTORY, DIRECTORY + "?page=2", DIRECTORY + "?page=3"]:
                    pages[key] = pages[key].replace(before, after)
                with self.assertRaises(ScrapeError):
                    scrape(pages.__getitem__)

    def test_missing_total_aborts(self):
        with self.assertRaises(ScrapeError):
            parse_home("<p>Welcome</p>")
        with self.assertRaises(ScrapeError):
            parse_directory("Page 1 of 3")

    def test_changed_count_mid_run_aborts(self):
        pages = fixture()
        pages[DIRECTORY + "?page=2"] = pages[DIRECTORY + "?page=2"].replace("34", "33")
        with self.assertRaisesRegex(ScrapeError, "Inconsistent"):
            scrape(pages.__getitem__)

    def test_two_urls_same_location_aborts(self):
        pages = fixture()
        pages[DIRECTORY + "/loc-2"] = pages[DIRECTORY + "/loc-1"]
        with self.assertRaisesRegex(ScrapeError, "Multiple URLs"):
            scrape(pages.__getitem__)

    def test_bad_detail_aborts_entire_snapshot(self):
        pages = fixture()
        pages[DIRECTORY + "/loc-24"] = "<h1>Not found</h1>"
        with self.assertRaises(ScrapeError):
            scrape(pages.__getitem__)

    def test_foreign_origin_and_redirect_denied(self):
        with patch("requests.Session.get") as get, public_fetcher() as fetch:
            with self.assertRaises(ScrapeError):
                fetch(BASE + ".example.org/communities")
            get.assert_not_called()
            get.return_value = Mock(status_code=302)
            with self.assertRaises(ScrapeError):
                fetch(DIRECTORY)
            self.assertFalse(get.call_args.kwargs["allow_redirects"])


class TestDetail(unittest.TestCase):
    def test_fields(self):
        self.assertEqual(parse_detail(detail(), "demo"), {
            "name": "Bellhaven of Maplewood", "street": "210 Orchard Lane",
            "city": "Maplewood", "state": "OH", "zip": "44280",
            "care": "Short-Term Rehabilitation & Nursing",
            "phone": "(202) 555-0100", "administrator": "Practice Administrator 1", "url": "demo"})

    def test_address_variants(self):
        for address in ["230 Main Street, New Carlisle, OH 01234-5566",
                        "<span>230 Main Street</span><span>New Carlisle, oh 01234-5566</span>",
                        "230 Main Street <br/> New Carlisle, OH&nbsp;01234-5566"]:
            with self.subTest(address=address):
                row = parse_detail(detail(address=address), "demo")
                self.assertEqual((row["street"], row["city"], row["state"], row["zip"]),
                                 ("230 Main Street", "New Carlisle", "OH", "01234-5566"))

    def test_multiple_care_badges(self):
        for badges in ["<span>Assisted Living</span><span>Memory Support</span>",
                       "<ul><li>Assisted Living</li><li>Memory Support</li></ul>",
                       "Assisted Living</dd><dd>Memory Support"]:
            html = detail().replace("Short-Term Rehabilitation &amp; Nursing", badges)
            self.assertEqual(parse_detail(html, "demo")["care"],
                             "Assisted Living, Memory Support")

    def test_missing_required_fields(self):
        for html in [detail(name=""), detail(address="Main St"),
                     detail().replace("Care offerings", "Unknown")]:
            with self.assertRaises(ScrapeError):
                parse_detail(html, "demo")

    def test_no_administrator_or_phone(self):
        row = parse_detail(detail().split("<dt>Administrator")[0], "demo")
        self.assertEqual((row["phone"], row["administrator"]), ("", ""))


if __name__ == "__main__":
    unittest.main()
