# Key checker for Omarchy

Press any shortcut and see what it is bound to, **without running it**. Open it with <kbd>Super</kbd> <kbd>Shift</kbd> <kbd>K</kbd>, press `Super+Space`, `Super+Enter`, an F-key or a media key, and the panel shows the chord and what Omarchy or you bound to it, or that nothing is.

Plugin id: `io.github.yinon-mitin.keycheck` · kind: `panel` · Omarchy 4.5 / 4.6+

| Key | Does |
|:--|:--|
| <kbd>Super</kbd> <kbd>Shift</kbd> <kbd>K</kbd> | open the checker |
| any chord | show what it is bound to, and what it does; the last chords stay listed below |
| <kbd>Enter</kbd> | copy the chord in Hyprland's form (`SUPER + RETURN`) and close |
| <kbd>Esc</kbd> | close (`Super+Esc` is just another chord to check) |

Chords are recognised by key position, not by the letter typed, so they read the same in the Russian layout. The power button is never captured. If the list of bindings cannot be read (Omarchy changed its format) the checker says so instead of "nothing is bound".

## Install

```bash
omarchy plugin add https://github.com/yinon-mitin/omarchy-key-checker --enable
~/.config/omarchy/plugins/io.github.yinon-mitin.keycheck/install.sh
```

The second step finishes the setup: it links the command line tool `omarchy-keycheck` into `~/.local/bin`, generates the hotkey and the capture submap for Hyprland, and installs a health check that runs after `omarchy update` and a few seconds after login. From a checkout, `./install.sh` copies the plugin into place first.

To use another hotkey, create `~/.config/omarchy/keycheck/settings.json` and run `omarchy-keycheck apply`:

```json
{ "keys": "SUPER CTRL + C" }
```

## What the install changes

- `~/.config/hypr/keycheck.lua`: generated (the hotkey and a submap that stops Hyprland taking keys while the panel is open); never edited by hand.
- `~/.config/hypr/bindings.lua`: one line is appended, `pcall(require, "hypr.keycheck")`. A copy is kept as `bindings.lua.keycheck-bak`. Nothing else in your configuration is touched.
- `~/.config/omarchy/hooks/post-update.d` and `post-boot.d`: the health check `yinon-keycheck`.
- `~/.local/bin/omarchy-keycheck`: a link to the tool inside the plugin folder.

`omarchy-keycheck doctor` checks all of this (and `--fix` repairs what an Omarchy update rewrote).

## Dependencies

Omarchy 4.5 or newer, `python3` (standard library only), `wl-clipboard` for Enter, `xkbcli` (optional: names for keys the built-in table lacks). No network access, no sudo.

Optional: if you use the [Key bindings panel](https://github.com/yinon-mitin/omarchy-key-bindings), the checker also reads its `~/.config/omarchy/keys/binds.json` to show your bindings by name. Nothing breaks without it.

## Remove

```bash
omarchy-keycheck uninstall        # removes the generated Lua, the bindings.lua line and the health-check hooks
omarchy plugin remove io.github.yinon-mitin.keycheck
rm -f ~/.local/bin/omarchy-keycheck
```

## Why it should survive Omarchy updates

1. **Clones nothing.** Only Quickshell's public modules, `hyprctl`, `omarchy menu keybindings --print`, `omarchy-shell shell toggle|hide` and the documented `o.bind` forms (`tests/test_static.py`).
2. **One adapter for Omarchy internals.** Only `Shell.qml` imports `qs.*`; `Theme.qml` falls back to plain colors if it fails.
3. **Hyprland stays isolated.** Its own generated file, one line in `bindings.lua`, everything under `pcall`, an `hl.bind` fallback when Omarchy's `o` helpers change, and a rollback when `hyprctl configerrors` complains.
4. **A way out that doesn't need the shell.** The capture submap has its own `ESCAPE` bind in the compositor; the panel also resets it on close, on destruction and after 3 minutes.
5. **Checks itself after updates.** `omarchy-keycheck doctor --fix --notify --smoke` opens and closes the panel for real and reads the shell log for QML errors.

The external surface is listed in [`docs/api-surface.md`](docs/api-surface.md).

## Development

```bash
tests/run.sh                                  # node + python tests, no desktop needed
./install.sh                                  # then, on a real session:
python3 tests/uinput_keys.py LEFTMETA+SPACE   # types chords on a virtual keyboard
```

MIT, see [LICENSE](LICENSE).
