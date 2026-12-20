"""Das Display des Radios als Licht: ein, aus, Helligkeit (siehe app/ha.h serve_display())."""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.light import ColorMode, LightEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import aiohttp_client
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DISPLAY_PORT, DOMAIN, SIGNAL_STATUS
from .helpers import slug
from .radio_data import RadioData

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    async_add_entities([SendspinDisplayLight(hass.data[DOMAIN][entry.entry_id])])


class SendspinDisplayLight(LightEntity):
    """An/aus und Helligkeit; ohne Helligkeitsangabe gilt die Einstellung im Radio-Menue."""

    _attr_has_entity_name = True
    _attr_translation_key = "display"
    _attr_color_mode = ColorMode.BRIGHTNESS
    _attr_supported_color_modes = {ColorMode.BRIGHTNESS}
    _attr_should_poll = False

    def __init__(self, radio: RadioData) -> None:
        self._radio = radio
        self._attr_unique_id = f"{radio.entry.entry_id}_display"
        self._attr_suggested_object_id = f"{slug(radio.name)}_display"
        self._attr_device_info = radio.device_info

    @property
    def available(self) -> bool:
        return bool(self._radio.ip)

    @property
    def is_on(self) -> bool:
        return self._radio.display_on

    @property
    def brightness(self) -> int:
        return round(self._radio.display_level * 255 / 100)

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, SIGNAL_STATUS.format(entry_id=self._radio.entry.entry_id), self._handle_status
            )
        )

    @callback
    def _handle_status(self) -> None:
        self.async_write_ha_state()

    async def _send(self, query: str) -> None:
        session = aiohttp_client.async_get_clientsession(self.hass)
        url = f"http://{self._radio.ip}:{DISPLAY_PORT}/display?key={self._radio.webhook_id}&{query}"
        try:
            async with session.get(url, timeout=5) as resp:
                resp.raise_for_status()
        except Exception as err:  # noqa: BLE001 - das Radio darf auch mal nicht erreichbar sein
            _LOGGER.warning("Display von %s nicht erreichbar: %s", self._radio.name, err)

    async def async_turn_on(self, **kwargs: Any) -> None:
        if "brightness" in kwargs:
            level = max(1, round(kwargs["brightness"] * 100 / 255))
            await self._send(f"state=on&level={level}")
        else:
            await self._send("state=on")

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._send("state=off")
