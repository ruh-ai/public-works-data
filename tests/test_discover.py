import asyncio

import httpx

from pubworks.discover import Fetcher, discover, is_bid_feed, parse_feed
from pubworks.ingest import listing_rows

HOME = """<html><head>
<link rel="alternate" type="application/rss+xml" title="News" href="/RSSFeed.aspx?ModID=1&CID=All-newsflash.xml">
<script src="https://www.civicplus.com/x.js"></script></head><body>
<a href="/Bids.aspx">Bid Postings</a>
<a href="https://qcpi.questcdn.com/cdn/posting/?group=1">Plans on QuestCDN</a>
</body></html>"""

BIDS_RSS = b"""<?xml version="1.0"?><rss version="2.0"><channel><title>Springfield, WA - Bid Postings</title>
<item><title>Main St Overlay</title><link>https://city.example.gov/bids.aspx?bidID=12</link>
<guid>https://city.example.gov/bids.aspx?bidID=12</guid><pubDate>Tue, 08 Dec 2026 10:00:00 GMT</pubDate>
<description>Bids due 1/5/2027</description></item></channel></rss>"""

NEWS_RSS = b"""<?xml version="1.0"?><rss version="2.0"><channel><title>News Flash</title>
<item><title>Holiday hours</title><link>https://city.example.gov/news/1</link></item></channel></rss>"""


def handler(request: httpx.Request) -> httpx.Response:
    path = request.url.raw_path.decode()
    if request.url.host == "qcpi.questcdn.com":
        raise AssertionError("QuestCDN must never be fetched")
    if path == "/robots.txt":
        return httpx.Response(200, text="User-agent: *\nDisallow: /private\n")
    if path == "/":
        return httpx.Response(200, html=HOME)
    if path == "/Bids.aspx":
        return httpx.Response(200, html="<html><body>No feeds here</body></html>")
    if path.startswith("/RSSFeed.aspx?ModID=76"):
        return httpx.Response(200, content=BIDS_RSS, headers={"content-type": "application/rss+xml"})
    if path.startswith("/RSSFeed.aspx?ModID=1"):
        return httpx.Response(200, content=NEWS_RSS, headers={"content-type": "application/rss+xml"})
    return httpx.Response(404)


def run_discover():
    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler), follow_redirects=True) as c:
            return await discover(Fetcher(c), "https://city.example.gov/")
    return asyncio.run(go())


def test_finds_civicplus_bid_feed_and_ignores_news():
    d = run_discover()
    assert d.status == "ok"
    assert d.builder == "civicplus"
    assert [f.url for f in d.bid_feeds] == ["https://city.example.gov/RSSFeed.aspx?ModID=76&CID=All-0"]
    assert len(d.feeds) == 2  # news feed found but not marked as bids


def test_notes_questcdn_without_fetching_it():
    d = run_discover()
    assert d.platforms == ["questcdn"]


def test_bid_feed_classifier():
    assert is_bid_feed("https://x.gov/RSSFeed.aspx?ModID=76&CID=All-0", "Springfield, WA - Bid Postings")
    assert is_bid_feed("https://x.gov/feed", "Requests for Proposals")
    assert not is_bid_feed("https://x.gov/RSSFeed.aspx?ModID=1", "News Flash")
    # Seen live 2026-12-10: on many CivicPlus sites the ModID=76 address returns a site-wide "Pages" feed.
    assert not is_bid_feed("https://x.gov/RSSFeed.aspx?ModID=76&CID=All-0", "Naperville, IL - Pages")
    # Seen live 2026-12-10: WordPress comment feeds and event calendars aren't bid notices.
    assert not is_bid_feed("https://x.gov/rfp/feed/", "Comments on: RFP")
    assert not is_bid_feed("https://x.gov/purchasing/feed/", "Comments for Imperial County Purchasing Department")
    assert not is_bid_feed("https://x.gov/RSSFeed.aspx?ModID=58", "Nampa, ID - Calendar - Public Works Projects and Events")
    # No title: fall back to the address itself.
    assert is_bid_feed("https://x.gov/bids/rss", "")
    assert not is_bid_feed("https://x.gov/RSSFeed.aspx?ModID=76&CID=All-0", "")


def test_listing_rows_are_stable_for_dedup():
    parsed = parse_feed(BIDS_RSS)
    rows1 = listing_rows("https://city.example.gov/RSSFeed.aspx?ModID=76&CID=All-0", parsed)
    rows2 = listing_rows("https://city.example.gov/RSSFeed.aspx?ModID=76&CID=All-0", parse_feed(BIDS_RSS))
    assert len(rows1) == 1
    assert rows1[0]["external_id"] == "https://city.example.gov/bids.aspx?bidID=12"
    assert rows1[0]["title"] == "Main St Overlay"
    assert rows1[0]["published_at"].startswith("2026-12-08")
    assert rows1 == rows2  # same feed read twice -> same rows, so re-reading never creates duplicates
