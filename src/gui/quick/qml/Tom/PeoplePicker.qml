import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

// 微信"发起群聊"的选人框：左边勾选好友，右边看已选，底部完成。
Popup {
    id: root
    required property QtObject chat
    objectName: "peoplePicker"
    property string mode: "group"
    property var messageKeys: []
    property string favoriteId: ""
    property bool merge: false
    readonly property bool forwarding: mode === "forward"
    readonly property var choices: forwarding ? chat.actions.recipients : chat.friends
    signal forwarded()

    function share(keys, merged, favorite) {
        messageKeys = keys.slice()
        favoriteId = favorite || ""
        merge = merged
        start("forward")
    }
    onClosed: {
        messageKeys = []
        favoriteId = ""
        picked = []
    }
    property var picked: []
    property string query: ""

    parent: Overlay.overlay
    modal: true
    focus: true
    width: Math.min(600, parent.width - 24)
    height: Math.min(500, parent.height - 24)
    padding: 0
    x: Math.round((parent.width - width) / 2)
    y: Math.round((parent.height - height) / 2)
    Overlay.modal: Rectangle { color: "#66000000" }

    function start(kind) {
        mode = kind
        picked = []
        query = ""
        search.clear()
        groupName.text = ""
        secret.checked = kind === "chat"
        open()
    }

    function toggle(name) {
        const list = picked.slice()
        const at = list.indexOf(name)
        if (mode === "chat") {
            picked = at >= 0 ? [] : [name]
            return
        }
        if (at >= 0)
            list.splice(at, 1)
        else if (list.length < (forwarding ? 9 : root.chat.maxGroupMembers))
            list.push(name)
        picked = list
    }

    function finish() {
        if (forwarding) {
            if (!root.chat.actions.forward(messageKeys, picked, merge, favoriteId)) return
            forwarded()
        } else if (mode === "group")
            root.chat.newGroup(groupName.text, picked)
        else if (picked.length === 1)
            root.chat.newChat(picked[0], secret.checked ? "high" : "low")
        close()
    }

    background: Rectangle {
        radius: 8
        color: Theme.cardBg
        border.color: Theme.lineStrong
        border.width: Theme.dark ? 1 : 0
    }

    contentItem: RowLayout {
        spacing: 0
        // 左：好友列表
        ColumnLayout {
            Layout.preferredWidth: Math.floor(root.width * 0.48)
            Layout.maximumWidth: Math.floor(root.width * 0.48)
            Layout.fillHeight: true
            spacing: 0
            SearchBox {
                id: search
                Layout.fillWidth: true
                Layout.margins: 16
                onEdited: (text) => root.query = text.trim().toLowerCase()
            }
            ListView {
                id: friendsView
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: WxScrollBar {}
                objectName: "recipientList"
                model: root.choices.filter((f) => root.query === "" || f.name.toLowerCase().indexOf(root.query) >= 0 || f.display.toLowerCase().indexOf(root.query) >= 0)
                delegate: Rectangle {
                    required property var modelData
                    readonly property bool on: root.picked.indexOf(modelData.name) >= 0
                    width: friendsView.width
                    height: 52
                    color: pickHover.hovered ? Theme.listHover : "transparent"
                    HoverHandler { id: pickHover }
                    MouseArea {
                        anchors.fill: parent
                        onClicked: root.toggle(modelData.name)
                    }
                    Accessible.role: Accessible.CheckBox
                    Accessible.checked: on
                    Accessible.name: modelData.display
                    Accessible.onPressAction: root.toggle(modelData.name)
                    Rectangle {
                        id: check
                        x: 16
                        anchors.verticalCenter: parent.verticalCenter
                        width: 18
                        height: 18
                        radius: 9
                        color: parent.on ? Theme.green : "transparent"
                        border.color: parent.on ? Theme.green : Theme.text3
                        border.width: 1
                        Icon { anchors.centerIn: parent; visible: parent.parent.on; name: "check"; size: 12; color: "#FFFFFF" }
                    }
                    Avatar {
                        id: pf
                        anchors.left: check.right
                        anchors.leftMargin: 12
                        anchors.verticalCenter: parent.verticalCenter
                        size: 34
                        image: modelData.avatarImage || ""
                        label: modelData.avatarText || ""
                        tint: modelData.avatarColor || "#65AADD"
                    }
                    Text {
                        anchors.left: pf.right
                        anchors.leftMargin: 10
                        anchors.right: parent.right
                        anchors.rightMargin: 12
                        anchors.verticalCenter: parent.verticalCenter
                        text: modelData.display
                        color: Theme.text
                        font.pixelSize: 14
                        elide: Text.ElideRight
                    }
                }
                Text {
                    anchors.centerIn: parent
                    visible: friendsView.count === 0
                    text: root.query ? "没有匹配结果" : "还没有好友"
                    color: Theme.text3
                    font.pixelSize: 12
                }
            }
        }

        Rectangle { Layout.preferredWidth: 1; Layout.fillHeight: true; color: Theme.line }

        // 右：已选 + 完成
        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.margins: 20
            spacing: 12
            Text {
                text: root.forwarding ? "发送给（" + root.picked.length + "/9）" : root.mode === "group"
                    ? (root.picked.length ? "已选择 " + root.picked.length + " 个联系人" : "请勾选需要添加的联系人")
                    : "新建聊天"
                color: Theme.text
                font.pixelSize: 15
                font.weight: Font.Medium
            }
            Flow {
                Layout.fillWidth: true
                Layout.minimumHeight: 0
                Layout.preferredHeight: 1
                Layout.fillHeight: true
                topPadding: 6
                spacing: 10
                clip: true
                Repeater {
                    model: root.picked
                    Column {
                        required property string modelData
                        readonly property var info: root.choices.find((f) => f.name === modelData) || ({})
                        width: 52
                        spacing: 4
                        Avatar {
                            anchors.horizontalCenter: parent.horizontalCenter
                            size: 40
                            image: parent.info.avatarImage || ""
                            label: parent.info.avatarText || ""
                            tint: parent.info.avatarColor || "#65AADD"
                            Rectangle {
                                anchors.right: parent.right
                                anchors.top: parent.top
                                anchors.margins: -5
                                width: 16
                                height: 16
                                radius: 8
                                color: Theme.text3
                                Icon { anchors.centerIn: parent; name: "close"; size: 8; color: "#FFFFFF" }
                                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.toggle(modelData) }
                            }
                        }
                        Text {
                            width: parent.width
                            text: parent.info.display || modelData
                            color: Theme.text2
                            font.pixelSize: 11
                            elide: Text.ElideRight
                            horizontalAlignment: Text.AlignHCenter
                        }
                    }
                }
            }
            Text {
                visible: root.forwarding
                Layout.fillWidth: true
                text: root.favoriteId ? "转发 1 条收藏" : (root.merge ? "合并转发 " : "逐条转发 ") + root.messageKeys.length + " 条消息"
                color: Theme.text2
                font.pixelSize: 13
            }
            WxField {
                id: groupName
                Layout.fillWidth: true
                visible: root.mode === "group"
                placeholderText: "群聊名称（可不填）"
                maximumLength: 32
            }
            RowLayout {
                Layout.fillWidth: true
                visible: root.mode === "chat"
                Text {
                    Layout.fillWidth: true
                    text: "私密聊天\n更严格的加密，图片和视频不能另存"
                    wrapMode: Text.Wrap
                    color: Theme.text2
                    font.pixelSize: 12
                }
                WxSwitch { id: secret }
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: 12
                Item { Layout.fillWidth: true }
                WxButton { text: "取消"; kind: "plain"; onClicked: root.close() }
                WxButton {
                    objectName: "confirmRecipients"
                    text: root.forwarding ? "发送" : "完成"
                    kind: "primary"
                    enabled: root.picked.length > 0
                    onClicked: root.finish()
                }
            }
        }
    }
}
