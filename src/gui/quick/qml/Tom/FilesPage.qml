import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

// 文件：聊天里收发过的文件，像微信"文件"页一样按时间排列。
Rectangle {
    id: root
    required property QtObject chat
    color: Theme.paneBg

    ColumnLayout {
        anchors.fill: parent
        spacing: 0
        Item {
            Layout.fillWidth: true
            Layout.preferredHeight: Qt.platform.os === "osx" ? 64 : 58
            Text {
                anchors.left: parent.left
                anchors.bottom: parent.bottom
                anchors.leftMargin: 24
                anchors.bottomMargin: 16
                text: "文件"
                color: Theme.text
                font.pixelSize: 16
                font.weight: Font.Medium
            }
            Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.line }
        }

        ListView {
            id: list
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            topMargin: 10
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: WxScrollBar {}
            model: root.chat.files
            delegate: Rectangle {
                required property var modelData
                width: list.width
                height: 68
                color: hover.hovered ? Theme.listHover : "transparent"
                HoverHandler { id: hover }
                TapHandler { onDoubleTapped: root.chat.openPath(modelData.path || "") }
                Rectangle {
                    id: badge
                    x: 24
                    anchors.verticalCenter: parent.verticalCenter
                    width: 36
                    height: 42
                    radius: 3
                    color: modelData.color || "#8A8A8A"
                    Text {
                        anchors.centerIn: parent
                        text: {
                            const parts = String(modelData.name || "").split(".")
                            return parts.length > 1 ? parts[parts.length - 1].toUpperCase().slice(0, 4) : "FILE"
                        }
                        color: "white"
                        font.pixelSize: 10
                        font.bold: true
                    }
                }
                Column {
                    anchors.left: badge.right
                    anchors.leftMargin: 14
                    anchors.right: buttons.left
                    anchors.rightMargin: 14
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 4
                    Text {
                        width: parent.width
                        text: modelData.name || ""
                        color: Theme.text
                        font.pixelSize: 14
                        elide: Text.ElideMiddle
                    }
                    Text {
                        width: parent.width
                        text: (modelData.direction === "in" ? "来自 " : "发给 ") + (modelData.peerName || "") + "  ·  " + (modelData.sizeText || "") + "  ·  " + (modelData.clock || "")
                        color: Theme.text2
                        font.pixelSize: 12
                        elide: Text.ElideRight
                    }
                }
                Row {
                    id: buttons
                    anchors.right: parent.right
                    anchors.rightMargin: 24
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 4
                    opacity: hover.hovered ? 1 : 0.0
                    IconButton { iconName: "file"; tip: "打开"; hoverBg: Theme.hover; onClicked: root.chat.openPath(modelData.path || "") }
                    IconButton { iconName: "folder"; tip: "在文件夹中显示"; hoverBg: Theme.hover; onClicked: root.chat.revealPath(modelData.path || "") }
                }
                Rectangle { anchors.bottom: parent.bottom; x: 74; width: parent.width - 98; height: 1; color: Theme.line }
            }
            EmptyState {
                anchors.fill: parent
                visible: list.count === 0
                iconName: "nav-files"
                text: "聊天中收发的文件会出现在这里"
            }
        }
    }
}
