"""Radio neu starten. Neuere Player zeigen dabei einen Hinweis auf dem Display (app/ha.h serve_display());
aeltere kennen den Befehl nicht, dann geht es ueber den hinterlegten SSH-Key (siehe installer.py)."""
from __future__ import annotations

from homeassistant.components.button import ButtonDeviceClass, ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import aiohttp_client
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import CONF_SSH_KEY, DISPLAY_PORT, DOMAIN
from .helpers import slug
from .installer import InstallError, RadioInstaller
from .radio_data import RadioData


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    async_add_entities([SendspinRestartButton(hass.data[DOMAIN][entry.entry_id])])


class SendspinRestartButton(ButtonEntity):
    _attr_has_entity_name = True
    _attr_translation_key = "restart"
    _attr_device_class = ButtonDeviceClass.RESTART
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, radio: RadioData) -> None:
        self._radio = radio
        self._attr_unique_id = f"{radio.entry.entry_id}_restart"
        self.entity_id = f"button.{slug(radio.name)}_restart"
        self._attr_device_info = radio.device_info

    async def _ask_player(self) -> bool:
        if not self._radio.ip:
            return False
        session = aiohttp_client.async_get_clientsession(self.hass)
        url = f"http://{self._radio.ip}:{DISPLAY_PORT}/display?key={self._radio.webhook_id}&reboot"
        try:
            async with session.get(url, timeout=5) as resp:
                return resp.status == 200
        except Exception:  # noqa: BLE001 - Player antwortet nicht, dann eben per SSH
            return False

    async def async_press(self) -> None:
        if await self._ask_player():
            return
        data = self._radio.entry.data
        client_key = data.get(CONF_SSH_KEY)
        if not client_key:
            raise HomeAssistantError(
                "Kein Schluessel hinterlegt. Einmal ueber Geraet -> Konfigurieren -> "
                "'Firmware aktualisieren' mit Passwort verbinden."
            )
        installer = RadioInstaller(aiohttp_client.async_get_clientsession(self.hass))
        try:
            # Die vom Radio gemeldete Adresse ist aktueller als die bei der Einrichtung gespeicherte.
            await installer.reboot(self._radio.ip or data["host"], client_key)
        except InstallError as err:
            raise HomeAssistantError(str(err)) from err
