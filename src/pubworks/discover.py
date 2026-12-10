"""Find bid RSS feeds (and bid pages / bid platforms) on an agency's official website.

For one website it:
  1. reads the homepage (and robots.txt; anything disallowed is skipped)
  2. spots the website builder (CivicPlus, Granicus…) and links to bid platforms (OpenGov, Bonfire, PlanetBids…)
  3. collects candidate feeds: <link rel=alternate> tags, feed links on the page, CivicPlus's standard bid feed
  4. keeps feeds that parse, and marks the ones that are about bids

QuestCDN and other platforms are only *noted* when the agency's own site links to them. We never fetch them.
"""

from __future__ import annotations

import re
import urllib.robotparser
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlparse

import feedparser
import httpx
from selectolax.lexbor import LexborHTMLParser as HTMLParser

UA = "RuhPublicWorksBot/0.1 (+https://github.com/ruh-ai/public-works-data; public bid notices)"

BID_WORDS = re.compile(
    r"\b(bids?|bidding|rfps?|rfqs?|rfi|solicitations?|procurement|purchasing|invitations? to bid|itb|tenders?"
    r"|requests? for (proposals?|qualifications|quotes?|bids?)|contracting opportunit|public works projects?)",
    re.I,
)
# Feed titles that mention bids but aren't bid notices: WordPress comment feeds, event calendars.
NOT_BIDS = re.compile(r"^\s*comments\b|\bcalendar\b", re.I)
FEED_WORDS = re.compile(r"(rss|atom|feed|\.xml\b)", re.I)

# Website builders, spotted from the homepage HTML.
BUILDERS = {
    "civicplus": re.compile(r"civicplus|/Bids\.aspx|/RSSFeed\.aspx|CivicSend|cp-Widget|AgendaCenter", re.I),
    "granicus": re.compile(r"granicus|govaccess|vision ?internet", re.I),
    "revize": re.compile(r"revize", re.I),
    "drupal": re.compile(r"drupal", re.I),
    "wordpress": re.compile(r"wp-content|wordpress", re.I),
}

# Bid platforms, spotted from links on the agency's own pages. Recorded only, never fetched.
PLATFORMS = {
    "opengov": re.compile(r"procurement\.opengov\.com", re.I),
    "bonfire": re.compile(r"bonfirehub\.com", re.I),
    "planetbids": re.compile(r"planetbids\.com", re.I),
    "questcdn": re.compile(r"questcdn\.com", re.I),
    "bidnet": re.compile(r"bidnetdirect\.com", re.I),
    "demandstar": re.compile(r"demandstar\.com", re.I),
    "bidexpress": re.compile(r"bidexpress\.com", re.I),
    "civcast": re.compile(r"civcastusa\.com", re.I),
    "periscope": re.compile(r"periscopeholdings\.com|bidsync\.com", re.I),
    "publicpurchase": re.compile(r"publicpurchase\.com", re.I),
    "bxwa": re.compile(r"bxwa\.com", re.I),
    "cal_eprocure": re.compile(r"caleprocure\.ca\.gov", re.I),
    "webs": re.compile(r"pr-webs-vendor\.des\.wa\.gov", re.I),
    "oregonbuys": re.compile(r"oregonbuys\.gov", re.I),
}

# Standard CivicPlus feed for the Bid Postings module (ModID 76).
CIVICPLUS_BID_FEED = "/RSSFeed.aspx?ModID=76&CID=All-0"


@dataclass
class Feed:
    url: str
    title: str
    is_bids: bool
    entries: int


@dataclass
class Discovery:
    website: str
    final_url: str = ""
    status: str = ""  # ok | unreachable | blocked_by_robots | http_<code>
    builder: str = ""
    platforms: list[str] = field(default_factory=list)
    bid_pages: list[str] = field(default_factory=list)
    feeds: list[Feed] = field(default_factory=list)

    @property
    def bid_feeds(self) -> list[Feed]:
        return [f for f in self.feeds if f.is_bids]


def detect_builder(html: str) -> str:
    for name, rx in BUILDERS.items():
        if rx.search(html):
            return name
    return ""


def detect_platforms(urls: list[str]) -> list[str]:
    return sorted({name for u in urls for name, rx in PLATFORMS.items() if rx.search(u)})


def page_links(html: str, base: str) -> list[tuple[str, str]]:
    """(absolute url, link text) for every <a href> on the page."""
    tree = HTMLParser(html)
    out = []
    for a in tree.css("a[href]"):
        href = (a.attributes.get("href") or "").strip()
        if not href or href.startswith(("mailto:", "tel:", "javascript:", "#")):
            continue
        out.append((urljoin(base, href), (a.text() or "").strip()))
    return out


def alternate_feeds(html: str, base: str) -> list[str]:
    tree = HTMLParser(html)
    out = []
    for link in tree.css("link[rel]"):
        rel = (link.attributes.get("rel") or "").lower()
        typ = (link.attributes.get("type") or "").lower()
        href = link.attributes.get("href")
        if "alternate" in rel and ("rss" in typ or "atom" in typ) and href:
            out.append(urljoin(base, href))
    return out


def candidate_feeds(html: str, base: str, builder: str) -> list[str]:
    cands = alternate_feeds(html, base)
    for url, text in page_links(html, base):
        if FEED_WORDS.search(url) and (BID_WORDS.search(url) or BID_WORDS.search(text) or "rss" in url.lower()):
            cands.append(url)
    if builder == "civicplus":
        cands.append(urljoin(base, CIVICPLUS_BID_FEED))
    host = urlparse(base).netloc
    seen, out = set(), []
    for c in cands:
        if urlparse(c).netloc.endswith(host.removeprefix("www.")) and c not in seen:  # stay on the agency's own site
            seen.add(c)
            out.append(c)
    return out[:12]


def find_bid_pages(html: str, base: str) -> list[str]:
    host = urlparse(base).netloc.removeprefix("www.")
    pages = []
    for url, text in page_links(html, base):
        if BID_WORDS.search(text) and urlparse(url).netloc.endswith(host) and url not in pages:
            pages.append(url)
    return pages[:5]


def is_bid_feed(url: str, title: str) -> bool:
    """A feed counts as bids only if its own title says so (or, with no title, its address does).

    The CivicPlus ModID=76 address alone is not proof: on many sites it returns a site-wide "Pages" feed.
    """
    if title and title.strip():
        if NOT_BIDS.search(title):
            return False
        return bool(BID_WORDS.search(title))
    path = urlparse(url).path + "?" + urlparse(url).query
    return bool(BID_WORDS.search(path.replace("ModID=76", "")))


def parse_feed(body: bytes) -> feedparser.FeedParserDict | None:
    parsed = feedparser.parse(body)
    if parsed.get("version") or parsed.entries:
        return parsed
    return None


class Fetcher:
    """Polite HTTP: one shared client, robots.txt respected, small timeouts."""

    def __init__(self, client: httpx.AsyncClient):
        self.client = client
        self.robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}

    async def allowed(self, url: str) -> bool:
        p = urlparse(url)
        root = f"{p.scheme}://{p.netloc}"
        if root not in self.robots:
            rp = urllib.robotparser.RobotFileParser()
            try:
                r = await self.client.get(root + "/robots.txt")
                rp.parse(r.text.splitlines() if r.status_code == 200 else [])
            except httpx.HTTPError:
                rp.parse([])
            self.robots[root] = rp
        rp = self.robots[root]
        return rp is None or rp.can_fetch(UA, url)

    async def get(self, url: str) -> httpx.Response | None:
        if not await self.allowed(url):
            return None
        return await self.client.get(url)


async def discover(fetcher: Fetcher, website: str) -> Discovery:
    d = Discovery(website=website)
    try:
        if not await fetcher.allowed(website):
            d.status = "blocked_by_robots"
            return d
        r = await fetcher.client.get(website)
    except (httpx.HTTPError, ValueError) as e:
        d.status = f"unreachable: {type(e).__name__}"
        return d
    if r.status_code >= 400:
        d.status = f"http_{r.status_code}"
        return d
    d.status = "ok"
    d.final_url = str(r.url)
    html = r.text
    d.builder = detect_builder(html)
    links = page_links(html, d.final_url)
    d.bid_pages = find_bid_pages(html, d.final_url)

    # Look one level deeper on the first bid page: that's where feeds and platform links usually are.
    extra_html = ""
    for page in d.bid_pages[:1]:
        try:
            pr = await fetcher.get(page)
            if pr is not None and pr.status_code < 400 and "html" in pr.headers.get("content-type", ""):
                extra_html = pr.text
                links += page_links(extra_html, str(pr.url))
        except httpx.HTTPError:
            pass
    d.platforms = detect_platforms([u for u, _ in links])

    cands = candidate_feeds(html, d.final_url, d.builder)
    if d.builder == "civicplus":
        # CivicPlus lists every feed the site offers on /rss.aspx; keep the bid-related ones.
        try:
            rr = await fetcher.get(urljoin(d.final_url, "/rss.aspx"))
            if rr is not None and rr.status_code < 400:
                for u, text in page_links(rr.text, str(rr.url)):
                    if "rssfeed.aspx" in u.lower() and BID_WORDS.search(text) and u not in cands:
                        cands.insert(0, u)
        except httpx.HTTPError:
            pass
    if extra_html:
        cands += [c for c in candidate_feeds(extra_html, d.final_url, "") if c not in cands]
    for url in cands:
        try:
            fr = await fetcher.get(url)
        except httpx.HTTPError:
            continue
        if fr is None or fr.status_code >= 400:
            continue
        parsed = parse_feed(fr.content)
        if parsed is None:
            continue
        title = parsed.feed.get("title", "")
        d.feeds.append(Feed(url=url, title=title, is_bids=is_bid_feed(url, title), entries=len(parsed.entries)))
    return d
