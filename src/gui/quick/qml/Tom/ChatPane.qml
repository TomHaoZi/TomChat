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
    property bool showBack: false
    signal browse()
    signal forward(var keys, bool merge)
    property bool picking: false
    property bool selecting: false
    property var selectedKeys: []
    function clearSelection() {
        selectedKeys = []
        selecting = false
    }
    function toggleKey(key) {
        const next = selectedKeys.slice()
        const i = next.indexOf(key)
        if (i >= 0) next.splice(i, 1)
        else if (next.length < 100) next.push(key)
        else { chat.toast("最多选择 100 条消息", false); return }
        selectedKeys = next
    }
    onVisibleChanged: if (!visible) {
        clearSelection()
        history.close()
        info.close()
    }
    readonly property alias drafts: composer.drafts
    readonly property int composerHeight: Math.max(composer.neededHeight,
        Math.min(Theme.layout.composerHeight, Math.floor(height * 0.55)))
    readonly property string conversation: header.conv || ""
    function focusInput() { composer.focusInput() }
    onConversationChanged: {
        clearSelection()
        messageMenu.close()
        history.close()
        info.close()
        composer.switchTo(conversation)
    }
    Component.onCompleted: composer.switchTo(conversation)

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
            Layout.preferredHeight: Theme.headerHeight
            RowLayout {
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                anchors.leftMargin: root.showBack ? 8 : 22
                anchors.rightMargin: 16
                anchors.bottomMargin: 12
                spacing: 6
                IconButton {
                    objectName: "showConversations"
                    visible: root.showBack
                    iconName: "back"; tip: "返回聊天列表"
                    onClicked: root.browse()
                }
                Text {
                    text: root.header.title + (root.header.kind === "group" ? "(" + root.header.subtitle + ")" : "")
                    color: Theme.text
                    font.pixelSize: 17
                    font.weight: Font.Medium
                    elide: Text.ElideRight
                    textFormat: Text.PlainText
                    Layout.maximumWidth: Math.max(80, root.width - (root.header.typing ? 232 : 150))
                }
                Icon {
                    visible: root.header.secret === true
                    name: "lock"
                    size: 14
                    color: Theme.green
                    WxTip { shown: lockHover.hovered; text: "私密聊天：端到端加密，图片和视频不能另存" }
                    HoverHandler { id: lockHover }
                }
                Icon {
                    visible: root.header.muted === true
                    name: "mute"; color: Theme.text2; size: 16
                }
                Text {
                    visible: root.header.kind === "dm" && root.header.typing === true
                    text: "对方正在输入…"
                    color: Theme.text2
                    font.pixelSize: 12
                }
                Item { Layout.fillWidth: true }
                IconButton {
                    objectName: "chatInfoButton"
                    iconName: "more"
                    iconSize: 24
                    tint: Theme.text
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
                objectName: "chatMessages"
                add: Transition {
                    enabled: messages.count > 0 && Theme.slide > 0
                    NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Theme.quick }
                }
                property bool followBottom: true
                property string locatedKey: ""
                Timer { id: clearHighlight; interval: 1300; onTriggered: messages.locatedKey = "" }
                onMovementStarted: {
                    root.forceEnd = false
                    followBottom = false
                }
                onMovementEnded: followBottom = nearBottom
                onHeightChanged: if (followBottom) Qt.callLater(positionViewAtEnd)
                onWidthChanged: if (followBottom) Qt.callLater(positionViewAtEnd)
                anchors.fill: parent
                model: root.chat.messageModel
                clip: true
                spacing: 0
                topMargin: 6
                bottomMargin: 12
                boundsBehavior: Flickable.StopAtBounds
                cacheBuffer: 1200
                visible: root.chatting
                ScrollBar.vertical: WxScrollBar {}
                readonly property bool nearBottom: contentHeight <= height || contentY + height >= contentHeight + originY - 60
                delegate: MessageDelegate {
                    chat: root.chat
                    selecting: root.selecting
                    checked: root.selectedKeys.includes(key)
                    located: key === messages.locatedKey
                    onToggle: root.toggleKey(key)
                    onMenuRequested: (r, mx, my) => messageMenu.show(r, mapToItem(messages, mx, my))
                    onAvatarClicked: (name) => root.showPerson(name)
                }
                onNearBottomChanged: {
                    if (nearBottom) {
                        followBottom = true
                        root.pending = 0
                        root.chat.noteBottom(true)
                    }
                }
                function toEnd() {
                    followBottom = true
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
                visible: opacity > 0
                opacity: root.pending > 0 && !messages.nearBottom ? 1 : 0
                Behavior on opacity { NumberAnimation { duration: Theme.quick } }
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
            z: 1
            color: inputGrip.pressed ? Theme.green : inputGrip.containsMouse ? Theme.lineStrong : Theme.line
            visible: root.chatting && !root.selecting
            MouseArea {
                anchors.fill: parent
                anchors.topMargin: -3
                anchors.bottomMargin: -3
                id: inputGrip
                objectName: "composerGrip"
                cursorShape: Qt.SizeVerCursor
                hoverEnabled: true
                preventStealing: true
                onDoubleClicked: Theme.layout.composerHeight = 164
                property real startY: 0
                property int startHeight: 0
                onPressed: (mouse) => {
                    startY = mapToItem(root, mouse.x, mouse.y).y
                    startHeight = root.composerHeight
                }
                onPositionChanged: (mouse) => {
                    if (!pressed) return
                    const y = mapToItem(root, mouse.x, mouse.y).y
                    Theme.layout.composerHeight = Math.round(Math.max(composer.neededHeight,
                        Math.min(root.height * 0.55, startHeight - (y - startY))))
                }
            }
        }

        Composer {
            id: composer
            objectName: "composer"
            onShowHistory: history.open()
            Layout.fillWidth: true
            Layout.preferredHeight: root.composerHeight
            visible: root.chatting && !root.selecting
            chat: root.chat
        }
        Rectangle {
            visible: root.selecting
            Layout.fillWidth: true; Layout.preferredHeight: 84
            color: Theme.cardBg
            Rectangle { width: parent.width; height: 1; color: Theme.line }
            RowLayout {
                anchors.fill: parent; anchors.margins: 12; spacing: 4
                Text { text: "已选 " + root.selectedKeys.length; color: Theme.text2; font.pixelSize: 12; Layout.fillWidth: true }
                Repeater {
                    model: ["逐条转发", "合并转发", "收藏", "删除"]
                    WxButton {
                        required property string modelData
                        required property int index
                        objectName: "batchAction" + index
                        visible: index === 3 || !root.header.secret
                        enabled: root.selectedKeys.length > 0
                        text: modelData; kind: index === 3 ? "danger" : "plain"
                        fontSize: 13; implicitWidth: index < 2 ? 68 : 46
                        onClicked: {
                            if (index < 2) root.forward(root.selectedKeys, index === 1)
                            else if (index === 2) {
                                if (root.chat.actions.collect(root.selectedKeys)) root.clearSelection()
                            } else confirmDelete.open()
                        }
                    }
                }
                IconButton { iconName: "close"; tip: "取消多选"; onClicked: root.clearSelection() }
            }
        }
    }

    Shortcut {
        sequence: "Escape"
        enabled: root.selecting && root.enabled && !confirmDelete.visible && !root.picking && !history.visible && !info.visible
        onActivated: root.clearSelection()
    }
    WxDialog {
        id: confirmDelete
        title: "删除选中的 " + root.selectedKeys.length + " 条消息？"
        okText: "删除"; danger: true
        Text { text: "仅从本机聊天记录移除，不会撤回对方的消息。"; color: Theme.text2; font.pixelSize: 13 }
        onAccepted: if (root.chat.actions.deleteSelected(root.selectedKeys)) root.clearSelection()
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
            if (!root.open) info.close()
        }
    }

    ChatHistory {
        id: history
        model: root.chat.messageModel
        count: messages.count
        onJump: (index) => {
            root.forceEnd = false
            messages.positionViewAtIndex(index, ListView.Center)
            messages.locatedKey = root.chat.messageModel.get(index).key
            clearHighlight.restart()
            messages.followBottom = messages.nearBottom
        }
    }
    Shortcut {
        sequence: "Ctrl+H"
        enabled: root.visible && root.enabled && root.chatting && Qt.platform.os !== "osx"
        onActivated: history.open()
    }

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
        readonly property bool shareable: target !== null && !root.header.secret && target.state === "accepted"
            && (!hasFile || (target.canSave && target.media !== "voice" && target.media !== "call"))
        WxMenuItem {
            objectName: "forwardMessage"
            text: "转发"; visible: messageMenu.shareable; height: visible ? implicitHeight : 0
            onTriggered: root.forward([messageMenu.target.key], false)
        }
        WxMenuItem {
            objectName: "collectMessage"
            text: "收藏"; visible: messageMenu.shareable; height: visible ? implicitHeight : 0
            onTriggered: root.chat.actions.collect([messageMenu.target.key])
        }
        WxMenuItem {
            objectName: "selectMessages"
            text: "多选"
            enabled: !root.chat.compose.recording
            onTriggered: {
                root.selectedKeys = [messageMenu.target.key]
                root.selecting = true
            }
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
