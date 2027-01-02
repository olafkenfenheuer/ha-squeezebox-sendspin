"""Hinweis, ob ein neues Firmware-Release auf GitHub liegt (siehe release_info.py).

Der Install-Knopf nutzt den in der ConfigEntry hinterlegten SSH-Key (installer.py erzeugt ihn bei
der ersten passwortbasierten Installation) - ohne Key (aeltere Eintraege) bleibt nur die Anzeige,
Aktualisieren geht dann ueber Geraet -> Konfigurieren -> "Firmware aktualisieren"
(config_flow.py, async_step_update), was dabei auch gleich einen Key fuer kuenftige Male anlegt.
"""
from __future__ import annotations

import logging
from datetime import timedelta

from homeassistant.components.update import UpdateDeviceClass, UpdateEntity, UpdateEntityFeature
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import aiohttp_client
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_track_time_interval

from .const import (
    CONF_HA_HOST,
    CONF_LANGUAGE,
    CONF_MA_HOST,
    CONF_NEW_KERNEL,
    CONF_SSH_KEY,
    CONF_WEBHOOK_ID,
    DOMAIN,
    SIGNAL_STATUS,
)
from .helpers import slug
from .installer import InstallError, RadioInstaller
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

    @property
    def supported_features(self) -> UpdateEntityFeature:
        # Nur mit hinterlegtem Key (siehe installer.py) - sonst bleibt es bei der reinen Anzeige.
        if self._radio.entry.data.get(CONF_SSH_KEY):
            return UpdateEntityFeature.INSTALL
        return UpdateEntityFeature(0)

    async def async_install(self, version: str | None, backup: bool, **kwargs) -> None:
        data = self._radio.entry.data
        client_key = data.get(CONF_SSH_KEY)
        if not client_key:
            raise HomeAssistantError(
                "Kein Schluessel hinterlegt. Einmal ueber Geraet -> Konfigurieren -> "
                "'Firmware aktualisieren' mit Passwort verbinden."
            )
        self._attr_in_progress = True
        self.async_write_ha_state()
        session = aiohttp_client.async_get_clientsession(self._hass)
        try:
            _mac, new_key = await RadioInstaller(session).install(
                data["host"],
                client_key=client_key,
                ma_host=data[CONF_MA_HOST],
                name=data["name"],
                title=data["title"],
                language=data[CONF_LANGUAGE],
                ha_host=data[CONF_HA_HOST],
                ha_port=8123,
                webhook_id=data[CONF_WEBHOOK_ID],
                new_kernel=data.get(CONF_NEW_KERNEL, False),
            )
        except InstallError as err:
            raise HomeAssistantError(str(err)) from err
        finally:
            self._attr_in_progress = False
            self.async_write_ha_state()
        if new_key != client_key:
            self._hass.config_entries.async_update_entry(
                self._radio.entry, data={**self._radio.entry.data, CONF_SSH_KEY: new_key}
            )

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
