"""SQL over HTTPS to the self-hosted Supabase (its Postgres port is closed to the outside).

Needs:
  PWD_STUDIO_QUERY_URL   the Studio pg-meta query endpoint (set locally; not stored in this public repo)
  Keychain items SUPABASE_MCP_USER / SUPABASE_MCP_PASSWORD (the dashboard login)

Everything this project writes lives in its own schema, `public_works`. Other schemas are never touched.
"""

from __future__ import annotations

import base64
import getpass
import json
import os
import subprocess
import time

import httpx

SCHEMA = "public_works"


def _keychain(name: str) -> str:
    out = subprocess.run(["security", "find-generic-password", "-a", getpass.getuser(), "-s", name, "-w"],
                         capture_output=True, text=True)
    if out.returncode != 0:
        raise RuntimeError(f"Keychain item {name} not found")
    return out.stdout.strip()


def literal(v) -> str:
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    s = v if isinstance(v, str) else json.dumps(v)
    s = s.replace("\x00", "")
    return "'" + s.replace("'", "''") + "'"


class Studio:
    def __init__(self, url: str | None = None):
        self.url = url or os.environ.get("PWD_STUDIO_QUERY_URL")
        if not self.url:
            raise RuntimeError("Set PWD_STUDIO_QUERY_URL (see README)")
        user, pw = _keychain("SUPABASE_MCP_USER"), _keychain("SUPABASE_MCP_PASSWORD")
        self.auth = "Basic " + base64.b64encode(f"{user}:{pw}".encode()).decode()
        self.client = httpx.Client(timeout=180)

    def sql(self, query: str):
        for attempt in range(1, 4):
            try:
                r = self.client.post(self.url, json={"query": query},
                                     headers={"Authorization": self.auth, "Content-Type": "application/json"})
            except httpx.HTTPError:
                if attempt == 3:
                    raise
                time.sleep(attempt)
                continue
            if r.is_success:
                return r.json()
            if 502 <= r.status_code <= 504 and attempt < 3:
                time.sleep(attempt)
                continue
            raise RuntimeError(r.text[:500])

    def upsert(self, table: str, rows: list[dict], conflict: str, update: list[str], batch: int = 300):
        if not rows:
            return
        cols = list(rows[0])
        for i in range(0, len(rows), batch):
            chunk = rows[i:i + batch]
            values = ",\n".join("(" + ",".join(literal(r[c]) for c in cols) + ")" for r in chunk)
            sets = ", ".join(f"{c} = excluded.{c}" for c in update) or None
            action = f"do update set {sets}" if sets else "do nothing"
            self.sql(f"insert into {SCHEMA}.{table} ({','.join(cols)}) values\n{values}\n"
                     f"on conflict ({conflict}) {action};")
