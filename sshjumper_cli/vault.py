"""Encrypted secret store: named secrets, readable only on this machine.

Secrets are added with ``sshjumper --secret add NAME`` and referenced from the
config as ``$$NAME$$``. They are kept in ``~/.ssh/sshjumper/secrets.vault``,
encrypted with AES-256-GCM.

The vault key never sits next to the vault:

* ``keyring``: a random key held by the desktop keyring (Secret Service via
  ``secret-tool``), when one is running.
* ``machine``: a random key in ``~/.local/share/sshjumper/vault.key`` (0600),
  combined with this machine's id. A copied vault cannot be opened elsewhere.

The store protects secrets at rest, in backups and on other machines. It does
not protect against other code running as the same user.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import subprocess
import tempfile
from pathlib import Path

from sshjumper_cli.paths import check_private_file, sshjumper_dir

NAME_RE = re.compile(r"^[A-Z][A-Z0-9_]{0,63}$")
REF_RE = re.compile(r"^\$\$([A-Z][A-Z0-9_]{0,63})\$\$$")
_VERSION = 1
_KEYRING_ATTRS = ["service", "sshjumper", "item", "vault-key"]


class VaultError(ValueError):
    """A secret cannot be stored or read; the message says what to do."""


def vault_path() -> Path:
    value = os.environ.get("SSHJUMPERVAULTFILE")
    return Path(value).expanduser() if value else sshjumper_dir() / "secrets.vault"


def key_file_path() -> Path:
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / "sshjumper" / "vault.key"


def reference_name(value: object) -> str | None:
    """``NAME`` if ``value`` is exactly ``$$NAME$$``, else None."""
    if not isinstance(value, str):
        return None
    match = REF_RE.match(value.strip())
    return match.group(1) if match else None


def check_name(name: str) -> str:
    if not NAME_RE.match(name):
        raise VaultError(
            f"invalid secret name {name!r}: use capital letters, digits and _ (e.g. APP_PASSWORD)"
        )
    return name


# --- key storage -------------------------------------------------------------


def _machine_id() -> bytes:
    for path in ("/etc/machine-id", "/var/lib/dbus/machine-id"):
        try:
            value = Path(path).read_text().strip()
        except OSError:
            continue
        if value:
            return value.encode()
    if shutil.which("ioreg"):  # macOS
        out = subprocess.run(
            ["ioreg", "-rd1", "-c", "IOPlatformExpertDevice"],
            capture_output=True, text=True, check=False,
        ).stdout
        match = re.search(r'"IOPlatformUUID"\s*=\s*"([^"]+)"', out)
        if match:
            return match.group(1).encode()
    raise VaultError("cannot read this machine's id (/etc/machine-id)")


def _keyring_ready() -> bool:
    if not shutil.which("secret-tool") or not os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        return False
    try:
        probe = subprocess.run(
            ["secret-tool", "search", *_KEYRING_ATTRS],
            capture_output=True, check=False, timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False  # no keyring answering: use the machine key
    return probe.returncode in (0, 1)  # 1 = nothing stored yet, keyring answered


def _keyring_get() -> bytes | None:
    try:
        out = subprocess.run(
            ["secret-tool", "lookup", *_KEYRING_ATTRS],
            capture_output=True, text=True, check=False, timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise VaultError("the desktop keyring did not answer") from exc
    value = out.stdout.strip()
    return base64.b64decode(value) if out.returncode == 0 and value else None


def _keyring_set(key: bytes) -> None:
    try:
        out = subprocess.run(
            ["secret-tool", "store", "--label=sshjumper vault key", *_KEYRING_ATTRS],
            input=base64.b64encode(key).decode(), capture_output=True, text=True, check=False, timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise VaultError("the desktop keyring did not answer") from exc
    if out.returncode != 0:
        raise VaultError(f"keyring refused the vault key: {out.stderr.strip() or out.returncode}")


def _machine_key(create: bool) -> bytes | None:
    path = key_file_path()
    if not path.is_file():
        if not create:
            return None
        path.parent.mkdir(parents=True, exist_ok=True)
        os.chmod(path.parent, 0o700)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as handle:
            handle.write(secrets.token_bytes(32))
    check_private_file(path)
    raw = path.read_bytes()
    # Bind the key to this machine: the key file alone is not enough elsewhere.
    return hmac.new(raw, b"sshjumper-vault:" + _machine_id(), hashlib.sha256).digest()


def _load_key(store: str) -> bytes:
    if store == "keyring":
        if not _keyring_ready():
            raise VaultError("the vault key is in the desktop keyring, which is not available now")
        key = _keyring_get()
    elif store == "machine":
        key = _machine_key(create=False)
    else:
        raise VaultError(f"unknown key store {store!r} in {vault_path()}")
    if key is None:
        raise VaultError(
            "the vault key is missing (vault made on another machine or key removed); "
            f"remove {vault_path()} and add the secrets again"
        )
    return key


def _new_key() -> tuple[str, bytes]:
    if _keyring_ready():
        # The keyring entry is not tied to one vault file: reuse a key that is
        # already there, or another vault using it could no longer be opened.
        key = _keyring_get()
        if key is None or len(key) != 32:
            key = secrets.token_bytes(32)
            _keyring_set(key)
        return "keyring", key
    key = _machine_key(create=True)
    if key is None:
        raise VaultError(f"cannot create the vault key {key_file_path()}")
    return "machine", key


# --- vault file --------------------------------------------------------------


def _aes():
    try:
        from Cryptodome.Cipher import AES
    except ImportError as exc:
        from sshjumper_cli import deps

        deps.warn("Secret store", deps.mismatch() or f"{type(exc).__name__}: {exc}")
        raise VaultError("the encryption library is not available") from exc
    return AES


def _header(store: str) -> bytes:
    return json.dumps({"version": _VERSION, "store": store}, sort_keys=True).encode()


def _read() -> tuple[str | None, bytes | None, dict[str, str]]:
    path = vault_path()
    if not path.is_file():
        return None, None, {}
    check_private_file(path)
    try:
        doc = json.loads(path.read_text())
        store = doc["store"]
        nonce, data, tag = (base64.b64decode(doc[k]) for k in ("nonce", "data", "tag"))
    except (ValueError, KeyError, TypeError) as exc:
        raise VaultError(f"{path} is damaged") from exc
    key = _load_key(store)
    cipher = _aes().new(key, _aes().MODE_GCM, nonce=nonce)
    cipher.update(_header(store))
    try:
        plain = cipher.decrypt_and_verify(data, tag)
    except ValueError as exc:
        raise VaultError(
            f"{path} cannot be opened on this machine (wrong key or modified file)"
        ) from exc
    return store, key, json.loads(plain)


def _write(store: str, key: bytes, items: dict[str, str]) -> None:
    path = vault_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    nonce = secrets.token_bytes(12)
    cipher = _aes().new(key, _aes().MODE_GCM, nonce=nonce)
    cipher.update(_header(store))
    data, tag = cipher.encrypt_and_digest(json.dumps(items).encode())
    doc = {
        "version": _VERSION,
        "store": store,
        "nonce": base64.b64encode(nonce).decode(),
        "data": base64.b64encode(data).decode(),
        "tag": base64.b64encode(tag).decode(),
    }
    fd, tmp = tempfile.mkstemp(prefix=".secrets-", dir=path.parent)  # created 0600
    try:
        with os.fdopen(fd, "w") as handle:
            json.dump(doc, handle)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


# --- public API --------------------------------------------------------------

_CACHE: dict[str, str] | None = None


def names() -> list[str]:
    return sorted(_read()[2])


def store_kind() -> str | None:
    return _read()[0]


def get(name: str) -> str:
    global _CACHE
    if _CACHE is None:
        _CACHE = _read()[2]
    if name not in _CACHE:
        raise VaultError(f"secret {name} is not stored; run: sshjumper --secret add {name}")
    return _CACHE[name]


def put(name: str, value: str) -> str:
    """Store ``value``; returns the key store used."""
    global _CACHE
    check_name(name)
    store, key, items = _read()
    if store is None or key is None:
        store, key = _new_key()
    items[name] = value
    _write(store, key, items)
    _CACHE = None
    return store


def remove(name: str) -> bool:
    global _CACHE
    store, key, items = _read()
    if store is None or key is None or name not in items:
        return False
    del items[name]
    _write(store, key, items)
    _CACHE = None
    return True


def resolve(value: object, field: str) -> str | None:
    """Value of a secret field: ``$$NAME$$`` is looked up, plaintext is refused."""
    if value in (None, ""):
        return None
    name = reference_name(value)
    if name is None:
        raise VaultError(
            f"{field}: plaintext secrets are not allowed; store it with "
            f"'sshjumper --secret add NAME' and use $$NAME$$ here"
        )
    return get(name)
