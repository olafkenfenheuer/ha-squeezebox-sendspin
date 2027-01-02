# Squeezebox Sendspin Radio fuer Home Assistant

Home-Assistant-Integration zu [squeezebox-sendspin](https://github.com/olafkenfenheuer/squeezebox-sendspin): einem
eigenen Sendspin-Player fuer die Logitech **Squeezebox Radio** / **UE Smart Radio**. Diese Integration installiert den
Player direkt aufs Radio und legt danach Presets, Gruppen-Taste und Display-Steuerung in Home Assistant an - ohne
Helfer-Entitaeten oder eigene Automationen von Hand anzulegen.

![Wiedergabe](docs/screen-wiedergabe.png) ![Menü](docs/screen-menue-v5.png)

[English version](README.md)

## Die drei Projekte

* [squeezebox-sendspin](https://github.com/olafkenfenheuer/squeezebox-sendspin/blob/main/README.de.md): der Player: Musik, Anzeige, Tasten und Menü
* **ha-squeezebox-sendspin** (dieses Projekt): die Home-Assistant-Integration: installiert Player und Kernel und steuert das Radio
* [squeezebox-kernel](https://github.com/olafkenfenheuer/squeezebox-kernel/blob/main/README.de.md): der neue Linux-Kernel 6.18, optional

## Voraussetzungen

* [Music Assistant](https://www.home-assistant.io/integrations/music_assistant/) in Home Assistant eingerichtet.
* Eine Logitech **Squeezebox Radio** oder **UE Smart Radio** (Modell X-R0001) mit **Squeezebox-Firmware 7.7.3**, SSH
  am Radio eingeschaltet (*Einstellungen → Erweitert → Remote-Anmeldung → SSH aktivieren*). Aus der Ersteinrichtung
  kommt man nach der Sprachauswahl, indem man den Pfeil links mehrere Sekunden gedrückt hält. Ausführlich:
  [Radio vorbereiten](https://github.com/olafkenfenheuer/squeezebox-sendspin/blob/main/README.de.md#1-radio-vorbereiten).
* [HACS](https://hacs.xyz/).

## Installation

1. In HACS: Benutzerdefiniertes Repository `https://github.com/olafkenfenheuer/ha-squeezebox-sendspin` als Typ
   *Integration* hinzufuegen, dann **Squeezebox Sendspin Radio** installieren. Home Assistant danach neu starten.
2. Einstellungen → Geraete & Dienste → Integration hinzufuegen → **Squeezebox Sendspin Radio**.
   Ein Radio im Netz wird automatisch erkannt (an seiner Hardware-Adresse); sonst die IP von Hand eintragen.
3. IP von Music Assistant, Name und Sprache angeben, dazu das **SSH-Passwort des Radios** (ab Werk `1234`). Es wird
   nur fuer diesen einen Vorgang gebraucht und nicht gespeichert.
4. **Neuen Linux-Kernel installieren** am besten eingeschaltet lassen, siehe unten.
5. Die Integration installiert den Player; das Radio startet neu und erscheint nach etwa zwei Minuten als Player in
   Music Assistant.

Mehrere Radios: den Vorgang fuer jedes wiederholen.

### Neuer Linux-Kernel

Auf Wunsch kommt der Kernel aus [squeezebox-kernel](https://github.com/olafkenfenheuer/squeezebox-kernel) mit (Linux 6.18
statt 2.6.26). Er liegt neben dem Originalsystem, das unverändert bleibt. Startet er dreimal nicht, läuft das Radio von
selbst mit dem alten Kernel weiter. Bei Radios mit einem anderen WLAN-Chip als dem getesteten (AR6002) wird nur der
Player installiert. Updates des Players bringen auch einen schon installierten neuen Kernel auf den aktuellen Stand.

### Nach einem Werksreset

Am Radio wieder Netzwerk und SSH einrichten und dann **dasselbe Radio noch einmal hinzufügen** (Schritt 2). Die Integration
erkennt es wieder und installiert alles neu. Name, Presets und Entitäten bleiben erhalten; Name, Sprache und Adressen aus
dem Formular werden dabei nicht übernommen.

Music Assistant legt das Radio nach einem Werksreset als neuen Player an, weil dabei auch dessen Geräteschlüssel gelöscht
wird. Den alten, nicht mehr verfügbaren Player dort bitte entfernen.

## Was angelegt wird

Am Geraet des Radios (Einstellungen → Geraete & Dienste → das Radio):

| Entitaet | Wirkung |
|---|---|
| `light.<radio>_display` | Display an/aus, Helligkeit (ohne Angabe gilt die Einstellung im Radio-Menue) |
| `select.<radio>_screen_off` | automatisch ausschalten nach Nie/1/5/15/60 Minuten ohne Wiedergabe |
| `select.<radio>_preset_1` … `_6` | was die Preset-Tasten am Radio abspielen |
| `select.<radio>_group` | welche Wiedergabegruppe die Plus-Taste am Radio ein- und ausschaltet |
| `button.<radio>_restart` | startet das Radio neu |
| `sensor.<radio>_kernel` | welcher Linux-Kernel auf dem Radio läuft (braucht einen Player neuer als v0.7.0) |
| `sensor.<radio>_battery` | Akkustand (nur bei Radios mit Akku) |
| `binary_sensor.<radio>_battery_charging` | ob der Akku geladen wird (nur bei Radios mit Akku) |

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
