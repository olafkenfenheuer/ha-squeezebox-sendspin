"""Gemeinsames der Akku-Entitaeten (sensor.py, binary_sensor.py).

Der Akku ist beim Radio Zubehoer. Die Entitaeten entstehen deshalb erst, wenn das Radio einen Akku
meldet; ein Radio ohne Akku (oder mit alter Firmware) bekommt keine leeren Eintraege.
"""
from __future__ import annotations

from collections.abc import Callable

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity

from .const import DOMAIN, SIGNAL_STATUS
from .radio_data import RadioData


@callback
def add_once_battery_seen(hass: HomeAssistant, entry: ConfigEntry, add: Callable[[], None]) -> None:
    """`add` einmal aufrufen, sobald das Radio einen Akku gemeldet hat."""
    radio: RadioData = hass.data[DOMAIN][entry.entry_id]
    done = False

    @callback
    def check() -> None:
        nonlocal done
        if not done and radio.battery is not None:
            done = True
            add()

    entry.async_on_unload(async_dispatcher_connect(hass, SIGNAL_STATUS.format(entry_id=entry.entry_id), check))
    check()


class BatteryEntity(Entity):
    """Folgt den Statusmeldungen; nicht verfuegbar, wenn der Akku entnommen wurde."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, hass: HomeAssistant, radio: RadioData) -> None:
        self._hass = hass
        self._radio = radio
        self._attr_device_info = radio.device_info

    @property
    def available(self) -> bool:
        return self._radio.battery is not None

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(
            async_dispatcher_connect(
                self._hass, SIGNAL_STATUS.format(entry_id=self._radio.entry.entry_id), self._handle_status
            )
        )

    @callback
    def _handle_status(self) -> None:
        self.async_write_ha_state()
