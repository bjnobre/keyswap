# keyswap

`keyswap` is a Linux keyboard substitution and text-expansion daemon built on top of `evdev`, `uinput`, and `xkbcommon`.

It listens to one or more input devices, forwards normal key events through a virtual keyboard, detects configured key combinations or text-expansion triggers, and injects replacement text system-wide.

The current runtime model is intentionally simple:

- runs as the **logged-in user**
- uses a **user-level systemd service**
- loads user config from `~/.config/keyswap/config.json`
- falls back to `/etc/keyswap/config.json`
- relies on Unix groups and `udev` rules for device access

This repository is both:

- a normal Git repo for local development
- a Debian-package source tree

---

## Current status

This is a working prototype, not a finished product.

What currently works:

- multiple configured input devices
- combo-to-text substitutions
- typed text expansions
- XKB-based typed character decoding
- user config overriding fallback config
- user-service runtime model
- Debian packaging scaffolding
- tolerant startup when some configured devices are missing
- removal of dead/hung-up input fds from the poll loop
- automatic keyboard discovery with `"devices": "auto"`
- hotplug/re-discovery for keyboards that disappear and later return, using `/dev/input` notifications when available
- CLI commands for managing mappings, validating config, controlling the user service, and reading its journal
- keyboards are grabbed only after held keys are released, so a key held during startup, `keyswap restart`, or reconnect is not left stuck in the compositor

What is still rough:

- auto-discovery depends on kernel/udev keyboard metadata and intentionally excludes known pseudo-keyboard devices
- fallback re-discovery is slower if `/dev/input` notifications are unavailable
- output character support is still limited to the built-in `CHARMAP`
- text expansion is still timing-sensitive under some fast typing patterns
- devices are accepted from config without strong keyboard-capability validation yet
- no formal release process yet

---

## Installation

There are two supported ways to run keyswap. Use one, not both.

### Debian package

```bash
./manage-deb-package.sh build
sudo apt install ../keyswap_*_all.deb
```

The package installs the daemon in `/usr/lib/keyswap`, the `keyswap` CLI in
`/usr/bin`, the user unit in `/usr/lib/systemd/user`, a udev rule, and the
fallback config in `/etc/keyswap/config.json`. See `debian/README.Debian` for
group setup. `apt remove keyswap` keeps `/etc/keyswap/config.json`; only
`apt purge` deletes it. `~/.config/keyswap` is never touched by the package.

### Source checkout

```bash
./setup-local-keyswap.sh
```

This runs keyswap directly from the checkout. It creates
`~/.config/keyswap/config.json` with `"devices": "auto"` if it does not exist,
writes `~/.config/systemd/user/keyswap.service` pointing at this checkout,
links `~/.local/bin/keyswap` to `bin/keyswap`, and enables the service. Pass
device paths to pin devices, `--no-service` to skip enabling the service, and
`--force-config` to overwrite an existing config. Code changes take effect
after `keyswap restart`.

Your user still needs read access to `/dev/input/event*` and write access to
`/dev/uinput`, usually through the `input` (and on some systems `uinput`)
group. `./purge-local-keyswap.sh` removes the local service and CLI link but
keeps your config.

---

## Configuration

Runtime configuration is loaded in this order:

1. `--config /path/to/config.json`
2. `~/.config/keyswap/config.json`
3. `/etc/keyswap/config.json`

The recommended device configuration is automatic keyboard discovery:

```json
{
  "devices": "auto"
}
```

With `"devices": "auto"`, `keyswap` listens to real keyboard devices detected through `/dev/input/event*`. This includes the internal laptop keyboard and connected USB/Bluetooth keyboards. It excludes its own virtual output device, mouse devices, and common pseudo-keyboards such as power buttons, video bus devices, hotkey-only devices, and PC speaker inputs.

Static device paths are still supported when you need explicit control:

```json
{
  "devices": [
    "/dev/input/event0"
  ]
}
```

Static `/dev/input/eventN` paths can change after reconnects. Prefer `"devices": "auto"` unless you have a specific reason to pin devices manually.

## Command-line interface

Run `keyswap` after installing the package, or `./bin/keyswap` from a source
checkout. Commands use `~/.config/keyswap/config.json` when it exists and fall
back to `/etc/keyswap/config.json`. Pass `--config PATH` before the command to
manage another file.

List mappings:

```bash
keyswap list all
keyswap list substitutions
keyswap list expansions
```

Add, replace, or delete mappings:

```bash
keyswap add substitution C-nk_minus "="
keyswap add expansion :phone "1234567890"
keyswap add expansion :phone "new value" --force
keyswap delete C-nk_minus
keyswap delete :phone
keyswap delete expansion :phone
```

`delete` searches both substitutions and expansions when the type is omitted.
If the same trigger exists in both, it refuses and asks for the type.
Substitution combos match regardless of modifier order, so `S-C-g` finds
`C-S-g`. Expansion triggers must match exactly.

While the service is running, typing an expansion trigger in the terminal
expands it. Break the trigger with shell quoting so the daemon never sees it
whole, for example `keyswap delete ':ph''one'` or `keyswap delete ':phon\e'`.

The CLI and JSON configuration both call typed replacements “expansions” and
store them under `"expansions"`. Changes are validated before the original file
is atomically replaced. Existing mappings are not overwritten unless `--force`
is passed. The legacy `"sequences"` key is not accepted.

Only `substitutions` interprets modifier combinations as keyboard shortcuts.
Use uppercase modifier names separated by hyphens, followed by the main key:

| Modifier | Key |
| --- | --- |
| `C` | Ctrl |
| `S` | Shift |
| `A` | Alt |
| `M` | Meta / Super |

For example, to insert text when pressing Ctrl+Shift+Alt+G:

```bash
keyswap add substitution C-S-A-g "great!!!"
```

Modifier order does not matter: `C-S-A-g` and `A-C-S-g` describe the same
shortcut. Left and right modifier keys are both accepted. Use hyphens in the
configuration and CLI, not plus signs.

`expansions` matches literal typed text. An expansion trigger such as `A-C-S-g`
requires typing those characters; pressing Ctrl+Shift+Alt+G does not activate
it. Shift can be used to type uppercase letters and symbols, but expansion
triggers do not interpret modifier names as shortcuts.

After changing mappings, run `keyswap restart` to reload them in the running
user service.

Validate configuration without opening input devices or starting the daemon:

```bash
keyswap test
keyswap --config ./config/config.json test
```

Running `keyswap` or `keyswap.py` without arguments prints the help and exits
with status 2 instead of starting the daemon. The systemd unit starts it with
`keyswap.py run`, and `keyswap run` does the same in the foreground. A unit
written by an older version has no `run` argument and will fail to start: after
updating a source checkout, run `./setup-local-keyswap.sh` again; after updating
the package, run `systemctl --user daemon-reload` and restart the service.

Control the existing systemd user service:

```bash
keyswap start
keyswap stop
keyswap restart
keyswap status
```

Read existing service logs from the systemd user journal:

```bash
keyswap history
keyswap history --lines 25
keyswap history --since today
keyswap history --bugs
```

`history` does not create a separate history database or enable additional
event logging. The `--bugs` option filters for the existing `BUG_CONTEXT`
incident records.

Do not judge typing latency while running with `--verbose`; debug logging is intentionally noisy and can affect interactive testing.

The systemd service uses the default `warning` log level, which records errors,
unusual conditions, and captured `BUG_CONTEXT` incidents without routine event
logging. Follow it with:

```bash
journalctl --user -u keyswap.service -f
```

For full per-key diagnostics, use `--log-level debug` (or its `--verbose`
alias). For errors and unusual conditions only, use `--log-level warning`.

Keyswap also keeps a quiet, in-memory flight recorder of the 80 most recent
input and output key transitions. When it detects a disconnect, stale virtual
key state, suspend/resume gap, or orphan repeat, it writes that context to the
service journal as a `BUG_CONTEXT` warning. Ordinary text keys are redacted;
navigation keys, modifiers, device names, event direction, and timing remain
visible. To retrieve captured incidents:

```bash
journalctl --user -u keyswap.service -g BUG_CONTEXT
```

The service also records `virtual output health` at startup, after a long
poll gap (such as resume), and when a keyboard is added or removed. It checks
whether the virtual `/dev/input/event*` node is still the same device, counts
key events written to uinput and independently echoed by the kernel, and
counts open descriptors held by niri or sway. A lost virtual node or compositor
descriptor creates a `BUG_CONTEXT` incident. A failed uinput write also
records an incident and lets systemd restart the service. The descriptor count
shows whether a compositor has the device open; it cannot prove that the
compositor is processing the events. The health checks and kernel echo reader
run on a separate diagnostic thread so they do not pause key forwarding.

---

## License

This project is licensed under the GNU General Public License v3.0 (GPL-3.0).

See the `LICENSE` file for the full license text.

---

## Development

Run the tests from the repository root:

```bash
python3 -m pytest -q tests
```

---

## Repository layout

```text
.
├── keyswap.py
├── bin/
│   └── keyswap              # CLI wrapper; prefers a sibling keyswap.py
├── manage-deb-package.sh    # version bumps and package builds
├── setup-local-keyswap.sh   # run from this checkout as a user service
├── purge-local-keyswap.sh   # undo the source-checkout setup
├── tests/
├── config/
│   └── config.json
├── systemd/
│   └── user/
│       └── keyswap.service
├── udev/
│   └── 70-keyswap.rules
└── debian/
    ├── changelog
    ├── control
    ├── install
    ├── keyswap.postinst
    ├── keyswap.postrm
    ├── rules
    └── source/
        └── format
