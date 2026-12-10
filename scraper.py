"""Read Bellhaven's public site without credentials and reject partial snapshots.

Use scrape() for the live site, or scrape(fetch=pages.__getitem__) to replay
saved HTML. The injected function takes an absolute HTTPS URL and returns text.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from collections import deque
import re
from urllib.parse import urljoin, urlsplit, urlunsplit, parse_qs

from bs4 import BeautifulSoup
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

BASE = "https://analyst-assessment-production.up.railway.app"
DIRECTORY = BASE + "/communities"
MAX_PAGES = 100
MAX_DETAILS = 2000
WORKERS = 4


class ScrapeError(ValueError):
    """Website content could not be reconciled. Keep the previous snapshot."""


def clean(value):
    return " ".join(value.split())


def local_link(page, href):
    """Follow only public links on this exact origin. Ignore fragment IDs."""
    try:
        parts = urlsplit(urljoin(page, href))
    except ValueError:
        return None
    if (parts.scheme, parts.netloc) != ("https", urlsplit(BASE).netloc):
        return None
    return urlunsplit((parts.scheme, parts.netloc, parts.path.rstrip("/"),
                       parts.query, ""))


def find_links(soup, url):
    details, pages = {}, {}
    for a in soup.select("a[href]"):
        link = local_link(url, a["href"])
        if not link:
            continue
        parts = urlsplit(link)
        path = parts.path
        # The unnumbered directory is the canonical first page.
        if path == "/communities" and "page" in parse_qs(parts.query):
            number = parse_qs(parts.query)["page"][0]
            if not number.isdigit() or int(number) < 1:
                raise ScrapeError(f"Invalid page number at {url}")
            if int(number) > 1:
                pages[link] = None
        elif re.fullmatch(r"/communities/page/\d+", path):
            if not path.endswith("/1"):
                pages[link] = None
        elif re.fullmatch(r"/communities/[\w-]+", path):
            details[BASE + path] = None
    return list(details), list(pages)


def parse_home(html):
    soup = BeautifulSoup(html, "html.parser")
    text = clean(soup.get_text(" ", strip=True))
    count = re.search(r"\b(\d+)\s+communities\b", text, re.I)
    if not count:
        raise ScrapeError("Homepage community total missing. Cannot verify coverage.")
    return int(count[1]), find_links(soup, BASE + "/")[0]


def parse_directory(html, url=DIRECTORY):
    soup = BeautifulSoup(html, "html.parser")
    text = clean(soup.get_text(" ", strip=True))
    page = re.search(r"\bPage\s+(\d+)\s+of\s+(\d+)\b", text, re.I)
    count = re.search(r"\b(\d+)\s+communities\s+listed\b", text, re.I)
    if not page or not count:
        raise ScrapeError(f"Directory coverage information missing at {url}")
    details, pages = find_links(soup, url)
    if not details:
        raise ScrapeError(f"No community links at {url}")
    return int(page[1]), int(page[2]), int(count[1]), details, pages


def parse_detail(html, url):
    """Preserve site values and ZIP strings. Never infer an address from a slug."""
    soup = BeautifulSoup(html, "html.parser")
    heading = soup.find("h1")
    name = clean(heading.get_text(" ", strip=True)) if heading else ""
    fields = {}
    for dt in soup.find_all("dt"):
        dd = dt.find_next_sibling(["dd", "dt"])
        if dd and dd.name == "dd":
            label = clean(dt.get_text(" ", strip=True)).lower().rstrip(":")
            fields[label] = dd

    def value(*labels):
        for label in labels:
            if label in fields:
                return clean(fields[label].get_text(" ", strip=True))
        return ""

    def care_text():
        for label in ("care offerings", "care offered", "care", "services"):
            if label not in fields:
                continue
            dd = fields[label]
            care = []
            # The website uses adjacent badges on communities with two services.
            while dd and dd.name == "dd":
                tags = dd.select("li") or dd.select("span")
                if len(tags) > 1:
                    care.extend(clean(tag.get_text(" ", strip=True)) for tag in tags)
                else:
                    care.append(clean(dd.get_text(" ", strip=True)))
                dd = dd.find_next_sibling(["dt", "dd"])
            return ", ".join(dict.fromkeys(item for item in care if item))
        return ""

    # Address often uses <br>, but some templates use nested spans or a comma.
    node = fields.get("address") or soup.find("address")
    address = ""
    if node:
        for br in node.find_all("br"):
            br.replace_with("\n")
        address = "\n".join(clean(s) for s in node.stripped_strings if clean(s))
    if not address:
        address = value("street", "street address") + "\n" + (
            f"{value('city')}, {value('state')} {value('zip', 'zip code')}"
        )
    tail = re.fullmatch(
        r"(.+?)(?:\s*\n\s*|,\s*)([^,\n]+?),?\s+([A-Za-z]{2})\s+"
        r"(\d{5}(?:-\d{4})?)", address.strip(), re.S,
    )
    if not tail:
        raise ScrapeError(f"Cannot parse street, city, state and ZIP at {url}: {address!r}")
    street, city, state, zipcode = tail.groups()
    result = dict(name=name, street=clean(street).rstrip(","), city=clean(city),
                  state=state.upper(), zip=zipcode,
                  care=care_text(),
                  phone=value("phone", "telephone"),
                  administrator=value("administrator"), url=url)
    for key in ("name", "street", "city", "state", "zip", "care"):
        if not result[key]:
            raise ScrapeError(f"Missing {key} at {url}")
    return result


@contextmanager
def public_fetcher():
    """A bounded pool, GET-only retries, and no cross-origin redirects."""
    with requests.Session() as client:
        client.headers.update({"User-Agent": "Bellhaven-Reconciliation/1.0"})
        client.mount("https://", HTTPAdapter(max_retries=Retry(
            total=3, allowed_methods={"GET"}, backoff_factor=0.5,
            status_forcelist=(429, 500, 502, 503, 504),
        )))

        def fetch(url):
            if not url.startswith(BASE + "/"):
                raise ScrapeError("Unexpected website origin")
            try:
                r = client.get(url, timeout=(5, 20), allow_redirects=False)
                if r.status_code != 200:
                    raise ScrapeError(f"Expected 200 at {url}, got {r.status_code}")
                return r.content.decode("utf-8-sig")
            except (requests.RequestException, UnicodeError) as exc:
                raise ScrapeError(f"Could not read {url}: {exc}") from exc
        yield fetch


def scrape(fetch=None):
    """Fetch the union of directory and homepage links, or fail as one unit."""
    if fetch is None:
        with public_fetcher() as get:
            return scrape(get)
    expected, featured = parse_home(fetch(BASE + "/"))
    todo, visited, numbered, directory = deque([DIRECTORY]), set(), set(), {}
    totals = None
    while todo:
        url = todo.popleft()
        if url in visited:
            continue
        if len(visited) >= MAX_PAGES:
            raise ScrapeError("Directory pagination limit exceeded")
        visited.add(url)
        number, pages, count, details, links = parse_directory(fetch(url), url)
        if totals is None:
            totals = (pages, count)
        if totals != (pages, count) or not (1 <= number <= pages <= MAX_PAGES):
            raise ScrapeError(f"Inconsistent directory totals at {url}")
        numbered.add(number)
        directory.update(dict.fromkeys(details))
        todo.extend(links)
    if numbered != set(range(1, pages + 1)) or len(directory) != count:
        raise ScrapeError(f"Directory incomplete: {len(numbered)}/{pages} pages, "
                          f"{len(directory)}/{count} unique listings")
    urls = list(dict.fromkeys([*directory, *featured]))
    if len(urls) != expected or not 0 < expected <= MAX_DETAILS:
        raise ScrapeError(f"Homepage advertises {expected} communities. Found {len(urls)}.")
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        locations = list(pool.map(lambda u: parse_detail(fetch(u), u), urls))
    identities = {(r["name"].casefold(), r["street"].casefold(), r["zip"]) for r in locations}
    if len(identities) != expected:
        raise ScrapeError("Multiple URLs returned the same facility. Check site coverage.")
    return locations
