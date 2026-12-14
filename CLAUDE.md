# omarchy-key-checker

Key checker panel for the Omarchy shell (`io.github.yinon-mitin.keycheck`). See README.md.

- The repository root is the plugin (marketplace layout): `manifest.json`, QML, JS, `i18n/`. `bin/omarchy-keycheck` (Python, stdlib only) generates the Hyprland Lua (hotkey and capture submap) and runs the health check.
- Only `Shell.qml` may `import qs.*`, and it imports `qs.Commons as Commons`. Nothing here may clone an `omarchy.*` plugin.
- Hyprland Lua key strings are `SUPER + SHIFT + K`; Omarchy prints `SUPER SHIFT + K`.
- One plugin per repository, no symlinks, no pipe-to-shell (`tests/test_static.py` enforces the marketplace rules).
- `Chord.js`, `Resolve.js`, `Capture.qml`, `Shell.qml`, `Theme.qml`, `KeyCap.qml` also live in omarchy-key-bindings (the other plugin): a plugin folder must be self-contained, so they are copies. Port a fix to both.
- Run `tests/run.sh` before committing. For QML changes test on the live session: `./install.sh`, `omarchy restart shell`, drive it with `tests/uinput_keys.py` and `grim` screenshots.
- Do not publish a release or submit to the marketplace without asking.
