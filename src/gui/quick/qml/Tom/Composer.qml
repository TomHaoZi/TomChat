import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import QtQuick.Dialogs

// 微信输入区：上面一排工具图标，中间多行输入，右下角"发送"。
Rectangle {
    id: root
    required property QtObject chat
    signal showHistory()
    property var drafts: ({})
    property string editing: ""
    readonly property int neededHeight: compose.recording ? 194
        : 126 + (compose.staged ? 64 : 0) + (compose.replyText ? 34 : 0)
    color: input.activeFocus ? Theme.cardBg : Theme.chatBg
    Behavior on color { ColorAnimation { duration: Theme.quick } }

    function switchTo(conv) {
        if (conv === editing) return
        mentionPanel.close()
        if (editing) {
            if (input.text.trim()) drafts[editing] = input.text
            else delete drafts[editing]
            draftsChanged()
            if (root.compose.staged) root.chat.clearStaged()
        }
        editing = conv
        input.text = drafts[conv] || ""
        input.cursorPosition = input.length
        if (conv) Qt.callLater(focusInput)
    }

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
            Layout.preferredHeight: 44
            Layout.leftMargin: 14
            Layout.rightMargin: 14
            spacing: 6
            IconButton {
                id: emojiButton
                iconName: "emoji"
                iconSize: 24
                tip: "表情"
                hoverTint: Theme.text
                active: emojiPanel.opened
                onClicked: emojiPanel.opened ? emojiPanel.close() : emojiPanel.open()
            }
            IconButton {
                iconName: "folder"
                iconSize: 24
                tip: "发送文件"
                hoverTint: Theme.text
                onClicked: openDialog.open()
            }
            IconButton {
                iconName: "mic"
                iconSize: 24
                tip: "语音消息"
                hoverTint: Theme.text
                active: root.compose.recording === true
                onClicked: root.compose.recording ? root.chat.finishRecording(false) : root.chat.startRecording()
            }
            IconButton {
                objectName: "chatHistoryButton"
                iconName: "history"
                iconSize: 23
                tip: "聊天记录"
                hoverTint: Theme.text
                onClicked: root.showHistory()
            }
            Item { Layout.fillWidth: true }
            IconButton {
                visible: root.chat.header.kind === "dm"
                iconName: "phone"
                iconSize: 23
                tip: "语音通话"
                hoverTint: Theme.text
                onClicked: root.chat.dial(false)
            }
            IconButton {
                visible: root.chat.header.kind === "dm"
                iconName: "video"
                iconSize: 24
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
                    Layout.preferredHeight: 44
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
                    objectName: "chatInput"
                    enabled: root.canType
                    wrapMode: TextEdit.Wrap
                    font.pixelSize: Theme.messageSize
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
                    onCursorPositionChanged: {
                        if (mentionPanel.visible && cursorPosition <= mentionPanel.start) mentionPanel.close()
                    }
                    onTextChanged: {
                        if (!activeFocus || inputMethodComposing || root.chat.header.kind !== "group") return
                        const before = text.slice(0, cursorPosition)
                        if (/(^|\s)@$/.test(before)) {
                            mentionPanel.start = cursorPosition - 1
                            mentions.currentIndex = 0
                            mentionPanel.open()
                        } else if (mentionPanel.visible && (cursorPosition <= mentionPanel.start || /\s/.test(mentionPanel.query))) {
                            mentionPanel.close()
                        }
                    }
                    Keys.onPressed: (event) => {
                        if (mentionPanel.visible && !input.inputMethodComposing) {
                            if (event.key === Qt.Key_Escape) mentionPanel.close()
                            else if (event.key === Qt.Key_Up) mentions.decrementCurrentIndex()
                            else if (event.key === Qt.Key_Down) mentions.incrementCurrentIndex()
                            else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter || event.key === Qt.Key_Tab)
                                mentionPanel.choose(mentions.currentIndex)
                            else return
                            event.accepted = true
                            return
                        }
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
            AbstractButton {
                id: sendButton
                implicitWidth: 88
                implicitHeight: 32
                hoverEnabled: true
                Accessible.name: "发送"
                enabled: root.canType && (input.text.trim() !== "" || root.compose.staged === true)
                onClicked: root.send()
                background: Rectangle {
                    radius: 4
                    color: sendButton.enabled && sendButton.hovered
                        ? (sendButton.pressed ? Theme.greenPress : Theme.green)
                        : (Theme.dark ? "#343434" : "#E9E9E9")
                    Behavior on color { ColorAnimation { duration: Theme.quick } }
                }
                contentItem: Text {
                    text: Qt.platform.os === "osx" ? "发送" : "发送(S)"
                    color: sendButton.enabled && sendButton.hovered ? "white" : (Theme.dark ? Theme.green : "#07A653")
                    font.pixelSize: 14
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                }
            }
        }
    }

    Popup {
        id: mentionPanel
        objectName: "mentionPanel"
        property int start: 0
        readonly property string query: visible ? input.text.slice(start + 1, input.cursorPosition).toLowerCase() : ""
        x: 16; y: -height - 2
        width: 208
        height: Math.min(228, root.y - 8, Math.max(1, mentions.count) * 42 + 8)
        padding: 4
        focus: false
        function choose(index) {
            const member = mentions.model[index]
            const end = input.cursorPosition
            close()
            if (member && input.text[start] === "@") {
                input.remove(start, end)
                input.insert(start, "@" + member.display + " ")
            }
            input.forceActiveFocus()
        }
        background: Rectangle { color: Theme.menuBg; border.color: Theme.line; radius: 5 }
        contentItem: ListView {
            id: mentions
            clip: true
            keyNavigationWraps: true
            model: mentionPanel.visible ? root.chat.header.members.filter(m => m.name !== root.chat.me
                && (m.display + " " + m.name).toLowerCase().includes(mentionPanel.query)) : []
            onCountChanged: if (count > 0 && currentIndex < 0) currentIndex = 0
            delegate: AbstractButton {
                required property var modelData
                required property int index
                width: mentions.width; height: 42
                hoverEnabled: true
                focusPolicy: Qt.NoFocus
                onClicked: mentionPanel.choose(index)
                background: Rectangle { color: parent.hovered || mentions.currentIndex === parent.index ? Theme.menuHover : "transparent" }
                contentItem: RowLayout {
                    spacing: 8
                    Avatar { Layout.leftMargin: 8; size: 28; label: modelData.text; tint: modelData.color; image: modelData.image }
                    Text { Layout.fillWidth: true; text: modelData.display; textFormat: Text.PlainText; color: Theme.text; font.pixelSize: 14; elide: Text.ElideRight }
                }
            }
            Text { anchors.centerIn: parent; visible: mentions.count === 0; text: "没有匹配的群成员"; color: Theme.text2; font.pixelSize: 13 }
        }
    }

    onVisibleChanged: if (!visible) mentionPanel.close()
    Popup {
        id: emojiPanel
        y: -height - 4
        x: 10
        width: Math.min(root.width - 20, 8 * 40 + 24)
        height: Math.min(root.y - 8, 5 * 40 + 24)
        enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Theme.quick } }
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
        enabled: root.visible && root.enabled && sendButton.enabled && input.activeFocus
        onActivated: root.send()
    }
}
