import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

// 会议室：成员直连的多人文字房间。没进房间时是创建 / 加入，进了以后是房间聊天。
Rectangle {
    id: root
    required property QtObject chat
    color: Theme.paneBg
    readonly property var room: chat.room

    // ---------------------------------------------------------------- 大厅
    ColumnLayout {
        anchors.centerIn: parent
        width: Math.min(380, parent.width - 60)
        visible: !root.room.active
        spacing: 14

        Rectangle {
            Layout.alignment: Qt.AlignHCenter
            width: 64
            height: 64
            radius: 14
            color: "#2782D7"
            Icon { anchors.centerIn: parent; name: "nav-room"; size: 34; color: "#FFFFFF" }
        }
        Text {
            Layout.alignment: Qt.AlignHCenter
            text: "会议室"
            color: Theme.text
            font.pixelSize: 20
            font.weight: Font.Medium
        }
        Text {
            Layout.alignment: Qt.AlignHCenter
            Layout.fillWidth: true
            text: "最多 8 人，消息只在成员之间直连传输，服务器只负责牵线。"
            color: Theme.text2
            font.pixelSize: 13
            wrapMode: Text.Wrap
            horizontalAlignment: Text.AlignHCenter
        }
        WxButton {
            Layout.fillWidth: true
            Layout.topMargin: 8
            implicitHeight: 38
            kind: "primary"
            text: "创建会议室"
            onClicked: root.chat.createRoom()
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            WxField {
                id: code
                Layout.fillWidth: true
                placeholderText: "输入房间号或邀请链接"
                onAccepted: root.chat.joinRoom(text)
            }
            WxButton {
                text: "加入"
                implicitWidth: 72
                implicitHeight: 36
                enabled: code.text.trim() !== ""
                onClicked: root.chat.joinRoom(code.text)
            }
        }
        Text {
            visible: (root.room.error || "") !== ""
            Layout.fillWidth: true
            text: root.room.error || ""
            color: Theme.red
            font.pixelSize: 12
            wrapMode: Text.Wrap
        }
        Text {
            visible: (root.room.recent || []).length > 0
            Layout.topMargin: 10
            text: "最近的房间"
            color: Theme.text2
            font.pixelSize: 12
        }
        Flow {
            Layout.fillWidth: true
            spacing: 8
            Repeater {
                model: root.room.recent || []
                AbstractButton {
                    required property string modelData
                    hoverEnabled: true
                    implicitHeight: 28
                    implicitWidth: label.implicitWidth + 20
                    background: Rectangle { radius: 14; color: parent.hovered ? Theme.buttonHover : Theme.buttonBg }
                    contentItem: Text {
                        id: label
                        text: parent.modelData
                        color: Theme.text
                        font.pixelSize: 12
                        font.family: Theme.mono
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                    }
                    onClicked: root.chat.joinRoom(modelData)
                }
            }
        }
    }

    // ---------------------------------------------------------------- 房间内
    ColumnLayout {
        anchors.fill: parent
        visible: root.room.active === true
        spacing: 0

        Item {
            Layout.fillWidth: true
            Layout.preferredHeight: Qt.platform.os === "osx" ? 64 : 58
            RowLayout {
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                anchors.leftMargin: 24
                anchors.rightMargin: 14
                anchors.bottomMargin: 12
                spacing: 8
                Text {
                    Layout.fillWidth: true
                    elide: Text.ElideRight
                    text: "会议室 " + (root.room.room || "") + "(" + (root.room.members || []).length + ")"
                    color: Theme.text
                    font.pixelSize: 16
                    font.weight: Font.Medium
                }
                Text {
                    visible: root.width >= 620 && (root.room.typing || []).length > 0
                    text: (root.room.typing || []).join("、") + " 正在输入…"
                    color: Theme.green
                    font.pixelSize: 12
                }
                Item { Layout.fillWidth: true }
                WxButton {
                    text: "复制邀请"
                    implicitHeight: 28
                    implicitWidth: 82
                    fontSize: 12
                    onClicked: root.chat.copyText(root.room.invite || "")
                }
                WxButton {
                    text: "离开"
                    kind: "danger"
                    implicitHeight: 28
                    implicitWidth: 60
                    fontSize: 12
                    onClicked: root.chat.leaveRoom()
                }
            }
            Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.line }
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 0

            ListView {
                id: messages
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                topMargin: 12
                bottomMargin: 12
                spacing: 14
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: WxScrollBar {}
                model: root.room.messages || []
                onCountChanged: Qt.callLater(positionViewAtEnd)
                delegate: Item {
                    required property var modelData
                    width: messages.width
                    height: modelData.kind === "system" ? 22 : Math.max(36, bubble.height)
                    Text {
                        anchors.centerIn: parent
                        visible: modelData.kind === "system"
                        text: modelData.text || ""
                        color: Theme.text2
                        font.pixelSize: 12
                    }
                    Avatar {
                        id: face
                        visible: modelData.kind !== "system"
                        size: 36
                        x: modelData.mine ? parent.width - 20 - size : 20
                        image: modelData.avatarImage || ""
                        label: modelData.avatarText || ""
                        tint: modelData.avatarColor || "#65AADD"
                    }
                    Rectangle {
                        id: bubble
                        visible: modelData.kind !== "system"
                        width: Math.min(roomText.implicitWidth, messages.width - 110) + 24
                        height: roomText.height + 18
                        radius: 4
                        x: modelData.mine ? face.x - 10 - width : face.x + face.width + 10
                        color: modelData.mine ? Theme.bubbleMine : Theme.bubbleOther
                        Text {
                            id: roomText
                            x: 12
                            y: 9
                            width: Math.min(implicitWidth, messages.width - 110)
                            text: modelData.text || ""
                            color: modelData.mine ? Theme.bubbleMineText : Theme.text
                            font.pixelSize: 14
                            wrapMode: Text.Wrap
                            textFormat: Text.PlainText
                        }
                    }
                }
            }

            Rectangle {
                Layout.preferredWidth: root.width < 620 ? 128 : 180
                Layout.fillHeight: true
                color: Theme.listBg
                Rectangle { width: 1; height: parent.height; color: Theme.line }
                Column {
                    x: 16
                    y: 14
                    width: parent.width - 28
                    spacing: 10
                    Text { text: "成员"; color: Theme.text2; font.pixelSize: 12 }
                    Repeater {
                        model: root.room.members || []
                        Row {
                            required property string modelData
                            spacing: 8
                            Rectangle {
                                width: 8
                                height: 8
                                radius: 4
                                anchors.verticalCenter: parent.verticalCenter
                                color: {
                                    const links = root.room.links || {}
                                    const state = links[modelData]
                                    return modelData === root.chat.me || state === "open" || state === "connected" ? Theme.green : Theme.text3
                                }
                            }
                            Text {
                                text: modelData + (modelData === root.chat.me ? "（我）" : "")
                                color: Theme.text
                                font.pixelSize: 13
                            }
                        }
                    }
                }
            }
        }

        Rectangle { Layout.fillWidth: true; height: 1; color: Theme.line }

        RowLayout {
            Layout.fillWidth: true
            Layout.margins: 14
            spacing: 10
            WxField {
                id: roomInput
                Layout.fillWidth: true
                placeholderText: "发消息给会议室成员"
                onTextEdited: root.chat.roomTyping(text !== "")
                onAccepted: send.clicked()
            }
            WxButton {
                id: send
                text: "发送"
                kind: "primary"
                implicitWidth: 72
                implicitHeight: 36
                enabled: roomInput.text.trim() !== ""
                onClicked: {
                    root.chat.sendRoom(roomInput.text)
                    roomInput.text = ""
                    root.chat.roomTyping(false)
                }
            }
        }
    }
}
