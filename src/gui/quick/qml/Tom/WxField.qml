import QtQuick
import QtQuick.Controls.Basic

TextField {
    id: root
    property bool flat: false
    implicitHeight: 36
    leftPadding: 12
    rightPadding: 12
    font.pixelSize: 14
    color: Theme.text
    placeholderTextColor: Theme.text3
    selectionColor: Theme.dark ? "#2E5E43" : "#B5E7C8"
    selectedTextColor: Theme.text
    selectByMouse: true
    background: Rectangle {
        radius: Theme.radius
        color: root.flat ? "transparent" : Theme.fieldBg
        border.width: root.flat ? 0 : 1
        border.color: root.activeFocus ? Theme.green : Theme.fieldLine
    }
}
