# Changelog

Versions follow [Semantic Versioning](https://semver.org): **major** (x.0.0) for breaking
changes, **minor** (x.y.0) for new features, **patch** (x.y.z) for fixes only. Each version
carries the date it was implemented (the git commit date for committed work). New work goes
under `[Unreleased]` until it gets its version.

## [Unreleased]

## [4.1.1] - 2026-12-24

### Fixed
- `sshjumper --ext enable` created `extensions.yml` readable by others, after which sshjumper refused to run; it is now created private (`0600`). The installer creates `~/.ssh/sshjumper` as `0700` and `sshjconfig.yml` as `0600`
- Key paths with spaces (e.g. `/mnt/c/Users/John Doe/...` on WSL) broke the generated ssh config; such paths are quoted now (also the `-M` socket path)
- TOTP on macOS: the code is answered automatically again instead of failing with an error (peer check without the Linux-only `SO_PEERCRED`)
- `hop1` together with `Hop1` / `hop01` silently connected to the wrong host; a repeated hop number is now an error
- File transfer: uploading a symlink (or a folder with links outside it) copied nothing and reported "up to date"; links are now copied as the files they point to, as with `scp -r`

### Security
- KeePass lookup no longer guesses: a loose match is used only when it is the only one; with several matching entries nothing is copied and a warning names the query (set `keepass_entry:` to the exact title)
- Creating a second vault (`SSHJUMPERVAULTFILE`) replaced the keyring key of the existing vault, making it unreadable; an existing keyring key is now reused
- `--secret import` reported a value as moved while the plaintext stayed in the file (inline YAML, or another `password:` key first); the file is changed only when the exact entry is replaced, otherwise it says what to edit by hand

## [4.1.0] - 2026-12-24

### Added
- `-M`: keep a server's connections open and reuse them (OpenSSH ControlMaster, every hop). `-M` (10m) / `-M 30m` (max 12h) opens or reuses, `-M status` shows each hop, `-M close` closes. A reused connection skips KeePass and TOTP; a jump host's connection is shared by the servers behind it. Off unless `-M` is given. Kept connections send keep-alives (15s) so a dropped network cannot hang the next session

### Changed
- An unknown server name suggests similar ones (`Server not found: app. Did you mean: app_server, app_worker, …?`) and no longer prints in quotes
- **Breaking:** the secret store and extension manager are options now: `sshjumper --secret add|list|remove|import` and `sshjumper --ext list|enable|disable|path` (were `sshjumper secret …` / `sshjumper ext …`). Every server name is usable again, including `secret` and `ext`; both options are listed in `-h`

### Fixed
- `sshjumper --secret add` ended silently when the prompt was cancelled (Ctrl+C / Ctrl+D) or a replace was declined; it now says nothing was stored

## [4.0.2] - 2026-12-24

### Changed
- `sshjumper secret add` asks for the value once (hidden) instead of twice
- The installer suggests a clipboard tool (`wl-clipboard` / `xclip`) when none is installed; README lists what to install per system

### Fixed
- WSL: "no clipboard" when the Windows folders are not on `PATH`. sshjumper now uses `clip.exe` from its Windows location, and reads the clipboard back through PowerShell so copied secrets are still cleared after 30 seconds

## [4.0.1] - 2026-12-24

### Fixed
- A refused or unreadable KeePass master password was reported twice (once for the password, once for TOTP); it is now shown once
- Creating the machine vault key no longer relies on an `assert` (skipped when Python runs with `-O`)

### Changed
- README: project layout lists the new modules and docs; the security section mentions the secret store
- SECURITY.md: scan results updated for 4.0.0 (Bandit, pip-audit: no known vulnerabilities)

## [4.0.0] - 2026-12-18

### Added
- Encrypted secret store: `sshjumper secret add|list|remove|import`. Secrets are kept in `~/.ssh/sshjumper/secrets.vault` (AES-256-GCM); the key is held by the desktop keyring when one is running, otherwise in a private key file bound to this machine's id, so a copied vault cannot be opened elsewhere
- `$$NAME$$` references to stored secrets in `password`, `totp` and the KeePass `master_password`. The KeePass master password is read from the secret `KEEPASS_MASTER` by default
- `sshjumper secret import` moves the plaintext KeePass master password from `passwords.yml` / `extensions.yml` into the store and lists plaintext values left in `sshjconfig.yml`

### Changed
- **Breaking:** plaintext secrets are refused: `password:` values, inline / `env:` / `file:` TOTP secrets, `master_password` in `passwords.yml`, `password` in `extensions.yml` and the `SSHJUMPERKEEPASSPASSWORD` variable. Each stops with a hint to store the value with `sshjumper secret add`. TOTP from KeePass (`keepass:<entry>`) is unchanged. Upgrade: run `sshjumper secret import` once
- README: badges, feature list and screenshots (`docs/screenshots/`, rendered from the example config)
- Server passwords are copied to the clipboard only; the passwords extension shows which secret a server uses, never its value (it used to print the value in hidden colours, which stayed in the scrollback)

## [3.5.0] - 2026-12-06

### Added
- `-i` / `-ii` with `-u` / `-d` show the transfer on the connection card: source → destination, where a folder lands (inside an existing destination folder, like `mv`), and that rsync is used with scp as fallback. `-ii` also prints copy/paste rsync and scp commands with the generated config

### Fixed
- `-u .` (or `..`) into an existing folder spread the folder's contents into the destination and, through rsync `-p`, gave the destination folder itself the local folder's permissions. Uploading into the remote home this could make the home group-writable, after which sshd refuses key logins ("Permission denied (publickey)"). Now `.` / `..` are sent under their real folder name (`-u . ~` → `~/<folder>`, like `mv`), and permissions are no longer copied: existing folders keep theirs, new files get the source mode minus umask (execute bits kept), as with scp
- `-d` of a whole remote home / current folder (`.`, `~`, empty) is refused with a hint to name the folder instead
- An `ssh_options` entry the local OpenSSH does not support (e.g. `WarnWeakCrypto` before OpenSSH 10.1) made ssh stop with `/tmp/sshjumper_xxxx.conf: line 18: Bad configuration option`. sshjumper now checks the options with `ssh -G` before connecting and stops with a clear message naming the option, the OpenSSH version and where it is set (`-i` shows the same note); the options are still passed exactly as written. The temporary config is also named after the server (`sshjumper-<server>-….conf`)
- `-ii` tunnel hint named the removed `-P`; it now says `-p`
- A library that could not be imported (e.g. `vendor/` built for a different Python version) silently turned KeePass and TOTP off ("no password" / "no secret"). sshjumper now prints a warning with the reason and the fix (`./install-vendor.sh`); the launcher also warns when `vendor/` is missing or was built for another Python

### Changed
- `vendor/` is no longer kept in git: its compiled libraries only work with the Python they were built for. `./install.sh` / `./install-vendor.sh` build it per machine (clean install, records the Python version in `vendor/.python-version`). After updating, run `./install-vendor.sh` once

## [3.4.0] - 2026-11-18

Faster transfers with rsync, security hardening, clearer command-line options.

### Changed
- Command-line options reviewed for clarity and common conventions, and made lowercase: capitals remain only for `-X` / `-T` (same meaning as in ssh) and `-V` (version). `--help` is grouped (Connection, Inspect, Credentials, File transfer, Configuration, General). **Breaking**, renamed (old spellings removed): `-P` → `-p`; `-U` / `-D` → `-u` / `-d`; `-E` / `--edit-config` → `-e` / `--edit`; `--copy-pass` → `--copy-password`; `-ii` is `-i` given twice (`--info-detail` removed). Added `-V` / `--version`. `-o` (copy TOTP) followed by a word such as `Name=value` is rejected with a hint to use `ssh_options`, so the ssh `-o` habit cannot silently copy a code
- `-u` / `-d` (upload / download) use rsync (compressed, changed data only) when both ends have it, so re-sending a file or folder is fast; scp is used when rsync is missing, and as a retry when rsync itself fails (protocol / version / broken remote rsync). Results match `scp -r` (copy into an existing directory, a missing target becomes the copy, `dir/` copies `dir`). Interrupted files are never left half-written and resume from `.rsync-partial`; nothing on the destination is deleted. The remote check, rsync and an scp retry share one SSH connection, so the jump chain and TOTP authenticate once. Progress is one live line (`└ ⇡ 45%  12.3 MB  9.8MB/s  0:00:04 left`) and the result a short summary: `⇡ ✓ 2 files · 12.4 MB · 3s`, or `⇡ ✓ up to date` when nothing had changed

### Security
- The KeePass master password (`SSHJUMPERKEEPASSPASSWORD`) is read once and removed from the environment, so ssh, rsync, scp, `localcommand`, the editor and clipboard tools no longer inherit it
- sshjumper refuses to start while `~/.ssh/sshjumper` is not `700`, or `sshjconfig.yml`, `extensions.yml`, `passwords.yml` (or a `-c` config) are readable or writable by other users or owned by someone else, and prints the `chmod` command to fix it
- KeePass master password can be kept in sshjumper's private `~/.ssh/sshjumper/passwords.yml` (`keepass: master_password: ...`), read before `SSHJUMPERKEEPASSPASSWORD`, so it no longer needs to live in `~/.bashrc`
- Transfers: rsync is used only when the local rsync is 3.4.0 or newer (fixes for CVE-2024-12084..12088, attacks by a malicious server), otherwise scp; `--safe-links` keeps a download from creating symlinks that point outside the destination; a local path starting with `-` is passed as `./-...` so it cannot be read as an option

### Added
- `SECURITY.md`: how sshjumper handles connections, secrets and files (system OpenSSH only, no own protocol or network code, no traffic inspection, no logging), security scan results (Bandit, pip-audit: no known vulnerabilities), how to repeat the scans and report a vulnerability
- `LICENSE` (MIT) and a use-at-your-own-risk notice in the README

## [3.3.2] - 2026-11-16

### Fixed
- `totp: keepass:<entry>` now finds TOTP set up with KeePassXC 2.6+ (stored in the entry's `otp` field). pykeepass keeps that field out of the entry's custom fields, so only the legacy `TOTP Seed` format was found and such hops showed `◷ no secret`

## [3.3.1] - 2026-11-13

### Changed
- `-E` / `--edit-config` opens the config in `$VISUAL` / `$EDITOR` (arguments allowed, e.g. `code -w`), falling back to vim, then vi; previously always vim. After the editor closes, the file is checked and a YAML error is reported right away instead of at the next connect
- The generated config no longer adds `IgnoreUnknown` for `ssh_options` names: options are passed as written, so an option the local OpenSSH doesn't support (or a misspelt one) is reported by ssh instead of silently skipped

## [3.3.0] - 2026-11-13

Generic OpenSSH options and Python 3.14 support.

### Added
- `ssh_options:` for any extra OpenSSH client option (`Option: value`), in `_global` (every server), per server (merged with `_global`, server wins) or per hop / `_hosts` template (that hop only, wins over both). Example: `WarnWeakCrypto: no-pq-kex` hides OpenSSH 10.1+'s post-quantum key exchange notice, which `~/.ssh/config` cannot do because sshjumper runs `ssh -F`. Options sshjumper writes itself (`HostName`, `User`, `Port`, `IdentityFile`, `ProxyJump`) are rejected, as are invalid names and multi-line values. Option names your OpenSSH doesn't know are skipped (`IgnoreUnknown`), so the same config works with older OpenSSH (e.g. 9.x, which has no `WarnWeakCrypto`)

### Fixed
- KeePass password copy and TOTP auto-fill failed after a system upgrade to Python 3.14 (status `⚿ no password  ◷ no secret`): the vendored compiled packages (`lxml`, `cffi`, `PyYAML`) were built for Python 3.12. `vendor/` is rebuilt for Python 3.14 with stale builds and duplicate package metadata removed; after a Python upgrade run `./install-vendor.sh`

## [3.2.1] - 2026-11-10

### Changed
- `-U` / `-D` transfers are compressed by default (`scp -C`), so fewer bytes cross each hop of the jump chain

## [3.2.0] - 2026-11-10

File transfer through the jump chain.

### Added
- `-U` / `--upload LOCAL_SRC REMOTE_DST` and `-D` / `--download REMOTE_SRC LOCAL_DST`: copy files or folders through the jump chain with `scp -r` using the generated config, so keys, keep-alive, KeePass copy and TOTP auto-fill all apply; the server's `remotecommand`, `localcommand`, tunnels and X11 are skipped for transfers. A missing path gives an error with the expected form and an example

## [3.1.0] - 2026-10-28

TOTP auto-fill, credential copy without login, security hardening, compact status line.

### Added
- TOTP auto-fill (`otp` extension): per-hop `totp:` (`keepass:<entry>`, `env:VAR`, `file:path`, or inline base32 / `otpauth://` URI) answers each jump server's `Verification code:` prompt via `SSH_ASKPASS`; codes are generated at prompt time, other prompts stay interactive, secrets never leave the sshjumper process
- `-i` / `-ii` show each hop's TOTP source
- Connecting to a server whose hops use `totp:` while the `otp` extension is off prints a hint to enable it
- `--copy-pass` / `--copy-otp`: copy a server's KeePass password or current TOTP code to the clipboard without logging in; the password is cleared after 30s and the code when it expires (only if the clipboard still holds it)
- Short options for every flag: `-g` (`--gui`), `-T` (`--no-tty`), `-k` (`--copy-pass`), `-o` (`--copy-otp`)

### Security
- The OSC 52 terminal-clipboard escape is only written to a real terminal, so secrets no longer leak into piped or logged output
- Hop `host` / `user` values with whitespace or control characters, and `key` values with control characters, are rejected, so a config value can no longer inject directives (e.g. `ProxyCommand`) into the generated ssh config
- Passwords copied to the clipboard are cleared after 30s, or when the session ends if sooner, but only if the clipboard still holds that password

### Changed
- Remote command parsing: sshjumper options are read before and directly after the server name; the first other word starts the remote command and is passed through unchanged (`server -P ls -P` runs `ls -P`). `--` forces the rest to the remote side. An unknown option is now always an error instead of becoming part of the remote command
- Connection status is one compact line: `● Title · env  → jump › target  ⚿ ✓  ◷ ✓`. Checks are bold text symbols (⚿ password, ◷ TOTP, ⎘ clipboard, ⇄ tunnel), green when done, amber when left to you, red when failed, with a short reason in place of the mark when there is one (`⚿ not found`). The TOTP check lands on the same line once ssh asks for it; later events go on an indented `└` line. No emoji; colour is off when not a terminal or `NO_COLOR` is set
- Long options must be typed in full (`--i` is an error instead of being guessed as `--info`)
- Removed unused code: `ServerConfig.final_hop` / `hop_path`, the `sudo` and `otp_secret` server fields (`otp_secret` is still accepted in `_global` so old configs load), and the `run_extensions` back-compat helper

## [3.0.0] - 2026-10-27

**Breaking:** `keep_alive` takes seconds only. Adds quick config editing.

### Added
- `-E` / `--edit-config`: open `sshjconfig.yml` in vim; exits with a warning if a vim/neovim swap file shows it is already being edited

### Changed
- **Breaking:** `keep_alive` is now a number of seconds (`ServerAliveInterval`), e.g. `keep_alive: 30`; `0` turns it off. `true` / `false` are no longer accepted (`true` used to mean a fixed 120s). `ServerAliveCountMax` is now 4 (was 3)
- Keep-alive settings (`ServerAliveInterval`, `ServerAliveCountMax`, `TCPKeepAlive`) are written into every hop of the generated ProxyJump config, so the jump-server links are kept alive too (previously only the final session was, causing `client_loop: send disconnect: Broken pipe` on idle multi-hop sessions)

## [2.3.0] - 2026-09-25

Opt-in port forwarding and the redesigned `-i` / `-ii` connection card.

### Added
- `port_forward` (server level -> final hop; hop level -> that hop): local port forwarding (`ssh -L`) through the jump chain
- `-P` / `--port-forward` CLI flag: forwards are applied only when it is passed
- `-i` / `-ii` show each configured tunnel on the hop it ends at
- `-ii -P` includes the `-L` flags in the copy/paste SSH chain and ProxyJump commands; `-ii` without `-P` warns that tunnels are left out
- Connecting with `-P` prints a one-line `Tunnel localhost:L ==> host:port` summary per forward
- Port forward validation: port range, `LOCAL:REMOTE` / `LOCAL:HOST:REMOTE` format, and duplicate local ports

### Changed
- `-i` / `-ii` redesigned as one compact thin-line tree (tags, description, hops with roles and keys, tunnels, remote/local commands) instead of separate hop-path, route and forward blocks
- `-i` shows only the tree; `-ii` adds the copy/paste nested SSH chain and ProxyJump commands
- The config loader no longer reads YAML 1.1 base-60 integers, so values like `8000:22` stay strings

## [2.2.0] - 2026-08-25

Extension framework, KeePass clipboard copy, and reserved config sections for globals/templates.

### Added
- `_global:` section for shared server defaults (e.g. `keep_alive: true` for all servers)
- `_hosts:` section for reusable hop templates (leading `_` = reserved / not a connectable server)
- Hop reference forms: `hop1: bastion` or `hop1: { use: bastion, port: 2222 }`
- Extension / plugin framework (`sshjumper_cli/extensions/`) with ON/OFF state in `~/.ssh/sshjumper/extensions.yml`
- Builtin extensions: `gui`, `passwords`, `keepass`, `clipboard`, `otp`, `terminal_title`
- KeePass lookup by server/entry name + clipboard copy (`pykeepass` and/or `keepassxc-cli`)
- CLI: `sshjumper ext list|enable|disable|path`
- Clear KeePass status lines: password copied / password not available / dependency missing

### Changed
- Prefer `_hosts:` / `_global:` over bare `hosts:` / `global:` (legacy aliases still work)
- Per-server keys override `_global` defaults (SSH `Host *` style)
- Pre/post-connect hooks run through the extension registry
- Interactive TUI (`--gui`) is gated by the `gui` extension (default on)
- Clipboard success is reported only after a verified native clipboard write

### Fixed
- `xclip` no longer hangs the connect path (it stays alive to own the selection; writes are timed out / detached)
- Missing clipboard tools report as dependency missing, not as password unavailable

### Notes
- Clipboard needs `xclip` (X11) or `wl-clipboard` (Wayland) plus a working `DISPLAY` / `WAYLAND_DISPLAY`
- KeePass DB path can be set under `extensions.yml` → `config.keepass.database`, or via env
- Unlock with `SSHJUMPERKEEPASSPASSWORD` (or an interactive prompt when available)
- `otp` ships as a stub; `passwords.yml` merge remains an enhancement
- `gui` requires Textual under `vendor/`; disable on headless CLI-only hosts

---

## [2.1.0] - 2026-07-24

### Added
- One-click `./install.sh` with OS detection (Ubuntu/Debian, Fedora/RHEL, openSUSE, Arch)
- Interactive package prompts for system deps: `y` / `a` (yes to all) / `c` (cancel)
- Shell integration file at `~/.sshjumper.rc` (sourced once from `~/.bashrc`)
- Checklist-style installer output for day-to-day users

### Changed
- Running with no arguments shows help (TUI is opt-in via `--gui`)
- Activate a session after install with `source ~/.sshjumper.rc` (not the full bashrc)
- Installer no longer prints internal paths or noisy prepare steps

### Fixed
- Bashrc include uses managed markers so re-running install does not duplicate `source` lines

---

## [2.0.0] - 2026-07-01

Python rewrite of the original Bash SSH jumper.

### Added
- `sshjumper_cli` package: YAML config, validation, ProxyJump `ssh_config` generation, OpenSSH execution
- Structured hop config (`hop1`, `hop2`, …) replacing the legacy hops string
- Interactive Textual TUI (`--gui`) with project/environment grouping and fuzzy filter
- Info modes: `-i` (hop path), `-ii` (full chain + generated config + command)
- Flags: `-l/--list`, `-c/--config`, `-q`, `-v`, `-X`, `--no-tty`
- Remote commands after `--` (e.g. `sshjumper host -- uptime`)
- Vendored deps via `./install-vendor.sh` (`vendor/`: PyYAML, Textual)
- Example config: `configs/sshjconfig.example.yml`
- Env vars: `SSHJUMPERCONFIGFILE`, `SSHJUMPERPASSWORDFILE`, `SSHJUMPERSSHKEYS`

### Changed
- Connections use system OpenSSH **ProxyJump** instead of nested `ssh` hops
- Relative identity keys resolve from `SSHJUMPERSSHKEYS` (default `~/.ssh/ssh_keys/`)

### Removed
- Bash implementation as the primary runtime (kept historically as `sshjumper_bkp`)

### Notes
- Extension placeholders retained but not fully ported: `copy`, `otp_secret`, `password`, `sudo`

---

## [1.x] - 2019-09-28 – 2023-08-30

Historical Bash implementation (`sshjumper_bkp`). Summarized newest-first.

### [1.8.0] - 2023-08-30
- Added `keep_alive` (`ServerAliveInterval` / `ServerAliveCountMax`)

### [1.7.0] - 2023-08-03
- Added `otp_secret` with OTP generation
- Password field drives clipboard copy (removed boolean copy flag)
- Terminal allocation on by default (`terminal: false` to disable)

### [1.6.0] - 2023-04-18
- Copy named password or OTP to clipboard (background `oathtool` refresh)
- KeePass via `keepassxc-cli` (`SSHJUMBERKEEPASSDATABASE`, `SSHJUMBERKEEPASSPASSWORD`)

### [1.5.0] - 2023-03-27
- Multi-hop password fields; selectable on-terminal display
- Removed auto copy-all-passwords-to-clipboard

### [1.4.0] - 2022-12-29
- Copy password without connecting

### [1.3.0] - 2022-11-16
- Copy password from passwords file into clipboard on connect

### [1.2.0] - 2022-07-18
- Local commands before SSH; config field renames; cleanup

### [1.1.0] - 2022-02-14
- Per-hop port (`&`) and identity key (`!`) in hop string

### [1.0.3] - 2021-11-06
- Clipboard password copy; `description` field

### [1.0.2] - 2020-05-12
- Tab completion for server names

### [1.0.1] - 2020-03-13
- Quiet mode for remote-command-only use

### [1.0.0] - 2019-09-28
- Initial configuration-driven multi-hop SSH jumper
- Optional terminal allocation and X11 forwarding

---

[Unreleased]: https://github.com/purushothamanpoovai/sshjumper/compare/v4.0.2...HEAD
[4.0.2]: https://github.com/purushothamanpoovai/sshjumper/compare/v4.0.1...v4.0.2
[4.0.1]: https://github.com/purushothamanpoovai/sshjumper/compare/v4.0.0...v4.0.1
[4.0.0]: https://github.com/purushothamanpoovai/sshjumper/compare/v3.5.0...v4.0.0
[3.5.0]: https://github.com/purushothamanpoovai/sshjumper/compare/v3.4.0...v3.5.0
[3.4.0]: https://github.com/purushothamanpoovai/sshjumper/compare/v3.3.2...v3.4.0
[3.3.2]: https://github.com/purushothamanpoovai/sshjumper/compare/v3.3.1...v3.3.2
[3.3.1]: https://github.com/purushothamanpoovai/sshjumper/compare/v3.3.0...v3.3.1
[3.3.0]: https://github.com/purushothamanpoovai/sshjumper/compare/v3.2.1...v3.3.0
[3.2.1]: https://github.com/purushothamanpoovai/sshjumper/compare/v3.2.0...v3.2.1
[3.2.0]: https://github.com/purushothamanpoovai/sshjumper/compare/v3.1.0...v3.2.0
[3.1.0]: https://github.com/purushothamanpoovai/sshjumper/compare/v3.0.0...v3.1.0
[3.0.0]: https://github.com/purushothamanpoovai/sshjumper/compare/v2.3.0...v3.0.0
[2.3.0]: https://github.com/purushothamanpoovai/sshjumper/compare/v2.2.0...v2.3.0
[2.2.0]: https://github.com/purushothamanpoovai/sshjumper/compare/v2.1.0...v2.2.0
[2.1.0]: https://github.com/purushothamanpoovai/sshjumper/compare/v2.0.0...v2.1.0
[2.0.0]: https://github.com/purushothamanpoovai/sshjumper/compare/v1.8.0...v2.0.0
[1.x]: https://github.com/purushothamanpoovai/sshjumper/releases
