import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import QtQuick.Dialogs

// 右侧聊天区：标题栏、消息列表、可拖动高度的输入区。
Rectangle {
    id: root
    required property QtObject chat
    signal showPerson(string name)
    color: Theme.chatBg

    readonly property var header: chat.header
    readonly property bool open: header.conv !== ""
    readonly property bool chatting: header.kind === "dm" || header.kind === "group"
    property int pending: 0
    property bool forceEnd: false
    property int composerHeight: 168

    EmptyState {
        anchors.fill: parent
        visible: !root.open
        iconName: "nav-chat-fill"
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0
        visible: root.open

        // ------------------------------------------------------------ 标题栏
        Item {
            Layout.fillWidth: true
            Layout.preferredHeight: Qt.platform.os === "osx" ? 64 : 58
            RowLayout {
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                anchors.leftMargin: 24
                anchors.rightMargin: 14
                anchors.bottomMargin: 14
                spacing: 6
                Text {
                    text: root.header.title + (root.header.kind === "group" ? "(" + root.header.subtitle + ")" : "")
                    color: Theme.text
                    font.pixelSize: 16
                    font.weight: Font.Medium
                    elide: Text.ElideRight
                    Layout.maximumWidth: root.width - 200
                }
                Icon {
                    visible: root.header.secret === true
                    name: "lock"
                    size: 14
                    color: Theme.green
                    WxTip { shown: lockHover.hovered; text: "私密聊天：端到端加密，图片和视频不能另存" }
                    HoverHandler { id: lockHover }
                }
                Text {
                    visible: root.header.kind === "dm" && (root.header.typing || root.header.subtitle !== "")
                    text: root.header.typing ? "对方正在输入…" : root.header.subtitle
                    color: root.header.typing ? Theme.green : Theme.text2
                    font.pixelSize: 12
                }
                Item { Layout.fillWidth: true }
                IconButton {
                    visible: root.header.kind === "dm"
                    iconName: "phone"
                    tip: "语音通话"
                    hoverBg: Theme.hover
                    onClicked: root.chat.dial(false)
                }
                IconButton {
                    visible: root.header.kind === "dm"
                    iconName: "video"
                    tip: "视频通话"
                    hoverBg: Theme.hover
                    onClicked: root.chat.dial(true)
                }
                IconButton {
                    iconName: "more"
                    tip: "聊天信息"
                    hoverBg: Theme.hover
                    active: info.opened
                    onClicked: info.opened ? info.close() : info.open()
                }
            }
            Rectangle {
                anchors.bottom: parent.bottom
                width: parent.width
                height: 1
                color: Theme.line
            }
        }

        // ------------------------------------------------------------ 消息
        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true

            ListView {
                id: messages
                anchors.fill: parent
                model: root.chat.messageModel
                clip: true
                spacing: 0
                topMargin: 10
                bottomMargin: 10
                boundsBehavior: Flickable.StopAtBounds
                cacheBuffer: 1200
                visible: root.chatting
                ScrollBar.vertical: WxScrollBar {}
                readonly property bool nearBottom: contentHeight <= height || contentY + height >= contentHeight + originY - 60
                delegate: MessageDelegate {
                    chat: root.chat
                    onMenuRequested: (r, mx, my) => messageMenu.show(r, mapToItem(messages, mx, my))
                    onAvatarClicked: (name) => root.showPerson(name)
                }
                onNearBottomChanged: {
                    if (nearBottom) {
                        root.pending = 0
                        root.chat.noteBottom(true)
                    }
                }
                function toEnd() {
                    positionViewAtEnd()
                    Qt.callLater(positionViewAtEnd)
                }
            }

            DropArea {
                id: drop
                anchors.fill: parent
                enabled: root.chatting
                onDropped: (event) => {
                    if (event.hasUrls) {
                        root.chat.stageUrls(event.urls)
                        event.acceptProposedAction()
                    }
                }
                Rectangle {
                    anchors.fill: parent
                    anchors.margins: 10
                    radius: 8
                    visible: drop.containsDrag
                    color: Theme.dark ? "#2207C160" : "#1407C160"
                    border.color: Theme.green
                    border.width: 2
                    Text {
                        anchors.centerIn: parent
                        text: "松开发送给 " + root.header.title
                        color: Theme.green
                        font.pixelSize: 15
                    }
                }
            }

            // 群邀请、入群申请等还没进群的状态
            Column {
                anchors.centerIn: parent
                spacing: 16
                visible: root.open && !root.chatting
                Avatar {
                    anchors.horizontalCenter: parent.horizontalCenter
                    size: 64
                    label: root.header.avatarText || (root.header.title || "?").slice(0, 1)
                    tint: root.header.avatarColor || "#65AADD"
                }
                Text {
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: root.header.title
                    color: Theme.text
                    font.pixelSize: 18
                }
                Text {
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: root.header.inviteText
                    color: Theme.text2
                    font.pixelSize: 13
                }
                Row {
                    anchors.horizontalCenter: parent.horizontalCenter
                    spacing: 12
                    visible: root.header.pending === true
                    WxButton { text: "拒绝"; onClicked: root.chat.declineInvite() }
                    WxButton {
                        text: root.header.kind === "request" ? "同意入群" : "加入群聊"
                        kind: "primary"
                        onClicked: root.chat.acceptInvite()
                    }
                }
            }

            Rectangle {
                id: pill
                visible: root.pending > 0 && !messages.nearBottom
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                anchors.margins: 16
                height: 30
                width: pillText.implicitWidth + 40
                radius: 15
                color: Theme.cardBg
                border.color: Theme.line
                Row {
                    anchors.centerIn: parent
                    spacing: 4
                    Icon {
                        name: "chevron"
                        size: 12
                        color: Theme.green
                        rotation: 90
                        anchors.verticalCenter: parent.verticalCenter
                    }
                    Text {
                        id: pillText
                        text: root.pending + " 条新消息"
                        color: Theme.green
                        font.pixelSize: 12
                        anchors.verticalCenter: parent.verticalCenter
                    }
                }
                MouseArea {
                    anchors.fill: parent
                    cursorShape: Qt.PointingHandCursor
                    onClicked: {
                        messages.toEnd()
                        root.pending = 0
                        root.chat.seenBottom()
                    }
                }
            }
        }

        // ------------------------------------------------------------ 分隔条 + 输入区
        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 1
            color: Theme.line
            visible: root.chatting
            MouseArea {
                anchors.fill: parent
                anchors.topMargin: -3
                anchors.bottomMargin: -3
                cursorShape: Qt.SizeVerCursor
                property real startY: 0
                property int startHeight: 0
                onPressed: (mouse) => {
                    startY = mapToItem(root, mouse.x, mouse.y).y
                    startHeight = root.composerHeight
                }
                onPositionChanged: (mouse) => {
                    const y = mapToItem(root, mouse.x, mouse.y).y
                    root.composerHeight = Math.max(130, Math.min(root.height * 0.6, startHeight - (y - startY)))
                }
            }
        }

        Composer {
            id: composer
            Layout.fillWidth: true
            Layout.preferredHeight: root.composerHeight
            visible: root.chatting
            chat: root.chat
        }
    }

    ChatInfo {
        id: info
        chat: root.chat
        height: root.height
        x: root.width - width
        onShowPerson: (name) => root.showPerson(name)
    }

    Connections {
        target: root.chat
        function onScrollToEnd(animated) {
            if (root.forceEnd || !animated || messages.nearBottom) {
                messages.toEnd()
                root.forceEnd = false
            }
        }
        function onNewBelow(count) {
            if (count === 0) {
                root.pending = 0
                root.forceEnd = true
            } else if (messages.nearBottom) {
                root.pending = 0
                root.chat.seenBottom()
            } else {
                root.pending = count
            }
        }
        function onHeaderChanged() {
            if (root.header.conv !== info.conv)
                info.close()
        }
    }

    onHeaderChanged: composer.focusInput()

    WxMenu {
        id: messageMenu
        property var target: null
        function show(r, point) {
            target = r
            popup(messages, point.x, point.y)
        }
        readonly property bool hasFile: target !== null && target.media !== ""
        WxMenuItem {
            text: "复制"
            visible: messageMenu.target !== null && messageMenu.target.media === ""
            height: visible ? implicitHeight : 0
            onTriggered: root.chat.copyMessage(messageMenu.target.key)
        }
        WxMenuItem {
            text: "引用"
            onTriggered: { root.chat.quoteMessage(messageMenu.target.key); composer.focusInput() }
        }
        WxMenuItem {
            text: messageMenu.target && messageMenu.target.media === "voice" ? "播放" : "打开"
            visible: messageMenu.hasFile
            height: visible ? implicitHeight : 0
            onTriggered: root.chat.openAttachment(messageMenu.target.key)
        }
        WxMenuItem {
            text: "在文件夹中显示"
            visible: messageMenu.hasFile && messageMenu.target.media !== "voice" && !messageMenu.target.encrypted
            height: visible ? implicitHeight : 0
            onTriggered: root.chat.revealAttachment(messageMenu.target.key)
        }
        WxMenuItem {
            text: "另存为…"
            visible: messageMenu.hasFile && messageMenu.target.media !== "voice" && messageMenu.target.canSave
            height: visible ? implicitHeight : 0
            onTriggered: {
                saveDialog.key = messageMenu.target.key
                saveDialog.selectedFile = "file:///" + encodeURIComponent(root.chat.attachmentName(messageMenu.target.key))
                saveDialog.open()
            }
        }
        WxMenuItem {
            text: "重新发送"
            visible: messageMenu.target !== null && messageMenu.target.state === "failed"
            height: visible ? implicitHeight : 0
            onTriggered: root.chat.retry(messageMenu.target.key)
        }
        MenuSeparator { contentItem: Rectangle { implicitHeight: 1; color: Theme.line } }
        WxMenuItem {
            text: "删除"
            danger: true
            onTriggered: root.chat.deleteMessage(messageMenu.target.key)
        }
    }

    FileDialog {
        id: saveDialog
        property string key: ""
        title: "另存为"
        fileMode: FileDialog.SaveFile
        onAccepted: root.chat.saveAttachment(key, selectedFile.toString())
    }
}
