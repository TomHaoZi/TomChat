import QtQuick
import QtQuick.Controls.Basic

// 细滚动条：平时隐身，滚动或悬停时出现。
ScrollBar {
    id: root
    policy: ScrollBar.AsNeeded
    implicitWidth: 8
    padding: 1
    minimumSize: 0.08
    contentItem: Rectangle {
        implicitWidth: 6
        radius: 3
        color: Theme.dark ? "#5A5A5A" : "#C1C1C1"
        opacity: root.pressed ? 1 : (root.active || root.hovered ? 0.85 : 0)
        Behavior on opacity { NumberAnimation { duration: 200 } }
    }
    background: Item {}
}
