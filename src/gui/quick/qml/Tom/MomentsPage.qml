import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import QtQuick.Dialogs

// 朋友圈：顶部封面 + 自己的头像，下面是动态流；点赞、评论在灰色小框里。
Rectangle {
    id: root
    required property QtObject chat
    color: Theme.cardBg

    ListView {
        id: feed
        anchors.horizontalCenter: parent.horizontalCenter
        width: Math.min(parent.width, 640)
        height: parent.height
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: WxScrollBar {}
        model: root.chat.moments
        header: Item {
            width: feed.width
            height: 300
            Rectangle {
                width: parent.width
                height: 250
                gradient: Gradient {
                    GradientStop { position: 0; color: Theme.dark ? "#26332B" : "#5C7A6A" }
                    GradientStop { position: 1; color: Theme.dark ? "#1A1F1C" : "#2F4A3C" }
                }
                Text {
                    anchors.left: parent.left
                    anchors.top: parent.top
                    anchors.margins: 22
                    anchors.topMargin: Qt.platform.os === "osx" ? 34 : 20
                    text: "朋友圈"
                    color: "white"
                    font.pixelSize: 18
                    font.weight: Font.Medium
                }
                IconButton {
                    anchors.right: parent.right
                    anchors.top: parent.top
                    anchors.rightMargin: 16
                    anchors.topMargin: Qt.platform.os === "osx" ? 28 : 14
                    iconName: "refresh"
                    tint: "#FFFFFF"
                    tip: "刷新"
                    onClicked: root.chat.refreshSocial()
                }
                WxButton {
                    anchors.right: parent.right
                    anchors.top: parent.top
                    anchors.rightMargin: 56
                    anchors.topMargin: Qt.platform.os === "osx" ? 28 : 14
                    implicitHeight: 30
                    implicitWidth: 76
                    fontSize: 13
                    kind: "primary"
                    text: "发表"
                    onClicked: composeDialog.open()
                }
            }
            Text {
                anchors.right: me.left
                anchors.rightMargin: 16
                y: 250 - implicitHeight - 10
                text: root.chat.myName
                color: "white"
                font.pixelSize: 17
                font.weight: Font.Medium
            }
            Avatar {
                id: me
                anchors.right: parent.right
                anchors.rightMargin: 22
                y: 250 - 50
                size: 72
                image: root.chat.myAvatar.image || ""
                label: root.chat.myAvatar.text || ""
                tint: root.chat.myAvatar.color || "#65AADD"
            }
        }
        footer: Item {
            width: feed.width
            height: 80
            Text {
                anchors.centerIn: parent
                text: feed.count === 0 ? "还没有朋友圈动态" : "— 到底了 —"
                color: Theme.text3
                font.pixelSize: 12
            }
        }
        delegate: Item {
            id: post
            required property var modelData
            readonly property var m: modelData
            width: feed.width
            height: postColumn.implicitHeight + 28

            Avatar {
                id: face
                x: 22
                y: 16
                size: 42
                image: post.m.avatarImage || ""
                label: post.m.avatarText || ""
                tint: post.m.avatarColor || "#65AADD"
                ring: Theme.cardBg
            }
            ColumnLayout {
                id: postColumn
                anchors.left: face.right
                anchors.leftMargin: 12
                anchors.right: parent.right
                anchors.rightMargin: 24
                y: 16
                spacing: 6
                Text {
                    text: post.m.name || ""
                    color: Theme.link
                    font.pixelSize: 15
                    font.weight: Font.Medium
                }
                Text {
                    Layout.fillWidth: true
                    visible: (post.m.body || "") !== ""
                    text: post.m.body || ""
                    color: Theme.text
                    font.pixelSize: 15
                    wrapMode: Text.Wrap
                    textFormat: Text.PlainText
                    lineHeight: 1.15
                }
                RoundImage {
                    visible: (post.m.imageUrl || "") !== ""
                    Layout.preferredWidth: 200
                    Layout.preferredHeight: 200
                    radius: 2
                    source: post.m.imageUrl || ""
                    sourceSize: Qt.size(400, 400)
                    MouseArea {
                        anchors.fill: parent
                        cursorShape: Qt.PointingHandCursor
                        onClicked: root.chat.imageReady(post.m.imageUrl, "朋友圈")
                    }
                }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 10
                    Text { text: post.m.clock || ""; color: Theme.text3; font.pixelSize: 12 }
                    Text {
                        visible: post.m.visibility === "private"
                        text: "仅自己可见"
                        color: Theme.text3
                        font.pixelSize: 12
                    }
                    Text {
                        visible: post.m.mine === true
                        text: "删除"
                        color: Theme.link
                        font.pixelSize: 12
                        MouseArea {
                            anchors.fill: parent
                            cursorShape: Qt.PointingHandCursor
                            onClicked: root.chat.deleteMoment(post.m.id)
                        }
                    }
                    Item { Layout.fillWidth: true }
                    AbstractButton {
                        id: dots
                        implicitWidth: 32
                        implicitHeight: 20
                        hoverEnabled: true
                        background: Rectangle { radius: 3; color: dots.hovered ? Theme.press : Theme.buttonBg }
                        contentItem: Row {
                            spacing: 4
                            leftPadding: 8
                            topPadding: 8
                            Repeater { model: 2; Rectangle { width: 4; height: 4; radius: 2; color: Theme.link } }
                        }
                        onClicked: actions.opened ? actions.close() : actions.open()
                        Popup {
                            id: actions
                            x: -width - 8
                            y: (parent.height - height) / 2
                            width: 180
                            height: 36
                            padding: 0
                            background: Rectangle { radius: 4; color: "#4C4C4C" }
                            contentItem: Row {
                                AbstractButton {
                                    width: 90
                                    height: 36
                                    hoverEnabled: true
                                    background: Rectangle { radius: 4; color: parent.hovered ? "#3E3E3E" : "transparent" }
                                    contentItem: Row {
                                        spacing: 6
                                        leftPadding: 18
                                        Icon { name: post.m.liked ? "heart-fill" : "heart"; size: 16; color: "#FFFFFF"; anchors.verticalCenter: parent.verticalCenter }
                                        Text { text: post.m.liked ? "取消" : "赞"; color: "white"; font.pixelSize: 13; anchors.verticalCenter: parent.verticalCenter }
                                    }
                                    onClicked: {
                                        actions.close()
                                        root.chat.likeMoment(post.m.id)
                                    }
                                }
                                Rectangle { width: 1; height: 20; color: "#3A3A3A"; anchors.verticalCenter: parent.verticalCenter }
                                AbstractButton {
                                    width: 89
                                    height: 36
                                    hoverEnabled: true
                                    background: Rectangle { radius: 4; color: parent.hovered ? "#3E3E3E" : "transparent" }
                                    contentItem: Row {
                                        spacing: 6
                                        leftPadding: 16
                                        Icon { name: "comment"; size: 16; color: "#FFFFFF"; anchors.verticalCenter: parent.verticalCenter }
                                        Text { text: "评论"; color: "white"; font.pixelSize: 13; anchors.verticalCenter: parent.verticalCenter }
                                    }
                                    onClicked: {
                                        actions.close()
                                        commentBox.replyTo = ""
                                        commentBox.replyName = ""
                                        commentBox.visible = true
                                        commentField.forceActiveFocus()
                                    }
                                }
                            }
                        }
                    }
                }

                Rectangle {
                    Layout.fillWidth: true
                    visible: (post.m.likeNames || "") !== "" || (post.m.comments || []).length > 0
                    implicitHeight: social.implicitHeight + 12
                    radius: 3
                    color: Theme.dark ? "#2F2F2F" : "#F3F3F5"
                    ColumnLayout {
                        id: social
                        x: 10
                        y: 6
                        width: parent.width - 20
                        spacing: 4
                        RowLayout {
                            Layout.fillWidth: true
                            visible: (post.m.likeNames || "") !== ""
                            spacing: 6
                            Icon { name: "heart"; size: 14; color: Theme.link; Layout.alignment: Qt.AlignTop; Layout.topMargin: 2 }
                            Text {
                                Layout.fillWidth: true
                                text: post.m.likeNames || ""
                                color: Theme.link
                                font.pixelSize: 13
                                wrapMode: Text.Wrap
                            }
                        }
                        Rectangle {
                            Layout.fillWidth: true
                            height: 1
                            color: Theme.line
                            visible: (post.m.likeNames || "") !== "" && (post.m.comments || []).length > 0
                        }
                        Repeater {
                            model: post.m.comments || []
                            Text {
                                required property var modelData
                                Layout.fillWidth: true
                                textFormat: Text.StyledText
                                wrapMode: Text.Wrap
                                font.pixelSize: 13
                                color: Theme.text
                                text: {
                                    const esc = (s) => String(s || "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
                                    const name = "<font color='" + Theme.link + "'>" + esc(modelData.name) + "</font>"
                                    const reply = modelData.reply_name ? "回复<font color='" + Theme.link + "'>" + esc(modelData.reply_name) + "</font>" : ""
                                    return name + reply + "：" + esc(modelData.body)
                                }
                                MouseArea {
                                    anchors.fill: parent
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: {
                                        commentBox.replyTo = modelData.id
                                        commentBox.replyName = modelData.name
                                        commentBox.visible = true
                                        commentField.forceActiveFocus()
                                    }
                                }
                            }
                        }
                    }
                }

                RowLayout {
                    id: commentBox
                    property string replyTo: ""
                    property string replyName: ""
                    Layout.fillWidth: true
                    visible: false
                    spacing: 8
                    WxField {
                        id: commentField
                        Layout.fillWidth: true
                        implicitHeight: 32
                        placeholderText: commentBox.replyName ? "回复 " + commentBox.replyName : "评论"
                        maximumLength: 200
                        onAccepted: sendComment.clicked()
                        Keys.onEscapePressed: commentBox.visible = false
                    }
                    WxButton {
                        id: sendComment
                        text: "发送"
                        kind: "primary"
                        implicitWidth: 60
                        implicitHeight: 32
                        fontSize: 12
                        enabled: commentField.text.trim() !== ""
                        onClicked: {
                            root.chat.commentMoment(post.m.id, commentField.text, commentBox.replyTo)
                            commentField.text = ""
                            commentBox.visible = false
                        }
                    }
                }
            }
            Rectangle {
                anchors.bottom: parent.bottom
                x: 22
                width: parent.width - 44
                height: 1
                color: Theme.line
            }
        }
    }

    WxDialog {
        id: composeDialog
        title: "发表朋友圈"
        okText: "发表"
        width: 440
        property string imagePath: ""
        okEnabled: postBody.text.trim() !== "" || imagePath !== ""
        onOpened: {
            postBody.text = ""
            imagePath = ""
            visibility.currentIndex = 0
            postBody.forceActiveFocus()
        }
        onAccepted: root.chat.postMoment(postBody.text, imagePath, visibility.currentIndex === 1 ? "private" : "friends")
        Column {
            width: parent.width
            spacing: 12
            Rectangle {
                width: parent.width
                height: 120
                radius: 4
                color: Theme.fieldBg
                border.color: postBody.activeFocus ? Theme.green : Theme.fieldLine
                ScrollView {
                    anchors.fill: parent
                    anchors.margins: 2
                    TextArea {
                        id: postBody
                        placeholderText: "这一刻的想法…"
                        placeholderTextColor: Theme.text3
                        color: Theme.text
                        font.pixelSize: 14
                        wrapMode: TextEdit.Wrap
                        background: null
                    }
                }
            }
            Row {
                spacing: 12
                Rectangle {
                    width: 72
                    height: 72
                    radius: 4
                    color: Theme.buttonBg
                    RoundImage {
                        anchors.fill: parent
                        visible: composeDialog.imagePath !== ""
                        source: composeDialog.imagePath
                        sourceSize: Qt.size(144, 144)
                    }
                    Icon {
                        anchors.centerIn: parent
                        visible: composeDialog.imagePath === ""
                        name: "plus"
                        size: 26
                        color: Theme.text3
                    }
                    MouseArea {
                        anchors.fill: parent
                        cursorShape: Qt.PointingHandCursor
                        onClicked: imageDialog.open()
                    }
                }
                Column {
                    spacing: 6
                    anchors.verticalCenter: parent.verticalCenter
                    Text { text: "谁可以看"; color: Theme.text2; font.pixelSize: 12 }
                    ComboBox {
                        id: visibility
                        model: ["所有朋友", "仅自己可见"]
                        implicitWidth: 140
                    }
                }
            }
        }
    }

    FileDialog {
        id: imageDialog
        title: "选择图片"
        nameFilters: ["图片 (*.jpg *.jpeg *.png *.gif *.webp *.heic *.bmp)"]
        onAccepted: composeDialog.imagePath = selectedFile.toString()
    }
}
