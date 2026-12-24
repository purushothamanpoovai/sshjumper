"""``-M``: keep a jump chain's SSH connections open and reuse them (ControlMaster).

Only active when ``-M`` is given: ``-M`` / ``-M 30m`` opens (or reuses) a master
on every hop, ``-M status`` and ``-M close`` inspect / close them without
logging in. The sockets live in a private 0700 folder; ``%C`` names them after
user, host and port, so a jump host is shared by every server behind it.
"""

from __future__ import annotations

import os
import re
import stat
import subprocess
import tempfile
import time
from pathlib import Path

from sshjumper_cli.paths import check_private_file, sshjumper_dir

DEFAULT_SECONDS = 600          # -M alone: 10 minutes
MAX_SECONDS = 12 * 3600        # a forgotten master never stays for days
ACTIONS = ("close", "status")
_DURATION_RE = re.compile(r"^(\d+)([smh]?)$")
_UNIX_SOCKET_MAX = 100         # sun_path is 104-108 bytes; %C adds 40 characters
CONTROL_SSH_OPTIONS = frozenset({"controlmaster", "controlpath", "controlpersist"})
# A kept master on a dead network (sleep, VPN drop) would hang new sessions;
# used only when the server sets no keep_alive (the first value in a block wins).
_DEAD_LINK_LINES = ("ServerAliveInterval 15", "ServerAliveCountMax 3")


class UnsafeSocketDir(ValueError):
    """The socket folder is not a private folder of this user."""


def parse_duration(text: str) -> int | None:
    """Seconds for ``90s`` / ``10m`` / ``2h`` / ``600``; None if it is not a duration."""
    match = _DURATION_RE.match(text.strip().lower())
    if not match:
        return None
    value = int(match.group(1)) * {"": 1, "s": 1, "m": 60, "h": 3600}[match.group(2)]
    return value if value > 0 else None


def is_control_value(text: str) -> bool:
    """True if ``text`` is a value ``-M`` takes (otherwise it is the server name)."""
    return text in ACTIONS or parse_duration(text) is not None


def resolve(value: str | None) -> tuple[str, int]:
    """``-M`` value -> ("open", seconds) | ("close", 0) | ("status", 0)."""
    if value in ACTIONS:
        return value, 0
    seconds = DEFAULT_SECONDS if value in (None, "", "open") else parse_duration(value)
    if seconds is None:
        raise ValueError(f"-M: expected a time (90s, 10m, 2h), close or status, not {value!r}")
    if seconds > MAX_SECONDS:
        raise ValueError("-M: at most 12h")
    return "open", seconds


def socket_dir(create: bool = True) -> Path:
    """Private folder for the sockets (short /tmp fallback for long home paths)."""
    folder = sshjumper_dir() / "sockets"
    if len(str(folder)) + 41 > _UNIX_SOCKET_MAX:
        folder = Path(tempfile.gettempdir()) / f"sshjumper-cm-{os.getuid()}"
    if create:
        try:
            folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        except OSError as exc:
            raise UnsafeSocketDir(f"-M: cannot create {folder}: {exc.strerror}") from None
    try:
        info = os.lstat(folder)
    except FileNotFoundError:
        return folder
    # Never follow a link or use a folder someone else made (shared /tmp).
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid():
        raise UnsafeSocketDir(f"-M: {folder} is not a folder owned by you; remove it and retry")
    if info.st_mode & 0o077:
        os.chmod(folder, 0o700)
    try:
        check_private_file(folder)
    except ValueError as exc:
        raise UnsafeSocketDir(f"-M: {exc}") from None
    return folder


def config_lines(seconds: int) -> list[str]:
    """ssh_config lines for every hop block."""
    from sshjumper_cli.ssh_config import config_path_value

    return [
        "ControlMaster auto",
        f"ControlPath {config_path_value(f'{socket_dir()}/%C')}",
        f"ControlPersist {seconds}",
        *_DEAD_LINK_LINES,
    ]


def describe(seconds: int) -> str:
    if seconds % 3600 == 0:
        return f"{seconds // 3600}h"
    if seconds % 60 == 0:
        return f"{seconds // 60}m"
    return f"{seconds}s"


def _ctl(config: Path, alias: str, command: str) -> bool:
    try:
        return subprocess.run(
            ["ssh", "-F", str(config), "-O", command, alias],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            timeout=10, check=False,
        ).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def is_open(config: Path, alias: str) -> bool:
    return _ctl(config, alias, "check")


def close(config: Path, alias: str) -> bool:
    return _ctl(config, alias, "exit")


def socket_path(config: Path, alias: str) -> Path | None:
    """Expanded ControlPath of ``alias`` (from ``ssh -G``)."""
    try:
        out = subprocess.run(
            ["ssh", "-G", "-F", str(config), alias],
            capture_output=True, text=True, timeout=10, check=False,
        ).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    for line in out.splitlines():
        if line.lower().startswith("controlpath "):
            return Path(line.split(None, 1)[1])
    return None


def opened_at(config: Path, alias: str) -> str | None:
    path = socket_path(config, alias)
    try:
        return time.strftime("%H:%M", time.localtime(path.stat().st_mtime)) if path else None
    except OSError:
        return None
