"""Das neueste Release auf GitHub: Tag und Link.

Fuer die Update-Anzeige (update.py) und zum Ablegen auf dem Radio beim Installieren
(installer.py). Ein gemeinsamer, kurzlebiger Cache reicht fuer alle Radios zusammen -
keine eigene Abfrage je Radio noetig.
"""
from __future__ import annotations

import logging
import time

import aiohttp

from .const import RELEASE_API

_LOGGER = logging.getLogger(__name__)
_TTL = 3600  # Sekunden

_cache: tuple[float, str, str] | None = None  # (geholt_um, tag, html_url)


async def fetch_latest_release(session: aiohttp.ClientSession) -> tuple[str, str]:
    """(tag, html_url) des neuesten Release; bei einem Fehler ("", "")."""
    global _cache
    if _cache and time.monotonic() - _cache[0] < _TTL:
        return _cache[1], _cache[2]
    try:
        async with session.get(RELEASE_API, timeout=aiohttp.ClientTimeout(total=20)) as r:
            r.raise_for_status()
            data = await r.json(content_type=None)
        tag = data.get("tag_name", "")
        url = data.get("html_url", "")
    except (aiohttp.ClientError, ValueError) as err:
        _LOGGER.warning("Release-Infos von GitHub nicht abrufbar: %s", err)
        return "", ""
    _cache = (time.monotonic(), tag, url)
    return tag, url
