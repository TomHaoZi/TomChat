import QtQuick
import QtQuick.Controls.Basic

MenuItem {
    id: root
    property bool danger: false
    implicitHeight: 32
    leftPadding: 14
    rightPadding: 14
    hoverEnabled: true
    contentItem: Text {
        text: root.text
        color: root.danger ? Theme.red : Theme.text
        opacity: root.enabled ? 1 : 0.4
        font.pixelSize: 13
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
    }
    background: Rectangle {
        radius: 4
        color: root.highlighted ? Theme.menuHover : "transparent"
    }
}
