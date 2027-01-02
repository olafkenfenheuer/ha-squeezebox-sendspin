"""Laufzeitzustand eines eingerichteten Radios: alles, was Webhook und Entitaeten teilen."""
from __future__ import annotations

from dataclasses import dataclass, field

from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.device_registry import CONNECTION_NETWORK_MAC
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.storage import Store

from .const import CONF_HA_HOST, CONF_LANGUAGE, CONF_MA_HOST, CONF_MAC, CONF_WEBHOOK_ID, DOMAIN

STORAGE_VERSION = 1


@dataclass
class RadioData:
    """Ein eingerichtetes Radio: Konfiguration, gemeldeter Zustand und gespeicherte Auswahl."""

    hass: object
    entry: ConfigEntry
    store: Store = field(init=False)

    # vom Webhook "status" gemeldet (siehe app/ha.h notify_ha); ohne Meldung noch leer/0
    ip: str = ""
    display_on: bool = True
    display_level: int = 0
    display_timeout: int = 0
    firmware_version: str = ""  # Release-Tag, z.B. "v0.6.3"; leer bei alter Firmware ohne das Feld
    kernel_version: str = ""  # z.B. "6.18.71-squeezebox"; leer bei aelterem Player ohne das Feld
    battery: int | None = None  # Ladestand in Prozent; None ohne Akku oder bei alter Firmware
    charging: bool = False

    # dauerhaft gespeichert (ueberlebt einen Neustart von Home Assistant)
    presets: dict = field(default_factory=dict)  # "1".."6" -> Medien-URI
    preset_names: dict = field(default_factory=dict)  # "1".."6" -> Anzeigename
    group_entity_id: str = ""

    # von Music Assistant geladen, falls ein Token eingerichtet ist (sonst leer)
    library: dict = field(default_factory=dict)  # Anzeigename -> Medien-URI

    def __post_init__(self) -> None:
        self.store = Store(self.hass, STORAGE_VERSION, f"{DOMAIN}_{self.entry.entry_id}")

    @property
    def name(self) -> str:
        return self.entry.data["name"]

    @property
    def mac(self) -> str:
        return self.entry.data[CONF_MAC]

    @property
    def webhook_id(self) -> str:
        return self.entry.data[CONF_WEBHOOK_ID]

    @property
    def ma_host(self) -> str:
        return self.entry.data[CONF_MA_HOST]

    @property
    def ha_host(self) -> str:
        return self.entry.data.get(CONF_HA_HOST) or self.ma_host

    @property
    def language(self) -> str:
        return self.entry.data[CONF_LANGUAGE]

    @property
    def device_info(self) -> DeviceInfo:
        """Eigenes Geraet. Sobald der Music-Assistant-Player auftaucht, bekommt dessen Geraet
        ueber _link_to_media_player_device (in __init__.py) dieselbe MAC-Verbindung wie dieses
        hier - beide bleiben getrennt, die "Verknuepfte Geraete"-Karte zeigt dann zueinander.

        (Ein gemeinsames Geraet mit zwei Eigentuemern wurde versucht und wieder verworfen: HA
        markiert das als veraltet, und beim Hochfahren kann es ausserdem zu einer Registry-Race
        kommen, bei der zwei Geraete-Eintraege mit denselben identifiers entstehen.)
        """
        return DeviceInfo(
            identifiers={(DOMAIN, self.entry.entry_id)},
            connections={(CONNECTION_NETWORK_MAC, self.mac)},
            name=self.name,
            manufacturer="Logitech",
            model="Squeezebox Radio (Sendspin)",
            configuration_url="https://github.com/olafkenfenheuer/squeezebox-sendspin",
        )

    def set_battery(self, percent: object, charging: object) -> None:
        """Akkumeldung uebernehmen. Ein Radio ohne Akku meldet -1."""
        value = percent if isinstance(percent, int) and not isinstance(percent, bool) else -1
        self.battery = value if 0 <= value <= 100 else None
        self.charging = self.battery is not None and charging is True

    async def async_load(self) -> None:
        data = await self.store.async_load()
        if data:
            self.presets = data.get("presets", {})
            self.preset_names = data.get("preset_names", {})
            self.group_entity_id = data.get("group_entity_id", "")
            self.display_timeout = data.get("display_timeout", 0)

    async def async_save(self) -> None:
        await self.store.async_save(
            {
                "presets": self.presets,
                "preset_names": self.preset_names,
                "group_entity_id": self.group_entity_id,
                "display_timeout": self.display_timeout,
            }
        )
