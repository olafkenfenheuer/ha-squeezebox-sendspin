"""Sender- und Playlisten-Liste fuer die Presets: ueber Home Assistants eigenen Medienbrowser.

Kein eigener Music-Assistant-Token noetig: das laeuft ueber dieselbe media_player-Entitaet,
die das Radio ohnehin schon in Home Assistant hat (media_player.browse_media).
"""
from __future__ import annotations

from homeassistant.components.media_player import DOMAIN as MEDIA_PLAYER_DOMAIN
from homeassistant.core import HomeAssistant

_BROWSE_NODES = ("radio", "playlists")


class LibraryError(Exception):
    """Sender-/Playlisten-Liste konnte nicht gelesen werden."""


async def fetch_library(hass: HomeAssistant, media_player_entity_id: str) -> dict[str, str]:
    component = hass.data.get(MEDIA_PLAYER_DOMAIN)
    entity = component.get_entity(media_player_entity_id) if component else None
    if entity is None:
        raise LibraryError(f"Media-Player {media_player_entity_id} nicht gefunden")

    items: dict[str, str] = {}
    for node_id in _BROWSE_NODES:
        try:
            browsed = await entity.async_browse_media(
                media_content_type="music_assistant", media_content_id=node_id
            )
        except Exception as err:  # Music Assistant evtl. nicht erreichbar oder Knoten unbekannt
            raise LibraryError(str(err)) from err
        for child in browsed.children or []:
            if child.can_play and child.title:
                items[child.title] = child.media_content_id
    return items
