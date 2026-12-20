"""Kleine Helfer, die Webhook-Verarbeitung und Entitaeten gemeinsam brauchen."""
from __future__ import annotations

import re

from homeassistant.core import HomeAssistant

_UMLAUTS = str.maketrans({"ä": "a", "ö": "o", "ü": "u", "ß": "ss", "Ä": "a", "Ö": "o", "Ü": "u"})


def slug(name: str) -> str:
    """Wie tools/ha_radio.py: fuer feste, sprachunabhaengige Entity-IDs (nicht fuer den Anzeigenamen)."""
    return re.sub(r"[^a-z0-9]+", "_", name.lower().translate(_UMLAUTS)).strip("_")


def find_media_player(hass: HomeAssistant, name: str) -> str | None:
    """Den media_player finden, den Music Assistant fuer dieses Radio angelegt hat.

    Ueber den Anzeigenamen statt per Slug, weil Music Assistant Umlaute und Leerzeichen
    anders umwandeln kann als diese Integration.
    """
    for state in hass.states.async_all("media_player"):
        if state.attributes.get("friendly_name", "").strip().lower() == name.strip().lower():
            return state.entity_id
    return None


def own_entity_ids(radio_name: str) -> list[str]:
    """Die Entity-IDs, die light.py/select.py fuer dieses Radio selbst vergeben (self.entity_id)."""
    s = slug(radio_name)
    return [
        f"light.{s}_display",
        f"select.{s}_screen_off",
        f"select.{s}_group",
        *(f"select.{s}_preset_{n}" for n in range(1, 7)),
    ]


def list_groups(hass: HomeAssistant) -> dict[str, str]:
    """{Anzeigename: entity_id} aller Music-Assistant-Wiedergabegruppen."""
    groups = {}
    for state in hass.states.async_all("media_player"):
        if state.attributes.get("mass_player_type") == "group":
            groups[state.attributes.get("friendly_name", state.entity_id)] = state.entity_id
    return groups
