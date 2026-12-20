import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import QtQuick.Window

// 主窗口：左导航 | 列表 | 内容。Mac 上标题栏透明，红绿灯按钮压在深色导航栏上，和微信一样。
ApplicationWindow {
    id: win
    required property QtObject chat
    width: 1000
    height: 680
    minimumWidth: 760
    minimumHeight: 520
    title: Qt.platform.os === "osx" ? "" : "TomChat"
    color: Theme.chatBg
    flags: Qt.platform.os === "osx"
        ? (Qt.Window | (Qt.ExpandedClientAreaHint || 0) | (Qt.NoTitleBarBackgroundHint || 0))
        : Qt.Window

    property int listWidth: 260

    RowLayout {
        anchors.fill: parent
        spacing: 0

        NavBar {
            Layout.fillHeight: true
            chat: win.chat
            onOpenSettings: settings.openAt(2)
            onOpenProfile: settings.openAt(0)
        }

        Item {
            Layout.preferredWidth: win.listWidth
            Layout.fillHeight: true
            visible: win.chat.page <= 1
            ChatList {
                anchors.fill: parent
                visible: win.chat.page === 0
                chat: win.chat
                onNewGroup: picker.start("group")
                onNewChat: picker.start("chat")
                onAddFriend: {
                    win.chat.showPage(1)
                    win.chat.pickContact("new")
                    contacts.focusSearch()
                }
            }
            ContactsList {
                id: contacts
                anchors.fill: parent
                visible: win.chat.page === 1
                chat: win.chat
                onNewGroup: picker.start("group")
            }
            MouseArea {
                anchors.right: parent.right
                width: 5
                height: parent.height
                cursorShape: Qt.SizeHorCursor
                property real startX: 0
                property int startWidth: 0
                onPressed: (mouse) => {
                    startX = mapToItem(null, mouse.x, 0).x
                    startWidth = win.listWidth
                }
                onPositionChanged: (mouse) => {
                    const dx = mapToItem(null, mouse.x, 0).x - startX
                    win.listWidth = Math.max(220, Math.min(380, startWidth + dx))
                }
            }
        }

        StackLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            currentIndex: win.chat.page
            ChatPane {
                chat: win.chat
                onShowPerson: (name) => {
                    if (name === win.chat.me) {
                        settings.openAt(0)
                        return
                    }
                    win.chat.showPage(1)
                    win.chat.pickContact("dm:" + name)
                }
            }
            ContactPane { chat: win.chat }
            MomentsPage { chat: win.chat }
            FilesPage { chat: win.chat }
            RoomsPage { chat: win.chat }
        }
    }

    // Mac 透明标题栏下，顶部一条可以拖动窗口
    Item {
        visible: Qt.platform.os === "osx"
        anchors.left: parent.left
        anchors.right: parent.right
        height: 28
        z: -1
        DragHandler {
            target: null
            onActiveChanged: if (active) win.startSystemMove()
        }
    }

    Toast { id: toast }

    PeoplePicker {
        id: picker
        chat: win.chat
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
        onActivated: win.chat.showPage(0)
    }
}
