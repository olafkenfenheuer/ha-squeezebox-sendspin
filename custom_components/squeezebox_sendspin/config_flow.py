"""Config-Flow: ein Squeezebox Radio finden, einrichten, aendern oder entfernen."""
from __future__ import annotations

import logging
import secrets
from typing import Any
from urllib.parse import urlparse

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.network import NoURLAvailableError, get_url

try:  # HA ab ca. 2024.6: eigenes Modul fuer Discovery-Datentypen
    from homeassistant.helpers.service_info.dhcp import DhcpServiceInfo
except ImportError:  # aeltere Home-Assistant-Versionen
    from homeassistant.components.dhcp import DhcpServiceInfo
from homeassistant.helpers import aiohttp_client, device_registry as dr
from homeassistant.helpers import selector

from .const import (
    CONF_HA_HOST,
    CONF_LANGUAGE,
    CONF_MA_HOST,
    CONF_MA_PORT,
    CONF_MAC,
    CONF_NEW_KERNEL,
    CONF_SSH_KEY,
    CONF_SSH_PASSWORD,
    CONF_WEBHOOK_ID,
    DEFAULT_MA_PORT,
    DEFAULT_SSH_PASSWORD,
    DOMAIN,
    LANGUAGES,
)
from .installer import InstallError, RadioInstaller

_LOGGER = logging.getLogger(__name__)


def _default_host(hass: HomeAssistant) -> str:
    """Rechner, auf dem diese Home-Assistant-Instanz selbst laeuft: Music Assistant laeuft meist dort."""
    try:
        url = get_url(hass, allow_external=False, allow_internal=True, allow_ip=True, prefer_external=False)
    except NoURLAvailableError:
        return ""
    return urlparse(url).hostname or ""


def _password_selector() -> vol.Marker:
    """Leer gelassen -> Werkspasswort 1234 (siehe _resolve_password)."""
    return vol.Optional(CONF_SSH_PASSWORD, default="")


def _resolve_password(raw: str) -> str:
    return raw or DEFAULT_SSH_PASSWORD


_PASSWORD_TEXT_SELECTOR = selector.TextSelector(selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD))


def _language_selector(default: str = "de") -> vol.Schema:
    return selector.SelectSelector(
        selector.SelectSelectorConfig(
            options=[{"value": k, "label": v} for k, v in LANGUAGES.items()], mode=selector.SelectSelectorMode.DROPDOWN
        )
    )


class SqueezeboxSendspinConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Ein Radio einrichten."""

    VERSION = 1

    def __init__(self) -> None:
        self._discovered_ip: str | None = None
        self._discovered_mac: str | None = None
        self._data: dict[str, Any] = {}
        self._password: str = ""
        self._mac: str = ""
        self._known: config_entries.ConfigEntry | None = None  # schon eingerichtetes Radio, z.B. nach Werksreset

    async def async_step_dhcp(self, discovery_info: DhcpServiceInfo) -> config_entries.ConfigFlowResult:
        """Ein Geraet mit einer Logitech/Squeezebox-Hardware-Adresse ist im Netz aufgetaucht."""
        mac = dr.format_mac(discovery_info.macaddress)
        await self.async_set_unique_id(mac)
        self._abort_if_unique_id_configured(updates={"host": discovery_info.ip})
        self._discovered_ip = discovery_info.ip
        self._discovered_mac = mac
        self.context["title_placeholders"] = {"ip": discovery_info.ip}
        return await self.async_step_user()

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> config_entries.ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            session = aiohttp_client.async_get_clientsession(self.hass)
            try:
                mac = await RadioInstaller(session).check_radio(
                    user_input["host"], _resolve_password(user_input[CONF_SSH_PASSWORD])
                )
            except InstallError as err:
                errors["base"] = "cannot_connect"
                _LOGGER.debug("Pruefung fehlgeschlagen: %s", err)
            else:
                mac = dr.format_mac(mac)
                await self.async_set_unique_id(mac)
                self._mac = mac
                self._password = _resolve_password(user_input.pop(CONF_SSH_PASSWORD))
                self._known = next(
                    (e for e in self._async_current_entries(include_ignore=False) if e.unique_id == mac), None
                )
                if self._known is not None:
                    # Name, Presets und Webhook bleiben; nur Adresse und Kernelwahl kommen aus dem Formular
                    self._data = {
                        **self._known.data, "host": user_input["host"], CONF_NEW_KERNEL: user_input[CONF_NEW_KERNEL]
                    }
                    return await self.async_step_reinstall()
                self._data = {**user_input, CONF_MAC: mac, CONF_WEBHOOK_ID: secrets.token_hex(16)}
                return await self.async_step_confirm()

        host_default = _default_host(self.hass)
        schema = vol.Schema(
            {
                vol.Required("host", default=self._discovered_ip or ""): str,
                vol.Required("name", default="Radio"): str,
                vol.Optional("title", default="Sendspin"): str,
                vol.Required(CONF_LANGUAGE, default="de"): _language_selector(),
                vol.Required(CONF_MA_HOST, default=host_default): str,
                vol.Optional(CONF_MA_PORT, default=DEFAULT_MA_PORT): int,
                vol.Optional(CONF_HA_HOST, default=host_default): str,
                vol.Required(CONF_NEW_KERNEL, default=True): bool,
                _password_selector(): _PASSWORD_TEXT_SELECTOR,
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    async def async_step_confirm(self, user_input: dict[str, Any] | None = None) -> config_entries.ConfigFlowResult:
        """Das Radio ist erreichbar; jetzt wirklich installieren (Neustart folgt)."""
        if user_input is not None:
            if not self._data.get(CONF_HA_HOST):
                self._data[CONF_HA_HOST] = self._data[CONF_MA_HOST]
            try:
                client_key = await self._install()
            except InstallError as err:
                return self.async_show_form(
                    step_id="confirm",
                    data_schema=vol.Schema({}),
                    errors={"base": "install_failed"},
                    description_placeholders={"error": str(err)},
                )
            self._data[CONF_SSH_KEY] = client_key
            return self.async_create_entry(title=self._data["name"], data=self._data)

        return self.async_show_form(
            step_id="confirm",
            data_schema=vol.Schema({}),
            description_placeholders={"mac": self._mac, "host": self._data["host"]},
        )

    async def _install(self) -> str:
        session = aiohttp_client.async_get_clientsession(self.hass)
        _mac, client_key = await RadioInstaller(session).install(
            self._data["host"],
            self._password,
            ma_host=self._data[CONF_MA_HOST],
            name=self._data["name"],
            title=self._data["title"],
            language=self._data[CONF_LANGUAGE],
            ha_host=self._data[CONF_HA_HOST],
            ha_port=8123,
            webhook_id=self._data[CONF_WEBHOOK_ID],
            new_kernel=self._data[CONF_NEW_KERNEL],
        )
        return client_key

    async def async_step_reinstall(self, user_input: dict[str, Any] | None = None) -> config_entries.ConfigFlowResult:
        """Ein schon eingerichtetes Radio neu bespielen (z.B. nach Werksreset); der Eintrag bleibt bestehen."""
        errors: dict[str, str] = {}
        placeholders = {"name": self._data["name"], "host": self._data["host"], "error": ""}
        if user_input is not None:
            try:
                self._data[CONF_SSH_KEY] = await self._install()
            except InstallError as err:
                errors["base"] = "install_failed"
                placeholders["error"] = str(err)
            else:
                # laedt den Eintrag ueber den Update-Listener neu
                self.hass.config_entries.async_update_entry(self._known, data=self._data)
                return self.async_abort(reason="reinstalled", description_placeholders=placeholders)
        return self.async_show_form(
            step_id="reinstall", data_schema=vol.Schema({}), errors=errors, description_placeholders=placeholders
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: config_entries.ConfigEntry) -> SqueezeboxSendspinOptionsFlow:
        return SqueezeboxSendspinOptionsFlow(config_entry)


class SqueezeboxSendspinOptionsFlow(config_entries.OptionsFlow):
    """Music-Assistant-Einstellungen aendern, die Firmware aktualisieren, die Sprache wechseln oder entfernen."""

    def __init__(self, config_entry: config_entries.ConfigEntry) -> None:
        self._entry = config_entry
        self._password = ""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> config_entries.ConfigFlowResult:
        return self.async_show_menu(
            step_id="init", menu_options=["mass", "update", "language", "rename", "uninstall"]
        )

    async def async_step_mass(self, user_input: dict[str, Any] | None = None) -> config_entries.ConfigFlowResult:
        if user_input is not None:
            data = {**self._entry.data, **user_input}
            self.hass.config_entries.async_update_entry(self._entry, data=data)
            return self.async_create_entry(title="", data={})
        schema = vol.Schema(
            {
                vol.Required(CONF_MA_HOST, default=self._entry.data[CONF_MA_HOST]): str,
                vol.Optional(CONF_MA_PORT, default=self._entry.data.get(CONF_MA_PORT, DEFAULT_MA_PORT)): int,
            }
        )
        return self.async_show_form(step_id="mass", data_schema=schema)

    async def _ask_password(self, step_id: str, user_input: dict[str, Any] | None, extra_schema: dict | None = None):
        """Gemeinsamer erster Schritt: nur das SSH-Passwort abfragen (wird nie gespeichert)."""
        if user_input is not None and CONF_SSH_PASSWORD in user_input:
            self._password = _resolve_password(user_input[CONF_SSH_PASSWORD])
            return None
        schema = {_password_selector(): _PASSWORD_TEXT_SELECTOR}
        if extra_schema:
            schema = {**extra_schema, **schema}
        return self.async_show_form(step_id=step_id, data_schema=vol.Schema(schema))

    async def async_step_update(self, user_input: dict[str, Any] | None = None) -> config_entries.ConfigFlowResult:
        """Mit hinterlegtem Key laeuft das ohne Passwortabfrage; ohne (aeltere Eintraege, oder
        der Key wurde ungueltig) wird einmalig das Passwort gebraucht - dabei wird dann auch
        gleich ein Key fuer kuenftige Male hinterlegt."""
        existing_key = self._entry.data.get(CONF_SSH_KEY)
        if user_input is not None and CONF_SSH_PASSWORD in user_input:
            existing_key = None  # der Key ging nicht (z.B. nach Werksreset), jetzt mit dem eingegebenen Passwort
        if existing_key is None:
            form = await self._ask_password("update", user_input)
            if form is not None:
                return form
        session = aiohttp_client.async_get_clientsession(self.hass)
        try:
            _mac, client_key = await RadioInstaller(session).install(
                self._entry.data["host"],
                password=None if existing_key else self._password,
                client_key=existing_key,
                ma_host=self._entry.data[CONF_MA_HOST],
                name=self._entry.data["name"],
                title=self._entry.data["title"],
                language=self._entry.data[CONF_LANGUAGE],
                ha_host=self._entry.data[CONF_HA_HOST],
                ha_port=8123,
                webhook_id=self._entry.data[CONF_WEBHOOK_ID],
                new_kernel=self._entry.data.get(CONF_NEW_KERNEL, False),
            )
        except InstallError as err:
            return self.async_show_form(
                step_id="update",
                data_schema=vol.Schema({_password_selector(): _PASSWORD_TEXT_SELECTOR}),
                errors={"base": "install_failed"},
                description_placeholders={"error": str(err)},
            )
        if client_key != self._entry.data.get(CONF_SSH_KEY):
            self.hass.config_entries.async_update_entry(
                self._entry, data={**self._entry.data, CONF_SSH_KEY: client_key}
            )
        return self.async_create_entry(title="", data={})

    async def async_step_language(self, user_input: dict[str, Any] | None = None) -> config_entries.ConfigFlowResult:
        if user_input is not None and CONF_SSH_PASSWORD in user_input:
            language = user_input[CONF_LANGUAGE]
            session = aiohttp_client.async_get_clientsession(self.hass)
            try:
                await RadioInstaller(session).set_language(
                    self._entry.data["host"], _resolve_password(user_input[CONF_SSH_PASSWORD]), language
                )
            except InstallError as err:
                return self.async_show_form(
                    step_id="language",
                    data_schema=vol.Schema(
                        {vol.Required(CONF_LANGUAGE, default=language): _language_selector(),
                         _password_selector(): _PASSWORD_TEXT_SELECTOR}
                    ),
                    errors={"base": "install_failed"},
                    description_placeholders={"error": str(err)},
                )
            data = {**self._entry.data, CONF_LANGUAGE: language}
            self.hass.config_entries.async_update_entry(self._entry, data=data)
            return self.async_create_entry(title="", data={})
        schema = {
            vol.Required(CONF_LANGUAGE, default=self._entry.data[CONF_LANGUAGE]): _language_selector(),
        }
        form = await self._ask_password("language", None, extra_schema=schema)
        return form

    async def async_step_rename(self, user_input: dict[str, Any] | None = None) -> config_entries.ConfigFlowResult:
        """Anzeigename aendern (/etc/sendspin-name), z.B. wenn Music Assistant ihn verschmolzen hat."""
        if user_input is not None and CONF_SSH_PASSWORD in user_input:
            name = user_input["name"].strip()
            session = aiohttp_client.async_get_clientsession(self.hass)
            try:
                await RadioInstaller(session).set_name(
                    self._entry.data["host"], _resolve_password(user_input[CONF_SSH_PASSWORD]), name
                )
            except InstallError as err:
                return self.async_show_form(
                    step_id="rename",
                    data_schema=vol.Schema(
                        {vol.Required("name", default=name): str, _password_selector(): _PASSWORD_TEXT_SELECTOR}
                    ),
                    errors={"base": "install_failed"},
                    description_placeholders={"error": str(err)},
                )
            data = {**self._entry.data, "name": name}
            self.hass.config_entries.async_update_entry(self._entry, data=data, title=name)
            return self.async_create_entry(title="", data={})
        schema = {
            vol.Required("name", default=self._entry.data["name"]): str,
        }
        form = await self._ask_password("rename", None, extra_schema=schema)
        return form

    async def async_step_uninstall(self, user_input: dict[str, Any] | None = None) -> config_entries.ConfigFlowResult:
        form = await self._ask_password("uninstall", user_input)
        if form is not None:
            return form
        session = aiohttp_client.async_get_clientsession(self.hass)
        try:
            await RadioInstaller(session).uninstall(self._entry.data["host"], self._password)
        except InstallError as err:
            return self.async_show_form(
                step_id="uninstall",
                data_schema=vol.Schema({_password_selector(): _PASSWORD_TEXT_SELECTOR}),
                errors={"base": "install_failed"},
                description_placeholders={"error": str(err)},
            )
        return self.async_create_entry(title="", data={"_uninstalled": True})
