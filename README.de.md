# Squeezebox Sendspin Radio fuer Home Assistant

Home-Assistant-Integration zu [squeezebox-sendspin](https://github.com/olafkenfenheuer/squeezebox-sendspin): einem
eigenen Sendspin-Player fuer die Logitech **Squeezebox Radio** / **UE Smart Radio**. Diese Integration installiert den
Player direkt aufs Radio und legt danach Presets, Gruppen-Taste und Display-Steuerung in Home Assistant an - ohne
Helfer-Entitaeten oder eigene Automationen von Hand anzulegen.

![Wiedergabe](docs/screen-wiedergabe.png) ![Menü](docs/screen-menue-v5.png)

[English version](README.md)

## Voraussetzungen

* [Music Assistant](https://www.home-assistant.io/integrations/music_assistant/) in Home Assistant eingerichtet.
* Eine Logitech **Squeezebox Radio** oder **UE Smart Radio** (Modell X-R0001) mit **Squeezebox-Firmware 7.7.3**, SSH
  am Radio eingeschaltet (Einstellungen → Erweitert → Fernzugriff).
* [HACS](https://hacs.xyz/).

## Installation

1. In HACS: Benutzerdefiniertes Repository `https://github.com/olafkenfenheuer/ha-squeezebox-sendspin` als Typ
   *Integration* hinzufuegen, dann **Squeezebox Sendspin Radio** installieren. Home Assistant danach neu starten.
2. Einstellungen → Geraete & Dienste → Integration hinzufuegen → **Squeezebox Sendspin Radio**.
   Ein Radio im Netz wird automatisch erkannt (an seiner Hardware-Adresse); sonst die IP von Hand eintragen.
3. IP von Music Assistant, Name und Sprache angeben, dazu das **SSH-Passwort des Radios** (ab Werk `1234`). Es wird
   nur fuer diesen einen Vorgang gebraucht und nicht gespeichert.
4. Die Integration installiert den Player; das Radio startet neu und erscheint nach etwa einer Minute als Player in
   Music Assistant.

Mehrere Radios: den Vorgang fuer jedes wiederholen.

## Was angelegt wird

Am Geraet des Radios (Einstellungen → Geraete & Dienste → das Radio):

| Entitaet | Wirkung |
|---|---|
| `light.<radio>_display` | Display an/aus, Helligkeit (ohne Angabe gilt die Einstellung im Radio-Menue) |
| `light.<radio>_clock_color` | freie RGB-Farbe von Ruhe-Uhr und Akzenten mit Farbwähler; aus stellt den Standard-Look (weiß/türkis) wieder her |
| `select.<radio>_screen_off` | automatisch ausschalten nach Nie/1/5/15/60 Minuten ohne Wiedergabe |
| `select.<radio>_clock_theme` | Uhr-Design im Ruhezustand: Klassisch/Kompakt/Fokus/Fat (auf dem Radio gespeichert, auch im Radio-Menü wählbar) |
| `select.<radio>_preset_1` … `_6` | was die Preset-Tasten am Radio abspielen |
| `select.<radio>_group` | welche Wiedergabegruppe die Plus-Taste am Radio ein- und ausschaltet |

Die Entity-IDs bleiben englisch (`display`, `screen_off`, `group`), unabhaengig von der Sprache der
Home-Assistant-Oberflaeche; nur der Anzeigename ist jeweils uebersetzt.

Presets und Gruppe werden sofort gespielt bzw. geschaltet, sobald man sie in Home Assistant auswaehlt - genau wie
beim Druecken der jeweiligen Taste am Radio.

**Sender- und Playlisten-Liste:** wird automatisch gefuellt, ueber Home Assistants eigenen Medienbrowser - dafuer
ist kein eigener Music-Assistant-Token noetig. Direkt nach der Einrichtung kann es eine Minute dauern, bis die
Liste bereitsteht; jedes Preset laesst sich auch direkt per Dienst `squeezebox_sendspin.set_preset` auf einen
Medien-Link setzen, der nicht in der Liste steht.

## Einstellungen aendern

Über die drei Punkte am Geraet → Einstellungen der Integration: Music-Assistant-Rechner aendern, die Firmware auf
die neueste Version bringen, die Display-Sprache wechseln, oder das Radio entfernen (stellt die
Originaloberflaeche wieder her). Jede dieser Aktionen fragt bei Bedarf noch einmal das SSH-Passwort ab.

### Tasten als Automation-Trigger

Unter **Tastendrücke an Home Assistant senden** lässt sich für jede physische Taste einzeln festlegen, ob ihr
Druck an Home Assistant gemeldet werden soll — einschließlich **Preset 1 bis 6, Plus und Glocke**. Die Auswahl wird
auf dem Radio in `/etc/sendspin-buttons` gespeichert; danach startet die Integration den Sendspin-Client neu.
Beim ersten Öffnen der erweiterten Auswahl sind Presets, Plus und Glocke voreingestellt, damit ihre bisherigen
Funktionen erhalten bleiben. **Wird eine dieser Tasten deaktiviert, stoppt auch ihre bisherige HA-Funktion**: Ein
Preset spielt dann nichts mehr ab, Plus schaltet keine Gruppe und die Glocke löst kein Glocken-Event mehr aus,
weil die Firmware keinen Webhook sendet. Der technische Statusbericht ist keine Taste und wird immer gesendet.

Jede übertragene Taste löst das Event `squeezebox_sendspin_button` aus; die Glocke löst zusätzlich das
bisherige `squeezebox_sendspin_bell` aus. In **Entwicklerwerkzeuge → Ereignisse** auf dieses Event lauschen und die
gewünschte Taste drücken. Für eine Automation als Trigger **Ereignis** wählen:

```yaml
triggers:
  - trigger: event
    event_type: squeezebox_sendspin_button
    event_data:
      button: playpause
      entry_id: DEINE_ENTRY_ID
actions:
  - action: light.toggle
    target:
      entity_id: light.deine_lampe
```

Das Event enthält `name`, `entry_id`, `button`, `device_id` und `mac`. Die verfügbaren Werte für `button` sind
`home`, `back`, `play`, `playpause` (die separate Pause-Taste), `next`, `previous`, `mute`, `power`, `wheel_press`,
`volume_up`, `volume_down`, `preset_1` bis `preset_6`, `plus` und `glocke` — jeweils nur, wenn die Taste in der
Auswahl aktiviert ist.

Für eine Benachrichtigung bei jeder aktivierten Taste eines Radios lässt du `button` weg und behältst dessen
`entry_id`. Dieses Beispiel verwendet eine Benachrichtigung pro Radio und Taste, statt bei jedem Druck eine neue
anzulegen:

```yaml
alias: Squeezebox Radio - alle Tasten
triggers:
  - trigger: event
    event_type: squeezebox_sendspin_button
    event_data:
      entry_id: DEINE_ENTRY_ID
actions:
  - action: persistent_notification.create
    data:
      notification_id: "squeezebox_{{ trigger.event.data.entry_id }}_{{ trigger.event.data.button }}"
      title: "Taste am {{ trigger.event.data.name }}"
      message: "Taste: {{ trigger.event.data.button }}"
mode: queued
max: 20
```

Wenn du `event_data` komplett weglässt, reagiert die Automation auf Tasten aller eingerichteten Radios. Die
`entry_id` eines Radios steht in seinen Eventdaten unter **Entwicklerwerkzeuge → Ereignisse**. Sie ist die
interne Config-Entry-ID von Home Assistant, nicht die MAC-Adresse, Device-ID oder Webhook-ID.

Tasten-Events, Options-Flow, Dokumentation und Gerätetests wurden mit **Mistral Vibe** vorbereitet. Alle 19
aktivierten Tasten sowie das Unterdrücken deaktivierter Tasten wurden an einem Squeezebox Radio getestet.

## Sicherheit

Das Radio spricht nur ein veraltetes SSH (dropbear von 2014). Diese Integration erlaubt die dafuer noetigen alten
Verfahren **nur fuer die Verbindung zu diesem einen Geraet**, nirgendwo sonst in Home Assistant. Das SSH-Passwort
wird nie gespeichert, nur fuer den jeweiligen Vorgang im Arbeitsspeicher gehalten.

## Fehlersuche

* **Home Assistant bietet zusaetzlich eine „squeezebox" / „Lyrion Music Server"-Integration zur Einrichtung
  an:** Das ist Home Assistants eigene, unabhaengige eingebaute Integration fuer einen echten Logitech-/Lyrion
  Media Server. Sie reagiert auf dieselbe Hardware-Adresse des Radios wie die Erkennung dieser Integration,
  obwohl dort kein solcher Server laeuft - nur der von dieser Integration installierte Sendspin-Player. Dort
  **Ignorieren** waehlen; die Meldung kann bei jeder neuen DHCP-Adresse des Radios wieder auftauchen (z. B.
  nach einem Neustart) und dann einfach erneut ignoriert werden, ohne Auswirkung auf Radio oder Integration.

## Lizenz

Apache 2.0, siehe [LICENSE](LICENSE).
