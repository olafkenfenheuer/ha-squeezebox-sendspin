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
import re
import tarfile

import aiohttp
import asyncssh

from .const import KERNEL_ARCHIVE, KERNEL_URL, RELEASE_ARCHIVE, RELEASE_URL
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
    "&& chmod 600 /root/.ssh/authorized_keys && echo hinterlegt"
)

# Original-Kernel: "Baby Board" in cpuinfo. Der neue Kernel (squeezebox-kernel) nennt das Geraet im Device Tree.
# Ergebnis als Text: dropbear 0.49 schickt den Rueckgabewert manchmal nicht mit (exit_status ist dann None).
_IS_RADIO_CMD = (
    "{ grep -q 'Baby Board' /proc/cpuinfo || grep -q 'Squeezebox Radio' /proc/device-tree/model; } && echo radio"
)


# Der neue Kernel passt nur zum Radio mit AR6002-WLAN-Chip (neuere ab Revision 9 haben einen anderen) und holt dessen
# Firmware beim Start aus dem Originalsystem - deshalb muss genau die getestete Datei dort liegen. Im neuen Kernel
# selbst ist das schon bewiesen.
_KERNEL_OK_CMD = (
    "case $(uname -r) in 6.*) echo passt;; 2.6.26.8-rt16) "
    "r=$(sed -n 's/^Revision[^:]*: *0*//p' /proc/cpuinfo); "
    "[ ${r:-0} -lt 9 ] && md5sum /lib/atheros/athwlan.bin | grep -q ^aa9283c9164b10ff18f8a3bd7ad647e8 && echo passt;; esac"
)
_KERNEL_DIR = "/etc/neu-kernel"
# Platzhalter fuer die WLAN-Adresse im Startmodul (gleiche Laenge, siehe board/fest/mac.py)
# Zaehler der Fehlversuche auf 0 (siehe neu-kernel.sh)
_RESET_COUNTER = "printf 'SBK0--------' | ./pmem w 0x7801c010 12"
_MAC_PLACEHOLDER = b"ath6kl_core.mac=00:04:20:00:00:00"
# So viel muss danach fuer kuenftige Player-Updates frei bleiben
_RESERVE_KB = 1800


class InstallError(Exception):
    """Installation auf dem Radio fehlgeschlagen."""


class RadioInstaller:
    """Eine Installation (oder ein Entfernen) auf genau einem Radio."""

    def __init__(self, session: aiohttp.ClientSession) -> None:
        self._session = session
        self._release: dict[str, bytes] | None = None
        self._kernel: dict[str, bytes] | None = None

    async def _fetch_release(self) -> dict[str, bytes]:
        """Das neueste Release von GitHub laden (einmal je Installer-Instanz)."""
        if self._release is None:
            self._release = await self._fetch_archive(RELEASE_URL, RELEASE_ARCHIVE)
        return self._release

    async def _fetch_kernel(self) -> dict[str, bytes]:
        """Das neueste Kernelpaket von GitHub laden."""
        if self._kernel is None:
            files = await self._fetch_archive(KERNEL_URL, KERNEL_ARCHIVE)
            if not {"start.ko", "pmem", "neu-kernel.sh"} <= files.keys():
                raise InstallError("Das Kernelpaket ist unvollstaendig.")
            if files["start.ko"].count(_MAC_PLACEHOLDER) != 1:
                raise InstallError("Das Kernelpaket passt nicht zu dieser Version der Integration.")
            self._kernel = files
        return self._kernel

    async def _fetch_archive(self, url: str, name: str) -> dict[str, bytes]:
        try:
            return await self._download(url, name)
        except (aiohttp.ClientError, TimeoutError, tarfile.TarError) as err:
            raise InstallError(f"{name} nicht von GitHub ladbar: {err or type(err).__name__}") from err

    async def _download(self, url: str, name: str) -> dict[str, bytes]:
        async with self._session.get(f"{url}/{name}", timeout=aiohttp.ClientTimeout(total=60)) as r:
            r.raise_for_status()
            archive = await r.read()
        async with self._session.get(
            f"{url}/{name}.sha256", timeout=aiohttp.ClientTimeout(total=30)
        ) as r:
            r.raise_for_status()
            expected = (await r.text()).split()[0]
        got = hashlib.sha256(archive).hexdigest()
        if got != expected:
            raise InstallError(f"Pruefsumme von {name} stimmt nicht ({got} statt {expected})")
        files: dict[str, bytes] = {}
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
            for member in tar.getmembers():
                if member.isfile():
                    extracted = tar.extractfile(member)
                    if extracted:
                        # "squeezebox-sendspin/build/sendspin-radio" -> "build/sendspin-radio"
                        files[member.name.split("/", 1)[1]] = extracted.read()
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
            raise InstallError(f"Keine SSH-Verbindung zu {host}: {err or type(err).__name__}") from err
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
        if "hinterlegt" not in (result.stdout or ""):
            raise InstallError(f"Schluessel konnte nicht auf dem Radio hinterlegt werden: {result.stderr}")
        return key.export_private_key().decode()

    async def _put(self, conn: asyncssh.SSHClientConnection, data: bytes, target: str, mode: str) -> None:
        """Datei schreiben und per Pruefsumme bestaetigen, wie install.sh es tut."""
        digest = hashlib.md5(data).hexdigest()
        for attempt in range(3):
            await conn.run(f"cat > {target}.neu", input=data, encoding=None, timeout=180)
            check = await conn.run(f"md5sum {target}.neu", timeout=20)
            if digest in (check.stdout or ""):
                await conn.run(f"mv {target}.neu {target}; chmod {mode} {target}", timeout=20)
                recheck = await conn.run(f"md5sum {target}", timeout=20)
                if digest in (recheck.stdout or ""):
                    return
            if attempt < 2:
                continue
        raise InstallError(f"Uebertragen von {target} fehlgeschlagen.")

    async def _install_kernel(self, conn: asyncssh.SSHClientConnection, files: dict[str, bytes]) -> None:
        """Neuen Kernel neben das Originalsystem legen. Solange "aus" existiert, bleibt das Radio beim alten; ein
        Abbruch schadet also nicht. Startet der neue dreimal nicht, bleibt es von selbst beim alten."""
        mac = ((await conn.run("cat /sys/class/net/eth0/address", timeout=10)).stdout or "").strip()
        if not re.fullmatch(r"([0-9a-f]{2}:){5}[0-9a-f]{2}", mac):
            raise InstallError("Hardware-Adresse des Radios nicht lesbar.")
        module = files["start.ko"].replace(_MAC_PLACEHOLDER, b"ath6kl_core.mac=" + mac.encode())
        digest = hashlib.md5(module).hexdigest()
        state = await conn.run(
            f"cd {_KERNEL_DIR} 2>/dev/null && [ ! -f aus ] && md5sum start.ko pmem neu-kernel.sh; echo fertig",
            timeout=30, check=False,
        )
        wanted = [digest] + [hashlib.md5(files[n]).hexdigest() for n in ("pmem", "neu-kernel.sh")]
        if all(d in (state.stdout or "") for d in wanted):
            await conn.run(f"cd {_KERNEL_DIR} && {_RESET_COUNTER}", timeout=20, check=False)
            return
        # zuerst sperren, dann Platz schaffen
        await conn.run(
            f"mkdir -p {_KERNEL_DIR}; touch {_KERNEL_DIR}/aus; rm -f {_KERNEL_DIR}/start.*; sync", timeout=30, check=False
        )
        df = await conn.run("df -k /mnt/storage | tail -n 1", timeout=10, check=False)
        fields = (df.stdout or "").split()
        free = int(fields[3]) if len(fields) > 3 and fields[3].isdigit() else 0
        if free < len(module) // 1024 + _RESERVE_KB:
            raise InstallError(f"Zu wenig Platz fuer den neuen Kernel ({free} KB frei).")
        await self._put(conn, module, f"{_KERNEL_DIR}/start.ko", "644")
        await self._put(conn, f"{digest}\n".encode(), f"{_KERNEL_DIR}/start.md5", "644")
        await self._put(conn, files["pmem"], f"{_KERNEL_DIR}/pmem", "755")
        await self._put(conn, files["neu-kernel.sh"], f"{_KERNEL_DIR}/neu-kernel.sh", "755")
        done = await conn.run(
            f"cd {_KERNEL_DIR} && sync && {_RESET_COUNTER} && rm aus && sync && echo frei",
            timeout=30, check=False,
        )
        if "frei" not in (done.stdout or ""):
            raise InstallError("Der neue Kernel liess sich nicht freigeben.")

    async def check_radio(self, host: str, password: str) -> str:
        """Verbinden, pruefen, dass es ein Squeezebox Radio ist, die MAC-Adresse liefern."""
        async with await self._connect(host, password) as conn:
            check = await conn.run(_IS_RADIO_CMD, timeout=10, check=False)
            if "radio" not in (check.stdout or ""):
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
        new_kernel: bool = False,
    ) -> tuple[str, str]:
        """Den Player installieren. Gibt (MAC-Adresse, Client-Key) zurueck.

        Mit Passwort verbunden wird dabei ein neuer Key erzeugt und auf dem Radio hinterlegt
        (ueberschreibt einen eventuell vorhandenen); mit einem Key verbunden bleibt der
        unveraendert - er ist dort ja schon hinterlegt. So liefert dieser Aufruf immer den
        Key, der in der ConfigEntry gespeichert werden sollte.

        Der neue Kernel kommt mit, wenn er gewuenscht oder auf dem Radio schon vorhanden ist. Passt er nicht
        zum Radio, wird nur der Player installiert.
        """
        files = await self._fetch_release()
        version, _ = await fetch_latest_release(self._session)
        try:
            binary = files["build/sendspin-radio"]
        except KeyError as err:
            raise InstallError("build/sendspin-radio fehlt im Release-Archiv.") from err

        async with await self._connect(host, password=password, client_key=client_key) as conn:
            check = await conn.run(_IS_RADIO_CMD, timeout=10, check=False)
            if "radio" not in (check.stdout or ""):
                raise InstallError("Das ist kein Squeezebox Radio (oder SSH ist nicht aktiv).")

            # Alles laden und pruefen, bevor auf dem Radio etwas geaendert wird
            kernel = None
            present = await conn.run(f"[ -f {_KERNEL_DIR}/start.ko ] && echo vorhanden", timeout=10, check=False)
            if new_kernel or "vorhanden" in (present.stdout or ""):
                fits = await conn.run(_KERNEL_OK_CMD, timeout=10, check=False)
                if "passt" in (fits.stdout or ""):
                    kernel = await self._fetch_kernel()
                else:
                    _LOGGER.warning("Der neue Kernel passt nicht zu %s, installiere nur den Player", host)

            await self._put(conn, binary, "/usr/bin/sendspin-radio", "755")
            await self._put(conn, files["radio/sendspin-radio.sh"], "/etc/init.d/sendspin-radio.sh", "755")
            await self._put(conn, files["radio/sendspin-mixer.sh"], "/etc/sendspin-mixer.sh", "755")
            # Behebt den DHCP-Race beim reinen WLAN-Boot (siehe install.sh) - ohne diese zwei
            # Dateien bleibt ein nur ueber diese Integration installiertes/aktualisiertes Radio
            # bei den Werks-Originalen und kann nach einem Reboot ohne Ethernet-Kabel ohne
            # IP-Adresse stehen bleiben.
            await self._put(conn, files["radio/wpa_action"], "/etc/network/wpa_action", "755")
            await self._put(conn, files["radio/interfaces"], "/etc/network/interfaces", "644")
            await self._put(conn, f"ws://{ma_host}:8927/sendspin\n".encode(), "/etc/sendspin-url", "644")
            await self._put(conn, f"{name}\n".encode(), "/etc/sendspin-name", "644")
            await self._put(conn, f"{title}\n".encode(), "/etc/sendspin-titel", "644")
            await self._put(conn, f"{language}\n".encode(), "/etc/sendspin-sprache", "644")
            await self._put(conn, f"{ha_host} {ha_port} {webhook_id}\n".encode(), "/etc/sendspin-ha", "600")
            if version:
                await self._put(conn, f"{version}\n".encode(), "/etc/sendspin-version", "644")
            if kernel:
                await self._install_kernel(conn, kernel)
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

    async def reboot(self, host: str, client_key: str) -> None:
        """Radio neu starten; erst nach dem Trennen, damit die Verbindung sauber endet."""
        async with await self._connect(host, client_key=client_key) as conn:
            await conn.run("sync; (sleep 1; reboot) >/dev/null 2>&1 </dev/null &", timeout=10, check=False)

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
