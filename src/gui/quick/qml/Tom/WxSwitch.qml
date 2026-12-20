import QtQuick
import QtQuick.Controls.Basic

// iOS / 微信风格的绿色开关。
AbstractButton {
    id: root
    checkable: true
    implicitWidth: 42
    implicitHeight: 24
    hoverEnabled: true
    focusPolicy: Qt.NoFocus
    background: Rectangle {
        radius: height / 2
        color: root.checked ? Theme.green : (Theme.dark ? "#444444" : "#E5E5E5")
        Behavior on color { ColorAnimation { duration: Theme.quick } }
    }
    contentItem: Item {
        Rectangle {
            width: root.height - 4
            height: width
            radius: width / 2
            y: 2
            x: root.checked ? root.width - width - 2 : 2
            color: "white"
            border.color: "#14000000"
            Behavior on x { NumberAnimation { duration: Theme.quick; easing.type: Easing.OutCubic } }
        }
    }
}
