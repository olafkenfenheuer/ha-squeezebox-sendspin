"""Squeezebox Radio als Sendspin-Player: Einrichtung, Webhook und Dienste.

Nimmt entgegen, was die Firmware meldet (siehe app/ha.h notify_ha: Tastendruecke und, alle paar
Minuten oder bei Aenderung, den eigenen Zustand), und spielt Presets ueber Music Assistant ab.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import timedelta

import voluptuous as vol
from aiohttp import web

from homeassistant.components import webhook
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import config_validation as cv, device_registry as dr, entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_time_interval

from .const import DOMAIN, SIGNAL_STATUS, EVENT_BELL, EVENT_BUTTON
from .helpers import find_media_player
from .library import LibraryError, fetch_library
from .radio_data import RadioData

LIBRARY_REFRESH = timedelta(hours=6)

_LOGGER = logging.getLogger(__name__)
PLATFORMS = [Platform.LIGHT, Platform.SELECT, Platform.SENSOR, Platform.UPDATE]

SERVICE_SET_PRESET = "set_preset"
SET_PRESET_SCHEMA = vol.Schema(
    {
        vol.Required("device_id"): cv.string,
        vol.Required("preset"): vol.All(vol.Coerce(int), vol.Range(min=1, max=6)),
        vol.Required("media_id"): cv.string,
        vol.Optional("name"): cv.string,
    }
)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    if entry.options.get("_uninstalled"):
        # Die Firmware wurde ueber den Options-Flow entfernt; der Eintrag wird nicht mehr gebraucht.
        hass.async_create_task(hass.config_entries.async_remove(entry.entry_id))
        return False

    hass.data.setdefault(DOMAIN, {})
    radio = RadioData(hass, entry)
    await radio.async_load()
    hass.data[DOMAIN][entry.entry_id] = radio

    async def handle_webhook(hass: HomeAssistant, webhook_id: str, request: web.Request) -> web.Response:
        try:
            data = await request.json()
        except ValueError:
            return web.Response(status=400)
        button = data.get("button")
        if button == "status":
            radio.ip = data.get("ip", radio.ip)
            radio.display_on = data.get("display") == "on"
            radio.display_level = int(data.get("level", 0) or 0)
            if "timeout" in data:
                radio.display_timeout = int(data["timeout"])
            if "theme" in data:
                radio.clock_theme = min(3, max(0, int(data["theme"]) or 0))
            if isinstance(data.get("color_default"), bool):
                radio.clock_color_default = data["color_default"]
            if isinstance(data.get("color"), list) and len(data["color"]) == 3:
                try:
                    color = tuple(int(channel) for channel in data["color"])
                    if all(0 <= channel <= 255 for channel in color):
                        radio.clock_rgb = color
                except (TypeError, ValueError):
                    pass  # ungueltigen Farbstatus ignorieren und letzten gueltigen Wert behalten
            if data.get("version"):
                radio.firmware_version = data["version"]
            async_dispatcher_send(hass, SIGNAL_STATUS.format(entry_id=entry.entry_id))
        elif isinstance(button, str) and button.startswith("preset_"):
            uri = radio.presets.get(button.split("_", 1)[1])
            mp = find_media_player(hass, radio.name)
            if uri and mp:
                await hass.services.async_call(
                    "music_assistant", "play_media", {"entity_id": mp, "media_id": uri}, blocking=False
                )
        elif button == "plus":
            await _toggle_group(hass, radio)
        elif button == "glocke":
            hass.bus.async_fire(EVENT_BELL, {"name": radio.name, "entry_id": entry.entry_id})
        # Generisches Event fuer jede von der Firmware freigegebene Taste - damit kann man
        # im Automation-Editor einfach auf "squeezebox_sendspin_button" triggern.
        if isinstance(button, str) and button != "status":
            device = dr.async_get(hass).async_get_device(identifiers={(DOMAIN, entry.entry_id)})
            hass.bus.async_fire(
                EVENT_BUTTON,
                {
                    "name": radio.name,
                    "entry_id": entry.entry_id,
                    "button": button,
                    "device_id": device.id if device else None,
                    "mac": radio.mac,
                },
            )
        return web.Response(text="")

    webhook.async_register(
        hass, DOMAIN, f"Squeezebox Sendspin: {radio.name}", radio.webhook_id, handle_webhook, local_only=True
    )
    entry.async_on_unload(lambda: webhook.async_unregister(hass, radio.webhook_id))
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))

    if not hass.services.has_service(DOMAIN, SERVICE_SET_PRESET):
        hass.services.async_register(DOMAIN, SERVICE_SET_PRESET, _make_set_preset(hass), schema=SET_PRESET_SCHEMA)

    async def _refresh_library(_now=None) -> None:
        mp = find_media_player(hass, radio.name)
        if not mp:
            return  # Radio noch nicht als Player da; naechster Versuch per Zeitplan oder unten per Wiederholung
        _link_to_media_player_device(hass, mp, radio.mac)
        try:
            radio.library = await fetch_library(hass, mp)
        except LibraryError as err:
            _LOGGER.warning("Sender-/Playlisten-Liste von Music Assistant nicht geladen: %s", err)
            return
        async_dispatcher_send(hass, SIGNAL_STATUS.format(entry_id=entry.entry_id))

    async def _refresh_library_after_install() -> None:
        # Direkt nach der Installation ist das Radio meist noch am Neustarten; kurz mehrfach versuchen.
        for _ in range(8):
            await _refresh_library()
            if radio.library:
                return
            await asyncio.sleep(15)

    entry.async_create_background_task(hass, _refresh_library_after_install(), "squeezebox_sendspin_library_initial")
    entry.async_on_unload(async_track_time_interval(hass, _refresh_library, LIBRARY_REFRESH))

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_remove_config_entry_device(hass: HomeAssistant, entry: ConfigEntry, device) -> bool:
    """Ein verwaistes Geraet dieses Eintrags darf geloescht werden (z.B. nach dem Umzug auf media_player)."""
    ent_reg = er.async_get(hass)
    return not any(e.device_id == device.id for e in ent_reg.entities.values())


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if ok:
        hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
    return ok


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Nach jeder Aenderung (Music-Assistant-Einstellungen, Sprache, Entfernen) neu laden."""
    if entry.options.get("_uninstalled"):
        await hass.config_entries.async_remove(entry.entry_id)
    else:
        await hass.config_entries.async_reload(entry.entry_id)


def _link_to_media_player_device(hass: HomeAssistant, mp_entity_id: str, mac: str) -> None:
    """Dem Music-Assistant-Geraet dieselbe MAC-Verbindung geben wie unserem eigenen.

    Beide Geraete bleiben getrennt (je eine Integration bleibt Eigentuemer ihres Geraets,
    wie von Home Assistant vorgesehen); nur ueber die gemeinsame Verbindung zeigt die
    "Verknuepfte Geraete"-Karte von selbst zueinander. Kein Entitaeten-Umzug, keine
    config_entry-Aenderung an einem fremden Geraet - nur eine zusaetzliche Verbindung.
    """
    ent_reg = er.async_get(hass)
    mp_entry = ent_reg.async_get(mp_entity_id)
    if not mp_entry or not mp_entry.device_id:
        return
    dev_reg = dr.async_get(hass)
    device = dev_reg.async_get(mp_entry.device_id)
    if device and (dr.CONNECTION_NETWORK_MAC, mac) not in device.connections:
        dev_reg.async_update_device(mp_entry.device_id, merge_connections={(dr.CONNECTION_NETWORK_MAC, mac)})


async def _toggle_group(hass: HomeAssistant, radio: RadioData) -> None:
    mp = find_media_player(hass, radio.name)
    if not mp or not radio.group_entity_id:
        return
    state = hass.states.get(radio.group_entity_id)
    members = (state.attributes.get("group_members") if state else None) or []
    if mp in members:
        await hass.services.async_call("media_player", "unjoin", {"entity_id": mp}, blocking=False)
    else:
        await hass.services.async_call(
            "media_player", "join", {"entity_id": radio.group_entity_id, "group_members": [mp]}, blocking=False
        )


def _make_set_preset(hass: HomeAssistant):
    """Dienst squeezebox_sendspin.set_preset: ein Preset auf einen beliebigen Medien-Link legen.

    Deckt ab, was in Music Assistant nicht als Sender oder Favorit gelistet ist.
    """

    async def set_preset(call: ServiceCall) -> None:
        dev_reg = dr.async_get(hass)
        device = dev_reg.async_get(call.data["device_id"])
        if not device:
            raise ValueError("Unbekanntes Geraet")
        entry_id = device.config_entry_id if device.config_entry_id in hass.data.get(DOMAIN, {}) else None
        if not entry_id:
            raise ValueError("Das ist kein Squeezebox-Sendspin-Geraet")
        radio: RadioData = hass.data[DOMAIN][entry_id]
        n = str(call.data["preset"])
        radio.presets[n] = call.data["media_id"]
        radio.preset_names[n] = call.data.get("name") or call.data["media_id"]
        await radio.async_save()
        async_dispatcher_send(hass, SIGNAL_STATUS.format(entry_id=entry_id))

    return set_preset
