"""Hinweis, ob ein neues Firmware-Release auf GitHub liegt (siehe release_info.py).

Nur eine Anzeige, kein Install-Knopf: Eine Installation braucht das SSH-Passwort des Radios,
das hier niemand automatisch abfragen kann. Zum Aktualisieren: Geraet -> Konfigurieren ->
"Firmware aktualisieren" (config_flow.py, async_step_update).
"""
from __future__ import annotations

import logging
from datetime import timedelta

from homeassistant.components.update import UpdateDeviceClass, UpdateEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import aiohttp_client
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_track_time_interval

from .const import DOMAIN, SIGNAL_STATUS
from .helpers import slug
from .radio_data import RadioData
from .release_info import fetch_latest_release

_LOGGER = logging.getLogger(__name__)

_CHECK_INTERVAL = timedelta(hours=1)
_DEFAULT_RELEASE_URL = "https://github.com/olafkenfenheuer/squeezebox-sendspin/releases/latest"


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    async_add_entities([SendspinFirmwareUpdate(hass, hass.data[DOMAIN][entry.entry_id])])


class SendspinFirmwareUpdate(UpdateEntity):
    """Installierte Version kommt vom Radio selbst (Statusmeldung), die neueste von GitHub."""

    _attr_has_entity_name = True
    _attr_translation_key = "firmware"
    _attr_device_class = UpdateDeviceClass.FIRMWARE
    _attr_should_poll = False

    def __init__(self, hass: HomeAssistant, radio: RadioData) -> None:
        self._hass = hass
        self._radio = radio
        self._attr_unique_id = f"{radio.entry.entry_id}_firmware"
        self.entity_id = f"update.{slug(radio.name)}_firmware"
        self._attr_device_info = radio.device_info
        self._latest = ""
        self._release_url = _DEFAULT_RELEASE_URL

    @property
    def installed_version(self) -> str | None:
        return self._radio.firmware_version or None

    @property
    def latest_version(self) -> str | None:
        # Ohne eigene Kenntnis (noch nicht geprueft, oder GitHub nicht erreichbar) lieber
        # "auf dem neuesten Stand" anzeigen als faelschlich ein Update zu behaupten.
        return self._latest or self.installed_version

    @property
    def release_url(self) -> str | None:
        return self._release_url

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(
            async_dispatcher_connect(
                self._hass, SIGNAL_STATUS.format(entry_id=self._radio.entry.entry_id), self._handle_status
            )
        )
        self.async_on_remove(async_track_time_interval(self._hass, self._async_check, _CHECK_INTERVAL))
        await self._check()

    @callback
    def _handle_status(self) -> None:
        self.async_write_ha_state()

    async def _async_check(self, _now=None) -> None:
        await self._check()

    async def _check(self) -> None:
        session = aiohttp_client.async_get_clientsession(self._hass)
        tag, url = await fetch_latest_release(session)
        if tag:
            self._latest = tag
            self._release_url = url or _DEFAULT_RELEASE_URL
            self.async_write_ha_state()
