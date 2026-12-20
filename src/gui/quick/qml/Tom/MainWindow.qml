import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import QtQuick.Window

// 主窗口：左导航 | 列表 | 内容。Mac 上标题栏透明，红绿灯按钮压在深色导航栏上，和微信一样。
ApplicationWindow {
    id: win
    required property QtObject chat
    objectName: "mainWindow"
    onClosing: (event) => {
        if (win.chat.update.busy) {
            event.accepted = false
            settings.openAt(2)
        }
    }
    width: Math.min(1040, Screen.desktopAvailableWidth)
    height: Math.min(720, Screen.desktopAvailableHeight)
    minimumWidth: 520
    minimumHeight: 480
    topPadding: 0
    title: Qt.platform.os === "osx" ? "" : "TomChat"
    color: Theme.chatBg
    flags: Qt.platform.os === "osx"
        ? (Qt.Window | (Qt.ExpandedClientAreaHint || 0) | (Qt.NoTitleBarBackgroundHint || 0))
        : Qt.Window

    readonly property bool compact: width < 740
    readonly property bool hasList: chat.page === 0 || chat.page === 1
    readonly property int maxListWidth: Math.min(400, width - nav.width - 402)
    readonly property int listWidth: compact ? Math.min(320, work.width - 60)
        : Math.min(maxListWidth, Math.max(218, Theme.layout.listWidth))
    property bool drawerOpen: false
    property bool collapsed: false
    readonly property bool overlayMode: compact || collapsed
    readonly property bool listShown: hasList && (!overlayMode || drawerOpen)
    readonly property int page: chat.page
    readonly property string currentChat: chat.currentConv

    onOverlayModeChanged: drawerOpen = overlayMode && hasList && (page === 1 || !currentChat)
    onCurrentChatChanged: drawerOpen = overlayMode && !currentChat
    onPageChanged: {
        drawerOpen = overlayMode && hasList && (page === 1 || !currentChat)
        if (Theme.slide) revealPage.restart()
    }

    NavBar {
        id: nav
        z: 3
        height: parent.height
        chat: win.chat
        onOpenSettings: settings.openAt(2)
        onOpenProfile: settings.openAt(0)
        onBrowse: (index) => {
            if (win.overlayMode && index === win.page && win.hasList)
                win.drawerOpen = !win.drawerOpen
            else
                win.chat.showPage(index)
        }
    }

    Item {
        id: work
        anchors.left: nav.right
        anchors.right: parent.right
        height: parent.height
        clip: true

        StackLayout {
            id: pages
            x: win.hasList && !win.overlayMode ? win.listWidth : 0
            width: parent.width - x
            height: parent.height
            currentIndex: win.page
            enabled: !picker.visible && !(win.overlayMode && win.listShown)
            NumberAnimation {
                id: revealPage
                target: pages; property: "opacity"
                from: 0.68; to: 1; duration: Theme.quick
            }
            ChatPane {
                id: pane
                objectName: "chatPane"
                chat: win.chat
                showBack: win.overlayMode
                onBrowse: win.drawerOpen = true
                picking: picker.visible
                onForward: (keys, merge) => picker.share(keys, merge, "")
                onConversationChanged: if (picker && picker.forwarding) picker.close()
                onShowPerson: (name) => {
                    if (name === win.chat.me) {
                        settings.openAt(0)
                        return
                    }
                    win.chat.showPage(1)
                    win.chat.pickContact("dm:" + name)
                    win.drawerOpen = false
                }
            }
            ContactPane {
                chat: win.chat
                showBack: win.overlayMode
                onBrowse: win.drawerOpen = true
            }
            MomentsPage { chat: win.chat }
            FilesPage { chat: win.chat }
            RoomsPage { chat: win.chat }
            FavoritesPage {
                chat: win.chat
                onForward: (itemId) => picker.share([], false, itemId)
            }
        }

        Rectangle {
            anchors.fill: parent
            color: "#26000000"
            opacity: win.overlayMode && win.listShown ? 1 : 0
            visible: opacity > 0
            Behavior on opacity { NumberAnimation { duration: Theme.quick } }
            MouseArea { anchors.fill: parent; onClicked: win.drawerOpen = false }
        }

        Item {
            id: sidebar
            objectName: "conversationSidebar"
            width: win.listWidth
            height: parent.height
            x: win.listShown ? 0 : -width
            visible: win.hasList && x > -width
            enabled: win.listShown && !picker.visible
            Behavior on x {
                enabled: win.overlayMode && win.hasList
                NumberAnimation { duration: Theme.slide; easing.type: Easing.OutCubic }
            }
            ChatList {
                id: chats
                anchors.fill: parent
                visible: win.page === 0
                chat: win.chat
                drafts: pane.drafts
                onSelectedEntry: {
                    win.drawerOpen = false
                    pane.focusInput()
                }
                onNewGroup: picker.start("group")
                onNewChat: picker.start("chat")
                onAddFriend: {
                    win.chat.showPage(1)
                    win.chat.pickContact("new")
                    if (win.overlayMode) win.drawerOpen = true
                    Qt.callLater(contacts.focusSearch)
                }
            }
            ContactsList {
                id: contacts
                anchors.fill: parent
                visible: win.page === 1
                chat: win.chat
                onSelectedEntry: win.drawerOpen = false
                onNewGroup: picker.start("group")
            }
            MouseArea {
                id: splitter
                objectName: "sidebarGrip"
                visible: !win.overlayMode
                anchors.horizontalCenter: parent.right
                width: 7
                height: parent.height
                cursorShape: Qt.SizeHorCursor
                hoverEnabled: true
                preventStealing: true
                property real offset: 0
                onPressed: (mouse) => offset = mouse.x - width / 2
                onPositionChanged: (mouse) => {
                    if (!pressed) return
                    const pos = mapToItem(work, mouse.x, 0).x - offset
                    Theme.layout.listWidth = Math.round(Math.max(218, Math.min(win.maxListWidth, pos)))
                }
                onDoubleClicked: Theme.layout.listWidth = 252
                Rectangle {
                    anchors.centerIn: parent
                    width: 2; height: parent.height
                    color: Theme.green
                    opacity: splitter.pressed ? 0.8 : splitter.containsMouse ? 0.32 : 0
                    Behavior on opacity { NumberAnimation { duration: Theme.quick } }
                }
            }
        }
    }

    Item {
        visible: Qt.platform.os === "osx"
        anchors.left: nav.right
        anchors.right: parent.right
        height: 20
        DragHandler {
            target: null
            onActiveChanged: if (active) win.startSystemMove()
        }
        TapHandler {
            onDoubleTapped: win.visibility === Window.Maximized ? win.showNormal() : win.showMaximized()
        }
    }

    Toast { id: toast }

    PeoplePicker {
        id: picker
        chat: win.chat
        onForwarded: pane.clearSelection()
    }

    WxDialog {
        id: fingerprint
        property string who: ""
        property string code: ""
        title: "与 " + who + " 的安全码"
        okText: "复制"
        cancelText: "关闭"
        width: 420
        onAccepted: win.chat.copyText(code)
        Column {
            width: parent.width
            spacing: 12
            Text {
                width: parent.width
                text: "在另一台设备上打开同一个聊天，两边显示的数字一致，就说明没有人在中间偷看。"
                color: Theme.text2
                font.pixelSize: 12
                wrapMode: Text.Wrap
            }
            Rectangle {
                width: parent.width
                height: codeText.implicitHeight + 24
                radius: 6
                color: Theme.buttonBg
                Text {
                    id: codeText
                    anchors.centerIn: parent
                    width: parent.width - 24
                    text: fingerprint.code
                    color: Theme.text
                    font.family: Theme.mono
                    font.pixelSize: 15
                    wrapMode: Text.WrapAnywhere
                    horizontalAlignment: Text.AlignHCenter
                    lineHeight: 1.3
                }
            }
        }
    }

    SettingsWindow { id: settings; chat: win.chat }
    CallWindow { chat: win.chat }
    ImageViewer { id: viewer }
    VideoPlayer { id: player; chat: win.chat }

    Connections {
        target: win.chat
        function onToast(text, error) { toast.show(text, error) }
        function onImageReady(url, title) { viewer.show2(url, title) }
        function onVideoReady(url, title, fileId) { player.play(url, title, fileId) }
        function onFingerprintReady(who, code) {
            fingerprint.who = who
            fingerprint.code = code
            fingerprint.open()
        }
    }

    Shortcut {
        sequence: StandardKey.Find
        onActivated: {
            win.chat.showPage(0)
            if (win.overlayMode) win.drawerOpen = true
            Qt.callLater(chats.focusSearch)
        }
    }
    Shortcut {
        sequence: "Ctrl+Shift+S"
        enabled: win.hasList
        onActivated: {
            if (win.compact) win.drawerOpen = !win.drawerOpen
            else win.collapsed = !win.collapsed
        }
    }
    Shortcut {
        sequence: "Escape"
        enabled: win.overlayMode && win.listShown && !win.chat.searching && !picker.visible
        onActivated: win.drawerOpen = false
    }
}
