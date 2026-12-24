# SSHJumper: multi-hop SSH through jump hosts (ProxyJump)

[![Release](https://img.shields.io/github/v/tag/purushothamanpoovai/sshjumper?label=release&sort=semver)](https://github.com/purushothamanpoovai/sshjumper/tags)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python](https://img.shields.io/badge/python-3.9%2B-blue)
![Platform](https://img.shields.io/badge/platform-Linux%20%7C%20macOS%20%7C%20WSL-lightgrey)
![OpenSSH](https://img.shields.io/badge/uses-OpenSSH-orange)
[![Security](https://img.shields.io/badge/security-policy-green)](SECURITY.md)
[![Website](https://img.shields.io/badge/website-sshjumper-78c878)](https://purushothamanpoovai.github.io/sshjumper/)

**SSHJumper** is a multi-hop SSH client for servers behind one or more **jump hosts (bastion hosts)**. One command (`sshjumper web01`) connects through the whole chain with **OpenSSH ProxyJump**: no nested `ssh jump1 ssh jump2` commands, and all private keys stay on your local machine.

It also fills in **TOTP / 2FA verification codes**, copies passwords from **KeePass**, keeps secrets in an **encrypted store**, opens **SSH tunnels (port forwarding)** and transfers files with **rsync or scp** through the same chain. A lightweight Python 3 CLI for Linux, macOS and WSL.

**Website:** https://purushothamanpoovai.github.io/sshjumper/

## Features

- **One command per server**: `sshjumper app_server` follows the whole jump-host chain.
- **Uses only your OpenSSH**: no SSH library of its own, no traffic inspection, no logs.
- **KeePass integration**: copies the server's password to the clipboard (cleared after 30s).
- **TOTP auto-fill**: verification codes are generated and typed into ssh's prompt for you.
- **Encrypted secret store**: `sshjumper --secret add NAME`, used in the config as `$$NAME$$`; plaintext secrets are refused.
- **Kept connections** (`-M`): reconnect instantly without TOTP for a set time (OpenSSH ControlMaster).
- **Fast file transfer**: `-u` / `-d` with rsync (resumable, only changed data), scp fallback.
- **Port forwards, X11, remote commands**, extra OpenSSH options per server or hop.
- **Server list, menu and connection card** showing the exact route.

## Screenshots

Output from the example config ([configs/sshjconfig.example.yml](configs/sshjconfig.example.yml)).

**Server list** (`sshjumper -l`)

![Server list](docs/screenshots/list.svg)

**Connection card** (`sshjumper -i app_server`): every hop, key, tunnel and remote command, without connecting

![Connection card](docs/screenshots/connection-card.svg)

**File transfer plan** (`sshjumper app_server -i -u ./app /srv/`)

![Transfer](docs/screenshots/transfer.svg)

**Secret store** (`sshjumper --secret add` / `list`): values are typed hidden and never shown

![Secrets](docs/screenshots/secrets.svg)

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
- Optional: `rsync` for faster transfers (scp is used otherwise), `keepassxc-cli` or the bundled pykeepass for KeePass, `secret-tool` to keep the vault key in the desktop keyring
- A clipboard tool, for KeePass passwords, `password:` secrets, `-k` and `-o` (optional; without one sshjumper shows `no clipboard`):

| System | Install |
|--------|---------|
| Wayland, including WSL2 with WSLg | `sudo apt install wl-clipboard` |
| X11 | `sudo apt install xclip` (or `xsel`) |
| WSL without WSLg | nothing: Windows `clip.exe` is used (also when the Windows folders are not on `PATH`) |
| macOS | nothing: `pbcopy` is built in |

  Copied secrets are cleared after 30 seconds, only if the clipboard still holds them. On WSL with `clip.exe`, the clipboard is read back through Windows PowerShell for this check.

## Setup (one-click)

Supported: **Ubuntu/Debian**, **Fedora/RHEL/Rocky/Alma**, openSUSE, Arch.

```bash
git clone https://github.com/purushothamanpoovai/sshjumper.git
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

`vendor/` is not in git: it holds compiled libraries for the local Python, so each machine builds its own. Run this after cloning, after `git pull` on an older checkout, and after a Python upgrade (sshjumper warns when `vendor/` is missing or was built for another Python):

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
  keep_alive: 30
  terminal: true
  ssh_options:                  # any OpenSSH option, on every connection
    WarnWeakCrypto: no-pq-kex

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
| `project` | Optional grouping label (e.g. `app`, `web`, `api`) for TUI |
| `keep_alive` | seconds, e.g. `30` (`0` = off) → `ServerAliveInterval` + `ServerAliveCountMax 4` on every hop (often set once in `_global`) |
| `terminal` | Allocate TTY (default: true) |
| `x11` | X11 forwarding |
| `quiet` | `LogLevel=QUIET` |
| `verbose` | `-vvv` |
| `localcommand` | Shell command run locally before SSH |
| `remotecommand` | Command run on the final host |
| `ssh_options` | Any extra OpenSSH options as `Option: value` (see below) |
| `port_forward` | Local port forward(s) to the final host, applied only with `--port-forward` (see [Port forwarding](#port-forwarding)) |
| `password` | `$$NAME$$` secret copied to the clipboard on connect; or a map of named secrets (see [Secrets](#secrets)) |
| `copy` | Which key of a `password:` map to copy |
| `keepass_entry` | Exact KeePass entry title for this server (see [Extensions](#extensions)) |

### Hop fields

| Field | Required | Description |
|-------|----------|-------------|
| `host` | yes* | Target hostname or IP (*or supplied via `_hosts` / `use`) |
| `user` | no | SSH user (defaults to local username) |
| `port` | no | SSH port |
| `key` | no | Identity file (relative or absolute) |
| `use` | no | Name of a template under top-level `_hosts:` |
| `port_forward` | no | Local port forward(s) to **this** hop, applied only with `--port-forward` |
| `totp` | no | TOTP source for this hop's verification-code prompt (needs the `otp` extension, see [TOTP](#totp-auto-fill)) |

A hop may also be a plain string (`hop1: gateway`) meaning `use: gateway`.

Any server name can be used: sshjumper's own commands are options (`--secret`, `--ext`).

## Usage

```bash
sshjumper server_name                  # connect
sshjumper -g                           # interactive TUI server picker (--gui)
sshjumper                              # show help
sshjumper --list                       # list configured servers
sshjumper -e                           # edit sshjconfig.yml in $EDITOR, default vim (exits if already open)
sshjumper -k server_name               # copy KeePass password to clipboard, no login (clears in 30s)
sshjumper -o server_name               # copy current TOTP code to clipboard, no login (clears when it expires)
sshjumper -i server_name               # connection card: hops, keys, tunnels, commands
sshjumper -ii server_name              # connection card + copy/paste SSH commands
sshjumper -c /path/to/config.yml name  # custom config file
sshjumper -q server_name               # quiet SSH
sshjumper -v server_name               # verbose SSH
sshjumper -X server_name               # X11 forwarding
sshjumper -T server_name               # disable terminal allocation (--no-tty)
sshjumper server_name uptime           # run a remote command
sshjumper server_name -u ./app.tar /tmp/   # upload a file or folder (rsync, or scp if rsync is missing; folders recursive)
sshjumper server_name -d /var/log/app ./   # download a file or folder
sshjumper server_name -p ls -p         # 1st -p is sshjumper's, 2nd -p goes to ls
sshjumper server_name -- -cmd --flag   # after --, everything goes to the remote host
sshjumper -p server_name               # connect + enable configured port_forward tunnels
sshjumper server_name -M 30m           # keep the connection open 30 min and reuse it
```

| Group | Options |
|-------|---------|
| Connection | `-p` `--port-forward` tunnels · `-M` `--master` keep open ([details](#keep-the-connection-open--m)) · `-X` `--x11` · `-T` `--no-tty` |
| Inspect (no login) | `-i` `--info` card (`-ii` adds commands) · `-l` `--list` · `-g` `--gui` picker |
| Credentials (no login) | `-k` `--copy-password` · `-o` `--copy-otp` |
| File transfer | `-u` `--upload LOCAL_SRC REMOTE_DST` · `-d` `--download REMOTE_SRC LOCAL_DST` |
| Configuration | `-c` `--config FILE` · `-e` `--edit` |
| General | `-q` `--quiet` · `-v` `--verbose` · `-V` `--version` · `-h` `--help` |

Options are lowercase. The only capitals are `-X`, `-T` and `-M`, which mean what they mean in ssh, and `-V` (version), since `-v` is verbose. Short options combine (`-iq`).

sshjumper options go before the server name or directly after it. The first other word after the server starts the remote command and everything from there is passed through unchanged. A remote command that itself starts with `-` must come after `--`. An unknown option is an error, never a remote command.

With the shell alias: `: server_name`, `: --gui`, `: --list`, bare `:` shows help.

## Connection preview (`-i` / `-ii`)

`-i` prints one compact view with everything about the connection: tags, description,
each hop with its role and key, tunnels, and the remote command. `-ii` adds the
copy/paste commands (nested SSH chain and ProxyJump) below it.

```text
app_server  app · test · keep-alive
application server behind a jump host

●
├── hop1  ubuntu@203.0.113.10
│   └ key     ~/.ssh/ssh_keys/bastion.pem
└── hop2  user@10.0.1.20
    └ tunnel  localhost:8080 ⇄ :80
```

`●` is your machine. In the terminal, jump-host arrows are yellow and the target arrow is magenta.

## Keep the connection open (`-M`)

`-M` keeps a server's connections open for a while (OpenSSH ControlMaster), so the next `-M` session opens instantly: no TOTP, KeePass or password prompt. Without `-M` nothing is kept or reused.

```bash
sshjumper app_server -M           # connect, keep open 10 minutes
sshjumper app_server -M 30m       # keep open 30 minutes (90s, 10m, 2h; at most 12h)
sshjumper app_server -M           # within that time: reuses it ("⇄ reused")
sshjumper app_server -M status    # open or not, per hop (no login; exit code 0 = open)
sshjumper app_server -M close     # close it now
```

- **Every hop is kept**, and a jump host's connection is shared by all servers behind it: after one TOTP login on the gateway, `-M` to any other server behind it skips the gateway's TOTP too.
- `-M close` closes every hop of that server, including a shared jump host, which also ends other servers' `-M` sessions through it.
- Tunnels opened with `-p` belong to the kept connection and stay open with it.
- Settings such as `keep_alive` or `ssh_options` apply when the connection opens; after changing them, `-M close` and connect again.
- `-M` takes the next word only if it is a time, `close` or `status`; for a server actually named `close` or `status`, put the server first (`sshjumper close -M`).
- Closing the terminal window ends the server's kept connection (OpenSSH runs the jump helper in that terminal); the jump host's connection stays.
- `-u` / `-d` ignore `-M`: transfers use their own short-lived connection.
- `-M` cannot be combined with `ControlMaster` / `ControlPath` / `ControlPersist` in `ssh_options`.
- Sockets are kept in `~/.ssh/sshjumper/sockets` (mode `700`, checked at start), or a private folder under `/tmp` when that path would be too long for a socket.

> While a connection is kept open, any program running as your user on this machine can open sessions on that server without TOTP. Use short times and `-M close` when done.

## File transfer (`-u` / `-d`)

```bash
sshjumper web01 -u ./app.tar.gz /tmp/      # upload
sshjumper web01 -d /var/log/app ./logs     # download (folders are recursive)
```

- Uses **rsync** when it is installed locally and on the server: only changed data is sent, so re-sending a file or folder is fast. Otherwise **scp** is used, and if rsync itself fails (e.g. a broken or very old rsync) the transfer is retried with scp.
- Same result as `scp -r`: an existing target directory receives the copy inside it; a missing target becomes the copy; `dir/` copies `dir` itself.
- Safe to interrupt: files are written under a temporary name and renamed when complete, so a destination file is never left half-written; partial data stays in `.rsync-partial` and is resumed on the next run. Nothing on the destination is deleted.
- One login per transfer: the check, rsync and any scp retry share a single connection, so TOTP is entered once.

## Port forwarding

Reach a port on a remote server (for example a web app) from `localhost`, directly
or through any number of jump hosts. This is a local forward (`ssh -L`).

Forwards are **opt-in per run**: configured `port_forward` entries are used only
when you pass `--port-forward` (`-p`). Without the flag the connection is plain SSH.

```yaml
tunnel_demo:
  keep_alive: 30
  port_forward: 8080:80        # server level: localhost:8080 -> final host:80
  hop1: gateway
  hop2:
    host: 10.0.1.30
    user: user
    port_forward: 8081:80      # hop level: localhost:8081 -> this hop:80
```

```bash
sshjumper -p tunnel_demo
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
- A forward to an *intermediate* hop is sent from the final host to that hop's `host` address, so the final host must be able to reach it. The nested copy/paste chain from `-i` relays the same local port through each hop instead (`ssh -L 8080:localhost:8080 jump 'ssh -L 8080:localhost:80 target'`).
- Tunnels bind to `127.0.0.1` only (OpenSSH default).
- Jump hosts do **not** need their own `port_forward` to reach a port on the final host. They only relay the encrypted SSH connection. Use a hop-level `port_forward` only for a service running on that hop itself.
- If the connection fails (for example `connect to host ... port 22: Connection refused`), the tunnel was never created. Fix plain SSH first (VPN, `nc -vz <jump> 22`, security groups): if `sshjumper server` works, `sshjumper -p server` will too.
- `sshjumper -i server` shows each configured tunnel on the hop it ends at. Add `-p` when connecting to open them.
- `sshjumper -ii -p server` puts the `-L` flags in the copy/paste commands. Without `-p`, `-ii` warns that the tunnels are left out.

## Secrets

Passwords and TOTP secrets are never written in plain text. Add them with sshjumper, which keeps them encrypted for this machine only:

```bash
sshjumper --secret add APP_PASSWORD      # typed hidden, then Enter
sshjumper --secret list             # names only
sshjumper --secret remove APP_PASSWORD
sshjumper --secret import           # move existing plaintext secrets into the store
```

Refer to a secret in `sshjconfig.yml` as `$$NAME$$`. It is looked up in memory when it is needed; the value is never shown.

```yaml
app_server:
  password: $$APP_PASSWORD$$          # copied to the clipboard on connect
  hop1: { host: 10.0.1.20, user: user, totp: $$GATEWAY_TOTP$$ }
```

- Names use capital letters, digits and `_`.
- `$$NAME$$` must be the whole value of `password`, `totp` or the KeePass `master_password`; it is not substituted inside commands, where the value would show up in process lists and shell history.
- Plaintext values in those fields stop sshjumper with a hint to store them.
- The store is `~/.ssh/sshjumper/secrets.vault` (AES-256-GCM). Its key is kept in the desktop keyring when one is running (`secret-tool`), otherwise in `~/.local/share/sshjumper/vault.key` combined with this machine's id, so a copied vault cannot be opened on another machine. Secrets must be added again on each machine.

## TOTP auto-fill

Hops whose jump server asks for a `Verification code:` can have it typed for you. Set `totp:` on the hop (or its `_hosts` template) and enable the extension once with `sshjumper --ext enable otp`.

```yaml
_hosts:
  gateway:
    host: 203.0.113.10
    user: ubuntu
    key: bastion.pem
    totp: keepass:gateway          # TOTP stored on that KeePass entry
    # totp: $$GW_TOTP$$            # or a stored secret: sshjumper --secret add GW_TOTP
```

Plaintext TOTP secrets (inline, `env:`, `file:`) are refused.

How it works:

- ssh runs with `SSH_ASKPASS_REQUIRE=force` (OpenSSH 8.4+) and a small helper, so every prompt goes through sshjumper, including prompts from ProxyJump hops.
- A `(user@host) Verification code:` prompt for a hop with `totp` gets a code generated at that moment, so slow earlier hops never leave a later hop with an expired code. Codes with under 3s left are skipped, and a seed shared by two hops is never reused within the same 30s window.
- Every other prompt (passwords, host-key `yes/no`, key passphrases) and any second prompt for the same hop (a rejected code) is asked on your terminal as usual.
- Secrets stay inside the sshjumper process. The helper only receives the 6 digits, over a private unix socket (owner-only, per-connection token), and nothing secret is printed or logged.
- KeePass entries may store TOTP the KeePassXC way (`otp`), the KeePass 2 way (`TimeOtp-Secret-Base32`) or the legacy `TOTP Seed` way.

## Interactive TUI

Open with `--gui` (not with empty args):

1. **TUI picker** — type anywhere to filter (no input box focus needed), **Tab** to complete, **Up/Down** to move in the list in parallel, **Enter** to connect
2. **SSH session** — full terminal; use `exit` or **Ctrl+D** to disconnect
3. **Returns to picker** — choose another server without re-running the command

Press **q** in the picker to quit entirely.

## How ProxyJump Works

For a two-hop server, a temporary config like this is generated:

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

`-F` means `~/.ssh/config` is not read. Put any extra OpenSSH option under `ssh_options` instead.

### Extra OpenSSH options (`ssh_options`)

Any OpenSSH client option, written into the generated config as `Option value`:

```yaml
_global:
  ssh_options:                     # every server, every hop
    WarnWeakCrypto: no-pq-kex      # hide OpenSSH 10.1+ "not using a post-quantum key exchange" notice
    StrictHostKeyChecking: accept-new

_hosts:
  gateway:
    host: bastion.example.com
    ssh_options:                   # this hop only (wherever the template is used)
      ConnectTimeout: 5

legacy_box:
  ssh_options:                     # this server: merged with _global, these win
    HostKeyAlgorithms: +ssh-rsa
    PubkeyAcceptedAlgorithms: +ssh-rsa
  hop1: gateway
```

- Precedence: hop > server > `_global` (merged option by option).
- Values: text, numbers, or `true` / `false` (written as `yes` / `no`).
- `HostName`, `User`, `Port`, `IdentityFile`, `ProxyJump` are rejected here: they come from the hop fields. Use `keep_alive` rather than `ServerAliveInterval`.
- Names must be plain option names and values single-line, so an entry cannot inject other directives.
- Every option must be supported by the local OpenSSH, or ssh stops with `Bad configuration option` (e.g. `WarnWeakCrypto` needs OpenSSH 10.1+).

## Project Layout

```text
install.sh             # one-click installer
install-vendor.sh      # builds vendor/ for the local Python
install/               # shell completion and alias helpers
sshjumper              # entry point
sshjumper_cli/         # Python package
  vault.py             # encrypted secret store
  secret_cmd.py        # sshjumper --secret add|list|remove|import
  deps.py              # library checks and warnings
  extensions/          # plugin framework + builtin extensions
    builtin/           # passwords, clipboard, keepass, otp, terminal_title
configs/               # example configuration
docs/screenshots/      # README screenshots (from the example config)
vendor/                # Python deps, built per machine (not in git)
CHANGELOG.md  SECURITY.md  LICENSE
```

## Extensions

Optional features run as **extensions** (enable / disable without changing core code).

```bash
sshjumper --ext list
sshjumper --ext enable otp
sshjumper --ext disable clipboard
sshjumper --ext path          # shows ~/.ssh/sshjumper/extensions.yml
```

| Extension | Default | Purpose |
|-----------|---------|---------|
| `gui` | on | Interactive Textual TUI (`--gui`) |
| `passwords` | on | Show password hints from server config |
| `keepass` | off | Lookup KeePass entry matching server name |
| `clipboard` | off | Copy KeePass/config secrets to clipboard |
| `otp` | off | Auto-answer TOTP prompts for hops with `totp:` ([TOTP](#totp-auto-fill)) |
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

Store the master password in the encrypted secret store, or leave it out and sshjumper asks for it when needed:

```bash
sshjumper --secret add KEEPASS_MASTER
```

To use another secret name, point to it from `~/.ssh/sshjumper/passwords.yml` with `keepass: master_password: $$OTHER_NAME$$`. A plaintext master password in `passwords.yml` or `extensions.yml` is refused.

On connect, KeePass looks up an entry named like the server (`app_server`, …) and copies that password to the clipboard. An exact title (or last path part) wins. A partial match is used only when it is the only one: if several entries match, nothing is copied and sshjumper warns:

```text
⚠ KeePass: 2 entries match 'app'; none copied. Set keepass_entry: <exact title> on the server.
```

Set the entry per server in `sshjconfig.yml` to pick it exactly:

```yaml
app_server:
  keepass_entry: App Server login   # exact KeePass title
  hop1: gateway                     # template, as above
  hop2: {host: 10.0.1.20, user: user}
```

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
| `SSHJUMPERPASSWORDFILE` | Secret references, default `~/.ssh/sshjumper/passwords.yml` (`$$NAME$$` only, no plaintext) |
| `SSHJUMPERVAULTFILE` | Encrypted secret store, default `~/.ssh/sshjumper/secrets.vault` |
| `SSHJUMPERSSHKEYS` | Directory for relative key paths |
| `SSHJUMPEREXTENSIONSFILE` | Extension ON/OFF state (default `~/.ssh/sshjumper/extensions.yml`) |
| `SSHJUMPERKEEPASSDATABASE` | KeePass `.kdbx` path (overrides extensions.yml) |

## Security

sshjumper refuses to run while its folder (`~/.ssh/sshjumper`, `700`) or files (`sshjconfig.yml`, `extensions.yml`, `passwords.yml`, `secrets.vault`, `600`) are accessible to other users, and prints the `chmod` to fix it.

sshjumper only builds and runs commands for the system OpenSSH client (`ssh`, `scp`) and `rsync`. It has no SSH or network code of its own, never reads or changes your session traffic, writes no logs, and keeps passwords and TOTP codes in memory only. Stored secrets are encrypted for the current machine ([Secrets](#secrets)); plaintext secrets in config files or the environment are refused.

Every release is scanned with [Bandit](https://github.com/PyCQA/bandit) (code) and [pip-audit](https://github.com/pypa/pip-audit) (known vulnerabilities in bundled libraries). Details, results, how to repeat the scans and how to report a vulnerability: [SECURITY.md](SECURITY.md).

> **Use at your own risk.** sshjumper is provided "as is", without warranty of any kind. You are responsible for your servers, credentials and for following your organisation's security policies.

## License

[MIT](LICENSE) © 2019-2026 Purushothaman
