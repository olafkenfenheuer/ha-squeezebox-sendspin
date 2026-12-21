"""Zeigt die aktuelle IP-Adresse des Radios, wie das Radio sie selbst meldet.

Die beim Einrichten gespeicherte `entry.data["host"]` kann veralten (DHCP-Lease laeuft ab, Radio
wechselt von Kabel auf WLAN o.ae.) - diese Entitaet zeigt stattdessen `radio.ip`, das bei jedem
Status-Webhook neu gemeldet wird (siehe `app/ha.h` notify_ha, `__init__.py`'s `handle_webhook`),
also auch nach einem solchen Wechsel aktuell bleibt, sobald das Radio sich einmal gemeldet hat.
"""
from __future__ import annotations

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, SIGNAL_STATUS
from .helpers import slug
from .radio_data import RadioData


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    async_add_entities([SendspinIpSensor(hass, hass.data[DOMAIN][entry.entry_id])])


class SendspinIpSensor(SensorEntity):
    """Diagnose-Sensor, kein Messwert - daher kein `device_class`/`state_class`."""

    _attr_has_entity_name = True
    _attr_translation_key = "ip"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:ip-network"
    _attr_should_poll = False

    def __init__(self, hass: HomeAssistant, radio: RadioData) -> None:
        self._hass = hass
        self._radio = radio
        self._attr_unique_id = f"{radio.entry.entry_id}_ip"
        self.entity_id = f"sensor.{slug(radio.name)}_ip"
        self._attr_device_info = radio.device_info

    @property
    def native_value(self) -> str | None:
        # Leer, solange sich das Radio noch nie gemeldet hat (z.B. direkt nach dem Einrichten).
        return self._radio.ip or None

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(
            async_dispatcher_connect(
                self._hass, SIGNAL_STATUS.format(entry_id=self._radio.entry.entry_id), self._handle_status
            )
        )

    @callback
    def _handle_status(self) -> None:
        self.async_write_ha_state()
