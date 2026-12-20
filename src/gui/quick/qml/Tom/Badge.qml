import QtQuick

// 红色未读角标；dot 为真时只画一个小红点（免打扰会话）。
Rectangle {
    id: root
    property int count: 0
    property bool dot: false
    visible: count > 0
    height: dot ? 10 : 18
    width: dot ? 10 : Math.max(18, label.implicitWidth + 10)
    radius: height / 2
    color: Theme.red

    Text {
        id: label
        anchors.centerIn: parent
        visible: !root.dot
        text: root.count > 99 ? "99+" : String(root.count)
        color: "white"
        font.pixelSize: 11
        font.weight: Font.Medium
    }
}
