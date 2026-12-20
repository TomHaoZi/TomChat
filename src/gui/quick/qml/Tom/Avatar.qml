import QtQuick

// 微信的头像是圆角方块：有图显示图，没图用纯色块加首字。
Item {
    id: root
    property string image: ""
    property string label: ""
    property color tint: "#65AADD"
    property int size: 40
    property bool online: false
    property color ring: Theme.listBg
    width: size
    height: size

    Rectangle {
        anchors.fill: parent
        radius: Math.max(3, Math.round(root.size / 10))
        color: root.tint
        visible: picture.status !== Image.Ready

        Text {
            anchors.centerIn: parent
            text: root.label
            color: "white"
            font.pixelSize: Math.round(root.size * 0.42)
            font.weight: Font.Medium
        }
    }

    RoundImage {
        id: picture
        anchors.fill: parent
        radius: Math.max(3, Math.round(root.size / 10))
        source: root.image
        sourceSize: Qt.size(root.size * 2, root.size * 2)
    }

    Rectangle {
        visible: root.online
        width: Math.max(8, Math.round(root.size / 4.5))
        height: width
        radius: width / 2
        color: Theme.green
        border.color: root.ring
        border.width: 2
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.rightMargin: -2
        anchors.bottomMargin: -2
    }
}
