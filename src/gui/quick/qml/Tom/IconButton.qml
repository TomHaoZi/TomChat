import QtQuick
import QtQuick.Controls.Basic

AbstractButton {
    id: root
    property string iconName: ""
    property int iconSize: 20
    property color tint: Theme.iconGray
    property color hoverTint: tint
    property color hoverBg: "transparent"
    property string tip: ""
    property bool active: false
    property color activeTint: Theme.green
    implicitWidth: 32
    implicitHeight: 32
    hoverEnabled: true
    scale: pressed ? 0.91 : 1
    Behavior on scale { NumberAnimation { duration: Theme.quick; easing.type: Easing.OutCubic } }
    focusPolicy: Qt.NoFocus

    background: Rectangle {
        radius: Theme.radius
        color: root.pressed && root.hoverBg != "transparent" ? Theme.press : (root.hovered ? root.hoverBg : "transparent")
    }

    contentItem: Item {
        Icon {
            anchors.centerIn: parent
            name: root.iconName
            size: root.iconSize
            color: root.active ? root.activeTint : (root.hovered ? root.hoverTint : root.tint)
            opacity: root.enabled ? (root.pressed ? 0.7 : 1) : 0.35
        }
    }

    Accessible.name: tip
    WxTip { shown: root.hovered && !root.pressed; text: root.tip }
}
