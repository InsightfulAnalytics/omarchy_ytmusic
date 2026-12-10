import QtQuick
import QtTest
import "../../components"

// A mouse wheel notch scrolls a list PanelWheel's 150 px, against the 72 px
// of Qt's own Flickable wheel handling.
Item {
  width: 300
  height: 300

  component Rows: ListView {
    width: 150
    height: 300
    boundsBehavior: Flickable.StopAtBounds
    model: 200
    property int clicked: -1
    delegate: Rectangle {
      id: row
      required property int index
      width: 150
      height: 20
      MouseArea {
        anchors.fill: parent
        cursorShape: Qt.PointingHandCursor
        onClicked: row.ListView.view.clicked = row.index
      }
    }
  }

  Rows { id: plain }
  Rows {
    id: doubled
    x: 150
    PanelWheel { id: doubledWheel; view: doubled }
  }

  TestCase {
    name: "PanelWheel"
    when: windowShown

    function notch(list) {
      list.contentY = 0
      mouseWheel(list, 75, 150, 0, -120)
      tryVerify(function() { return !list.moving && list.contentY > 0 }, 3000)
      wait(400)
      return list.contentY
    }

    function test_stepPerNotch() {
      var qt = notch(plain)
      var ours = notch(doubled)
      fuzzyCompare(qt, 72, 2)
      fuzzyCompare(ours, 150, 2)
    }

    // A touchpad scroll arrives in phases with a pixel delta; Hyprland scales
    // layer surfaces by the global factor only, so the panel scales it too.
    function test_touchpadScalesPixelDelta() {
      doubled.contentY = 0
      doubledWheel.handleWheel({ phase: Qt.ScrollUpdate, pixelDelta: Qt.point(0, -10), angleDelta: Qt.point(0, 0), accepted: false })
      fuzzyCompare(doubled.contentY, 125, 0.5)
    }

    function test_touchpadStopsAtTop() {
      doubled.contentY = 0
      doubledWheel.handleWheel({ phase: Qt.ScrollUpdate, pixelDelta: Qt.point(0, 100), angleDelta: Qt.point(0, 0), accepted: false })
      compare(doubled.contentY, 0)
    }

    function test_clicksReachTheRows() {
      doubled.contentY = 0
      mouseClick(doubled, 75, 50)
      compare(doubled.clicked, 2)
    }

    function test_stopsAtEnds() {
      doubled.contentY = 0
      mouseWheel(doubled, 75, 150, 0, 120)
      wait(400)
      compare(doubled.contentY, 0)
      doubled.positionViewAtEnd()
      var end = doubled.contentY
      mouseWheel(doubled, 75, 150, 0, -120 * 5)
      wait(400)
      compare(doubled.contentY, end)
    }
  }
}
