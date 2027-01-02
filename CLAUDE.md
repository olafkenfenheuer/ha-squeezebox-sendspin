# CLAUDE.md

Home Assistant custom integration `squeezebox_sendspin` (HACS, domain `squeezebox_sendspin`) for the
companion firmware repo **squeezebox-sendspin** (a from-scratch Sendspin player replacing the stock
firmware on a Logitech Squeezebox Radio / UE Smart Radio). This integration is what *installs* that
firmware onto a radio (over SSH, factory password `1234` unless changed) and then exposes presets, a
group button, display control and a firmware `update` entity in Home Assistant - no hand-written
automations or helper entities. Default branch: `master`. Not an official Logitech/Sendspin project.

## Layout

- `custom_components/squeezebox_sendspin/`
  - `const.py` - `DOMAIN`, all `CONF_*` keys, `DEFAULT_SSH_PASSWORD = "1234"`, `LANGUAGES`
    (de/en/fr/es/nl), `SCREEN_OFF_MINUTES = [0, 1, 5, 15, 60]`, `DISPLAY_PORT = 8929` (must match
    the firmware's webhook listener in `squeezebox-sendspin`'s `app/ha.h`), release URLs
  - `config_flow.py` - `SqueezeboxSendspinConfigFlow`: DHCP auto-discovery (`dhcp: macaddress:
    000420*` in `manifest.json`) or manual IP entry → `async_step_confirm` installs the firmware via
    `RadioInstaller` and creates the entry (`CONF_MAC`, a fresh `secrets.token_hex(16)` webhook ID).
    `_resolve_password()` falls back to `DEFAULT_SSH_PASSWORD` when the field is left empty - the
    password itself is **never stored**, only used for the one SSH session.
    `SqueezeboxSendspinOptionsFlow` reuses the same install path for later changes: reconfigure MA
    host, change language, or trigger a firmware update (`async_step_mass` / `async_step_language` /
    `async_step_update`)
  - `installer.py` - `RadioInstaller`: does over SSH (via `asyncssh`) what a human would do with the
    firmware repo's `install.sh`/`get.sh` by hand - downloads the latest release, copies files,
    restarts the radio. `_LEGACY_SSH_OPTIONS` enables the old key-exchange/cipher/MAC algorithms the
    radio's `dropbear` still requires, plus `signature_algs: ["ssh-rsa"]` - without it a modern
    client offers `rsa-sha2-*` first and this `dropbear 0.49` rejects it even with a correct key.
    Use `signature_algs`, not the newer `pubkey_signature_algs` - users may have an older
    `asyncssh` already installed (`manifest.json` only sets a minimum version) that raises a
    `TypeError` on the newer name, which isn't an `asyncssh.Error`/`OSError` and so isn't caught -
    that is exactly what happened in production once (see commit history). `_connect()` catches
    `TypeError` too now, as a safety net for the next such mismatch. `install()` takes *either*
    `password` *or* `client_key` and returns `(mac, client_key)`:
    connected by password it generates a fresh RSA keypair and pushes the public half to
    `/root/.ssh/authorized_keys` (persists across reboots in the radio's unionfs overlay, wiped only
    by a factory reset); connected by key it leaves the existing key alone and returns it unchanged.
    Callers are expected to store the returned key in the config entry.
  - `__init__.py` - `async_setup_entry`/`async_unload_entry`, `PLATFORMS = [BINARY_SENSOR, BUTTON, LIGHT, SELECT, SENSOR, UPDATE]`;
    `service: set_preset`; `_link_to_media_player_device()` merges this integration's device with the
    Music Assistant player device that shares the radio's MAC, so both show up on one device page;
    `_toggle_group()` backs the group-button select; listens for the firmware's status webhook
    (`SIGNAL_STATUS`, `EVENT_BELL`) to update entities and play chimes/announcements
  - `radio_data.py` - `RadioData`: per-radio state persisted via `Store` (`STORAGE_VERSION = 1`) -
    presets, selected group, screen-off minutes
  - `light.py` - `SendspinDisplayLight`: on/off + brightness, talks to the radio's webhook listener
    on `DISPLAY_PORT`
  - `select.py` - `SendspinPresetSelect` (×6, backed by `library.py`'s fetched titles),
    `SendspinGroupSelect` (toggle membership in a Music-Assistant player group),
    `SendspinScreenOffSelect` (`SCREEN_OFF_MINUTES`, German option labels via `_SCREEN_OFF_WORDS`)
  - `button.py` - `SendspinRestartButton`: reboots the radio over SSH with the stored key
  - `sensor.py` - `SendspinIpSensor`: diagnostic entity showing `radio.ip` (reported fresh by the
    radio on every status webhook, see `radio_data.py`) - not the possibly-stale `entry.data["host"]`
    saved at setup time, which doesn't track DHCP/network changes (the installer and `update.py`
    still connect via `entry.data["host"]`, so a changed IP breaks those until reconfigured; this
    sensor at least makes a stale `host` visible instead of a mysterious connection failure)
  - `update.py` - `SendspinFirmwareUpdate`: compares `/etc/sendspin-version` (reported by the radio,
    written by the firmware's `install.sh -V`) against `release_info.py`'s latest-GitHub-release
    check (`_CHECK_INTERVAL = 1h`). `supported_features` (hence the install button) only reports
    `INSTALL` once `CONF_SSH_KEY` is in the config entry - `async_install()` then calls
    `RadioInstaller.install()` with that key, no password prompt. Entries without a key yet (created
    before this existed) fall back to the password-based `Konfigurieren -> "Firmware aktualisieren"`
    options-flow step (`async_step_update`), which also plants the key for next time.
  - `release_info.py` - `fetch_latest_release()`, 1h TTL cache of the firmware repo's latest tag
  - `library.py` - `fetch_library()`: gets the preset dropdown's choices (radio stations +
    playlists) by calling the existing media player's own `media_player/browse_media` over Home
    Assistant's websocket - deliberately *not* a direct Music Assistant API call, so no separate MA
    auth token is ever needed
  - `helpers.py` - `slug()` (umlaut-safe), `find_media_player()`, `list_groups()`
  - `brand/icon.png` / `icon@2x.png` - also present directly in the integration folder (not just the
    repo-root `brand/`) so HACS's own brand-asset check passes even before/without a
    `home-assistant/brands` submission
  - `strings.json` / `translations/de.json`, `services.yaml` (just `set_preset`)
- No `tests/` directory yet - validation today is `python -m compileall` plus the two CI workflows
  below, not pytest.

## Commands

```bash
python -m compileall -q custom_components   # quick syntax check, no pytest suite exists yet
```

CI (`.github/workflows/`): `hassfest.yaml` (official HA manifest validation) and `hacs.yaml` (HACS
Action, category `integration`) must both stay green - `hacs/default` submissions require linking a
green run of each. `release-zip.yaml` attaches a `squeezebox_sendspin.zip` to every GitHub release
(for HACS's download counter).

Releases: Actions -> "Release" -> Run workflow (`release.yaml`, started by hand on `master`). It publishes the
`version` from `manifest.json` with the zip attached and fails if that version already exists.

## Conventions

- Bump `version` in `manifest.json` and cut a matching GitHub release for anything meant to reach
  users via HACS or via `update.py`'s install path - HACS and the `hacs/default` submission process
  both expect the live release to match the latest green commit.
- Never store or log the SSH password; `_resolve_password()` is the only place it should touch
  anything beyond a single `RadioInstaller` call. The generated `CONF_SSH_KEY` is not the user's
  password and is fine to store in the config entry - it's a credential this integration created
  and controls, exactly to avoid ever needing the real password again.
- Keep `DISPLAY_PORT` (8929) and the webhook command set here in sync with `app/ha.h` in the
  `squeezebox-sendspin` firmware repo - they're two halves of one protocol.
- When adding a user-facing string or a new language option, update both `strings.json` and
  `translations/de.json` (English lives in `strings.json`, there is no separate `en.json`).
- Prefer going through Home Assistant's own APIs (`browse_media`, the entity/device registries) over
  talking to Music Assistant directly - avoids a second authentication path and keeps this
  integration usable without any MA-side token.
- This talks to real hardware with an old SSH server (`asyncssh` + `_LEGACY_SSH_OPTIONS`) - changes
  to `installer.py` should be tested against an actual radio before release, not just compiled.
