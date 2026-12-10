"""Download free documents, store by content hash, extract text (PDF via PyMuPDF). Paid/login docs are skipped."""
from __future__ import annotations

import logging

import pymupdf

from . import config, db
from .fetch import Fetcher, store_blob

log = logging.getLogger("pworks.documents")


def extract_text(content: bytes, filename: str | None) -> str | None:
    name = (filename or "").lower()
    if content[:4] == b"%PDF" or name.endswith(".pdf"):
        try:
            with pymupdf.open(stream=content, filetype="pdf") as doc:
                return "\n".join(page.get_text() for page in doc)
        except Exception as e:  # noqa: BLE001
            log.warning("pdf text failed %s: %s", filename, e)
            return None
    if name.endswith((".txt", ".csv", ".htm", ".html")):
        return content.decode("utf-8", errors="replace")
    return None


def process(limit: int = 50) -> dict:
    done = failed = 0
    with db.connect() as conn, Fetcher(conn=None) as http:
        rows = conn.execute(
            """SELECT d.id, d.url, d.filename FROM document d JOIN project p ON p.id = d.project_id
               WHERE d.fetched_at IS NULL AND NOT d.requires_login AND p.status = 'open'
               ORDER BY p.bid_due_at NULLS LAST LIMIT %s""",
            (limit,),
        ).fetchall()
        for r in rows:
            try:
                resp = http.get(r["url"], snapshot=False)
                if resp.status != 200 or len(resp.content) > config.DOC_MAX_BYTES:
                    raise RuntimeError(f"status {resp.status}, {len(resp.content)} bytes")
                ctype = resp.headers.get("content-type", "")
                if "text/html" in ctype and not (r["filename"] or "").lower().endswith((".htm", ".html")):
                    raise RuntimeError("got an HTML page (probably a login or landing page), not a file")
                key = store_blob(resp.content, "docs")
                text = extract_text(resp.content, r["filename"])
                conn.execute(
                    """UPDATE document SET fetched_at = now(), content_hash = %s, storage_key = %s, size_bytes = %s,
                           text_chars = %s, fetch_error = NULL WHERE id = %s""",
                    (resp.content_hash, key, len(resp.content), len(text) if text else None, r["id"]),
                )
                if text:
                    store_blob(text.encode(), "doctext")
                done += 1
            except Exception as e:  # noqa: BLE001
                conn.execute("UPDATE document SET fetched_at = now(), fetch_error = %s WHERE id = %s", (str(e)[:500], r["id"]))
                failed += 1
            conn.commit()
    return {"downloaded": done, "failed": failed}
