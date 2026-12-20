import QtQuick
import QtQuick.Controls.Basic

// 桌面微信的悬停提示：小号圆角浅色块，深色模式下跟随系统变暗。
ToolTip {
    id: tip
    property bool shown: false
    visible: shown && text !== ""
    delay: 600
    timeout: 4000
    padding: 0
    topPadding: 4
    bottomPadding: 4
    leftPadding: 8
    rightPadding: 8
    y: -implicitHeight - 6
    x: parent ? Math.round((parent.width - implicitWidth) / 2) : 0
    closePolicy: Popup.NoAutoClose

    contentItem: Text {
        text: tip.text
        color: Theme.dark ? "#E6E6E6" : "#1A1A1A"
        font.pixelSize: 12
    }

    background: Rectangle {
        radius: 4
        color: Theme.dark ? "#3A3A3A" : "#FFFFFF"
        border.width: 1
        border.color: Theme.dark ? "#4A4A4A" : "#DADADA"
    }

    enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 90 } }
    exit: Transition { NumberAnimation { property: "opacity"; from: 1; to: 0; duration: 60 } }
}
