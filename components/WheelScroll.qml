import QtQuick

// The mouse wheel for a Flickable: `factor` times as far a notch as Qt's own
// step (QStyleHints.wheelScrollLines x 24 px, 72 px by default), so 144 px.
// Each notch moves on from where the last one was heading and eases there;
// the ends hold, as StopAtBounds does. Declare it inside the Flickable, which
// takes it as its own handler. A touchpad's scroll is synthesized by the
// system, which this handler leaves to the Flickable's own pixel scrolling.
WheelHandler {
  id: handler

  required property Flickable view
  property real factor: 2

  // After each notch that moved the view (LyricsView counts it as a scroll
  // by hand).
  signal scrolled()

  readonly property real step: Application.styleHints.wheelScrollLines * 24 * factor

  target: null
  acceptedDevices: PointerDevice.Mouse
  orientation: Qt.Vertical

  function lastY() {
    return view.originY + Math.max(0, view.contentHeight - view.height)
  }

  onWheel: function(event) {
    var notches = event.angleDelta.y / 120
    if (notches === 0 || !view.interactive) return
    var from = settle.running ? settle.to : view.contentY
    var to = Math.max(view.originY, Math.min(from - notches * step, lastY()))
    if (to === view.contentY) return
    settle.stop()
    settle.to = to
    settle.start()
    scrolled()
  }

  property NumberAnimation settle: NumberAnimation {
    target: handler.view
    property: "contentY"
    duration: 300
    easing.type: Easing.OutExpo
    // A ListView's height for rows not yet made is an estimate: put the view
    // back inside its bounds if the end moved while it scrolled.
    onFinished: handler.view.returnToBounds()
  }

  // A drag or a flick takes over from a notch still easing.
  property Connections _drag: Connections {
    target: handler.view
    function onMovementStarted() { handler.settle.stop() }
  }
}
