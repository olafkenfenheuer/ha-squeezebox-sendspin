"""IP-Adresse, Kernel-Version und, bei Radios mit Akku, der Ladestand (siehe battery.py).

Zeigt die aktuelle IP-Adresse des Radios, wie das Radio sie selbst meldet.

Die beim Einrichten gespeicherte `entry.data["host"]` kann veralten (DHCP-Lease laeuft ab, Radio
wechselt von Kabel auf WLAN o.ae.) - diese Entitaet zeigt stattdessen `radio.ip`, das bei jedem
Status-Webhook neu gemeldet wird (siehe `app/ha.h` notify_ha, `__init__.py`'s `handle_webhook`),
also auch nach einem solchen Wechsel aktuell bleibt, sobald das Radio sich einmal gemeldet hat.
"""
from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE, EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .battery import BatteryEntity, add_once_battery_seen
from .const import DOMAIN, SIGNAL_STATUS
from .helpers import slug
from .radio_data import RadioData


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    radio = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([SendspinIpSensor(hass, radio), SendspinKernelSensor(hass, radio)])
    add_once_battery_seen(hass, entry, lambda: async_add_entities([SendspinBatterySensor(hass, radio)]))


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


class SendspinKernelSensor(SendspinIpSensor):
    """Welcher Linux-Kernel laeuft: 2.6.26.8-rt16 ist der von Logitech, alles andere der neue."""

    _attr_translation_key = "kernel"
    _attr_icon = "mdi:chip"

    def __init__(self, hass: HomeAssistant, radio: RadioData) -> None:
        super().__init__(hass, radio)
        self._attr_unique_id = f"{radio.entry.entry_id}_kernel"
        self.entity_id = f"sensor.{slug(radio.name)}_kernel"

    @property
    def native_value(self) -> str | None:
        return self._radio.kernel_version or None


class SendspinBatterySensor(BatteryEntity, SensorEntity):
    _attr_translation_key = "battery"
    _attr_device_class = SensorDeviceClass.BATTERY
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, hass: HomeAssistant, radio: RadioData) -> None:
        super().__init__(hass, radio)
        self._attr_unique_id = f"{radio.entry.entry_id}_battery"
        self.entity_id = f"sensor.{slug(radio.name)}_battery"

    @property
    def native_value(self) -> int | None:
        return self._radio.battery
