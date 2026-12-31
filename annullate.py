#!/usr/bin/env python3
"""The tenders an authority has called off, read every night.

The nightly pull brings `tender` publications only. A procurement abandoned on simap therefore
stayed on the site as open, deadline and all, and went out in the alerts: on 29.12.2026 there
were six. simap's project-search lists the projects whose newest publication is an abandonment;
this reads the last twelve months of that list and writes dati/annullate.json:

    {"letto": "2026-12-31", "gare": {projectId: ["48904-02", "2026-12-08"]}}

A project counts only when every lot was called off. avvisi/rettifiche.py applies the list, and
only to a tender older than the notice: a tender published again after it is open.
The list is read whole every night, so a project that moves on leaves it. If simap does not
answer, or the list stops half way, the last complete one stays: better a day old than wrong.

    python3 annullate.py            # one polite run, one request at a time
"""
from __future__ import annotations

import datetime
import http.client
import json
import os
import pathlib
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

FILE = pathlib.Path(__file__).resolve().parent / "dati" / "annullate.json"
SEARCH = "https://www.simap.ch/api/publications/v2/project/project-search?"
UA = "auftragsregister.ch (+https://auftragsregister.ch)"
DAYS = 365
PAGE = 20
MAX_PAGES = 150         # about three times a normal year
PAUSE = 0.35            # seconds between two requests, as in lotti.py
BACKOFF = (2, 5, 15, 40)
SHRINK = 0.7            # a list that lost a third of itself overnight is not believed


def get(query: dict) -> dict:
    req = urllib.request.Request(SEARCH + urllib.parse.urlencode(query),
                                 headers={"User-Agent": UA, "Accept": "application/json"})
    for wait in (*BACKOFF, None):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except (OSError, http.client.HTTPException, ValueError) as exc:
            code = getattr(exc, "code", 0)
            if wait is None or (code and code != 429 and code < 500):
                raise
            time.sleep(wait)
    raise AssertionError


def read(today: datetime.date) -> dict:
    """The whole list, or an exception: never a part of it."""
    since = today - datetime.timedelta(days=DAYS)
    query = {"newestPubTypes": "abandonment", "newestPublicationFrom": since.isoformat(), "lang": "de"}
    found, marks, oldest = {}, set(), today.isoformat()
    while True:
        page = get(query)
        for p in page["projects"]:
            oldest = min(oldest, p["publicationDate"])
            lots = p.get("lots") or []
            if p["lotsType"] != "without" and not lots:
                continue        # in lots, but which ones were called off is not said
            if {x.get("pubType") for x in lots or [p]} == {"abandonment"}:
                found[p["id"]] = [p["publicationNumber"], p["publicationDate"]]
        if len(page["projects"]) < PAGE:
            break
        mark = (page.get("pagination") or {}).get("lastItem")
        if not mark or mark in marks or len(marks) >= MAX_PAGES:
            raise ValueError("list cut short")
        marks.add(mark)
        query["lastItem"] = mark
        time.sleep(PAUSE)
    if (datetime.date.fromisoformat(oldest) - since).days > 45:
        raise ValueError(f"list ends at {oldest}")
    return found


def main() -> int:
    today = datetime.date.today()
    try:
        old = json.loads(FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        old = {"letto": "", "gare": {}}
    try:
        found = read(today)
        if len(found) < SHRINK * len(old["gare"]):
            raise ValueError(f"{len(found)} instead of {len(old['gare'])}")
    except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError) as exc:
        print(f"gare annullate non lette ({type(exc).__name__}: {str(exc)[:80]}): resta l'elenco del {old['letto'] or 'mai'}")
        return 1
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps({"letto": today.isoformat(), "gare": found}, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, FILE)
    new = len(set(found) - set(old["gare"]))
    print(f"gare annullate: {len(found)} in dodici mesi, {new} nuove")
    return 0


if __name__ == "__main__":
    sys.exit(main())
