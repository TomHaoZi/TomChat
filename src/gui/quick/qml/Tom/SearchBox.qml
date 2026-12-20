import QtQuick
import QtQuick.Controls.Basic

// 微信会话列表顶上那条灰色搜索框：没聚焦时放大镜和"搜索"居中，聚焦后变白靠左。
FocusScope {
    id: root
    property alias text: field.text
    property string placeholder: "搜索"
    signal edited(string text)
    signal accepted()
    signal escaped()
    implicitHeight: 26
    implicitWidth: 200

    function activate() {
        field.forceActiveFocus()
        field.selectAll()
    }

    function clear() {
        field.text = ""
    }

    Rectangle {
        anchors.fill: parent
        radius: Theme.radius
        color: field.activeFocus ? Theme.searchFocus : Theme.searchBg
        border.width: field.activeFocus ? 1 : 0
        border.color: Theme.fieldLine
        Behavior on color { ColorAnimation { duration: Theme.quick } }
    }

    Row {
        id: hint
        spacing: 4
        anchors.verticalCenter: parent.verticalCenter
        x: field.activeFocus || field.text ? 8 : (root.width - width) / 2
        Behavior on x { NumberAnimation { duration: Theme.quick; easing.type: Easing.OutCubic } }
        Icon {
            name: "search"
            size: 13
            color: Theme.text2
            anchors.verticalCenter: parent.verticalCenter
        }
        Text {
            visible: !field.text
            text: root.placeholder
            color: Theme.text2
            font.pixelSize: 12
            anchors.verticalCenter: parent.verticalCenter
        }
    }

    TextInput {
        id: field
        focus: true
        Accessible.role: Accessible.EditableText
        Accessible.name: root.placeholder
        anchors.fill: parent
        anchors.leftMargin: 26
        anchors.rightMargin: clearButton.visible ? 24 : 8
        verticalAlignment: TextInput.AlignVCenter
        color: Theme.text
        font.pixelSize: 12
        selectByMouse: true
        clip: true
        selectionColor: Theme.dark ? "#2E5E43" : "#B5E7C8"
        onTextChanged: root.edited(text)
        onAccepted: root.accepted()
        Keys.onEscapePressed: {
            root.clear()
            root.focus = false
            root.escaped()
        }
    }

    Rectangle {
        id: clearButton
        visible: field.text !== ""
        width: 14
        height: 14
        radius: 7
        color: Theme.text3
        anchors.right: parent.right
        anchors.rightMargin: 6
        anchors.verticalCenter: parent.verticalCenter
        Icon {
            anchors.centerIn: parent
            name: "close"
            size: 8
            color: "#FFFFFF"
        }
        MouseArea {
            anchors.fill: parent
            cursorShape: Qt.PointingHandCursor
            onClicked: root.clear()
        }
    }
}
