import QtQuick

// 没打开任何聊天时，右侧只放一个淡淡的微信式图标。
Item {
    id: root
    property string iconName: "nav-chat"
    property string text: ""
    Column {
        anchors.centerIn: parent
        spacing: 14
        Icon {
            anchors.horizontalCenter: parent.horizontalCenter
            name: root.iconName
            size: 96
            color: Theme.dark ? "#333333" : "#DCDCDC"
        }
        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            visible: root.text !== ""
            text: root.text
            color: Theme.text3
            font.pixelSize: 13
        }
    }
}
