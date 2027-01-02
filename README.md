# Squeezebox Sendspin Radio for Home Assistant

Home Assistant integration for [squeezebox-sendspin](https://github.com/olafkenfenheuer/squeezebox-sendspin): a
custom Sendspin player for the Logitech **Squeezebox Radio** / **UE Smart Radio**. This integration installs the
player on the radio for you and then sets up presets, a group button and display control in Home Assistant -
no helper entities or hand-written automations required.

![Now playing](docs/screen-wiedergabe.png) ![Menu](docs/screen-menu-v5.png)

[Deutsche Fassung](README.de.md)

## The three projects

* [squeezebox-sendspin](https://github.com/olafkenfenheuer/squeezebox-sendspin): the player: music, display, buttons and menu
* **ha-squeezebox-sendspin** (this project): the Home Assistant integration: installs player and kernel and controls the radio
* [squeezebox-kernel](https://github.com/olafkenfenheuer/squeezebox-kernel): the new Linux kernel 6.18, optional

## Requirements

* [Music Assistant](https://www.home-assistant.io/integrations/music_assistant/) set up in Home Assistant.
* A Logitech **Squeezebox Radio** or **UE Smart Radio** (model X-R0001) running **Squeezebox firmware 7.7.3**, with
  SSH switched on (*Settings → Advanced → Remote Login → Enable SSH*). To leave the initial
  setup, choose the language and then hold the left arrow for several seconds. In detail:
  [Prepare the radio](https://github.com/olafkenfenheuer/squeezebox-sendspin#1-prepare-the-radio).
* [HACS](https://hacs.xyz/).

## Installation

1. In HACS, add the custom repository `https://github.com/olafkenfenheuer/ha-squeezebox-sendspin` as an
   *Integration*, then install **Squeezebox Sendspin Radio**. Restart Home Assistant afterwards.
2. Settings → Devices & Services → Add Integration → **Squeezebox Sendspin Radio**.
   A radio on the network is found automatically (by its hardware address); otherwise enter its IP manually.
3. Enter the Music Assistant host, a name and a language, plus the radio's **SSH password** (factory default
   `1234`). It is used only for this one step and is never stored.
4. It is best to leave **Install the new Linux kernel** switched on, see below.
5. The integration installs the player; the radio restarts and appears as a player in Music Assistant after about two
   minutes.

For more than one radio, repeat the process for each.

### New Linux kernel

Optionally, the kernel from [squeezebox-kernel](https://github.com/olafkenfenheuer/squeezebox-kernel) is installed as well
(Linux 6.18 instead of 2.6.26). It sits next to the original system, which stays unchanged. If it fails to start three
times, the radio carries on with the old kernel by itself. On radios with a Wi-Fi chip other than the tested one (AR6002)
only the player is installed. Player updates also bring an already installed new kernel up to date.

### After a factory reset

Set up network and SSH on the radio again, then **add the same radio once more** (step 2). The integration recognises it and
installs everything again. Name, presets and entities are kept; name, language and addresses from the form are not used.

Music Assistant creates a new player for the radio after a factory reset, because the reset also deletes its device key.
Please remove the old, unavailable player there.

## What gets created

On the radio's device page (Settings → Devices & Services → the radio):

| Entity | Effect |
|---|---|
| `light.<radio>_display` | display on/off, brightness (without a value, the radio menu's own setting applies) |
| `select.<radio>_screen_off` | turn the display off automatically after never/1/5/15/60 minutes without playback |
| `select.<radio>_preset_1` … `_6` | what the preset buttons on the radio play |
| `select.<radio>_group` | which playback group the radio's plus button joins or leaves |
| `button.<radio>_restart` | restarts the radio |
| `sensor.<radio>_kernel` | which Linux kernel the radio runs (needs a player newer than v0.7.0) |
| `sensor.<radio>_battery` | battery level (only on radios with a battery) |
| `binary_sensor.<radio>_battery_charging` | whether the battery is charging (only on radios with a battery) |

Presets and the group play or switch immediately when chosen in Home Assistant - just like pressing the matching
button on the radio.

**Station and playlist list:** filled in automatically, through Home Assistant's own media browser - no separate
Music Assistant token needed. Right after setup it can take a minute before the list is ready; any preset can
also be set directly with the service `squeezebox_sendspin.set_preset`, for a media link not in that list.

## Changing settings

Via the three dots on the device page → the integration's settings: change the Music Assistant host, update the
firmware to the latest release, change the display language, or remove the radio (restores the original
interface). Each of these asks for the SSH password again if needed.

## Security

The radio only speaks an outdated SSH (dropbear from 2014). This integration enables the legacy algorithms needed
for that **only for the connection to that one device**, nowhere else in Home Assistant. The SSH password is never
stored, only held in memory for the current action.

## Troubleshooting

* **Home Assistant also offers to set up a "squeezebox" / "Lyrion Music Server" integration:** this is Home
  Assistant's own, unrelated built-in integration for a real Logitech/Lyrion Media Server. It reacts to the
  radio's hardware address the same way this integration's discovery does, even though no such server is
  running - only the Sendspin player installed by this integration. Choose **Ignore** on it; it can reappear
  whenever the radio gets a new DHCP lease (for example after a reboot), and can be ignored again each time
  without affecting the radio or this integration.

## License

Apache 2.0, see [LICENSE](LICENSE).
