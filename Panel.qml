import QtQuick
import QtQuick.Layouts
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import "Chord.js" as Chord
import "Resolve.js" as Resolve

// Key checker: press any shortcut and see what it is and what it does.
// Esc closes, Enter copies the chord, everything else is a chord to look at.
//
// The look follows the Omarchy theme through Shell.qml. If that adapter fails
// to load (Omarchy renamed something inside the shell) plain colors are used.
Item {
  id: root

  property var shell: null
  property var manifest: null
  property bool opened: false

  // ---- theme ------------------------------------------------------------------

  Theme { id: themeProvider }
  readonly property var theme: themeProvider.theme

  // ---- data -------------------------------------------------------------------

  property string labels: "mac"      // "mac": Cmd/Opt, "pc": Super/Alt
  property var sources: ({ own: null, print: null, hypr: null })
  property var history: []           // newest first
  property var current: null         // { mask, key, canonical, known, code, answer }
  property string copiedText: ""

  function setSource(name, list) {
    var next = ({ own: sources.own, print: sources.print, hypr: sources.hypr })
    next[name] = list
    root.sources = next
    if (root.current) root.current = root.describe(root.current)
  }

  function describe(c) {
    var answer = Resolve.lookup(root.sources, c.mask, c.key)
    return { mask: c.mask, key: c.key, canonical: c.canonical, known: c.known, code: c.code, answer: answer }
  }

  function reload() {
    printProc.running = false; printProc.running = true
    hyprProc.running = false; hyprProc.running = true
    ownProc.running = false; ownProc.running = true
  }

  Process {
    id: printProc
    command: ["omarchy", "menu", "keybindings", "--print"]
    stdout: StdioCollector { onStreamFinished: root.setSource("print", Resolve.parsePrint(text)) }
  }
  Process {
    id: hyprProc
    command: ["hyprctl", "binds", "-j"]
    stdout: StdioCollector { onStreamFinished: root.setSource("hypr", Resolve.parseBinds(text)) }
  }
  Process {
    id: ownProc
    command: ["sh", "-c", 'cat "${XDG_CONFIG_HOME:-$HOME/.config}/omarchy/keys/binds.json" 2>/dev/null']
    stdout: StdioCollector {
      onStreamFinished: {
        var own = text.trim() === "" ? [] : Resolve.parseOwn(text)
        root.setSource("own", own)
        try { root.labels = JSON.parse(text).settings.labels === "pc" ? "pc" : "mac" } catch (e) {}
      }
    }
  }

  // ---- lifecycle --------------------------------------------------------------

  function open(payloadJson) {
    root.current = null
    root.history = []
    root.copiedText = ""
    root.sources = ({ own: null, print: null, hypr: null })
    root.reload()
    root.opened = true
  }

  function close() { root.opened = false }

  function dismiss() {
    if (root.shell && typeof root.shell.hide === "function")
      root.shell.hide((root.manifest && root.manifest.id) || "io.github.yinon-mitin.keycheck")
    else root.close()
  }

  onOpenedChanged: {
    if (root.opened) { capture.start(); keys.forceActiveFocus() }
    else capture.stop()
  }

  Capture {
    id: capture
    onChord: function(result) {
      var c = root.describe(result)
      if (root.current && root.current.canonical !== c.canonical) {
        root.history = [root.current].concat(root.history).slice(0, 5)
      }
      root.current = c
      root.copiedText = ""
    }
    onCopyRequested: root.copyCurrent()
    onCloseRequested: root.dismiss()
    onTimeout: root.dismiss()
  }

  function copyCurrent() {
    if (!root.current) return
    Quickshell.execDetached(["wl-copy", root.current.canonical])
    root.copiedText = root.current.canonical
    copiedTimer.restart()
  }
  Timer { id: copiedTimer; interval: 1600; onTriggered: root.copiedText = "" }

  // ---- what is on screen ------------------------------------------------------

  // Live modifiers until a key is pressed, then the chord that was pressed.
  readonly property bool live: capture.heldMask !== 0 && !capture.chordSinceDown
  readonly property var shownParts: {
    if (root.live) return Chord.parts(capture.heldMask, "", root.labels)
    if (root.current) return Chord.parts(root.current.mask, root.current.key, root.labels)
    return []
  }
  readonly property bool waitingForKey: root.live
  readonly property bool empty: !root.live && !root.current

  readonly property string answerText: {
    var c = root.current
    if (root.live || !c) return ""
    if (!c.known) return root.theme.tr("desc.unknownKey", "Unknown key (code %1)").replace("%1", String(c.code))
    var a = c.answer
    if (a.state === "bound") return a.items[0].desc
    if (a.state === "free") return root.theme.tr("desc.free", "Nothing is bound to this")
    return root.theme.tr("desc.unknown", "Can't read the list of bindings")
  }
  readonly property string answerNote: {
    var c = root.current
    if (root.live || !c) return ""
    var a = c.answer
    if (a.state === "bound") {
      var bits = []
      if (a.items.length > 1) bits.push(root.theme.tr("desc.more", "+%1 more").replace("%1", String(a.items.length - 1)))
      if (a.items[0].source === "own") bits.push(root.theme.tr("desc.own", "your binding"))
      return bits.join(" · ")
    }
    if (a.state === "unknown" && c.known) return root.theme.tr("desc.unknown.hint", "Run `omarchy-keycheck doctor` in a terminal")
    return ""
  }
  readonly property color answerColor: {
    var c = root.current
    if (!c || root.live) return root.theme.dim
    if (!c.known || c.answer.state === "unknown") return root.theme.urgent
    return c.answer.state === "bound" ? root.theme.text : root.theme.dim
  }

  // ---- window -----------------------------------------------------------------

  PanelWindow {
    id: window
    visible: root.opened
    anchors { top: true; bottom: true; left: true; right: true }
    color: "transparent"
    WlrLayershell.namespace: "omarchy-keycheck"
    WlrLayershell.layer: WlrLayer.Overlay
    WlrLayershell.keyboardFocus: WlrKeyboardFocus.Exclusive
    exclusionMode: ExclusionMode.Ignore
    onVisibleChanged: if (visible) keys.forceActiveFocus()

    Rectangle { anchors.fill: parent; color: root.theme.scrim }

    Item {
      id: keys
      anchors.fill: parent
      focus: true
      Keys.priority: Keys.BeforeItem
      Keys.onPressed: function(event) { event.accepted = capture.press(event) }
      Keys.onReleased: function(event) { event.accepted = capture.release(event) }
    }

    Rectangle {
      id: card
      anchors.centerIn: parent
      width: Math.min(window.width - root.theme.space(48), Math.max(root.theme.space(560), column.implicitWidth + 2 * root.theme.space(48)))
      height: column.implicitHeight + 2 * root.theme.space(40)
      radius: root.theme.radius
      color: root.theme.bg
      border.width: 1
      border.color: root.theme.border

      ColumnLayout {
        id: column
        anchors.centerIn: parent
        spacing: root.theme.space(22)

        Text {
          Layout.alignment: Qt.AlignHCenter
          text: root.theme.tr("title", "Key checker")
          textFormat: Text.PlainText
          color: root.theme.dim
          font.family: root.theme.font
          font.pixelSize: root.theme.space(15)
        }

        // The chord, as key caps
        RowLayout {
          id: capsRow
          Layout.alignment: Qt.AlignHCenter
          spacing: root.theme.space(12)
          Repeater {
            model: root.shownParts
            delegate: RowLayout {
              spacing: root.theme.space(12)
              Text {
                visible: index > 0
                text: "+"
                textFormat: Text.PlainText
                color: root.theme.dim
                font.family: root.theme.font
                font.pixelSize: root.theme.space(24)
              }
              KeyCap { theme: root.theme; label: modelData }
            }
          }
          // Waiting for the key after the modifiers, or for anything at all
          RowLayout {
            visible: root.waitingForKey || root.empty
            spacing: root.theme.space(12)
            Text {
              visible: root.waitingForKey
              text: "+"
              textFormat: Text.PlainText
              color: root.theme.dim
              font.family: root.theme.font
              font.pixelSize: root.theme.space(24)
            }
            KeyCap { theme: root.theme; label: "?"; ghost: true }
          }
        }

        Text {
          Layout.alignment: Qt.AlignHCenter
          Layout.maximumWidth: window.width - root.theme.space(160)
          horizontalAlignment: Text.AlignHCenter
          wrapMode: Text.WordWrap
          text: root.empty || root.waitingForKey ? root.theme.tr("hint.press", "Press a shortcut") : root.answerText
          textFormat: Text.PlainText
          color: root.empty || root.waitingForKey ? root.theme.dim : root.answerColor
          font.family: root.theme.font
          font.pixelSize: root.theme.space(26)
          font.bold: !root.empty && !root.waitingForKey
        }

        Text {
          Layout.alignment: Qt.AlignHCenter
          visible: text !== ""
          text: root.copiedText !== "" ? root.theme.tr("copied", "Copied") + ": " + root.copiedText : root.answerNote
          textFormat: Text.PlainText
          color: root.copiedText !== "" ? root.theme.accent : root.theme.dim
          font.family: root.theme.font
          font.pixelSize: root.theme.space(15)
        }

        // The last few chords
        RowLayout {
          Layout.alignment: Qt.AlignHCenter
          visible: root.history.length > 0
          spacing: root.theme.space(8)
          Text {
            text: root.theme.tr("history", "Earlier")
            textFormat: Text.PlainText
            color: root.theme.dim
            font.family: root.theme.font
            font.pixelSize: root.theme.space(13)
          }
          Repeater {
            model: root.history
            delegate: Rectangle {
              implicitWidth: chipText.implicitWidth + root.theme.space(20)
              implicitHeight: chipText.implicitHeight + root.theme.space(10)
              radius: root.theme.radius
              color: "transparent"
              border.width: 1
              border.color: root.theme.border
              Text {
                id: chipText
                anchors.centerIn: parent
                text: Chord.label(modelData.mask, modelData.key, root.labels)
                textFormat: Text.PlainText
                color: root.theme.dim
                font.family: root.theme.font
                font.pixelSize: root.theme.space(13)
              }
            }
          }
        }

        Text {
          Layout.alignment: Qt.AlignHCenter
          text: root.theme.tr("hint.keys", "Enter copies · Esc closes")
          textFormat: Text.PlainText
          color: root.theme.dim
          font.family: root.theme.font
          font.pixelSize: root.theme.space(13)
        }

        Text {
          Layout.alignment: Qt.AlignHCenter
          Layout.maximumWidth: window.width - root.theme.space(160)
          visible: !capture.captureOk
          horizontalAlignment: Text.AlignHCenter
          wrapMode: Text.WordWrap
          text: root.theme.tr("banner.capture", "Key capture is off: shortcuts Hyprland uses may not show here. Run `omarchy-keycheck apply`.")
          textFormat: Text.PlainText
          color: root.theme.urgent
          font.family: root.theme.font
          font.pixelSize: root.theme.space(13)
        }
      }
    }
  }
}
