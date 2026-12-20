import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import QtQuick.Dialogs

// 微信输入区：上面一排工具图标，中间多行输入，右下角"发送"。
Rectangle {
    id: root
    required property QtObject chat
    color: Theme.chatBg

    readonly property var compose: chat.compose
    readonly property bool canType: compose.canSend === true

    function focusInput() {
        if (visible)
            input.forceActiveFocus()
    }

    function send() {
        if (root.chat.sendText(input.text)) {
            input.text = ""
        }
        input.forceActiveFocus()
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        // ------------------------------------------------------------ 工具栏
        RowLayout {
            Layout.fillWidth: true
            Layout.preferredHeight: 40
            Layout.leftMargin: 14
            Layout.rightMargin: 14
            spacing: 4
            IconButton {
                id: emojiButton
                iconName: "emoji"
                iconSize: 21
                tip: "表情"
                hoverTint: Theme.text
                active: emojiPanel.opened
                onClicked: emojiPanel.opened ? emojiPanel.close() : emojiPanel.open()
            }
            IconButton {
                iconName: "folder"
                iconSize: 21
                tip: "发送文件"
                hoverTint: Theme.text
                onClicked: openDialog.open()
            }
            IconButton {
                iconName: "mic"
                iconSize: 21
                tip: "语音消息"
                hoverTint: Theme.text
                active: root.compose.recording === true
                onClicked: root.compose.recording ? root.chat.finishRecording(false) : root.chat.startRecording()
            }
            Item { Layout.fillWidth: true }
            IconButton {
                visible: root.chat.header.kind === "dm"
                iconName: "phone"
                iconSize: 20
                tip: "语音通话"
                hoverTint: Theme.text
                onClicked: root.chat.dial(false)
            }
            IconButton {
                visible: root.chat.header.kind === "dm"
                iconName: "video"
                iconSize: 21
                tip: "视频通话"
                hoverTint: Theme.text
                onClicked: root.chat.dial(true)
            }
        }

        // ------------------------------------------------------------ 引用条
        Rectangle {
            Layout.fillWidth: true
            Layout.leftMargin: 20
            Layout.rightMargin: 20
            Layout.preferredHeight: visible ? 30 : 0
            visible: root.compose.replyText !== "" && root.compose.replyText !== undefined
            radius: 4
            color: Theme.quoteBg
            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 10
                anchors.rightMargin: 4
                Text {
                    Layout.fillWidth: true
                    text: (root.compose.replyAuthor || "") + "：" + (root.compose.replyText || "")
                    color: Theme.text2
                    font.pixelSize: 12
                    elide: Text.ElideRight
                    textFormat: Text.PlainText
                }
                IconButton { iconName: "close"; iconSize: 10; implicitWidth: 22; implicitHeight: 22; onClicked: root.chat.clearQuote() }
            }
        }

        // ------------------------------------------------------------ 待发附件
        Rectangle {
            Layout.leftMargin: 20
            Layout.topMargin: 4
            Layout.preferredWidth: Math.min(320, root.width - 40)
            Layout.preferredHeight: visible ? 56 : 0
            visible: root.compose.staged === true
            radius: 4
            color: Theme.cardBg
            border.color: Theme.line
            RowLayout {
                anchors.fill: parent
                anchors.margins: 8
                spacing: 10
                Item {
                    Layout.preferredWidth: 40
                    Layout.preferredHeight: 40
                    RoundImage {
                        anchors.fill: parent
                        visible: root.compose.stagedImage !== ""
                        source: root.compose.stagedImage || ""
                        sourceSize: Qt.size(80, 80)
                    }
                    Rectangle {
                        anchors.fill: parent
                        visible: root.compose.stagedImage === "" || root.compose.stagedImage === undefined
                        radius: 3
                        color: Theme.green
                        Icon {
                            anchors.centerIn: parent
                            name: root.compose.stagedMedia === "video" ? "play" : "file"
                            size: 20
                            color: "#FFFFFF"
                        }
                    }
                }
                Column {
                    Layout.fillWidth: true
                    spacing: 3
                    Text {
                        width: parent.width
                        text: root.compose.stagedName || ""
                        color: Theme.text
                        font.pixelSize: 13
                        elide: Text.ElideMiddle
                    }
                    Text {
                        text: (root.compose.stagedMeta || "") + "  ·  按 Enter 发送"
                        color: Theme.text2
                        font.pixelSize: 11
                    }
                }
                IconButton { iconName: "close"; iconSize: 10; implicitWidth: 22; implicitHeight: 22; onClicked: root.chat.clearStaged() }
            }
        }

        // ------------------------------------------------------------ 输入框 / 录音面板
        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true

            ScrollView {
                id: scroller
                anchors.fill: parent
                anchors.leftMargin: 14
                anchors.rightMargin: 14
                visible: !root.compose.recording
                ScrollBar.vertical: WxScrollBar { parent: scroller; x: scroller.width - width; height: scroller.height }
                TextArea {
                    id: input
                    enabled: root.canType
                    wrapMode: TextEdit.Wrap
                    font.pixelSize: 14
                    color: Theme.text
                    selectByMouse: true
                    selectionColor: Theme.dark ? "#2E5E43" : "#B5E7C8"
                    selectedTextColor: Theme.text
                    placeholderText: root.canType ? "" : "先同意加入，才能在群里发消息"
                    placeholderTextColor: Theme.text3
                    leftPadding: 6
                    rightPadding: 6
                    topPadding: 2
                    background: null
                    textFormat: TextEdit.PlainText
                    Keys.onPressed: (event) => {
                        if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
                            if (event.modifiers & (Qt.ShiftModifier | Qt.ControlModifier | Qt.MetaModifier | Qt.AltModifier)) {
                                input.insert(input.cursorPosition, "\n")
                            } else if (!input.inputMethodComposing) {
                                root.send()
                            } else {
                                return
                            }
                            event.accepted = true
                        } else if (event.matches(StandardKey.Paste)) {
                            if (root.chat.pasteImage())
                                event.accepted = true
                        } else if (event.key === Qt.Key_Escape && root.compose.staged) {
                            root.chat.clearStaged()
                            event.accepted = true
                        }
                    }
                }
            }

            Rectangle {
                anchors.fill: parent
                anchors.margins: 12
                visible: root.compose.recording === true
                radius: 6
                color: Theme.cardBg
                ColumnLayout {
                    anchors.centerIn: parent
                    spacing: 10
                    Row {
                        Layout.alignment: Qt.AlignHCenter
                        spacing: 8
                        Rectangle {
                            width: 8
                            height: 8
                            radius: 4
                            color: Theme.red
                            anchors.verticalCenter: parent.verticalCenter
                            SequentialAnimation on opacity {
                                running: root.compose.recording === true
                                loops: Animation.Infinite
                                NumberAnimation { from: 1; to: 0.2; duration: 500 }
                                NumberAnimation { from: 0.2; to: 1; duration: 500 }
                            }
                        }
                        Text {
                            text: "正在录音  " + (root.compose.recordText || "0:00")
                            color: Theme.text
                            font.pixelSize: 14
                        }
                    }
                    Row {
                        Layout.alignment: Qt.AlignHCenter
                        Layout.preferredHeight: 28
                        spacing: 3
                        Repeater {
                            model: 24
                            Rectangle {
                                required property int index
                                readonly property real level: {
                                    const levels = root.compose.levels || []
                                    const at = levels.length - 24 + index
                                    return at >= 0 ? levels[at] : 0
                                }
                                width: 3
                                height: Math.max(3, 28 * Math.min(1, level))
                                radius: 1.5
                                color: Theme.green
                                anchors.verticalCenter: parent.verticalCenter
                            }
                        }
                    }
                    Row {
                        Layout.alignment: Qt.AlignHCenter
                        spacing: 12
                        WxButton { text: "取消"; kind: "plain"; onClicked: root.chat.cancelRecording() }
                        WxButton { text: "发送"; kind: "primary"; onClicked: root.chat.finishRecording(false) }
                    }
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.rightMargin: 20
            Layout.bottomMargin: 14
            Layout.topMargin: 4
            visible: !root.compose.recording
            Item { Layout.fillWidth: true }
            Text {
                text: "Enter 发送，Shift+Enter 换行"
                color: Theme.text3
                font.pixelSize: 11
                visible: input.activeFocus && input.text.length > 0
                Layout.rightMargin: 8
            }
            AbstractButton {
                id: sendButton
                implicitWidth: 84
                implicitHeight: 30
                hoverEnabled: true
                Accessible.name: "发送"
                enabled: root.canType && (input.text.trim() !== "" || root.compose.staged === true)
                onClicked: root.send()
                background: Rectangle {
                    radius: 4
                    color: !sendButton.enabled ? (Theme.dark ? "#2E2E2E" : "#E9E9E9")
                        : sendButton.pressed ? Theme.greenPress
                        : sendButton.hovered ? Theme.greenHover : Theme.green
                }
                contentItem: Text {
                    text: "发送(S)"
                    color: sendButton.enabled ? "white" : (Theme.dark ? "#666666" : "#B2B2B2")
                    font.pixelSize: 13
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                }
            }
        }
    }

    Popup {
        id: emojiPanel
        y: -height - 4
        x: 10
        width: 8 * 40 + 24
        height: 5 * 40 + 24
        padding: 12
        background: Rectangle {
            radius: 8
            color: Theme.menuBg
            border.color: Theme.lineStrong
        }
        contentItem: GridView {
            cellWidth: 40
            cellHeight: 40
            model: root.chat.emojis
            clip: true
            delegate: AbstractButton {
                required property string modelData
                width: 40
                height: 40
                hoverEnabled: true
                background: Rectangle { radius: 6; color: parent.hovered ? Theme.menuHover : "transparent" }
                contentItem: Text {
                    text: parent.modelData
                    font.pixelSize: 22
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                }
                onClicked: {
                    input.insert(input.cursorPosition, modelData)
                    emojiPanel.close()
                    input.forceActiveFocus()
                }
            }
        }
    }

    FileDialog {
        id: openDialog
        title: "选择要发送的文件"
        fileMode: FileDialog.OpenFile
        onAccepted: {
            root.chat.stagePath(selectedFile.toString())
            input.forceActiveFocus()
        }
    }

    Shortcut {
        sequence: "Alt+S"
        enabled: root.visible && sendButton.enabled
        onActivated: root.send()
    }
}
