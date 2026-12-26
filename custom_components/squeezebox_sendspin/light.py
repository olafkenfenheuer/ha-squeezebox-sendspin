"""Display-Helligkeit und freie RGB-Uhrfarbe des Radios (siehe app/ha.h serve_display())."""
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
    radio = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([SendspinDisplayLight(radio), SendspinClockColorLight(radio)])


class _SendspinLightBase(LightEntity):
    """Gemeinsame Radio-Anbindung; Helligkeit und Schaltzustand definieren die Ableitungen."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, radio: RadioData) -> None:
        self._radio = radio
        self._attr_device_info = radio.device_info

    @property
    def available(self) -> bool:
        return bool(self._radio.ip)

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, SIGNAL_STATUS.format(entry_id=self._radio.entry.entry_id), self._handle_status
            )
        )

    @callback
    def _handle_status(self) -> None:
        self.async_write_ha_state()

    async def _send(self, query: str) -> bool:
        session = aiohttp_client.async_get_clientsession(self.hass)
        url = f"http://{self._radio.ip}:{DISPLAY_PORT}/display?key={self._radio.webhook_id}&{query}"
        try:
            async with session.get(url, timeout=5) as resp:
                resp.raise_for_status()
            return True
        except Exception as err:  # noqa: BLE001 - das Radio darf auch mal nicht erreichbar sein
            _LOGGER.warning("Display von %s nicht erreichbar: %s", self._radio.name, err)
            return False


class SendspinDisplayLight(_SendspinLightBase):
    """An/aus und Helligkeit; ohne Helligkeitsangabe gilt die Einstellung im Radio-Menue."""

    _attr_translation_key = "display"
    _attr_color_mode = ColorMode.BRIGHTNESS
    _attr_supported_color_modes = {ColorMode.BRIGHTNESS}

    def __init__(self, radio: RadioData) -> None:
        super().__init__(radio)
        self._attr_unique_id = f"{radio.entry.entry_id}_display"
        self.entity_id = f"light.{slug(radio.name)}_display"

    @property
    def is_on(self) -> bool:
        return self._radio.display_on

    @property
    def brightness(self) -> int:
        return round(self._radio.display_level * 255 / 100)

    async def async_turn_on(self, **kwargs: Any) -> None:
        if "brightness" in kwargs:
            level = max(1, round(kwargs["brightness"] * 100 / 255))
            await self._send(f"state=on&level={level}")
        else:
            await self._send("state=on")

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._send("state=off")


class SendspinClockColorLight(_SendspinLightBase):
    """Freie Farbe der Ruhe-Uhr; aus stellt den Standard-Look (weiss/tuerkis) wieder her."""

    _attr_translation_key = "clock_color"
    _attr_color_mode = ColorMode.RGB
    _attr_supported_color_modes = {ColorMode.RGB}
    _attr_icon = "mdi:palette-outline"

    def __init__(self, radio: RadioData) -> None:
        super().__init__(radio)
        self._attr_unique_id = f"{radio.entry.entry_id}_clock_color"
        self.entity_id = f"light.{slug(radio.name)}_clock_color"

    @property
    def is_on(self) -> bool:
        return not self._radio.clock_color_default

    @property
    def brightness(self) -> int:
        # HA bietet bei RGB auch einen Helligkeitsregler an; die Firmware kennt dafuer keinen eigenen Wert.
        return max(self._radio.clock_rgb)

    @property
    def rgb_color(self) -> tuple[int, int, int] | None:
        return None if self._radio.clock_color_default else self._radio.clock_rgb

    async def async_turn_on(self, **kwargs: Any) -> None:
        red, green, blue = kwargs.get("rgb_color", self._radio.clock_rgb)
        if await self._send(f"rgb={red},{green},{blue}"):
            self._radio.clock_rgb = (red, green, blue)
            self._radio.clock_color_default = False
            self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        if await self._send("color_default=1"):
            self._radio.clock_color_default = True
            self.async_write_ha_state()
