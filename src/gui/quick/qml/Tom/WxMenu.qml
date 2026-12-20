import QtQuick
import QtQuick.Controls.Basic

Menu {
    id: root
    padding: 4
    implicitWidth: 150
    delegate: WxMenuItem {}
    background: Rectangle {
        implicitWidth: 150
        radius: 6
        color: Theme.menuBg
        border.color: Theme.lineStrong
        border.width: 1
    }
    enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Theme.quick } }
    exit: Transition { NumberAnimation { property: "opacity"; from: 1; to: 0; duration: Theme.quick } }
}
