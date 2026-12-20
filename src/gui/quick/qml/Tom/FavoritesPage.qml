import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Rectangle {
    id: root
    required property QtObject chat
    signal forward(string itemId)
    readonly property QtObject actions: chat.actions
    color: Theme.paneBg
    onVisibleChanged: if (visible && actions) actions.load()
    function matches(item) {
        const q = search.text.trim().toLowerCase()
        if (q && ![item.text, item.name, item.source, item.sender, item.date].join(" ").toLowerCase().includes(q)) return false
        switch (tabs.current) {
        case 1: return item.media === "note"
        case 2: return item.media === "image" || item.media === "video"
        case 3: return item.media === "file"
        case 4: return /https?:\/\//i.test(item.text)
        default: return true
        }
    }
    ColumnLayout {
        anchors.fill: parent
        spacing: 0
        RowLayout {
            Layout.fillWidth: true
            Layout.preferredHeight: Theme.headerHeight
            Layout.leftMargin: 22; Layout.rightMargin: 16
            spacing: 12
            Text {
                Layout.fillWidth: true
                Layout.topMargin: Qt.platform.os === "osx" ? 12 : 0
                text: "收藏"; color: Theme.text; font.pixelSize: 17; font.weight: Font.Medium
            }
            SearchBox {
                id: search
                objectName: "favoriteSearch"
                Layout.topMargin: Qt.platform.os === "osx" ? 12 : 0
                Layout.preferredWidth: Math.min(240, root.width * 0.4)
                placeholder: "搜索收藏"
            }
            IconButton {
                objectName: "newNote"
                Layout.topMargin: Qt.platform.os === "osx" ? 12 : 0
                iconName: "plus"; tip: "新建笔记"
                onClicked: note.open()
            }
        }
        CategoryTabs {
            id: tabs
            objectName: "favoriteTabs"
            Layout.preferredWidth: Math.min(400, root.width - 32)
            Layout.leftMargin: 12
            labels: ["全部", "笔记", "图片与视频", "文件", "链接"]
        }
        Rectangle { Layout.fillWidth: true; height: 1; color: Theme.line }
        ListView {
            id: list
            objectName: "favoritesList"
            Layout.fillWidth: true; Layout.fillHeight: true
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: WxScrollBar {}
            model: root.actions.favorites.filter(item => root.matches(item))
            delegate: Rectangle {
                id: entry
                required property var modelData
                readonly property var item: modelData
                readonly property bool attachment: !!item.name
                width: list.width
                height: content.implicitHeight + 34
                color: hover.hovered ? Theme.hover : Theme.cardBg
                HoverHandler { id: hover }
                ColumnLayout {
                    id: content
                    anchors.left: parent.left; anchors.right: parent.right
                    anchors.leftMargin: 22; anchors.rightMargin: 18; y: 14
                    spacing: 5
                    RowLayout {
                        Layout.fillWidth: true
                        Text {
                            Layout.fillWidth: true
                            text: entry.item.sender === entry.item.source ? entry.item.source : entry.item.source + " · " + entry.item.sender
                            textFormat: Text.PlainText; elide: Text.ElideRight; font.pixelSize: 12; color: Theme.text2
                        }
                        Text { text: entry.item.date; color: Theme.text2; font.pixelSize: 12 }
                        IconButton {
                            iconName: "more"; tip: "更多"
                            onClicked: { menu.entry = entry.item; menu.popup() }
                        }
                    }
                    Text {
                        Layout.fillWidth: true
                        text: (entry.attachment ? entry.item.name + (entry.item.text ? "\n" : "") : "") + entry.item.text
                        textFormat: Text.PlainText; wrapMode: Text.Wrap; maximumLineCount: 4; elide: Text.ElideRight
                        font.pixelSize: 15; color: entry.attachment ? Theme.link : Theme.text
                        MouseArea {
                            anchors.fill: parent
                            cursorShape: Qt.PointingHandCursor
                            onClicked: {
                                if (entry.attachment) root.actions.openFavorite(entry.item.id)
                                else { details.body = entry.item.text; details.open() }
                            }
                        }
                    }
                }
                Rectangle { anchors.bottom: parent.bottom; x: 22; width: parent.width - 22; height: 1; color: Theme.line }
            }
            Column {
                visible: list.count === 0
                anchors.centerIn: parent; spacing: 10
                Icon { anchors.horizontalCenter: parent.horizontalCenter; name: "nav-favorites"; size: 46; color: Theme.text3 }
                Text {
                    text: root.actions.favorites.length ? "没有匹配的收藏" : "右键收藏聊天消息，或点 ＋ 新建笔记"
                    color: Theme.text2; font.pixelSize: 14
                }
            }
        }
    }
    WxMenu {
        id: menu
        property var entry: ({})
        WxMenuItem { text: "转发"; onTriggered: root.forward(menu.entry.id) }
        WxMenuItem { text: "复制"; onTriggered: root.chat.copyText(menu.entry.text || menu.entry.name) }
        WxMenuItem { text: "删除收藏"; danger: true; onTriggered: confirm.open() }
    }
    WxDialog {
        id: confirm
        title: "删除这条收藏？"
        okText: "删除"; danger: true
        onAccepted: root.actions.remove(menu.entry.id)
    }
    WxDialog {
        id: note
        title: "新建笔记"; okText: "保存"
        okEnabled: editor.text.trim().length > 0 && editor.text.length <= 12000
        onOpened: editor.forceActiveFocus()
        onAccepted: {
            if (root.actions.saveNote(editor.text)) {
                editor.clear()
                tabs.current = 0
                search.clear()
            }
        }
        ScrollView {
            width: parent.width; height: Math.min(220, root.height - 200)
            clip: true
            TextArea {
                id: editor
                objectName: "noteEditor"
                wrapMode: TextEdit.Wrap; textFormat: TextEdit.PlainText; color: Theme.text; font.pixelSize: 15
                placeholderText: "写下笔记，仅保存在这台电脑"
                background: Rectangle { color: Theme.fieldBg; border.color: Theme.fieldLine; radius: 4 }
            }
        }
    }
    WxDialog {
        id: details
        property string body: ""
        title: "收藏详情"; showCancel: false; okText: "关闭"
        ScrollView {
            width: parent.width; height: Math.min(240, root.height - 200)
            clip: true
            TextArea {
                text: details.body; readOnly: true; selectByMouse: true; wrapMode: TextEdit.Wrap
                textFormat: TextEdit.PlainText; color: Theme.text; font.pixelSize: 15
                background: null
            }
        }
    }
}
