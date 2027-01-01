"""Wird der Akku des Radios gerade geladen? Nur bei Radios mit Akku, siehe battery.py."""
from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .battery import BatteryEntity, add_once_battery_seen
from .const import DOMAIN
from .helpers import slug
from .radio_data import RadioData


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    radio = hass.data[DOMAIN][entry.entry_id]
    add_once_battery_seen(hass, entry, lambda: async_add_entities([SendspinChargingSensor(hass, radio)]))


class SendspinChargingSensor(BatteryEntity, BinarySensorEntity):
    _attr_translation_key = "battery_charging"
    _attr_device_class = BinarySensorDeviceClass.BATTERY_CHARGING
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, hass: HomeAssistant, radio: RadioData) -> None:
        super().__init__(hass, radio)
        self._attr_unique_id = f"{radio.entry.entry_id}_battery_charging"
        self.entity_id = f"binary_sensor.{slug(radio.name)}_battery_charging"

    @property
    def is_on(self) -> bool:
        return self._radio.charging
