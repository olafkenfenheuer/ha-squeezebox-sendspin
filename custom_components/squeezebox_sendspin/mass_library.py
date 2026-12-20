"""Sender und Playlisten direkt aus Music Assistant lesen, fuer die Preset-Auswahl.

Rein optional: ohne Music-Assistant-Token funktionieren die Presets trotzdem, per
Dienst squeezebox_sendspin.set_preset; es fehlt dann nur die huebsche Auswahlliste.
Spricht das rohe Websocket-Protokoll von Music Assistant (ws://HOST:PORT/ws), nicht
die Home-Assistant-eigene API.
"""
from __future__ import annotations

import asyncio
import json
import logging

import websockets

_LOGGER = logging.getLogger(__name__)


class MassLibraryError(Exception):
    """Verbindung oder Anmeldung bei Music Assistant fehlgeschlagen."""


async def fetch_library(host: str, port: int, token: str) -> dict[str, str]:
    """{Anzeigename: Medien-URI} ueber Sender und favorisierte Playlisten."""
    items: dict[str, str] = {}
    try:
        async with websockets.connect(f"ws://{host}:{port}/ws", open_timeout=10, max_size=None) as ws:
            await asyncio.wait_for(ws.recv(), timeout=10)  # Begruessung

            async def call(command: str, **args):
                await ws.send(json.dumps({"message_id": command, "command": command, "args": args}))
                parts: list = []
                while True:
                    msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=15))
                    if msg.get("message_id") != command:
                        continue
                    if msg.get("error_code"):
                        raise MassLibraryError(msg.get("details") or msg["error_code"])
                    if msg.get("partial"):
                        parts += msg["result"]
                        continue
                    return (parts + msg["result"]) if parts else msg.get("result")

            await call("auth", token=token)
            for kind in ("radios", "playlists"):
                for entry in await call(f"music/{kind}/library_items", limit=500):
                    if kind == "playlists" and not entry.get("favorite"):
                        continue
                    name = entry.get("name")
                    uri = entry.get("uri")
                    if name and uri:
                        items.setdefault(name.strip(), uri)
    except (OSError, asyncio.TimeoutError, websockets.exceptions.WebSocketException) as err:
        raise MassLibraryError(str(err)) from err
    return items
