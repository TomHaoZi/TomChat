import QtQuick
import QtQuick.Controls.Basic

// 微信的按钮：主按钮绿底白字，次按钮浅灰底，危险按钮浅灰底红字。
AbstractButton {
    id: root
    property string kind: "default"   // primary / default / danger / plain
    property int radiusSize: Theme.radius
    property int fontSize: 14
    implicitWidth: Math.max(88, label.implicitWidth + 32)
    implicitHeight: 34
    hoverEnabled: true
    focusPolicy: Qt.StrongFocus
    Accessible.name: text

    readonly property color fill: {
        if (kind === "primary")
            return !enabled ? (Theme.dark ? "#2F4F3D" : "#9DE0BB") : (pressed ? Theme.greenPress : (hovered ? Theme.greenHover : Theme.green))
        if (kind === "plain")
            return pressed ? Theme.press : (hovered ? Theme.hover : "transparent")
        return pressed ? Theme.press : (hovered ? Theme.buttonHover : Theme.buttonBg)
    }
    readonly property color ink: {
        if (kind === "primary")
            return "white"
        if (kind === "danger")
            return Theme.red
        if (kind === "link")
            return Theme.link
        return Theme.dark ? "#E0E0E0" : (kind === "default" ? Theme.green : Theme.text)
    }

    background: Rectangle {
        radius: root.radiusSize
        color: root.fill
        opacity: root.enabled || root.kind === "primary" ? 1 : 0.5
        border.width: root.activeFocus && root.focusReason === Qt.TabFocusReason ? 1 : 0
        border.color: Theme.green
    }

    contentItem: Text {
        id: label
        text: root.text
        color: root.ink
        opacity: root.enabled ? 1 : 0.6
        font.pixelSize: root.fontSize
        font.weight: root.kind === "primary" ? Font.Medium : Font.Normal
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
    }
}
