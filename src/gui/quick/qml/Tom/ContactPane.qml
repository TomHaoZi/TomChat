import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

// 通讯录右侧：好友名片、群名片，或者"新的朋友"（申请、搜索结果、群邀请）。
Rectangle {
    id: root
    required property QtObject chat
    color: Theme.paneBg

    readonly property var card: chat.contactCard
    readonly property var req: chat.requests
    property bool showBack: false
    signal browse()

    IconButton {
        objectName: "showContacts"
        visible: root.showBack
        x: 8; y: Theme.headerHeight - height - 12
        iconName: "back"; tip: "返回通讯录"
        onClicked: root.browse()
    }

    EmptyState {
        anchors.fill: parent
        visible: root.card.kind === "" || root.card.kind === undefined
        iconName: "nav-contacts-fill"
    }

    // ---------------------------------------------------------------- 好友 / 群名片
    Item {
        anchors.fill: parent
        visible: root.card.kind === "person" || root.card.kind === "group"

        ColumnLayout {
            anchors.horizontalCenter: parent.horizontalCenter
            y: Math.max(60, parent.height * 0.14)
            width: Math.min(420, parent.width - 80)
            spacing: 0

            RowLayout {
                Layout.fillWidth: true
                spacing: 18
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 6
                    RowLayout {
                        spacing: 6
                        Text {
                            text: root.card.display || ""
                            color: Theme.text
                            font.pixelSize: 22
                            font.weight: Font.Medium
                        }
                        Rectangle {
                            visible: root.card.online === true
                            width: 8
                            height: 8
                            radius: 4
                            color: Theme.green
                        }
                    }
                    Text {
                        visible: root.card.kind === "person"
                        text: "账号：" + (root.card.name || "")
                        color: Theme.text2
                        font.pixelSize: 13
                    }
                    Text {
                        visible: (root.card.bio || "") !== ""
                        Layout.fillWidth: true
                        text: root.card.bio || ""
                        color: Theme.text2
                        font.pixelSize: 13
                        wrapMode: Text.Wrap
                    }
                }
                Avatar {
                    size: 64
                    image: root.card.avatarImage || ""
                    label: root.card.avatarText || ""
                    tint: root.card.avatarColor || "#65AADD"
                }
            }

            Rectangle { Layout.fillWidth: true; Layout.topMargin: 26; Layout.bottomMargin: 6; height: 1; color: Theme.line }

            // 私密聊天线程
            Repeater {
                model: root.card.kind === "person" ? (root.card.threads || []) : []
                RowLayout {
                    required property var modelData
                    Layout.fillWidth: true
                    Layout.preferredHeight: 36
                    Text { text: modelData.secret ? "私密聊天" : "聊天"; color: Theme.text2; font.pixelSize: 13; Layout.preferredWidth: 70 }
                    Text {
                        Layout.fillWidth: true
                        text: modelData.title
                        color: Theme.link
                        font.pixelSize: 13
                        elide: Text.ElideRight
                        MouseArea {
                            anchors.fill: parent
                            cursorShape: Qt.PointingHandCursor
                            onClicked: root.chat.openConversation(modelData.conv)
                        }
                    }
                }
            }

            // 群成员
            Flow {
                Layout.fillWidth: true
                Layout.topMargin: 8
                visible: root.card.kind === "group"
                spacing: 12
                Repeater {
                    model: root.card.kind === "group" ? (root.card.members || []) : []
                    Column {
                        required property var modelData
                        width: 52
                        spacing: 4
                        Avatar {
                            anchors.horizontalCenter: parent.horizontalCenter
                            size: 40
                            image: modelData.image || ""
                            label: modelData.text || ""
                            tint: modelData.color || "#65AADD"
                        }
                        Text {
                            width: parent.width
                            text: modelData.display || modelData.name
                            color: Theme.text2
                            font.pixelSize: 11
                            elide: Text.ElideRight
                            horizontalAlignment: Text.AlignHCenter
                        }
                    }
                }
            }

            RowLayout {
                Layout.alignment: Qt.AlignHCenter
                Layout.topMargin: 40
                spacing: 36
                CardAction {
                    iconName: "nav-chat"
                    label: "发消息"
                    onClicked: {
                        if (root.card.kind === "person")
                            root.chat.openFriendChat(root.card.name)
                        else
                            root.chat.openConversation("group:" + root.card.name)
                    }
                }
                CardAction {
                    visible: root.card.kind === "person"
                    iconName: "phone"
                    label: "语音通话"
                    onClicked: root.chat.dialPeer(root.card.name, false)
                }
                CardAction {
                    visible: root.card.kind === "person"
                    iconName: "video"
                    label: "视频通话"
                    onClicked: root.chat.dialPeer(root.card.name, true)
                }
                CardAction {
                    visible: root.card.kind === "person"
                    iconName: "lock"
                    label: "私密聊天"
                    onClicked: root.chat.openSecretChat(root.card.name)
                }
            }
        }

        IconButton {
            visible: root.card.kind === "person"
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.topMargin: Qt.platform.os === "osx" ? 30 : 16
            anchors.rightMargin: 16
            iconName: "more"
            hoverBg: Theme.hover
            onClicked: personMenu.popup()
        }
    }

    WxMenu {
        id: personMenu
        WxMenuItem { text: "删除好友"; danger: true; onTriggered: confirmRemove.open() }
        WxMenuItem { text: "加入黑名单"; danger: true; onTriggered: root.chat.friendBlock(root.card.name) }
    }

    WxDialog {
        id: confirmRemove
        title: "删除联系人"
        okText: "删除"
        danger: true
        Text {
            width: parent.width
            text: "将联系人「" + (root.card.display || "") + "」删除，同时删除与该联系人的聊天记录入口。"
            color: Theme.text2
            font.pixelSize: 13
            wrapMode: Text.Wrap
        }
        onAccepted: root.chat.friendRemove(root.card.name)
    }

    // ---------------------------------------------------------------- 新的朋友
    Flickable {
        anchors.fill: parent
        anchors.topMargin: root.showBack ? Theme.headerHeight : 0
        visible: root.card.kind === "new"
        contentHeight: newColumn.implicitHeight + 60
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: WxScrollBar {}

        ColumnLayout {
            id: newColumn
            x: Math.max(24, (parent.width - width) / 2)
            y: root.showBack ? 0 : (Qt.platform.os === "osx" ? 40 : 24)
            width: Math.min(560, root.width - 48)
            spacing: 8

            Text {
                text: root.chat.contactQuery !== "" ? "搜索结果" : "新的朋友"
                color: Theme.text
                font.pixelSize: 18
                font.weight: Font.Medium
                Layout.bottomMargin: 8
            }

            Text {
                visible: root.chat.contactQuery !== "" && (root.req.results || []).length === 0 && (root.req.groupResults || []).length === 0
                text: "没有找到「" + root.chat.contactQuery + "」"
                color: Theme.text2
                font.pixelSize: 13
            }

            Repeater {
                model: root.req.results || []
                PersonRow {
                    required property var modelData
                    person: modelData
                    note: modelData.bio || ""
                    WxButton {
                        visible: modelData.relation === "none"
                        text: "添加"
                        kind: "primary"
                        implicitWidth: 64
                        implicitHeight: 28
                        fontSize: 12
                        onClicked: {
                            greetDialog.target = modelData.name
                            greetDialog.open()
                        }
                    }
                    WxButton {
                        visible: modelData.relation === "incoming"
                        text: "接受"
                        kind: "primary"
                        implicitWidth: 64
                        implicitHeight: 28
                        fontSize: 12
                        onClicked: root.chat.friendRespond(modelData.name, true)
                    }
                    WxButton {
                        visible: modelData.relation === "friend"
                        text: "发消息"
                        implicitWidth: 64
                        implicitHeight: 28
                        fontSize: 12
                        onClicked: root.chat.openFriendChat(modelData.name)
                    }
                    Text {
                        visible: ["outgoing", "blocked", "unavailable", "self"].indexOf(modelData.relation) >= 0
                        text: ({ outgoing: "等待验证", blocked: "已拉黑", unavailable: "无法添加", self: "我自己" })[modelData.relation] || ""
                        color: Theme.text2
                        font.pixelSize: 12
                    }
                }
            }
            Repeater {
                model: root.req.groupResults || []
                PersonRow {
                    required property var modelData
                    person: ({ display: modelData.name, avatarText: (modelData.name || "群").slice(0, 1), avatarColor: "#65AADD" })
                    note: (modelData.size || 0) + " 人" + (modelData.via ? " · " + modelData.via + " 的群" : "")
                    WxButton {
                        visible: modelData.relation !== "member" && modelData.relation !== "requested"
                        text: "申请加入"
                        kind: "primary"
                        implicitWidth: 80
                        implicitHeight: 28
                        fontSize: 12
                        onClicked: root.chat.groupJoin(modelData.name)
                    }
                    Text {
                        visible: modelData.relation === "member" || modelData.relation === "requested"
                        text: modelData.relation === "member" ? "已加入" : "已申请"
                        color: Theme.text2
                        font.pixelSize: 12
                    }
                }
            }

            Repeater {
                model: root.req.incoming || []
                PersonRow {
                    required property var modelData
                    person: modelData
                    note: modelData.greeting || "请求添加你为朋友"
                    WxButton { text: "拒绝"; implicitWidth: 56; implicitHeight: 28; fontSize: 12; kind: "plain"; onClicked: root.chat.friendRespond(modelData.name, false) }
                    WxButton { text: "接受"; implicitWidth: 56; implicitHeight: 28; fontSize: 12; kind: "primary"; onClicked: root.chat.friendRespond(modelData.name, true) }
                }
            }
            Repeater {
                model: root.req.groupInvites || []
                PersonRow {
                    required property var modelData
                    person: ({ display: modelData.group, avatarText: (modelData.group || "群").slice(0, 1), avatarColor: "#65AADD" })
                    note: (modelData.inviter || "好友") + " 邀请你加入群聊"
                    WxButton { text: "拒绝"; implicitWidth: 56; implicitHeight: 28; fontSize: 12; kind: "plain"; onClicked: root.chat.groupRespond(modelData.group, false) }
                    WxButton { text: "加入"; implicitWidth: 56; implicitHeight: 28; fontSize: 12; kind: "primary"; onClicked: root.chat.groupRespond(modelData.group, true) }
                }
            }
            Repeater {
                model: root.req.groupRequests || []
                PersonRow {
                    required property var modelData
                    person: ({ display: modelData.username, avatarText: (modelData.username || "?").slice(0, 1).toUpperCase(), avatarColor: "#7BC862" })
                    note: "申请加入「" + modelData.group + "」"
                    WxButton { text: "拒绝"; implicitWidth: 56; implicitHeight: 28; fontSize: 12; kind: "plain"; onClicked: root.chat.groupApprove(modelData.group, modelData.username, false) }
                    WxButton { text: "同意"; implicitWidth: 56; implicitHeight: 28; fontSize: 12; kind: "primary"; onClicked: root.chat.groupApprove(modelData.group, modelData.username, true) }
                }
            }
            Repeater {
                model: root.req.outgoing || []
                PersonRow {
                    required property var modelData
                    person: modelData
                    note: modelData.greeting || "已发送好友申请"
                    Text { text: "等待验证"; color: Theme.text2; font.pixelSize: 12 }
                }
            }
            Repeater {
                model: root.req.groupJoining || []
                PersonRow {
                    required property var modelData
                    person: ({ display: modelData.group, avatarText: (modelData.group || "群").slice(0, 1), avatarColor: "#65AADD" })
                    note: "已申请加入"
                    Text { text: "等待群主同意"; color: Theme.text2; font.pixelSize: 12 }
                }
            }
            Repeater {
                model: root.req.rejected || []
                PersonRow {
                    required property var modelData
                    person: modelData
                    note: "对方没有通过"
                    Text { text: "已拒绝"; color: Theme.text3; font.pixelSize: 12 }
                }
            }

            Text {
                visible: (root.req.blocked || []).length > 0
                Layout.topMargin: 16
                text: "黑名单"
                color: Theme.text2
                font.pixelSize: 12
            }
            Repeater {
                model: root.req.blocked || []
                PersonRow {
                    required property var modelData
                    person: modelData
                    note: "已拉黑"
                }
            }

            Text {
                visible: root.chat.contactQuery === ""
                    && (root.req.incoming || []).length === 0 && (root.req.outgoing || []).length === 0
                    && (root.req.groupInvites || []).length === 0 && (root.req.groupRequests || []).length === 0
                    && (root.req.groupJoining || []).length === 0 && (root.req.rejected || []).length === 0
                Layout.topMargin: 30
                Layout.alignment: Qt.AlignHCenter
                text: "暂时没有新的朋友\n在左上角搜索账号来添加朋友"
                color: Theme.text3
                font.pixelSize: 13
                horizontalAlignment: Text.AlignHCenter
            }
        }
    }

    WxDialog {
        id: greetDialog
        property string target: ""
        title: "申请添加朋友"
        okText: "发送"
        onOpened: greeting.text = "我是 " + root.chat.myName
        WxField {
            id: greeting
            width: parent.width
            placeholderText: "发送添加朋友申请"
            maximumLength: 60
        }
        onAccepted: root.chat.friendRequest(target, greeting.text)
    }

    component PersonRow: Rectangle {
        id: pr
        property var person: ({})
        property string note: ""
        default property alias actions: actionRow.data
        Layout.fillWidth: true
        Layout.preferredHeight: 64
        radius: 6
        color: Theme.cardBg
        Avatar {
            id: prFace
            x: 14
            anchors.verticalCenter: parent.verticalCenter
            size: 40
            image: pr.person.avatarImage || ""
            label: pr.person.avatarText || ""
            tint: pr.person.avatarColor || "#65AADD"
            ring: Theme.cardBg
        }
        Column {
            anchors.left: prFace.right
            anchors.leftMargin: 12
            anchors.right: actionRow.left
            anchors.rightMargin: 12
            anchors.verticalCenter: parent.verticalCenter
            spacing: 3
            Text {
                width: parent.width
                text: (pr.person.display || pr.person.name || "") + (pr.person.name && pr.person.display && pr.person.display !== pr.person.name ? "  (" + pr.person.name + ")" : "")
                color: Theme.text
                font.pixelSize: 14
                elide: Text.ElideRight
            }
            Text {
                width: parent.width
                visible: pr.note !== ""
                text: pr.note
                color: Theme.text2
                font.pixelSize: 12
                elide: Text.ElideRight
            }
        }
        Row {
            id: actionRow
            anchors.right: parent.right
            anchors.rightMargin: 14
            anchors.verticalCenter: parent.verticalCenter
            spacing: 8
        }
    }

    component CardAction: AbstractButton {
        id: ca
        property string iconName: ""
        property string label: ""
        hoverEnabled: true
        Accessible.name: label
        implicitWidth: 64
        implicitHeight: 64
        background: Item {}
        contentItem: Column {
            spacing: 6
            Icon {
                anchors.horizontalCenter: parent.horizontalCenter
                name: ca.iconName
                size: 26
                color: ca.hovered ? Theme.green : Theme.link
            }
            Text {
                anchors.horizontalCenter: parent.horizontalCenter
                text: ca.label
                color: ca.hovered ? Theme.green : Theme.link
                font.pixelSize: 12
            }
        }
    }
}
