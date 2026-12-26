"""Presets, Gruppe, Display-Timeout sowie Uhr-Design als Auswahlen in Home Assistant."""
from __future__ import annotations

import logging

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import aiohttp_client
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DISPLAY_PORT, DOMAIN, SCREEN_OFF_MINUTES, SIGNAL_STATUS
from .helpers import list_groups, slug
from .radio_data import RadioData

_LOGGER = logging.getLogger(__name__)

NONE_OPTION = "—"

# Anzeigetexte fuer "Display aus"; passend zu app/i18n.h (T::NEVER, Minutenzahlen bleiben gleich).
_SCREEN_OFF_WORDS = {
    "de": ["Nie", "1 min", "5 min", "15 min", "60 min"],
    "en": ["Never", "1 min", "5 min", "15 min", "60 min"],
    "fr": ["Jamais", "1 min", "5 min", "15 min", "60 min"],
    "es": ["Nunca", "1 min", "5 min", "15 min", "60 min"],
    "nl": ["Nooit", "1 min", "5 min", "15 min", "60 min"],
}

# Anzeigetexte passend zu app/i18n.h; die Reihenfolge entspricht den Firmware-Indizes.
_CLOCK_THEME_WORDS = {
    "de": ["Klassisch", "Kompakt", "Fokus", "Fat"],
    "en": ["Classic", "Compact", "Focus", "Fat"],
    "fr": ["Classique", "Compact", "Focus", "Fat"],
    "es": ["Clásico", "Compacto", "Enfoque", "Fat"],
    "nl": ["Klassiek", "Compact", "Focus", "Fat"],
}


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    radio: RadioData = hass.data[DOMAIN][entry.entry_id]
    entities = [SendspinPresetSelect(radio, n) for n in range(1, 7)]
    entities.append(SendspinGroupSelect(radio))
    entities.append(SendspinScreenOffSelect(radio))
    entities.append(SendspinClockThemeSelect(radio))
    async_add_entities(entities)


class _SendspinSelectBase(SelectEntity):
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, radio: RadioData) -> None:
        self._radio = radio
        self._attr_device_info = radio.device_info

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, SIGNAL_STATUS.format(entry_id=self._radio.entry.entry_id), self._handle_status
            )
        )

    @callback
    def _handle_status(self) -> None:
        self.async_write_ha_state()


class SendspinPresetSelect(_SendspinSelectBase):
    """Preset 1-6: Sender oder Playliste, die diese Taste am Radio abspielt."""

    def __init__(self, radio: RadioData, number: int) -> None:
        super().__init__(radio)
        self._n = str(number)
        self._attr_unique_id = f"{radio.entry.entry_id}_preset_{number}"
        self.entity_id = f"select.{slug(radio.name)}_preset_{number}"
        self._attr_translation_key = "preset"
        self._attr_translation_placeholders = {"number": str(number)}
        self._attr_icon = "mdi:radio"

    @property
    def options(self) -> list[str]:
        names = [NONE_OPTION, *sorted(self._radio.library)]
        current = self._radio.preset_names.get(self._n)
        if current and current not in names:
            names.append(current)
        return names

    @property
    def current_option(self) -> str:
        return self._radio.preset_names.get(self._n, NONE_OPTION)

    async def async_select_option(self, option: str) -> None:
        if option == NONE_OPTION:
            self._radio.presets.pop(self._n, None)
            self._radio.preset_names.pop(self._n, None)
        else:
            uri = self._radio.library.get(option)
            if uri is None:
                return
            self._radio.presets[self._n] = uri
            self._radio.preset_names[self._n] = option
        await self._radio.async_save()
        self.async_write_ha_state()


class SendspinGroupSelect(_SendspinSelectBase):
    """Welche Wiedergabegruppe die Plus-Taste am Radio ein- und ausschaltet."""

    _attr_translation_key = "group"
    _attr_icon = "mdi:speaker-multiple"

    def __init__(self, radio: RadioData) -> None:
        super().__init__(radio)
        self._attr_unique_id = f"{radio.entry.entry_id}_group"
        self.entity_id = f"select.{slug(radio.name)}_group"

    @property
    def options(self) -> list[str]:
        return [NONE_OPTION, *list_groups(self.hass)]

    @property
    def current_option(self) -> str:
        groups = list_groups(self.hass)
        for name, entity_id in groups.items():
            if entity_id == self._radio.group_entity_id:
                return name
        return NONE_OPTION

    async def async_select_option(self, option: str) -> None:
        groups = list_groups(self.hass)
        self._radio.group_entity_id = "" if option == NONE_OPTION else groups.get(option, "")
        await self._radio.async_save()
        self.async_write_ha_state()


class SendspinScreenOffSelect(_SendspinSelectBase):
    """Display automatisch ausschalten, wenn so lange keine Wiedergabe lief (siehe app/menu.h)."""

    _attr_translation_key = "screen_off"
    _attr_icon = "mdi:timer-outline"

    def __init__(self, radio: RadioData) -> None:
        super().__init__(radio)
        self._attr_unique_id = f"{radio.entry.entry_id}_screen_off"
        self.entity_id = f"select.{slug(radio.name)}_screen_off"
        self._words = _SCREEN_OFF_WORDS.get(radio.language, _SCREEN_OFF_WORDS["en"])

    @property
    def available(self) -> bool:
        return bool(self._radio.ip)

    @property
    def options(self) -> list[str]:
        return self._words

    @property
    def current_option(self) -> str:
        try:
            return self._words[SCREEN_OFF_MINUTES.index(self._radio.display_timeout)]
        except ValueError:
            return self._words[0]

    async def async_select_option(self, option: str) -> None:
        minutes = SCREEN_OFF_MINUTES[self._words.index(option)]
        session = aiohttp_client.async_get_clientsession(self.hass)
        url = f"http://{self._radio.ip}:{DISPLAY_PORT}/display?key={self._radio.webhook_id}&timeout={minutes}"
        try:
            async with session.get(url, timeout=5) as resp:
                resp.raise_for_status()
        except Exception as err:  # noqa: BLE001 - das Radio darf auch mal nicht erreichbar sein
            _LOGGER.warning("Display von %s nicht erreichbar: %s", self._radio.name, err)
            return
        self._radio.display_timeout = minutes
        await self._radio.async_save()
        self.async_write_ha_state()


class SendspinClockThemeSelect(_SendspinSelectBase):
    """Uhr-Design auf dem Radio (siehe app/menu.h Page::ClockTheme); das Radio speichert selbst."""

    _attr_translation_key = "clock_theme"
    _attr_icon = "mdi:clock-outline"

    def __init__(self, radio: RadioData) -> None:
        super().__init__(radio)
        self._attr_unique_id = f"{radio.entry.entry_id}_clock_theme"
        self.entity_id = f"select.{slug(radio.name)}_clock_theme"
        self._words = _CLOCK_THEME_WORDS.get(radio.language, _CLOCK_THEME_WORDS["en"])

    @property
    def available(self) -> bool:
        return bool(self._radio.ip)

    @property
    def options(self) -> list[str]:
        return self._words

    @property
    def current_option(self) -> str:
        theme = self._radio.clock_theme
        return self._words[theme] if 0 <= theme < len(self._words) else self._words[0]

    async def async_select_option(self, option: str) -> None:
        theme = self._words.index(option)
        session = aiohttp_client.async_get_clientsession(self.hass)
        url = f"http://{self._radio.ip}:{DISPLAY_PORT}/display?key={self._radio.webhook_id}&theme={theme}"
        try:
            async with session.get(url, timeout=5) as resp:
                resp.raise_for_status()
        except Exception as err:  # noqa: BLE001 - das Radio darf auch mal nicht erreichbar sein
            _LOGGER.warning("Uhr-Design von %s nicht erreichbar: %s", self._radio.name, err)
            return
        self._radio.clock_theme = theme  # das Radio meldet den Wert auch per Status-Webhook zurueck
        self.async_write_ha_state()
