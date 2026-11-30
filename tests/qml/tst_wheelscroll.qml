import QtQuick
import QtTest
import "../../components"

// A mouse wheel notch scrolls a list twice as far with WheelScroll as Qt's
// own Flickable wheel handling does.
Item {
  width: 300
  height: 300

  component Rows: ListView {
    width: 150
    height: 300
    boundsBehavior: Flickable.StopAtBounds
    model: 200
    delegate: Rectangle { width: 150; height: 20 }
  }

  Rows { id: plain }
  Rows {
    id: doubled
    x: 150
    WheelScroll { view: doubled }
  }

  TestCase {
    name: "WheelScroll"
    when: windowShown

    function notch(list) {
      list.contentY = 0
      mouseWheel(list, 75, 150, 0, -120)
      tryVerify(function() { return !list.moving && list.contentY > 0 }, 3000)
      wait(400)
      return list.contentY
    }

    function test_twiceAsFar() {
      var qt = notch(plain)
      var ours = notch(doubled)
      verify(qt > 0)
      fuzzyCompare(ours, 2 * qt, 2)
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
