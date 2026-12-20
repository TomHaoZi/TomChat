import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

// 中间的会话列表：顶部搜索 + 加号，下面是会话行。
Rectangle {
    id: root
    required property QtObject chat
    signal newGroup()
    signal newChat()
    signal addFriend()
    color: Theme.listBg

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        Item {
            Layout.fillWidth: true
            Layout.preferredHeight: Qt.platform.os === "osx" ? 64 : 58
            RowLayout {
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                anchors.leftMargin: 12
                anchors.rightMargin: 12
                anchors.bottomMargin: 12
                spacing: 8
                SearchBox {
                    id: search
                    Layout.fillWidth: true
                    onEdited: (text) => root.chat.search(text)
                    onAccepted: {
                        if (list.count > 0)
                            root.chat.openConversation(root.chat.conversationModel.get(0).key)
                    }
                }
                AbstractButton {
                    id: plus
                    Layout.preferredWidth: 26
                    Layout.preferredHeight: 26
                    hoverEnabled: true
                    background: Rectangle {
                        radius: Theme.radius
                        color: plus.pressed ? Theme.press : (plus.hovered ? Theme.listSelected : Theme.searchBg)
                    }
                    contentItem: Item {
                        Icon { anchors.centerIn: parent; name: "plus"; size: 14; color: Theme.iconGray }
                    }
                    onClicked: plusMenu.popup(plus, 0, plus.height + 4)
                    Accessible.name: "发起群聊或添加朋友"
                    WxTip { shown: parent.hovered; text: "发起群聊 / 添加朋友"; y: parent.height + 6 }
                }
            }
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: visible ? 36 : 0
            visible: root.chat.bannerMode !== "hidden"
            color: root.chat.bannerMode === "warn" ? (Theme.dark ? "#3A3220" : "#FFF7E6") : (Theme.dark ? "#3A2424" : "#FDECEC")
            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 14
                anchors.rightMargin: 14
                spacing: 8
                Icon {
                    name: "alert"
                    size: 16
                    color: root.chat.bannerMode === "warn" ? Theme.warn : Theme.red
                }
                Text {
                    Layout.fillWidth: true
                    text: root.chat.bannerText || "网络不可用"
                    color: Theme.text
                    font.pixelSize: 12
                    elide: Text.ElideRight
                }
            }
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: visible ? 36 : 0
            visible: root.chat.update.available === true
            color: Theme.dark ? "#1F3527" : "#E9F8EF"
            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 14
                anchors.rightMargin: 10
                spacing: 6
                Icon { name: "download"; size: 15; color: Theme.green }
                Text {
                    Layout.fillWidth: true
                    text: "新版本 " + (root.chat.update.version || "") + " 可用"
                    color: Theme.text
                    font.pixelSize: 12
                    elide: Text.ElideRight
                }
                Text {
                    text: "更新"
                    color: Theme.green
                    font.pixelSize: 12
                    font.weight: Font.Medium
                    MouseArea {
                        anchors.fill: parent
                        anchors.margins: -6
                        cursorShape: Qt.PointingHandCursor
                        onClicked: root.chat.installUpdate()
                    }
                }
            }
        }

        ListView {
            id: list
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            model: root.chat.conversationModel
            boundsBehavior: Flickable.StopAtBounds
            reuseItems: true
            ScrollBar.vertical: WxScrollBar {}
            delegate: ConversationRow {}

            Text {
                anchors.centerIn: parent
                visible: list.count === 0
                text: root.chat.searching ? "没有找到相关结果" : "还没有聊天\n点右上角 + 发起"
                color: Theme.text3
                font.pixelSize: 12
                horizontalAlignment: Text.AlignHCenter
            }
        }
    }

    Rectangle {
        anchors.right: parent.right
        width: 1
        height: parent.height
        color: Theme.line
    }

    WxMenu {
        id: plusMenu
        WxMenuItem { text: "发起群聊"; onTriggered: root.newGroup() }
        WxMenuItem { text: "添加朋友"; onTriggered: root.addFriend() }
        WxMenuItem { text: "新建私密聊天"; onTriggered: root.newChat() }
    }

    WxMenu {
        id: rowMenu
        property string key: ""
        property bool pinned: false
        property bool muted: false
        property int unread: 0
        WxMenuItem { text: rowMenu.pinned ? "取消置顶" : "置顶"; onTriggered: root.chat.togglePin(rowMenu.key) }
        WxMenuItem { text: rowMenu.muted ? "开启新消息提醒" : "消息免打扰"; onTriggered: root.chat.toggleMute(rowMenu.key) }
        WxMenuItem { text: "标为已读"; enabled: rowMenu.unread > 0; onTriggered: root.chat.markRead(rowMenu.key) }
        MenuSeparator { contentItem: Rectangle { implicitHeight: 1; color: Theme.line } }
        WxMenuItem { text: "不显示该聊天"; onTriggered: root.chat.hideConversation(rowMenu.key) }
    }

    component ConversationRow: Rectangle {
        id: row
        required property int index
        required property string key
        required property string title
        required property string preview
        required property string clock
        required property int unread
        required property bool pinned
        required property bool muted
        required property bool online
        required property bool secret
        required property string kind
        required property string avatarColor
        required property string avatarText
        required property string avatarImage
        readonly property bool selected: root.chat.currentConv === key
        width: ListView.view.width
        height: 64
        color: selected ? Theme.listSelected : (hover.hovered ? Theme.listHover : (pinned ? Theme.listPinned : "transparent"))

        Accessible.role: Accessible.ListItem
        Accessible.name: row.title
        Accessible.onPressAction: root.chat.openConversation(row.key)
        HoverHandler { id: hover }
        TapHandler {
            acceptedButtons: Qt.LeftButton
            onTapped: root.chat.openConversation(row.key)
        }
        TapHandler {
            acceptedButtons: Qt.RightButton
            onTapped: {
                rowMenu.key = row.key
                rowMenu.pinned = row.pinned
                rowMenu.muted = row.muted
                rowMenu.unread = row.unread
                rowMenu.popup()
            }
        }

        Avatar {
            id: face
            x: 12
            anchors.verticalCenter: parent.verticalCenter
            size: 40
            image: row.avatarImage
            label: row.avatarText
            tint: row.avatarColor
            ring: row.color.a > 0 ? row.color : Theme.listBg
        }
        Badge {
            count: row.unread
            dot: row.muted
            anchors.horizontalCenter: face.right
            anchors.verticalCenter: face.top
            anchors.horizontalCenterOffset: row.muted ? -2 : -3
            anchors.verticalCenterOffset: row.muted ? 2 : 3
        }

        Text {
            id: name
            anchors.left: face.right
            anchors.leftMargin: 10
            anchors.right: time.left
            anchors.rightMargin: 6
            y: row.preview === "" ? (row.height - height) / 2 : 13
            text: row.title
            color: Theme.text
            font.pixelSize: 14
            elide: Text.ElideRight
        }
        Icon {
            visible: row.secret
            name: "lock"
            size: 12
            color: Theme.green
            x: name.x + Math.min(name.implicitWidth, name.width) + 4
            anchors.verticalCenter: name.verticalCenter
        }
        Text {
            id: time
            anchors.right: parent.right
            anchors.rightMargin: 12
            anchors.verticalCenter: name.verticalCenter
            text: row.clock
            color: Theme.text3
            font.pixelSize: 11
        }
        Text {
            anchors.left: name.left
            anchors.right: muteIcon.visible ? muteIcon.left : parent.right
            anchors.rightMargin: muteIcon.visible ? 4 : 12
            y: 37
            text: (row.muted && row.unread > 0 ? "[" + row.unread + "条] " : "") + row.preview
            color: row.preview === "对方正在输入…" ? Theme.green : Theme.text2
            font.pixelSize: 12
            elide: Text.ElideRight
            maximumLineCount: 1
            textFormat: Text.PlainText
        }
        Icon {
            id: muteIcon
            visible: row.muted
            name: "mute"
            size: 13
            color: Theme.text3
            anchors.right: parent.right
            anchors.rightMargin: 12
            y: 39
        }
    }
}
