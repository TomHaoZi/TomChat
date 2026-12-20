import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

// 通讯录列表：顶部"新的朋友"，下面按群聊、首字母分组。
Rectangle {
    id: root
    required property QtObject chat
    signal selectedEntry()
    signal newGroup()
    color: Theme.listBg

    function choose(key) {
        root.chat.pickContact(key)
        root.selectedEntry()
    }

    function focusSearch() {
        search.activate()
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        Rectangle {
            color: Theme.listHeader
            Layout.fillWidth: true
            Layout.preferredHeight: Theme.headerHeight
            RowLayout {
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                anchors.leftMargin: 12
                anchors.rightMargin: 12
                anchors.bottomMargin: 13
                spacing: 8
                SearchBox {
                    id: search
                    objectName: "contactSearch"
                    onAccepted: root.choose("new")
                    Layout.fillWidth: true
                    placeholder: "搜索 / 添加朋友"
                    onEdited: (text) => {
                        root.chat.searchContacts(text)
                        if (text.trim() !== "")
                            root.chat.pickContact("new")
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
                        Icon { anchors.centerIn: parent; name: "user-add"; size: 15; color: Theme.iconGray }
                    }
                    objectName: "addContact"
                    Accessible.name: "添加朋友"
                    onClicked: {
                        root.chat.pickContact("new")
                        search.activate()
                    }
                    WxTip { shown: parent.hovered; text: "添加朋友"; y: parent.height + 6 }
                }
            }
        }

        ListView {
            id: list
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: WxScrollBar {}
            model: root.chat.contactList
            header: Column {
                width: list.width
                topPadding: 4
                EntryRow {
                    key: "new"
                    title: "新的朋友"
                    iconName: "user-add"
                    iconColor: "#FA9D3B"
                    badge: root.chat.contactBadge
                }
                EntryRow {
                    key: "__group"
                    title: "发起群聊"
                    iconName: "group"
                    iconColor: Theme.green
                    onActivated: root.newGroup()
                }
            }
            delegate: Loader {
                required property var modelData
                width: list.width
                sourceComponent: modelData.kind === "header" ? headerRow : personRow
                Component {
                    id: headerRow
                    SectionTitle { text: modelData.title }
                }
                Component {
                    id: personRow
                    Rectangle {
                        readonly property bool selected: root.chat.contactPick === modelData.key
                        height: 60
                        color: selected ? Theme.listSelected : (hover.hovered ? Theme.listHover : "transparent")
                        Accessible.role: Accessible.ListItem
                        Accessible.name: modelData.title
                        Accessible.onPressAction: root.choose(modelData.key)
                        HoverHandler { id: hover }
                        TapHandler { onTapped: root.choose(modelData.key) }
                        TapHandler {
                            acceptedButtons: Qt.LeftButton
                            onDoubleTapped: {
                                if (modelData.kind === "person")
                                    root.chat.openFriendChat(modelData.key.slice(3))
                                else
                                    root.chat.openConversation(modelData.key)
                            }
                        }
                        Avatar {
                            id: face
                            x: 12
                            anchors.verticalCenter: parent.verticalCenter
                            size: 36
                            image: modelData.avatarImage || ""
                            label: modelData.avatarText || ""
                            tint: modelData.avatarColor || "#65AADD"
                            online: modelData.online === true
                            ring: parent.color.a > 0 ? parent.color : Theme.listBg
                        }
                        Column {
                            anchors.left: face.right
                            anchors.leftMargin: 10
                            anchors.right: parent.right
                            anchors.rightMargin: 12
                            anchors.verticalCenter: parent.verticalCenter
                            spacing: 2
                            Text {
                                width: parent.width
                                text: modelData.title
                                color: Theme.text
                                font.pixelSize: 14
                                elide: Text.ElideRight
                            }
                            Text {
                                width: parent.width
                                visible: (modelData.subtitle || "") !== ""
                                text: modelData.subtitle || ""
                                color: Theme.text2
                                font.pixelSize: 11
                                elide: Text.ElideRight
                            }
                        }
                    }
                }
            }
        }
    }

    Rectangle {
        anchors.right: parent.right
        width: 1
        height: parent.height
        color: Theme.listDivider
    }

    component SectionTitle: Item {
        property alias text: label.text
        width: ListView.view ? ListView.view.width : root.width
        height: 28
        Text {
            id: label
            x: 14
            anchors.bottom: parent.bottom
            anchors.bottomMargin: 6
            color: Theme.text2
            font.pixelSize: 11
        }
    }

    component EntryRow: Rectangle {
        id: entry
        property string key: ""
        property string title: ""
        property string iconName: ""
        property color iconColor: Theme.green
        property int badge: 0
        signal activated()
        width: list.width
        height: 60
        color: root.chat.contactPick === key ? Theme.listSelected : (entryHover.hovered ? Theme.listHover : "transparent")
        Accessible.role: Accessible.ListItem
        Accessible.name: entry.title
        Accessible.onPressAction: entry.key.startsWith("__") ? entry.activated() : root.choose(entry.key)
        HoverHandler { id: entryHover }
        TapHandler {
            onTapped: {
                if (entry.key.startsWith("__"))
                    entry.activated()
                else
                    root.choose(entry.key)
            }
        }
        Rectangle {
            id: box
            x: 12
            anchors.verticalCenter: parent.verticalCenter
            width: 36
            height: 36
            radius: 4
            color: entry.iconColor
            Icon { anchors.centerIn: parent; name: entry.iconName; size: 20; color: "#FFFFFF" }
        }
        Text {
            anchors.left: box.right
            anchors.leftMargin: 10
            anchors.verticalCenter: parent.verticalCenter
            text: entry.title
            color: Theme.text
            font.pixelSize: 14
        }
        Badge {
            count: entry.badge
            anchors.right: parent.right
            anchors.rightMargin: 14
            anchors.verticalCenter: parent.verticalCenter
        }
    }
}
