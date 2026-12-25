"""Sendspin-Player auf ein Squeezebox Radio bringen - das Gegenstueck zu install.sh.

Die Radios sprechen nur veraltete SSH-Verfahren (dropbear 0.49 von 2014). asyncssh kann das,
wenn man sie ausdruecklich erlaubt - das gilt auch fuer Pubkey-Auth: ein moderner SSH-Client
bietet von sich aus rsa-sha2-* Signaturen an, die diese Dropbear-Version nicht versteht: ohne
"signature_algs": ["ssh-rsa"] schlaegt der Login mit "Permission denied" fehl, obwohl der Key
korrekt hinterlegt ist. Bewusst "signature_algs" statt des neueren "pubkey_signature_algs" -
Letzteres kennt nicht jede bei Nutzern tatsaechlich installierte asyncssh-Version (manifest.json
verlangt nur eine Mindestversion, keine Obergrenze) und wirft dann ein TypeError, das nicht als
InstallError abgefangen wird ("SSHClientConnectionOptions.prepare() got an unexpected keyword
argument"). "signature_algs" ist der aeltere, durchgehend unterstuetzte Name.
"""
from __future__ import annotations

import hashlib
import io
import logging
import tarfile

import aiohttp
import asyncssh

from .const import RELEASE_ARCHIVE, RELEASE_URL
from .release_info import fetch_latest_release

_LOGGER = logging.getLogger(__name__)

# Siehe install.sh: SSH_OPTS. Ohne diese Erweiterungen lehnt ein moderner SSH-Client das
# Radio schon beim Schluesselaustausch ab ("No matching key exchange algorithm").
_LEGACY_SSH_OPTIONS = {
    "server_host_key_algs": ["ssh-rsa"],
    "kex_algs": ["diffie-hellman-group14-sha1", "diffie-hellman-group1-sha1"],
    "encryption_algs": ["aes128-ctr", "aes128-cbc"],
    "mac_algs": ["hmac-sha1"],
    "signature_algs": ["ssh-rsa"],
}

# Wohin der erzeugte Public Key auf dem Radio kommt (busybox/dropbear erwartet ihn hier wie bei
# jedem gewoehnlichen Linux); persistiert ueber die UnionFS-Overlay (/mnt/storage), also auch
# ueber einen Neustart hinweg - nur ein Factory-Reset des Radios setzt ihn zurueck.
_AUTHORIZED_KEYS_CMD = (
    "mkdir -p /root/.ssh && chmod 700 /root/.ssh && "
    "cat > /root/.ssh/authorized_keys.neu && mv /root/.ssh/authorized_keys.neu /root/.ssh/authorized_keys "
    "&& chmod 600 /root/.ssh/authorized_keys"
)


class InstallError(Exception):
    """Installation auf dem Radio fehlgeschlagen."""


class RadioInstaller:
    """Eine Installation (oder ein Entfernen) auf genau einem Radio."""

    def __init__(self, session: aiohttp.ClientSession) -> None:
        self._session = session
        self._release: dict[str, bytes] | None = None

    async def _fetch_release(self) -> dict[str, bytes]:
        """Das neueste Release von GitHub laden (einmal je Installer-Instanz)."""
        if self._release is not None:
            return self._release
        async with self._session.get(f"{RELEASE_URL}/{RELEASE_ARCHIVE}", timeout=aiohttp.ClientTimeout(total=60)) as r:
            r.raise_for_status()
            archive = await r.read()
        async with self._session.get(
            f"{RELEASE_URL}/{RELEASE_ARCHIVE}.sha256", timeout=aiohttp.ClientTimeout(total=30)
        ) as r:
            r.raise_for_status()
            expected = (await r.text()).split()[0]
        got = hashlib.sha256(archive).hexdigest()
        if got != expected:
            raise InstallError(f"Pruefsumme des Release stimmt nicht ({got} statt {expected})")
        files: dict[str, bytes] = {}
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
            for member in tar.getmembers():
                if member.isfile():
                    extracted = tar.extractfile(member)
                    if extracted:
                        # "squeezebox-sendspin/build/sendspin-radio" -> "build/sendspin-radio"
                        files[member.name.split("/", 1)[1]] = extracted.read()
        self._release = files
        return files

    async def _connect(
        self, host: str, password: str | None = None, client_key: str | None = None
    ) -> asyncssh.SSHClientConnection:
        """Verbinden per Passwort oder per hinterlegtem Key - genau eines von beiden."""
        try:
            return await asyncssh.connect(
                host,
                username="root",
                password=password if client_key is None else None,
                known_hosts=None,
                client_keys=[asyncssh.import_private_key(client_key)] if client_key else None,
                connect_timeout=10,
                login_timeout=30,
                **_LEGACY_SSH_OPTIONS,
            )
        except asyncssh.PermissionDenied as err:
            if client_key is not None:
                raise InstallError(
                    "Der hinterlegte Schluessel wird vom Radio nicht mehr akzeptiert (z.B. nach einem "
                    "Factory-Reset). Einmal ueber 'Firmware aktualisieren' mit dem Passwort neu verbinden."
                ) from err
            raise InstallError("Falsches Passwort fuer das Radio.") from err
        except (asyncssh.Error, OSError) as err:
            raise InstallError(f"Keine SSH-Verbindung zu {host}: {err}") from err
        except TypeError as err:
            # z.B. eine zu alte installierte asyncssh-Version, die eine der _LEGACY_SSH_OPTIONS
            # noch nicht kennt - sonst kommt beim Nutzer nur ein nichtssagendes "Unknown error
            # occurred" an, ohne dass klar wird, woran es liegt.
            raise InstallError(f"Unerwarteter SSH-Verbindungsfehler ({err}).") from err

    async def _ensure_key(self, conn: asyncssh.SSHClientConnection, client_key: str | None) -> str:
        """Ohne vorhandenen Key einen neuen erzeugen und auf dem Radio hinterlegen; mit einem
        vorhandenen Key (gerade per Key verbunden) nichts tun - der steht dort schon."""
        if client_key is not None:
            return client_key
        key = asyncssh.generate_private_key("ssh-rsa", key_size=2048)
        public_line = key.export_public_key().decode().strip()
        result = await conn.run(_AUTHORIZED_KEYS_CMD, input=f"{public_line}\n", timeout=20, check=False)
        if result.exit_status != 0:
            raise InstallError(f"Schluessel konnte nicht auf dem Radio hinterlegt werden: {result.stderr}")
        return key.export_private_key().decode()

    async def _put(self, conn: asyncssh.SSHClientConnection, data: bytes, target: str, mode: str) -> None:
        """Datei schreiben und per Pruefsumme bestaetigen, wie install.sh es tut."""
        digest = hashlib.md5(data).hexdigest()
        for attempt in range(3):
            result = await conn.run(f"cat > {target}.neu", input=data, encoding=None, timeout=60)
            if result.exit_status != 0:
                continue
            check = await conn.run(f"md5sum {target}.neu", timeout=20)
            if digest in (check.stdout or ""):
                await conn.run(f"mv {target}.neu {target}; chmod {mode} {target}", timeout=20)
                recheck = await conn.run(f"md5sum {target}", timeout=20)
                if digest in (recheck.stdout or ""):
                    return
            if attempt < 2:
                continue
        raise InstallError(f"Uebertragen von {target} fehlgeschlagen.")

    async def check_radio(self, host: str, password: str) -> str:
        """Verbinden, pruefen, dass es ein Squeezebox Radio ist, die MAC-Adresse liefern."""
        async with await self._connect(host, password) as conn:
            check = await conn.run("grep -q 'Baby Board' /proc/cpuinfo", timeout=10, check=False)
            if check.exit_status != 0:
                raise InstallError("Das ist kein Squeezebox Radio (oder SSH ist nicht aktiv).")
            mac = await conn.run("cat /sys/class/net/eth0/address", timeout=10)
            return mac.stdout.strip()

    async def install(
        self,
        host: str,
        password: str | None = None,
        client_key: str | None = None,
        *,
        ma_host: str,
        name: str,
        title: str,
        language: str,
        ha_host: str,
        ha_port: int,
        webhook_id: str,
    ) -> tuple[str, str]:
        """Den Player installieren. Gibt (MAC-Adresse, Client-Key) zurueck.

        Mit Passwort verbunden wird dabei ein neuer Key erzeugt und auf dem Radio hinterlegt
        (ueberschreibt einen eventuell vorhandenen); mit einem Key verbunden bleibt der
        unveraendert - er ist dort ja schon hinterlegt. So liefert dieser Aufruf immer den
        Key, der in der ConfigEntry gespeichert werden sollte.
        """
        files = await self._fetch_release()
        version, _ = await fetch_latest_release(self._session)
        try:
            binary = files["build/sendspin-radio"]
        except KeyError as err:
            raise InstallError("build/sendspin-radio fehlt im Release-Archiv.") from err

        async with await self._connect(host, password=password, client_key=client_key) as conn:
            check = await conn.run("grep -q 'Baby Board' /proc/cpuinfo", timeout=10, check=False)
            if check.exit_status != 0:
                raise InstallError("Das ist kein Squeezebox Radio (oder SSH ist nicht aktiv).")

            await self._put(conn, binary, "/usr/bin/sendspin-radio", "755")
            await self._put(conn, files["radio/sendspin-radio.sh"], "/etc/init.d/sendspin-radio.sh", "755")
            await self._put(conn, files["radio/sendspin-mixer.sh"], "/etc/sendspin-mixer.sh", "755")
            await self._put(conn, f"ws://{ma_host}:8927/sendspin\n".encode(), "/etc/sendspin-url", "644")
            await self._put(conn, f"{name}\n".encode(), "/etc/sendspin-name", "644")
            await self._put(conn, f"{title}\n".encode(), "/etc/sendspin-titel", "644")
            await self._put(conn, f"{language}\n".encode(), "/etc/sendspin-sprache", "644")
            await self._put(conn, f"{ha_host} {ha_port} {webhook_id}\n".encode(), "/etc/sendspin-ha", "600")
            if version:
                await self._put(conn, f"{version}\n".encode(), "/etc/sendspin-version", "644")
            # Zuletzt der Autostart, damit ein Abbruch vorher nichts veraendert (wie install.sh)
            await self._put(conn, files["radio/rcS.local"], "/etc/init.d/rcS.local", "755")

            await conn.run("rm -f /etc/sendspin-aus /etc/sendspin-einmal; sync", timeout=20, check=False)
            mac = await conn.run("cat /sys/class/net/eth0/address", timeout=10)
            new_client_key = await self._ensure_key(conn, client_key)
            await conn.run("(sleep 1; reboot) >/dev/null 2>&1 </dev/null &", timeout=10, check=False)
            return mac.stdout.strip(), new_client_key

    async def set_language(self, host: str, password: str, language: str) -> None:
        """Sprache auf dem Radio umstellen (/etc/sendspin-sprache) und den Client neu starten."""
        async with await self._connect(host, password) as conn:
            await self._put(conn, f"{language}\n".encode(), "/etc/sendspin-sprache", "644")
            await conn.run("killall sendspin-radio", timeout=10, check=False)

    async def set_name(self, host: str, password: str, name: str) -> None:
        """Namen auf dem Radio umstellen (/etc/sendspin-name, wie Music Assistant es anzeigt)."""
        async with await self._connect(host, password) as conn:
            await self._put(conn, f"{name}\n".encode(), "/etc/sendspin-name", "644")
            await conn.run("killall sendspin-radio", timeout=10, check=False)

    async def set_buttons(self, host: str, password: str | None = None,
                          client_key: str | None = None, buttons: dict[str, bool] | None = None) -> None:
        """Button-Filter auf dem Radio schreiben (/etc/sendspin-buttons) und Client neu starten.

        Format der Datei: eine Zeile pro Taste "name=0|1". Die Firmware liest das beim Start
        (siehe app/ha.h, ButtonFilter). Der technische "status"-Report ist keine Taste und
        wird immer gesendet.
        """
        if buttons is None:
            buttons = {}
        lines = [f"{name}={1 if on else 0}" for name, on in sorted(buttons.items())]
        data = ("\n".join(lines) + "\n").encode() if lines else b""
        async with await self._connect(host, password=password, client_key=client_key) as conn:
            await self._put(conn, data, "/etc/sendspin-buttons", "644")
            await conn.run("killall sendspin-radio", timeout=10, check=False)

    async def uninstall(self, host: str, password: str) -> None:
        """Player entfernen, Originaloberflaeche wiederherstellen (wie install.sh -u)."""
        async with await self._connect(host, password) as conn:
            await conn.run(
                "rm -f /etc/init.d/rcS.local /etc/init.d/sendspin-radio.sh /usr/bin/sendspin-radio "
                "/etc/sendspin-* /etc/.sendspin*; sync",
                timeout=20,
                check=False,
            )
            await conn.run("(sleep 1; reboot) >/dev/null 2>&1 </dev/null &", timeout=10, check=False)
