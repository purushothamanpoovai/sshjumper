"""Invoke the system OpenSSH client — no SSH protocol handling in Python."""

from __future__ import annotations

import atexit
import os
import shlex
import subprocess
import sys
from pathlib import Path
from dataclasses import dataclass, replace

from sshjumper_cli import ui
from sshjumper_cli.config import GENERIC_GROUP, Hop, ServerConfig
from sshjumper_cli.extensions import run_post_connect, run_pre_connect
from sshjumper_cli.transfer import run_transfer
from sshjumper_cli.ssh_config import (
    GeneratedSSHConfig,
    build_nested_ssh_chain,
    build_proxyjump_stdin_command,
    collect_port_forwards,
    generate_ssh_config,
    proxyjump_forward_specs,
    ssh_cli_options,
)

GREEN = "\033[1;32m"
MAGENTA = "\033[1;35m"
YELLOW = "\033[1;33m"
CYAN = "\033[36m"
BLUE = "\033[1;34m"
RESET = "\033[0m"


@dataclass
class RunOptions:
    info: bool = False
    info_detail: bool = False
    quiet: bool = False
    verbose: bool = False
    x11: bool = False
    no_tty: bool = False
    remote_command: str | None = None
    port_forward: bool = False
    # ("upload" | "download", source, destination): run scp instead of a session
    transfer: tuple[str, str, str] | None = None
    # -M: ("open", seconds) | ("close", 0) | ("status", 0); None = no control master
    control: tuple[str, int] | None = None


def _merge_options(server: ServerConfig, options: RunOptions) -> RunOptions:
    if options.transfer:
        # A copy is not a session: no remotecommand, tunnels or X11 from the config.
        return RunOptions(
            info=options.info,
            info_detail=options.info_detail,
            quiet=options.quiet or server.quiet,
            verbose=options.verbose or server.verbose,
            transfer=options.transfer,
            control=options.control,  # only to say it is ignored
        )
    return RunOptions(
        info=options.info,
        info_detail=options.info_detail,
        quiet=options.quiet or server.quiet,
        verbose=options.verbose or server.verbose,
        x11=options.x11 or server.x11,
        no_tty=options.no_tty,
        remote_command=options.remote_command or server.remotecommand,
        port_forward=options.port_forward,
        control=options.control,
    )


def build_ssh_command(
    server: ServerConfig,
    generated: GeneratedSSHConfig,
    options: RunOptions,
    terminal: bool,
) -> list[str]:
    """Assemble argv for the system ``ssh`` binary. OpenSSH handles the session."""
    cmd = ["ssh", "-F", str(generated.path)]
    cmd.extend(
        ssh_cli_options(
            server,
            terminal=terminal,
            no_tty=options.no_tty,
            quiet=options.quiet,
            verbose=options.verbose,
            x11=options.x11,
        )
    )
    if options.port_forward:
        for spec in proxyjump_forward_specs(server):
            cmd.extend(["-L", spec])
    cmd.append(generated.final_alias)

    if options.remote_command:
        cmd.append(options.remote_command)

    return cmd


def _info_connection_kwargs(
    server: ServerConfig,
    options: RunOptions,
    terminal: bool,
) -> dict[str, object]:
    return {
        "remote_command": options.remote_command,
        "terminal": terminal,
        "no_tty": options.no_tty,
        "quiet": options.quiet,
        "verbose": options.verbose,
        "x11": options.x11,
        "port_forward": options.port_forward,
    }


def _env(extra_env: dict[str, str] | None) -> dict[str, str] | None:
    return {**os.environ, **extra_env} if extra_env else None


def invoke_ssh(cmd: list[str], extra_env: dict[str, str] | None = None) -> int:
    """Run ``ssh`` as a subprocess and return its exit code. No shell."""
    env = _env(extra_env)
    try:
        return subprocess.run(cmd, env=env).returncode
    except KeyboardInterrupt:
        print("\nConnection interrupted.", file=sys.stderr)
        return 130


def _print_title(server: ServerConfig) -> None:
    meta = [server.environment] if server.environment != GENERIC_GROUP else []
    ui.header(server.description or server.name, meta)


def _print_route(server: ServerConfig, options: RunOptions) -> None:
    if options.info or options.info_detail:
        return

    ui.segment("route", "→ " + " › ".join(hop.host for hop in server.hops))
    if options.remote_command:
        ui.segment("run", f"$ {options.remote_command}")
    if options.transfer:
        direction, source, destination = options.transfer
        ui.segment(direction, f"{source} → {destination or '~'}")
    if options.port_forward:
        ports = ",".join(str(fwd.local_port) for _target, fwd in collect_port_forwards(server))
        if ports:
            ui.segment(ui.TUNNEL, ports)


DIM = "\033[2m"
BOLD = "\033[1m"


def _format_hop_endpoint(hop: Hop) -> str:
    user = f"{hop.user}@" if hop.user else ""
    if hop.port and hop.port != 22:
        return f"{user}{hop.host}:{hop.port}"
    return f"{user}{hop.host}"


def _short_path(value: object) -> str:
    text = str(value)
    home = str(Path.home())
    return "~" + text[len(home):] if text.startswith(home + "/") else text


def _server_tags(server: ServerConfig, options: RunOptions, terminal: bool) -> list[str]:
    tags = [label for label in (server.project, server.environment) if label != "Generic"]
    if server.keep_alive:
        tags.append(f"keep-alive {server.keep_alive}s")
    if not terminal:
        tags.append("no-tty")
    if options.x11:
        tags.append("x11")
    if options.quiet:
        tags.append("quiet")
    if options.verbose:
        tags.append("verbose")
    return tags


def _tunnel_lines(server: ServerConfig, options: RunOptions) -> dict[int, list[str]]:
    """Tunnel detail lines grouped by the hop index they terminate at."""
    lines: dict[int, list[str]] = {}
    for target, fwd in collect_port_forwards(server):
        dest = f"{fwd.remote_host}:" if fwd.remote_host else ":"
        lines.setdefault(target, []).append(
            f"tunnel  {CYAN}localhost:{fwd.local_port}{RESET} {YELLOW}⇄{RESET} "
            f"{dest}{CYAN}{fwd.remote_port}{RESET}"
        )
    return lines


def _ssh_version() -> str:
    try:
        out = subprocess.run(["ssh", "-V"], capture_output=True, text=True, timeout=5).stderr
    except (OSError, subprocess.TimeoutExpired):
        return "OpenSSH"
    return out.split(",", 1)[0].strip() or "OpenSSH"


def _print_rejected_options(generated: GeneratedSSHConfig) -> None:
    """Explain an ssh_options entry this machine's ssh cannot use, before connecting."""
    version = _ssh_version()
    for name, reason in generated.rejected_options:
        print(
            f"{ui.paint('✗', ui.RED, ui.BOLD)} Cannot use ssh option {ui.paint(name, ui.BOLD)}: "
            f"{reason} ({version}).",
            file=sys.stderr,
        )
    print(
        f"  It is set under {ui.paint('ssh_options', ui.BOLD)} in your sshjconfig.yml.",
        file=sys.stderr,
    )


def _print_card(server: ServerConfig, options: RunOptions, terminal: bool) -> None:
    """One compact view of everything about a connection (used by -i and -ii)."""
    tags = _server_tags(server, options, terminal)
    tag_text = f"  {DIM}{' · '.join(tags)}{RESET}" if tags else ""

    print(f"{GREEN}{server.name}{RESET}{tag_text}")
    if server.description:
        print(f"{DIM}{server.description}{RESET}")
    print()

    local_note = f"  {DIM}runs locally first:{RESET} {server.localcommand}" if server.localcommand else ""
    print(f"{GREEN}●{RESET}{local_note}")

    tunnels = _tunnel_lines(server, options)
    last = len(server.hops) - 1
    for index, hop in enumerate(server.hops):
        is_last = index == last
        branch = "└──" if is_last else "├──"
        stem = "   " if is_last else "│  "
        role_color = MAGENTA if is_last else YELLOW  # arrow colour: jump vs target
        endpoint = _format_hop_endpoint(hop)
        print(
            f"{role_color}{branch}{RESET} {DIM}hop{hop.number}{RESET}  {BOLD}{endpoint}{RESET}"
        )

        details: list[str] = []
        key = hop.resolved_key or hop.key
        if key:
            details.append(f"key     {DIM}{_short_path(key)}{RESET}")
        if hop.totp:
            source = hop.totp  # keepass:<entry> or $$NAME$$, never the secret itself
            details.append(f"totp    {DIM}{source}{RESET}")
        details.extend(tunnels.get(index, []))
        if is_last and options.remote_command:
            details.append(f"run     {BLUE}${RESET} {options.remote_command}")
        if is_last and options.transfer:
            details.extend(_transfer_lines(options.transfer))

        for position, detail in enumerate(details, start=1):
            corner = "└" if position == len(details) else "├"
            print(f"{DIM}{stem} {corner}{RESET} {detail}")


def _transfer_lines(transfer: tuple[str, str, str]) -> list[str]:
    """Card lines for -u / -d: what goes where, and how folders land."""
    direction, source, destination = transfer
    icon, label = ("⇡", "upload") if direction == "upload" else ("⇣", "download")
    target = destination or "~"
    lines = [f"{label:<8}{BLUE}{icon}{RESET} {source} {DIM}→{RESET} {target}"]
    if direction == "upload":
        from sshjumper_cli.transfer import _named_local_source

        source = _named_local_source(source)
    name = source.rstrip("/").rsplit("/", 1)[-1] or source
    if target.endswith("/") or target in ("~", ".", ""):
        lines.append(f"lands   {DIM}{target.rstrip('/') or '~'}/{name}{RESET}")
    else:
        lines.append(
            f"lands   {DIM}{target}/{name} if {target} is a folder, else {target}{RESET}"
        )
    lines.append(f"via     {DIM}rsync (scp if rsync is missing on either side){RESET}")
    return lines


def _print_transfer_commands(
    server: ServerConfig, generated: GeneratedSSHConfig, transfer: tuple[str, str, str]
) -> None:
    from sshjumper_cli.transfer import PARTIAL_DIR, local_path

    direction, source, destination = transfer
    config_file = f"~/.ssh/sshj_{server.name}.conf"
    remote = f"{generated.final_alias}:"
    if direction == "upload":
        src, dst = local_path(source), remote + (destination or "")
    else:
        src, dst = remote + source, local_path(destination)
    print()
    print(f"{DIM}──{RESET} {BOLD}File transfer{RESET} {DIM}(copy/paste) ────────────────────{RESET}")
    print(f"(umask 077; cat > {config_file}) <<'EOF'")
    print(generated.content.rstrip())
    print("EOF")
    print(
        f"rsync -rltz --safe-links --protect-args --partial-dir={PARTIAL_DIR} --info=progress2 "
        f"-e 'ssh -F {config_file}' {shlex.quote(src)} {shlex.quote(dst)}"
    )
    print(f"{DIM}# or{RESET}")
    print(f"scp -F {config_file} -r -C {shlex.quote(src)} {shlex.quote(dst)}")


def _print_copy_paste_commands(
    server: ServerConfig,
    generated: GeneratedSSHConfig,
    options: RunOptions,
    terminal: bool,
) -> None:
    kwargs = _info_connection_kwargs(server, options, terminal)
    chain = build_nested_ssh_chain(server, **kwargs)
    proxy = build_proxyjump_stdin_command(generated, server, **kwargs)

    if collect_port_forwards(server) and not options.port_forward:
        print()
        print(f"{YELLOW}!{RESET} tunnels not included below · add {BOLD}-p{RESET} to include the -L flags")
    print()
    print(f"{DIM}──{RESET} {BOLD}Nested SSH chain{RESET} {DIM}(copy/paste) ─────────────────{RESET}")
    print(chain)
    print()
    print(f"{DIM}──{RESET} {BOLD}ProxyJump{RESET} {DIM}(copy/paste, no temp file) ──────────{RESET}")
    print(proxy)
    if options.transfer:
        _print_transfer_commands(server, generated, options.transfer)


def _register_cleanup(generated: GeneratedSSHConfig):
    def _cleanup() -> None:
        generated.cleanup()

    atexit.register(_cleanup)
    return _cleanup


def _control_aliases(server: ServerConfig, generated) -> list[tuple[Hop, str]]:
    from sshjumper_cli.ssh_config import hop_alias

    return [(hop, hop_alias(server.name, hop)) for hop in server.hops]


def _print_control_hint(server: ServerConfig, generated, seconds: int, options: RunOptions) -> None:
    from sshjumper_cli import control
    from sshjumper_cli.ssh_config import hop_alias

    if not control.is_open(generated.path, hop_alias(server.name, server.hops[-1])):
        return
    tunnel = " · tunnels stay open with it" if options.port_forward else ""
    print(
        ui.paint(f"⇄ connection kept open {control.describe(seconds)}{tunnel} · "
                 f"close: sshjumper {server.name} -M close", ui.DIM),
        file=sys.stderr,
    )


def run_control_action(server: ServerConfig, action: str) -> int:
    """``-M status`` / ``-M close``: never logs in, never asks for secrets."""
    from sshjumper_cli import control

    generated = generate_ssh_config(server, control.DEFAULT_SECONDS)
    try:
        hops = _control_aliases(server, generated)
        print(ui.paint(f"{server.name}", ui.BOLD) + ui.paint("  control master", ui.DIM))
        final_open = False
        for index, (hop, alias) in enumerate(reversed(hops) if action == "close" else hops):
            endpoint = f"{hop.user}@{hop.host}" if hop.user else hop.host
            label = f"  hop{hop.number}  {endpoint:<34}"
            if not control.is_open(generated.path, alias):
                print(label + ui.paint("not open", ui.DIM))
                continue
            if hop is server.hops[-1]:
                final_open = True
            if action == "status":
                since = control.opened_at(generated.path, alias)
                print(label + ui.paint("open", ui.GREEN) + (f" since {since}" if since else ""))
            else:
                done = control.close(generated.path, alias)
                print(label + (ui.paint("closed", ui.GREEN) if done else ui.paint("could not close", ui.RED)))
        if action == "close" and len(hops) > 1:
            print(ui.paint("  Jump host connections are shared: -M sessions of other servers through them ended too.", ui.DIM))
        return 0 if action == "close" or final_open else 1
    finally:
        generated.cleanup()


def _prepare_control(server: ServerConfig, options: RunOptions) -> tuple[int, ServerConfig, bool] | int:
    """Seconds to keep masters, the server as extensions should see it, and
    whether the final hop is reused. Returns an exit code on a conflict."""
    if not options.control or options.control[0] != "open":
        return 0, server, False
    from sshjumper_cli import control
    from sshjumper_cli.ssh_config import control_conflicts

    clash = control_conflicts(server)
    if clash:
        print(
            ui.paint(f"✗ -M cannot be combined with ssh_options {', '.join(clash)}", ui.RED, ui.BOLD)
            + "\n  Remove them from sshjconfig.yml or run without -M.",
            file=sys.stderr,
        )
        return 1
    seconds = options.control[1]
    probe = generate_ssh_config(server, seconds)
    try:
        open_aliases = {alias for _, alias in _control_aliases(server, probe)
                        if control.is_open(probe.path, alias)}
    finally:
        probe.cleanup()
    from sshjumper_cli.ssh_config import hop_alias

    final_reused = hop_alias(server.name, server.hops[-1]) in open_aliases
    # Hops reached through an open master never prompt: no TOTP for them.
    hops = [replace(hop, totp=None) if hop_alias(server.name, hop) in open_aliases else hop
            for hop in server.hops]
    return seconds, replace(server, hops=hops), final_reused


def run_connection(server: ServerConfig, options: RunOptions) -> int:
    options = _merge_options(server, options)
    if options.control and options.control[0] in ("close", "status"):
        return run_control_action(server, options.control[0])
    if options.control and options.transfer:
        print(ui.paint("▲ -M is ignored for -u / -d (transfers use their own connection)", ui.YELLOW),
              file=sys.stderr)
        options = replace(options, control=None)
    prepared = _prepare_control(server, options)
    if isinstance(prepared, int):
        return prepared
    control_seconds, ext_server, reused = prepared
    terminal = server.terminal and not options.no_tty
    if options.transfer and options.transfer[0] == "upload" and not Path(options.transfer[1]).exists():
        print(f"Upload source not found: {options.transfer[1]}", file=sys.stderr)
        return 1
    generated = generate_ssh_config(server, control_seconds)
    cmd = [] if options.transfer else build_ssh_command(server, generated, options, terminal)

    dry_run = options.info or options.info_detail
    # One status line: title, target, then extension checks (⚿ ✓ ...). It stays
    # open while ssh logs in only when the TOTP broker will close it (◷ ✓).
    if not dry_run:
        _print_title(server)
        _print_route(server, options)
        if generated.rejected_options:
            ui.end_line()
            _print_rejected_options(generated)
            generated.cleanup()
            return 1
    if reused and not dry_run:
        # The master is already logged in: no password, KeePass or TOTP needed.
        from sshjumper_cli.extensions.base import ExtensionContext

        ext_ctx = ExtensionContext(server=server)
        ui.mark("⇄", "ok", "reused")
    else:
        ext_ctx = run_pre_connect(ext_server, dry_run=dry_run)
    if "SSH_ASKPASS" not in ext_ctx.ssh_env:
        ui.end_line()

    if dry_run:
        _print_card(server, options, terminal)
        if options.control:
            from sshjumper_cli import control

            state = "open, will be reused" if reused else f"opens on connect, kept {control.describe(control_seconds)}"
            print(f"\n{ui.paint('control', ui.DIM)}  -M: {state} (every hop)", flush=True)
        if generated.rejected_options:
            print(flush=True)
            _print_rejected_options(generated)
        if options.info_detail:
            _print_copy_paste_commands(server, generated, options, terminal)
        generated.cleanup()
        run_post_connect(ext_ctx, 0)
        return 0

    if server.localcommand and not options.transfer:
        ui.end_line()
        subprocess.run(server.localcommand, shell=True, check=False)

    cleanup = _register_cleanup(generated)
    exit_code = 1
    try:
        if options.transfer:
            direction, source, destination = options.transfer
            exit_code = run_transfer(
                generated, direction, source, destination,
                quiet=options.quiet, verbose=options.verbose, env=_env(ext_ctx.ssh_env),
            )
        else:
            exit_code = invoke_ssh(cmd, ext_ctx.ssh_env)
            if control_seconds and not reused:
                _print_control_hint(server, generated, control_seconds, options)
    finally:
        cleanup()
        run_post_connect(ext_ctx, exit_code)

    return exit_code
