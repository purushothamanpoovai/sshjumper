"""Builtin extension: list which stored secrets a server uses (names only)."""

from __future__ import annotations

from sshjumper_cli import ui
from sshjumper_cli.extensions.base import BaseExtension, ExtensionContext
from sshjumper_cli.vault import reference_name


class PasswordsExtension(BaseExtension):
    name = "passwords"
    description = "Show which stored secrets a server uses (values go to the clipboard, never the screen)"
    default_enabled = True

    def pre_connect(self, ctx: ExtensionContext) -> None:
        passwords = ctx.server.password
        if not passwords:
            return
        items = passwords.items() if isinstance(passwords, dict) else [("password", passwords)]
        for label, ref in items:
            ui.segment("secret", f"{label}: ${reference_name(ref) or '?'}")
