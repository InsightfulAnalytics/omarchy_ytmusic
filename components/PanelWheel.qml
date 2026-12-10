import QtQuick

// The mouse wheel for a Flickable: `step` px a notch, against Qt's own
// QStyleHints.wheelScrollLines x 24 px (72 px by default), which felt slow.
// Each notch moves on from where the last one was heading and eases there;
// the ends hold, as StopAtBounds does. Declare it inside the Flickable: it
// lays itself over the view, takes no clicks and sets no cursor.
//
// A MouseArea, not a WheelHandler: on Wayland, Qt gives every scroll the
// seat's one pointing device, a TouchPad, so a WheelHandler for mice gets
// none, and one for touchpads would also take the touchpad's scrolling.
// Here a wheel's notch (no scroll phase) eases `step` px; a touchpad's
// scroll (ScrollBegin/Update/End phases) moves with the finger, scaled by
// touchpadFactor because Hyprland gives layer surfaces only the global
// touchpad factor.
MouseArea {
  id: area

  required property Flickable view
  property real step: 150

  // Hyprland ignores per-window scroll rules for layer surfaces, so this panel
  // always scrolls at the global touchpad factor (0.4 on Omarchy). The shell's
  // own panels scale the touchpad's pixel delta for the same reason
  // (Style.touchpadScrollFactor = 3.0). 12.5 is 5.0 / 0.4: the 5.0 this
  // desktop sets for Qt apps via o.window(..., { scroll_touchpad = 5.0 }), so
  // a list here moves as fast as it does in Write. Tune this one number.
  property real touchpadFactor: 12.5

  // After each scroll that moved the view (LyricsView counts it as a scroll
  // by hand).
  signal scrolled()

  anchors.fill: parent
  z: 1
  acceptedButtons: Qt.NoButton
  hoverEnabled: false
  cursorShape: undefined

  // A Flickable puts what is declared inside it on its contentItem, which
  // moves with the rows; this belongs over the view itself.
  Component.onCompleted: parent = view

  function lastY() {
    return view.originY + Math.max(0, view.contentHeight - view.height)
  }

  onWheel: function(wheel) { area.handleWheel(wheel) }

  function handleWheel(wheel) {
    var notches = wheel.angleDelta.y / 120

    if (wheel.phase !== Qt.NoScrollPhase) {
      // Touchpad (or anything that scrolls in phases): follow the finger,
      // scaled past Hyprland's global factor.
      var dy = wheel.pixelDelta ? wheel.pixelDelta.y : 0
      if (dy === 0 || !view.interactive) {
        wheel.accepted = false
        return
      }
      settle.stop()
      view.contentY = Math.max(view.originY, Math.min(view.contentY - dy * touchpadFactor, lastY()))
      wheel.accepted = true
      scrolled()
      return
    }

    if (notches === 0 || !view.interactive) {
      wheel.accepted = false
      return
    }
    var from = settle.running ? settle.to : view.contentY
    var to = Math.max(view.originY, Math.min(from - notches * step, lastY()))
    if (to === view.contentY) {
      wheel.accepted = false
      return
    }
    settle.stop()
    settle.to = to
    settle.start()
    scrolled()
  }

  NumberAnimation {
    id: settle
    target: area.view
    property: "contentY"
    duration: 300
    easing.type: Easing.OutExpo
    // A ListView's height for rows not yet made is an estimate: put the view
    // back inside its bounds if the end moved while it scrolled.
    onFinished: area.view.returnToBounds()
  }

  // A drag or a flick takes over from a notch still easing.
  Connections {
    target: area.view
    function onMovementStarted() { settle.stop() }
  }
}
