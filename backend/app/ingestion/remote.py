"""Explicit, opt-in API adapters. Never put request URLs in audit metadata."""

import logging
import re
import time
from datetime import date, timedelta
from hashlib import sha256
from urllib.parse import quote

import httpx

from .satellite import SatelliteAdapter, SatelliteObservation
from .sources import SourceError, csv_rows, json_rows
from .validation import bbox


class Remote:
    mode = "api"
    filename = "remote"

    def __init__(self, config, transport=None):
        self.config = config
        self.transport = transport
        self.metadata = {}

    def fetch(self, url, params=None):
        if not url.startswith("https://"):
            raise SourceError("HTTPS required")
        # FIRMS places credentials in the URL path. Suppress transport request logs.
        for name in ("httpx", "httpcore"):
            logging.getLogger(name).setLevel(logging.WARNING)
        with httpx.Client(
            timeout=self.config.request_timeout, transport=self.transport
        ) as client:
            for attempt in range(self.config.retries + 1):
                delay = 2**attempt
                try:
                    response = client.get(url, params=params)
                    if response.status_code == 200:
                        return response.text
                    if response.status_code not in (429, 500, 502, 503, 504):
                        raise SourceError(f"Upstream HTTP {response.status_code}")
                    retry = response.headers.get("Retry-After", "")
                    if retry.isdigit():
                        delay = max(delay, int(retry))
                    elif retry:
                        raise SourceError("Retry later as requested by upstream")
                except httpx.HTTPError:
                    pass
                if attempt == self.config.retries or delay > 60:
                    break
                time.sleep(delay)
        raise SourceError("Upstream unavailable or rate limited. Retry later.")


class Firms(Remote, SatelliteAdapter):
    def __init__(self, config, product, area, start: date, days=1, transport=None):
        super().__init__(config, transport)
        if area != "world":
            bbox(area)
        if not re.fullmatch("[A-Z0-9_]+", product) or not 1 <= days <= 5:
            raise ValueError("Invalid product or day range")
        self.name = "nasa.firms." + product
        self.metadata = dict(
            product=product, area=area, start=start.isoformat(), days=days
        )

    def observations(self):
        key = self.config.firms_api_key.get_secret_value()
        if not key:
            raise SourceError("FIRMS_API_KEY is unset")
        m = self.metadata
        url = f"{self.config.firms_base_url.rstrip('/')}/{quote(key, safe='')}/{m['product']}/{m['area']}/{m['days']}/{m['start']}"
        for r in csv_rows(
            self.fetch(url).lstrip("\ufeff"),
            ["acq_date", "acq_time", "latitude", "longitude"],
        ):
            clock = (r.get("acq_time") or "").zfill(4)
            stamp = (
                f"{r['acq_date']}T{clock[:2]}:{clock[2:]}Z"
                if re.fullmatch(r"\d{4}", clock) and r.get("acq_time")
                else ""
            )
            identity = (
                "|".join(
                    str(r.get(k))
                    for k in ("latitude", "longitude", "satellite", "instrument")
                )
                + "|"
                + stamp
            )
            yield SatelliteObservation(
                detection_id=sha256(identity.encode()).hexdigest(),
                latitude=r.get("latitude"),
                longitude=r.get("longitude"),
                acquired_at=stamp,
                frp_mw=r.get("frp"),
                confidence=r.get("confidence"),
                satellite=r.get("satellite"),
                daynight=r.get("daynight"),
                raw=r,
            )


class Eonet(Remote):
    name = "nasa.eonet"

    def __init__(self, config, start: date, end: date, transport=None):
        super().__init__(config, transport)
        if end < start:
            raise ValueError("Reversed window")
        self.start = start
        self.end = end
        self.metadata = {"windows": []}

    def records(self):
        day = self.start
        while day <= self.end:
            end = min(day + timedelta(days=6), self.end)
            params = dict(start=day.isoformat(), end=end.isoformat(), status="all")
            meta = {}
            self.metadata["windows"].append(dict(query=params, document=meta))
            yield from json_rows(
                self.fetch(self.config.eonet_base_url.rstrip("/") + "/events", params),
                {"events": "event"},
                meta,
            )
            day = end + timedelta(days=1)
