# External surface

Everything this plugin relies on that it does not own. When Omarchy updates, check these.
`omarchy-keycheck doctor` covers each of them.

## Omarchy
| Dependency | Used by | Checked by |
|:--|:--|:--|
| plugin manifest `schemaVersion: 1`, `kinds: ["panel"]`, `keepLoaded`, `entryPoints.panel` | the plugin | `omarchy plugin validate` |
| panel contract: root `Item` with `shell`, `manifest`, `opened`, `open(payload)`, `close()`; `shell.hide(id)` | Panel.qml | doctor: shell loaded the plugin; `--smoke` opens it |
| `omarchy-shell shell toggle <id>`, `shell hide <id>`, `shell listPlugins`, `shell reloadPlugins` | the hotkey, `close`, doctor | doctor |
| `omarchy menu keybindings --print`, lines `MODS + KEY → description` | what a chord does | doctor counts parsable lines; the panel says "can't read" instead of "free" when 0 |
| `o.bind(keys, description, { panel = id })` | `keycheck.lua` | falls back to `hl.bind` + `exec_cmd` |
| `omarchy plugin enable/validate`, `omarchy hook install`, `omarchy version` | install.sh, doctor | doctor |
| `omarchy-notification-send` | doctor `--notify` | — |
| `~/.config/hypr/bindings.lua` loads user bindings | the one added line | doctor re-adds it |

## Shell internals (only in `Shell.qml`)
`qs.Commons`: `Color` (`menu.*`, `accent`, `urgent`), `Style` (`font.menuFamily`, `cornerRadius`, `space()`, `duration()`), `Translations`.
If any of these change, `Theme.qml` falls back to plain values and the panel keeps working; fix `Shell.qml`.

## Quickshell (public)
`PanelWindow`, `WlrLayershell`, `Process`/`StdioCollector`, `Quickshell.execDetached`, `Quickshell.Hyprland` (`Hyprland.onRawEvent`, event `submap`).

## Hyprland 0.57 (Lua)
`hl.define_submap(name, fn)`, `hl.bind`, `hl.unbind`, `hl.dispatch`, `hl.dsp.submap`, `hl.dsp.exec_cmd`; `hyprctl dispatch 'hl.dsp.submap("…")'`, `hyprctl binds -j`, `hyprctl configerrors`, `hyprctl reload`, `hyprctl layers -j`, `hyprctl submap`.
Key strings in the Lua API are `SUPER + SHIFT + K`, unlike the `SUPER SHIFT + K` Omarchy prints: `hypr_keys()` in `bin/omarchy-keycheck` converts.
A submap must be defined before it can be entered.

## System
`python3` (stdlib only; a hard dependency of the omarchy package), `wl-copy`, `xkbcli` (optional).
