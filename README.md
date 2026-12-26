# Squeezebox Sendspin Radio for Home Assistant

Home Assistant integration for [squeezebox-sendspin](https://github.com/olafkenfenheuer/squeezebox-sendspin): a
custom Sendspin player for the Logitech **Squeezebox Radio** / **UE Smart Radio**. This integration installs the
player on the radio for you and then sets up presets, a group button and display control in Home Assistant -
no helper entities or hand-written automations required.

![Now playing](docs/screen-wiedergabe.png) ![Menu](docs/screen-menu-v5.png)

[Deutsche Fassung](README.de.md)

## Requirements

* [Music Assistant](https://www.home-assistant.io/integrations/music_assistant/) set up in Home Assistant.
* A Logitech **Squeezebox Radio** or **UE Smart Radio** (model X-R0001) running **Squeezebox firmware 7.7.3**, with
  SSH switched on (Settings → Advanced → Remote Access).
* [HACS](https://hacs.xyz/).

## Installation

1. In HACS, add the custom repository `https://github.com/olafkenfenheuer/ha-squeezebox-sendspin` as an
   *Integration*, then install **Squeezebox Sendspin Radio**. Restart Home Assistant afterwards.
2. Settings → Devices & Services → Add Integration → **Squeezebox Sendspin Radio**.
   A radio on the network is found automatically (by its hardware address); otherwise enter its IP manually.
3. Enter the Music Assistant host, a name and a language, plus the radio's **SSH password** (factory default
   `1234`). It is used only for this one step and is never stored.
4. The integration installs the player; the radio restarts and appears as a player in Music Assistant after about a
   minute.

For more than one radio, repeat the process for each.

## What gets created

On the radio's device page (Settings → Devices & Services → the radio):

| Entity | Effect |
|---|---|
| `light.<radio>_display` | display on/off, brightness (without a value, the radio menu's own setting applies) |
| `light.<radio>_clock_color` | free RGB color of the idle clock and its accents, with color picker; off restores the default white/turquoise look |
| `select.<radio>_screen_off` | turn the display off automatically after never/1/5/15/60 minutes without playback |
| `select.<radio>_clock_theme` | clock design on the idle screen: Classic / Compact / Focus / Fat (stored on the radio, also selectable in the radio menu) |
| `select.<radio>_preset_1` … `_6` | what the preset buttons on the radio play |
| `select.<radio>_group` | which playback group the radio's plus button joins or leaves |

Presets and the group play or switch immediately when chosen in Home Assistant - just like pressing the matching
button on the radio.

**Station and playlist list:** filled in automatically, through Home Assistant's own media browser - no separate
Music Assistant token needed. Right after setup it can take a minute before the list is ready; any preset can
also be set directly with the service `squeezebox_sendspin.set_preset`, for a media link not in that list.

## Changing settings

Via the three dots on the device page → the integration's settings: change the Music Assistant host, update the
firmware to the latest release, change the display language, or remove the radio (restores the original
interface). Each of these asks for the SSH password again if needed.

### Buttons as automation triggers

Under **Button presses to send to Home Assistant**, every physical button can be enabled or disabled individually,
including **presets 1–6, plus and bell**. The selection is stored on the radio as `/etc/sendspin-buttons`; the
integration then restarts the Sendspin client. When the expanded selection is first opened, presets, plus and bell
are enabled to preserve their existing functions. **Disabling one of these buttons also stops its existing Home
Assistant function**: a preset no longer plays media, plus no longer switches groups, and the bell no longer fires
its bell event, because the firmware sends no webhook. The technical status report is not a button and is always sent.

Every transmitted button fires `squeezebox_sendspin_button`; the bell additionally fires the existing
`squeezebox_sendspin_bell` event. Listen for this event under **Developer tools → Events**, then press the
desired button. Use **Event** as the automation
trigger:

```yaml
triggers:
  - trigger: event
    event_type: squeezebox_sendspin_button
    event_data:
      button: playpause
      entry_id: YOUR_ENTRY_ID
actions:
  - action: light.toggle
    target:
      entity_id: light.your_light
```

The event contains `name`, `entry_id`, `button`, `device_id` and `mac`. Available `button` values are `home`,
`back`, `play`, `playpause` (the separate pause button), `next`, `previous`, `mute`, `power`, `wheel_press`,
`volume_up`, `volume_down`, `preset_1` through `preset_6`, `plus` and `glocke` — provided the button is enabled.

To notify on every enabled button of one radio, omit `button` and keep its `entry_id`. This example reuses one
notification per radio and button instead of creating a new notification for every press:

```yaml
alias: Squeezebox Radio - all buttons
triggers:
  - trigger: event
    event_type: squeezebox_sendspin_button
    event_data:
      entry_id: YOUR_ENTRY_ID
actions:
  - action: persistent_notification.create
    data:
      notification_id: "squeezebox_{{ trigger.event.data.entry_id }}_{{ trigger.event.data.button }}"
      title: "Button on {{ trigger.event.data.name }}"
      message: "Button: {{ trigger.event.data.button }}"
mode: queued
max: 20
```

Omit `event_data` entirely to react to buttons from every configured radio. You can find a radio's
`entry_id` in the event data under **Developer tools → Events**. It is Home Assistant's internal config-entry
ID, not the MAC address, device ID or webhook ID.

Button events, the options flow, documentation and on-device tests were prepared with **Mistral Vibe**.
All 19 enabled buttons and the suppression of disabled buttons were tested on a Squeezebox Radio.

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
