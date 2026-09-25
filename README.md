# SSHJumper

Multi-hop SSH jumper that connects through a chain of hosts using **OpenSSH ProxyJump**. All identity keys stay on your local machine — no nested `ssh jump1 ssh jump2` commands.

Re-engineered from the original Bash implementation into a lightweight Python 3 CLI.

## Architecture

```text
Old:  local -> ssh jump1 -> ssh jump2 -> ssh final
New:  local -> OpenSSH ProxyJump chain -> final
```

Python only loads YAML, validates it, writes a minimal temporary `ssh_config`
(routing: Host, ProxyJump, keys), and runs the system `ssh` binary via
`subprocess`. OpenSSH alone handles authentication, known_hosts, ProxyJump,
terminal allocation, forwarding, and the full connection lifecycle.

## Requirements

- Python 3.9+
- OpenSSH client (`ssh`)
- pip (for installing vendor dependencies)

## Setup (one-click)

Supported: **Ubuntu/Debian**, **Fedora/RHEL/Rocky/Alma**, openSUSE, Arch.

```bash
git clone git@github.com:purushothamanpoovai/sshjumper.git
cd sshjumper
./install.sh
source ~/.sshjumper.rc
```

Prompts: `y` = yes · `a` = yes to all · `c` = cancel (system packages only).

### Config

| What | Path |
|------|------|
| **Config** | `~/.ssh/sshjumper/sshjconfig.yml` |
| Keys | `~/.ssh/ssh_keys/` |

```bash
$EDITOR ~/.ssh/sshjumper/sshjconfig.yml
```

### Connect

```bash
: server_name          # short alias (recommended)
: --list
: --gui                # interactive TUI
:                      # show help
sshjumper server_name  # same without alias
```

### Manual / vendor-only

```bash
./install-vendor.sh
chmod +x sshjumper
# then: ./install.sh   (or source ~/.sshjumper.rc after install)
```
## Config Format

System sections use a leading `_` so they are never mistaken for server names
(SSH-style defaults: `_global` applies to all servers; a per-server value wins).

```yaml
_global:
  keep_alive: true
  terminal: true

_hosts:
  gateway:
    host: bastion.example.com
    user: ubuntu
    key: bastion.pem          # relative keys resolve from SSHJUMPERSSHKEYS

app_server:
  description: application server behind a jump host
  environment: test
  project: app
  remotecommand: sudo su -

  hop1: gateway          # reuse _hosts.gateway
  hop2:
    host: 10.0.1.20
    user: user

web_server:
  hop1: gateway          # same jump host
  hop2:
    host: 10.0.2.15
    user: appuser
```

Override a hop field when needed:

```yaml
hop1:
  use: gateway
  port: 2222
```

Hops are ordered numerically: `hop1` → `hop2` → `hop10` (not lexicographic).
Top-level `_global:` and `_hosts:` are not connectable servers.
Legacy aliases `global:` / `hosts:` are still accepted.

### Server metadata

| Field | Description |
|-------|-------------|
| `description` | Shown before connecting |
| `environment` | Optional grouping label (e.g. `test`, `demo`) for TUI |
| `project` | Optional grouping label (e.g. `app`, `db`, `api`) for TUI |
| `keep_alive` | `ServerAliveInterval` / `ServerAliveCountMax` (often set once in `_global`) |
| `terminal` | Allocate TTY (default: true) |
| `x11` | X11 forwarding |
| `quiet` | `LogLevel=QUIET` |
| `verbose` | `-vvv` |
| `localcommand` | Shell command run locally before SSH |
| `remotecommand` | Command run on the final host |
| `port_forward` | Local port forward(s) to the final host, applied only with `--port-forward` (see [Port forwarding](#port-forwarding)) |
| `copy`, `otp_secret`, `password`, `sudo` | Extension placeholders (phase 4) |

### Hop fields

| Field | Required | Description |
|-------|----------|-------------|
| `host` | yes* | Target hostname or IP (*or supplied via `_hosts` / `use`) |
| `user` | no | SSH user (defaults to local username) |
| `port` | no | SSH port |
| `key` | no | Identity file (relative or absolute) |
| `use` | no | Name of a template under top-level `_hosts:` |
| `port_forward` | no | Local port forward(s) to **this** hop, applied only with `--port-forward` |

A hop may also be a plain string (`hop1: gateway`) meaning `use: gateway`.

## Usage

```bash
sshjumper server_name                  # connect
sshjumper --gui                        # interactive TUI server picker
sshjumper                              # show help
sshjumper --list                       # list configured servers
sshjumper -i server_name               # connection card: hops, keys, tunnels, commands
sshjumper -ii server_name              # connection card + copy/paste SSH commands
sshjumper -c /path/to/config.yml name  # custom config file
sshjumper -q server_name               # quiet SSH
sshjumper -v server_name               # verbose SSH
sshjumper -X server_name               # X11 forwarding
sshjumper --no-tty server_name         # disable terminal allocation
sshjumper server_name -- remote cmd    # run remote command
sshjumper -P server_name               # connect + enable configured port_forward tunnels
```

Aliases: `-P` (port-forward), `-i` (info), `-q` (quiet), `-v` (verbose), `-X` (x11), `-c` (config), `--gui` (TUI).

With the shell alias: `: server_name`, `: --gui`, `: --list`, bare `:` shows help.

## Connection preview (`-i` / `-ii`)

`-i` prints one card with everything about the connection: tags, description,
each hop with its role and key, tunnels, and the remote command. `-ii` adds the
copy/paste commands (nested SSH chain and ProxyJump) below the card.

```text
╭─ app_server  db · prod · keep-alive
│  application server behind a jump host
│
│  ◉ local
│  ┃
│  ┣━━▶ hop1  ubuntu@203.0.113.10  jump
│  ┃      └ key     ~/.ssh/ssh_keys/bastion.pem
│  ┃
│  ┗━━▶ hop2  user@10.0.1.20  target
│         └ tunnel  localhost:33061 ━━▶ :3306  [off]
│
╰─ tunnels are off · connect with sshjumper -P app_server
```

## Port forwarding

Reach a port on a remote server (for example a web app) from `localhost`, directly
or through any number of jump hosts. This is a local forward (`ssh -L`).

Forwards are **opt-in per run**: configured `port_forward` entries are used only
when you pass `--port-forward` (`-P`). Without the flag the connection is plain SSH.

```yaml
tunnel_demo:
  keep_alive: true
  port_forward: 8080:80        # server level: localhost:8080 -> final host:80
  hop1: gateway
  hop2:
    host: 10.0.1.30
    user: ubuntu
    port_forward: 8081:80      # hop level: localhost:8081 -> this hop:80
```

```bash
sshjumper -P tunnel_demo
# in another terminal, while the session is open, point your client at 127.0.0.1:8080
```

The tunnel lives as long as the SSH session is open.

**Where the forward goes**

| Placement | Target |
|-----------|--------|
| Top level of the server | The final hop |
| Inside `hopN:` (or a `_hosts` template) | That hop, including an intermediate jump host |

**Value forms** (a single value or a YAML list):

| Value | Meaning |
|-------|---------|
| `80` | `localhost:80` -> target hop `80` |
| `8080:80` | `localhost:8080` -> target hop `80` |
| `8080:app.internal:80` | `localhost:8080` -> `app.internal:80`, resolved from the target hop |

```yaml
port_forward:
  - 8080:80
  - 8080:app.internal:80
```

Notes:

- Write it with a space after the key: `port_forward: 8080:80`. The form `port_forward:8080:80` is not valid YAML.
- Local ports must be unique across the server's `port_forward` entries.
- The ProxyJump connection needs no ports opened on intermediate hosts. Traffic goes through the SSH chain.
- A forward to an *intermediate* hop is sent from the final host to that hop's `host` address, so the final host must be able to reach it. The nested copy/paste chain from `-i` relays the same local port through each hop instead (`ssh -L 3000:localhost:8080 jump 'ssh -L 3000:localhost:3306 db'`).
- Tunnels bind to `127.0.0.1` only (OpenSSH default).
- Jump hosts do **not** need their own `port_forward` to reach a port on the final host. They only relay the encrypted SSH connection. Use a hop-level `port_forward` only for a service running on that hop itself.
- If the connection fails (for example `connect to host ... port 22: Connection refused`), the tunnel was never created. Fix plain SSH first (VPN, `nc -vz <jump> 22`, security groups): if `sshjumper server` works, `sshjumper -P server` will too.
- `sshjumper -i server` shows each tunnel on the hop it ends at, marked `[on]` or `[off]`.
- `sshjumper -ii -P server` puts the `-L` flags in the copy/paste commands. Without `-P`, `-ii` warns that the tunnels are left out.

## Interactive TUI

Open with `--gui` (not with empty args):

1. **TUI picker** — type anywhere to filter (no input box focus needed), **Tab** to complete, **Up/Down** to move in the list in parallel, **Enter** to connect
2. **SSH session** — full terminal; use `exit` or **Ctrl+D** to disconnect
3. **Returns to picker** — choose another server without re-running the command

Press **q** in the picker to quit entirely.

## How ProxyJump Works

For a three-hop server, a temporary config like this is generated:

```sshconfig
Host sshj_app_server_hop1
    HostName bastion.example.com
    User ubuntu
    IdentityFile /home/user/.ssh/ssh_keys/bastion.pem

Host sshj_app_server_hop2
    HostName 10.0.1.20
    User user
    ProxyJump sshj_app_server_hop1
```

Then:

```bash
ssh -F /tmp/sshjumper_XXXX.conf sshj_app_server_hop2
```

## Project Layout

```text
install.sh             # one-click installer
install-vendor.sh      # pip install into vendor/
install/               # shell rc templates
sshjumper              # entry point
sshjumper_cli/         # Python package
  extensions/          # plugin framework + builtin extensions
    builtin/           # passwords, clipboard, keepass, otp, terminal_title
configs/               # example configuration
vendor/                # vendored Python deps
```

## Extensions

Optional features run as **extensions** (enable / disable without changing core code).

```bash
sshjumper ext list
sshjumper ext enable otp
sshjumper ext disable clipboard
sshjumper ext path          # shows ~/.ssh/sshjumper/extensions.yml
```

| Extension | Default | Purpose |
|-----------|---------|---------|
| `gui` | on | Interactive Textual TUI (`--gui`) |
| `passwords` | on | Show password hints from server config |
| `keepass` | off | Lookup KeePass entry matching server name |
| `clipboard` | off | Copy KeePass/config secrets to clipboard |
| `otp` | off | OTP from `otp_secret` (oathtool) |
| `terminal_title` | off | Set / restore terminal title around SSH |

KeePass + clipboard example (`~/.ssh/sshjumper/extensions.yml`):

```yaml
enabled:
  keepass: true
  clipboard: true
config:
  keepass:
    database: ~/keepass/passwords.kdbx
```

Set the master password via env (recommended):

```bash
export SSHJUMPERKEEPASSPASSWORD='your-master-password'
```

On connect, KeePass looks up an entry named like the server (`app_server`, …) and clipboard copies that password. Override entry name per server with `keepass_entry: Other Title` in sshjconfig.

State file: `~/.ssh/sshjumper/extensions.yml`. New builtins can be added under `sshjumper_cli/extensions/builtin/` and registered in `builtin/__init__.py`.

## Migration from Bash / Old YAML

The old compact format:

```yaml
server:
  hops: user@jump!/key user@target
```

is replaced by structured `hop1`, `hop2`, … sections. See `configs/sshjconfig.example.yml`.

## Environment Variables

| Variable | Purpose |
|----------|---------|
| `SSHJUMPERCONFIGFILE` | Config file path |
| `SSHJUMPERPASSWORDFILE` | Passwords file (extensions) |
| `SSHJUMPERSSHKEYS` | Directory for relative key paths |
| `SSHJUMPEREXTENSIONSFILE` | Extension ON/OFF state (default `~/.ssh/sshjumper/extensions.yml`) |
| `SSHJUMPERKEEPASSDATABASE` | KeePass `.kdbx` path (overrides extensions.yml) |
| `SSHJUMPERKEEPASSPASSWORD` | KeePass master password (preferred over storing in YAML) |

## License

See repository for license details.
