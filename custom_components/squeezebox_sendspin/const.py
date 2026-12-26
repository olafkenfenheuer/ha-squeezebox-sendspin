"""Gemeinsame Konstanten der Integration."""
from __future__ import annotations

DOMAIN = "squeezebox_sendspin"

CONF_MAC = "mac"
CONF_LANGUAGE = "language"
CONF_MA_HOST = "ma_host"
CONF_MA_PORT = "ma_port"
CONF_HA_HOST = "ha_host"
CONF_WEBHOOK_ID = "webhook_id"
CONF_BUTTONS = "buttons"
CONF_SSH_PASSWORD = "ssh_password"  # nur im Config-Flow, nie gespeichert
DEFAULT_SSH_PASSWORD = "1234"  # Werkspasswort; wird genommen, wenn das Feld leer gelassen wird
# Bei jeder erfolgreichen Passwort-Installation neu erzeugt und auf dem Radio hinterlegt (RadioInstaller),
# damit spaetere Installationen (v.a. ueber den Update-Button) ohne Passwortabfrage auskommen.
CONF_SSH_KEY = "ssh_key"

DEFAULT_MA_PORT = 8095

LANGUAGES = {"de": "Deutsch", "en": "English", "fr": "Français", "es": "Español", "nl": "Nederlands"}

# "Display aus" nach so vielen Minuten ohne Wiedergabe; muss zu app/i18n.h passen (OFF_MINUTES).
SCREEN_OFF_MINUTES = [0, 1, 5, 15, 60]

RELEASE_URL = "https://github.com/olafkenfenheuer/squeezebox-sendspin/releases/latest/download"
RELEASE_ARCHIVE = "squeezebox-sendspin.tar.gz"
RELEASE_API = "https://api.github.com/repos/olafkenfenheuer/squeezebox-sendspin/releases/latest"

# Radio-seitig: Port, auf dem die Firmware Display-Befehle entgegennimmt (siehe app/ha.h, serve_display()).
DISPLAY_PORT = 8929

SIGNAL_STATUS = f"{DOMAIN}_status_{{entry_id}}"
EVENT_BELL = f"{DOMAIN}_bell"
EVENT_BUTTON = f"{DOMAIN}_button"

# Alle physischen Tasten, die per Options-Flow an- und abgeschaltet werden koennen
# (Firmware: /etc/sendspin-buttons). Der technische "status"-Report ist keine Taste.
BUTTONS = {
    "home": "Home/Menü",
    "back": "Zurück (Pfeil links)",
    "play": "Play",
    "playpause": "Pause",
    "next": "Nächster Titel",
    "previous": "Vorheriger Titel",
    "mute": "Stumm",
    "power": "Power",
    "wheel_press": "Großes Rad gedrückt",
    "volume_up": "Lautstärke +",
    "volume_down": "Lautstärke -",
    "preset_1": "Preset 1",
    "preset_2": "Preset 2",
    "preset_3": "Preset 3",
    "preset_4": "Preset 4",
    "preset_5": "Preset 5",
    "preset_6": "Preset 6",
    "plus": "Plus (Gruppe)",
    "glocke": "Glocke",
}

# Bisherige HA-Funktionen beim ersten Öffnen der erweiterten Auswahl nicht abschalten.
# Einmal gespeicherte =0-Werte bleiben dagegen immer massgeblich.
DEFAULT_ENABLED_BUTTONS = frozenset(
    {"plus", "glocke", *(f"preset_{number}" for number in range(1, 7))}
)
