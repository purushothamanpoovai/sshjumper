"""``sshjumper --secret add|list|remove|import``: manage the encrypted secret store."""

from __future__ import annotations

import getpass
import os
import re
import sys
from pathlib import Path

from sshjumper_cli import ui, vault
from sshjumper_cli.paths import (
    KEEPASS_MASTER_SECRET,
    default_config_path,
    default_password_path,
    extensions_state_path,
)

USAGE = """usage: sshjumper --secret add NAME       store a secret (typed hidden)
       sshjumper --secret list           show stored secret names (never values)
       sshjumper --secret remove NAME    delete a secret
       sshjumper --secret import         move plaintext secrets into the store

Use a stored secret in sshjconfig.yml as $$NAME$$, e.g.
  password: $$APP_PASSWORD$$
  totp: $$GATEWAY_TOTP$$
The KeePass master password is read from the secret KEEPASS_MASTER."""


def _error(message: str) -> int:
    print(ui.paint(f"✗ {message}", ui.RED, ui.BOLD), file=sys.stderr)
    return 1


def _ok(message: str) -> None:
    print(ui.paint("✓ ", ui.GREEN) + message)


def _ask(name: str) -> str | None:
    if not sys.stdin.isatty():
        _error("a terminal is needed to type the secret")
        return None
    try:
        value = getpass.getpass(f"Value for {name}: ")
    except (EOFError, KeyboardInterrupt):
        print(file=sys.stderr)
        _error("cancelled, nothing stored")
        return None
    if not value:
        _error("empty value, nothing stored")
        return None
    return value


def _add(name: str) -> int:
    vault.check_name(name)
    if name in vault.names():
        try:
            answer = input(f"{name} is already stored. Replace it? [y/N] ")
        except (EOFError, KeyboardInterrupt):
            print()
            answer = ""
        if answer.strip().lower() not in ("y", "yes"):
            return _error(f"{name} kept unchanged")
    value = _ask(name)
    if value is None:
        return 1
    store = vault.put(name, value)
    where = "desktop keyring" if store == "keyring" else "this machine only"
    _ok(f"{name} stored (encrypted, key: {where}). Use it as $${name}$$")
    return 0


def _list() -> int:
    names = vault.names()
    if not names:
        print("No secrets stored. Add one with: sshjumper --secret add NAME")
        return 0
    store = vault.store_kind()
    print(ui.paint(f"Secrets in {vault.vault_path()} (key: {store}):", ui.DIM))
    for name in names:
        print(f"  {name}")
    return 0


def _remove(name: str) -> int:
    if not vault.remove(name):
        return _error(f"{name} is not stored")
    _ok(f"{name} removed")
    return 0


# --- import ------------------------------------------------------------------


def _replace_value(path: Path, key: str, ref: str, lookup) -> bool:
    """Swap the plaintext ``key:`` value in a small YAML file for ``ref``.

    Edits the line in place (comments are kept) and writes only if the parsed
    result has ``ref`` exactly where ``lookup(data)`` reads it.
    """
    import yaml

    text = path.read_text(encoding="utf-8")
    pattern = re.compile(rf"^(\s*{re.escape(key)}\s*:\s*)\S.*$", re.MULTILINE)
    for match in pattern.finditer(text):
        new = text[:match.start()] + match.group(1) + ref + text[match.end():]
        try:
            if lookup(yaml.safe_load(new) or {}) != ref:
                continue
        except (yaml.YAMLError, AttributeError, TypeError):
            continue
        tmp = path.with_name(path.name + ".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(new)
        os.replace(tmp, path)
        return True
    return False


def _swap_or_warn(path: Path, key: str, lookup, where: str) -> None:
    ref = f"$${KEEPASS_MASTER_SECRET}$$"
    if not _replace_value(path, key, ref, lookup):
        print(ui.paint(f"! Stored, but {path} was not changed: set {where} to {ref} by hand "
                       "(the plaintext is still in the file).", ui.YELLOW))


def _store_plain(name: str, value: str, origin: str) -> None:
    vault.put(name, value)
    _ok(f"{origin} → secret {name}")


def _import() -> int:
    import yaml

    moved = 0

    pw_path = default_password_path()
    if pw_path.is_file():
        data = yaml.safe_load(pw_path.read_text(encoding="utf-8")) or {}
        value = (data.get("keepass") or {}).get("master_password") if isinstance(data, dict) else None
        if value and not vault.reference_name(value):
            _store_plain(KEEPASS_MASTER_SECRET, str(value), f"{pw_path} keepass.master_password")
            _swap_or_warn(pw_path, "master_password",
                          lambda d: d["keepass"]["master_password"], "keepass.master_password")
            moved += 1

    ext_path = extensions_state_path()
    if ext_path.is_file():
        data = yaml.safe_load(ext_path.read_text(encoding="utf-8")) or {}
        value = ((data.get("config") or {}).get("keepass") or {}).get("password") if isinstance(data, dict) else None
        if isinstance(value, str) and value and not vault.reference_name(value):
            if KEEPASS_MASTER_SECRET not in vault.names():
                _store_plain(KEEPASS_MASTER_SECRET, value, f"{ext_path} keepass.password")
            _swap_or_warn(ext_path, "password",
                          lambda d: d["config"]["keepass"]["password"], "config.keepass.password")
            moved += 1

    from sshjumper_cli import paths

    if paths._env_password_seen:
        print(ui.paint("! SSHJUMPERKEEPASSPASSWORD is set in your environment.", ui.YELLOW))
        if KEEPASS_MASTER_SECRET not in vault.names():
            print(f"  Store it with: sshjumper --secret add {KEEPASS_MASTER_SECRET}")
        print("  Then remove it from ~/.bashrc / ~/.profile and open a new shell.")

    moved += _report_config_plaintext()
    if moved == 0:
        print("No plaintext secrets found in passwords.yml or extensions.yml.")
    return 0


def _report_config_plaintext() -> int:
    """List plaintext password/totp values in sshjconfig.yml (it is not rewritten)."""
    import yaml

    path = default_config_path()
    if not path.is_file():
        return 0
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    found: list[str] = []

    def check(label: str, field: str, value: object) -> None:
        if value in (None, "") or vault.reference_name(value):
            return
        if field == "totp" and str(value).startswith("keepass:"):
            return
        found.append(f"{label}.{field}")

    for name, section in data.items() if isinstance(data, dict) else []:
        if not isinstance(section, dict):
            continue
        password = section.get("password")
        if isinstance(password, dict):
            for key, value in password.items():
                check(name, f"password.{key}", value)
        else:
            check(name, "password", password)
        check(name, "totp", section.get("totp"))
        for key, hop in section.items():
            if str(key).startswith("hop") and isinstance(hop, dict):
                check(f"{name}.{key}", "totp", hop.get("totp"))
    if found:
        print(ui.paint(f"! Plaintext secrets in {path}:", ui.YELLOW))
        for item in found:
            print(f"  {item}")
        print("  For each: sshjumper --secret add NAME, then replace the value with $$NAME$$")
        print("  (TOTP from KeePass can stay as keepass:<entry>).")
    return len(found)


def cmd_secret(argv: list[str]) -> int:
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(USAGE)
        return 0 if argv else 1
    action, rest = argv[0], argv[1:]
    try:
        if action == "add" and len(rest) == 1:
            return _add(rest[0])
        if action in ("list", "ls") and not rest:
            return _list()
        if action in ("remove", "rm") and len(rest) == 1:
            return _remove(rest[0])
        if action == "import" and not rest:
            return _import()
    except (vault.VaultError, OSError) as exc:
        return _error(str(exc))
    print(USAGE, file=sys.stderr)
    return 1
