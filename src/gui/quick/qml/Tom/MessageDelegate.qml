import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

// 一行聊天记录：时间、系统提示、安全提示或一条消息（文字 / 图片 / 视频 / 语音 / 文件）。
Item {
    id: row
    required property int index
    required property string key
    required property string kind
    required property string sender
    required property string senderName
    required property bool mine
    required property string body
    required property string clock
    required property string state
    required property bool showName
    required property string replyAuthor
    required property string replyText
    required property string media
    required property string fileName
    required property string fileSize
    required property string fileExt
    required property string imageUrl
    required property int imageWidth
    required property int imageHeight
    required property real progress
    required property int durationMs
    required property string durationText
    required property var peaks
    required property bool playing
    required property real playRatio
    required property bool canSave
    required property bool encrypted
    required property string avatarColor
    required property string avatarText
    required property string avatarImage

    property QtObject chat
    signal menuRequested(var row, real x, real y)
    signal avatarClicked(string sender)
    signal toggle()
    property bool selecting: false
    property bool checked: false
    property bool located: false
    Rectangle {
        anchors.fill: parent
        color: Theme.dark ? "#343F37" : "#E0ECDF"
        opacity: row.located && !row.selecting ? 1 : 0
        Behavior on opacity { NumberAnimation { duration: Theme.slide } }
    }

    readonly property int avatarSize: 36
    readonly property int sideGap: width < 450 ? 14 : 22
    readonly property real maxBubble: Math.max(140, Math.min(width - 156, width * 0.65, 560))
    readonly property bool isFile: media !== "" && media !== "image" && media !== "voice" && media !== "video" && media !== "call"
    readonly property bool isText: media === ""

    width: ListView.view ? ListView.view.width : 400
    height: loader.item ? loader.item.implicitHeight + (kind === "message" ? 18 : 6) : 0

    Rectangle {
        visible: row.selecting && row.kind === "message"
        anchors.fill: parent
        color: row.checked ? (Theme.dark ? "#223D31" : "#E2F2E9") : pick.containsMouse ? Theme.hover : "transparent"
    }
    MouseArea {
        id: pick
        visible: row.selecting && row.kind === "message"
        anchors.fill: parent
        z: 2
        hoverEnabled: true
        onClicked: row.toggle()
        Accessible.role: Accessible.CheckBox
        Accessible.name: row.senderName + " " + (row.body || row.fileName)
        Accessible.checked: row.checked
        Accessible.onPressAction: row.toggle()
        Rectangle {
            x: 12; y: 18; width: 18; height: 18; radius: 9
            border.color: row.checked ? Theme.green : Theme.text3
            color: row.checked ? Theme.green : "transparent"
            Icon { anchors.centerIn: parent; visible: row.checked; name: "check"; size: 13; color: "white" }
        }
    }
    Loader {
        id: loader
        width: parent.width
        y: row.kind === "message" ? 9 : 3
        sourceComponent: row.kind === "date" ? dateItem : (row.kind === "system" ? systemItem : (row.kind === "security" ? securityItem : messageItem))
    }

    Component {
        id: dateItem
        Item {
            implicitHeight: 28
            Text {
                anchors.centerIn: parent
                text: row.body
                color: Theme.text3
                font.pixelSize: 12
            }
        }
    }

    Component {
        id: systemItem
        Item {
            implicitHeight: sys.implicitHeight + 12
            Rectangle {
                anchors.centerIn: sys
                width: sys.width + 16
                height: sys.implicitHeight + 8
                radius: 4
                color: Theme.dark ? "#2A2A2A" : "#E8E8E8"
                visible: false
            }
            Text {
                id: sys
                anchors.centerIn: parent
                width: Math.min(implicitWidth, row.width - 120)
                text: row.body
                color: Theme.text2
                font.pixelSize: 12
                wrapMode: Text.Wrap
                horizontalAlignment: Text.AlignHCenter
                textFormat: Text.PlainText
            }
        }
    }

    Component {
        id: securityItem
        Item {
            implicitHeight: card.height + 8
            Rectangle {
                id: card
                anchors.horizontalCenter: parent.horizontalCenter
                width: Math.min(secText.implicitWidth + 44, row.width - 100)
                height: secText.implicitHeight + 14
                radius: 4
                color: Theme.dark ? "#33291A" : "#FFF7E6"
                Icon {
                    id: secIcon
                    name: "lock"
                    size: 13
                    color: Theme.warn
                    x: 12
                    y: 8
                }
                Text {
                    id: secText
                    anchors.left: secIcon.right
                    anchors.leftMargin: 6
                    anchors.right: parent.right
                    anchors.rightMargin: 12
                    y: 7
                    text: row.body
                    color: Theme.dark ? "#E0B070" : "#B86E00"
                    font.pixelSize: 12
                    wrapMode: Text.Wrap
                    textFormat: Text.PlainText
                }
            }
        }
    }

    Component {
        id: messageItem
        Item {
            id: msg
            implicitHeight: Math.max(row.avatarSize, column.implicitHeight)

            Avatar {
                id: face
                size: row.avatarSize
                x: row.mine ? row.width - row.sideGap - size : (row.selecting ? 42 : row.sideGap)
                image: row.mine ? (row.chat ? row.chat.myAvatar.image || "" : "") : row.avatarImage
                label: row.mine ? (row.chat ? row.chat.myAvatar.text || "" : "") : row.avatarText
                tint: row.mine ? (row.chat ? row.chat.myAvatar.color || "#65AADD" : "#65AADD") : row.avatarColor
                MouseArea {
                    anchors.fill: parent
                    cursorShape: Qt.PointingHandCursor
                    onClicked: row.avatarClicked(row.sender)
                }
            }

            Column {
                id: column
                spacing: 4
                x: row.mine ? face.x - 12 - width : face.x + face.width + 12
                width: Math.max(bubbleHolder.width, quoteBox.visible ? quoteBox.width : 0)

                Text {
                    visible: row.showName
                    text: row.senderName
                    color: Theme.text2
                    font.pixelSize: 12
                    anchors.left: row.mine ? undefined : parent.left
                    anchors.right: row.mine ? parent.right : undefined
                }

                Item {
                    id: bubbleHolder
                    width: content.width
                    height: content.height
                    anchors.left: row.mine ? undefined : parent.left
                    anchors.right: row.mine ? parent.right : undefined

                    Loader {
                        id: content
                        sourceComponent: row.media === "image" ? imageBubble
                            : row.media === "video" ? videoBubble
                            : row.media === "voice" ? voiceBubble
                            : row.media === "call" ? callBubble
                            : row.isFile ? fileBubble : textBubble
                    }

                    // 发送中转圈、失败红点，放在气泡外侧。
                    Item {
                        width: 18
                        height: 18
                        anchors.verticalCenter: parent.verticalCenter
                        anchors.right: row.mine ? parent.left : undefined
                        anchors.left: row.mine ? undefined : parent.right
                        anchors.rightMargin: 8
                        anchors.leftMargin: 8
                        visible: row.state === "sending" || row.state === "failed"
                        BusyIndicator {
                            anchors.fill: parent
                            running: row.state === "sending" && row.media !== "image" && !row.isFile
                            visible: running
                            padding: 0
                        }
                        Rectangle {
                            anchors.fill: parent
                            radius: 9
                            color: Theme.red
                            visible: row.state === "failed"
                            Text {
                                anchors.centerIn: parent
                                text: "!"
                                color: "white"
                                font.pixelSize: 13
                                font.bold: true
                            }
                            MouseArea {
                                anchors.fill: parent
                                cursorShape: Qt.PointingHandCursor
                                onClicked: row.chat.retry(row.key)
                            }
                            WxTip { shown: failHover.hovered; text: "发送失败，点一下重发" }
                            HoverHandler { id: failHover }
                        }
                    }

                    TapHandler {
                        acceptedButtons: Qt.RightButton
                        onTapped: (point) => {
                            const p = bubbleHolder.mapToItem(row, point.position.x, point.position.y)
                            row.menuRequested(row, p.x, p.y)
                        }
                    }
                }

                Rectangle {
                    id: quoteBox
                    visible: row.replyText !== ""
                    width: Math.min(quoteText.implicitWidth + 16, row.maxBubble)
                    height: quoteText.implicitHeight + 10
                    radius: 4
                    color: Theme.quoteBg
                    anchors.left: row.mine ? undefined : parent.left
                    anchors.right: row.mine ? parent.right : undefined
                    Text {
                        id: quoteText
                        x: 8
                        y: 5
                        width: Math.min(implicitWidth, row.maxBubble - 16)
                        text: row.replyAuthor + "：" + row.replyText
                        color: Theme.text2
                        font.pixelSize: 12
                        wrapMode: Text.Wrap
                        maximumLineCount: 2
                        elide: Text.ElideRight
                        textFormat: Text.PlainText
                    }
                }
            }
        }
    }

    // ---------------------------------------------------------------- 文字气泡
    Component {
        id: textBubble
        Item {
            readonly property color fill: row.mine ? Theme.bubbleMine : Theme.bubbleOther
            width: textEdit.width + 24
            height: Math.max(36, textEdit.implicitHeight + 16)

            Rectangle {
                id: shape
                anchors.fill: parent
                radius: 4
                color: bubbleHover.hovered ? (row.mine ? Theme.bubbleMineHover : Theme.bubbleOtherHover) : parent.fill
            }
            Rectangle {
                width: 9
                height: 9
                rotation: 45
                radius: 1.5
                color: shape.color
                y: 13
                x: row.mine ? parent.width - 5 : -4
            }
            Text {
                id: measure
                visible: false
                text: row.body
                font: textEdit.font
                textFormat: Text.PlainText
            }
            TextEdit {
                id: textEdit
                x: 12
                y: Math.round((parent.height - height) / 2)
                width: Math.min(Math.ceil(measure.implicitWidth) + 1, row.maxBubble - 24)
                text: row.body
                readOnly: true
                selectByMouse: true
                wrapMode: TextEdit.Wrap
                textFormat: TextEdit.PlainText
                color: row.mine ? Theme.bubbleMineText : Theme.text
                selectionColor: row.mine ? "#6FC24A" : (Theme.dark ? "#2E5E43" : "#B5E7C8")
                selectedTextColor: Theme.text
                font.pixelSize: Theme.messageSize
                persistentSelection: false
            }
            HoverHandler { id: bubbleHover }
        }
    }

    // ---------------------------------------------------------------- 图片
    Component {
        id: imageBubble
        Item {
            readonly property real ratio: row.imageWidth > 0 && row.imageHeight > 0 ? row.imageWidth / row.imageHeight : 1.33
            readonly property real box: Math.min(230, row.maxBubble)
            width: row.imageUrl === "" ? 160 : Math.max(60, ratio >= 1 ? box : box * ratio)
            height: row.imageUrl === "" ? 120 : Math.max(60, ratio >= 1 ? box / ratio : box)

            Rectangle {
                anchors.fill: parent
                radius: 4
                color: Theme.dark ? "#2A2A2A" : "#E6E6E6"
                visible: pic.status !== Image.Ready
                Icon {
                    anchors.centerIn: parent
                    name: "image"
                    size: 32
                    color: Theme.text3
                }
            }
            RoundImage {
                id: pic
                anchors.fill: parent
                radius: 4
                source: row.imageUrl
                sourceSize: Qt.size(440, 440)
            }
            Rectangle {
                anchors.fill: parent
                radius: 4
                color: "#66000000"
                visible: row.state === "sending" && row.progress >= 0
                Text {
                    anchors.centerIn: parent
                    text: Math.round(row.progress * 100) + "%"
                    color: "white"
                    font.pixelSize: 14
                }
            }
            MouseArea {
                anchors.fill: parent
                cursorShape: Qt.PointingHandCursor
                onClicked: row.chat.openAttachment(row.key)
            }
        }
    }

    // ---------------------------------------------------------------- 视频
    Component {
        id: videoBubble
        Rectangle {
            width: 200
            height: 130
            radius: 4
            color: "#1E1E1E"
            Rectangle {
                anchors.centerIn: parent
                width: 44
                height: 44
                radius: 22
                color: "#80000000"
                border.color: "white"
                border.width: 1.5
                Icon {
                    anchors.centerIn: parent
                    anchors.horizontalCenterOffset: 2
                    name: "play"
                    size: 20
                    color: "#FFFFFF"
                }
            }
            Text {
                anchors.left: parent.left
                anchors.bottom: parent.bottom
                anchors.margins: 8
                width: parent.width - 16
                text: row.fileName + (row.fileSize ? "  " + row.fileSize : "")
                color: "#DDDDDD"
                font.pixelSize: 11
                elide: Text.ElideMiddle
            }
            Rectangle {
                anchors.left: parent.left
                anchors.top: parent.top
                height: 3
                color: Theme.green
                visible: row.state === "sending" && row.progress >= 0
                width: parent.width * Math.max(0, Math.min(1, row.progress))
                Behavior on width { NumberAnimation { duration: Theme.quick } }
            }
            MouseArea {
                anchors.fill: parent
                cursorShape: Qt.PointingHandCursor
                onClicked: row.chat.openAttachment(row.key)
            }
        }
    }

    // ---------------------------------------------------------------- 语音
    Component {
        id: voiceBubble
        Item {
            readonly property real seconds: Math.max(1, row.durationMs / 1000)
            width: Math.min(row.maxBubble, 80 + Math.min(60, seconds) * 2.6)
            height: 36
            Rectangle {
                id: vshape
                anchors.fill: parent
                radius: 4
                color: vhover.hovered ? (row.mine ? Theme.bubbleMineHover : Theme.bubbleOtherHover) : (row.mine ? Theme.bubbleMine : Theme.bubbleOther)
            }
            Rectangle {
                width: 9
                height: 9
                rotation: 45
                radius: 1.5
                color: vshape.color
                y: 13
                x: row.mine ? parent.width - 5 : -4
            }
            Rectangle {
                anchors.left: parent.left
                anchors.top: parent.top
                anchors.bottom: parent.bottom
                radius: 4
                width: parent.width * row.playRatio
                color: "#14000000"
                visible: row.playing
            }
            Icon {
                id: wave
                name: "voice-wave"
                size: 18
                color: row.mine ? Theme.bubbleMineText : Theme.text
                anchors.verticalCenter: parent.verticalCenter
                anchors.right: row.mine ? parent.right : undefined
                anchors.left: row.mine ? undefined : parent.left
                anchors.margins: 12
                mirror: row.mine
                SequentialAnimation on opacity {
                    running: row.playing
                    loops: Animation.Infinite
                    alwaysRunToEnd: true
                    NumberAnimation { from: 1; to: 0.35; duration: 380 }
                    NumberAnimation { from: 0.35; to: 1; duration: 380 }
                }
            }
            Text {
                anchors.verticalCenter: parent.verticalCenter
                anchors.right: row.mine ? wave.left : undefined
                anchors.left: row.mine ? undefined : wave.right
                anchors.margins: 6
                text: row.durationText
                color: row.mine ? Theme.bubbleMineText : Theme.text
                font.pixelSize: 13
            }
            HoverHandler { id: vhover }
            MouseArea {
                anchors.fill: parent
                cursorShape: Qt.PointingHandCursor
                onClicked: row.chat.toggleVoice(row.key)
            }
        }
    }

    // ---------------------------------------------------------------- 通话记录
    Component {
        id: callBubble
        Item {
            width: callRow.implicitWidth + 24
            height: 36
            Rectangle {
                id: cshape
                anchors.fill: parent
                radius: 4
                color: chover.hovered ? (row.mine ? Theme.bubbleMineHover : Theme.bubbleOtherHover) : (row.mine ? Theme.bubbleMine : Theme.bubbleOther)
            }
            Rectangle {
                width: 9
                height: 9
                rotation: 45
                radius: 1.5
                color: cshape.color
                y: 13
                x: row.mine ? parent.width - 5 : -4
            }
            Row {
                id: callRow
                anchors.centerIn: parent
                spacing: 6
                layoutDirection: row.mine ? Qt.RightToLeft : Qt.LeftToRight
                Icon {
                    anchors.verticalCenter: parent.verticalCenter
                    name: row.fileName === "video" ? "video" : "phone"
                    size: 16
                    color: row.mine ? Theme.bubbleMineText : Theme.text
                }
                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    text: row.body
                    color: row.mine ? Theme.bubbleMineText : Theme.text
                    font.pixelSize: 14
                }
            }
            HoverHandler { id: chover }
            MouseArea {
                anchors.fill: parent
                cursorShape: Qt.PointingHandCursor
                onClicked: row.chat.dial(row.fileName === "video")
            }
        }
    }

    // ---------------------------------------------------------------- 文件卡片
    Component {
        id: fileBubble
        Item {
            width: Math.min(252, row.maxBubble)
            height: 102
            Rectangle {
                id: fshape
                anchors.fill: parent
                radius: 4
                color: fhover.hovered ? Theme.bubbleOtherHover : Theme.bubbleOther
            }
            Rectangle {
                width: 9
                height: 9
                rotation: 45
                radius: 1.5
                color: fshape.color
                y: 13
                x: row.mine ? parent.width - 5 : -4
            }
            Text {
                id: fname
                x: 14
                y: 12
                width: parent.width - 80
                text: row.fileName
                textFormat: Text.PlainText
                color: Theme.text
                font.pixelSize: 14
                wrapMode: Text.WrapAnywhere
                maximumLineCount: 2
                elide: Text.ElideMiddle
            }
            Text {
                x: 14
                anchors.top: fname.bottom
                anchors.topMargin: 4
                text: row.fileSize
                width: parent.width - 80
                elide: Text.ElideRight
                color: Theme.text2
                font.pixelSize: 12
            }
            Rectangle {
                anchors.right: parent.right
                anchors.rightMargin: 14
                y: 16
                width: 38
                height: 46
                radius: 3
                color: row.fileExt || "#8A8A8A"
                Rectangle {
                    anchors.right: parent.right
                    width: 12
                    height: 12
                    color: "#44FFFFFF"
                    bottomLeftRadius: 3
                    Rectangle {
                        x: 1; y: -6
                        width: 17; height: 17
                        rotation: 45
                        color: fshape.color
                    }
                }
                Text {
                    anchors.centerIn: parent
                    text: {
                        const parts = row.fileName.split(".")
                        return parts.length > 1 ? parts[parts.length - 1].toUpperCase().slice(0, 4) : "FILE"
                    }
                    color: "white"
                    font.pixelSize: 10
                    font.bold: true
                }
            }
            Rectangle {
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.bottom: footer.top
                height: 1
                color: Theme.line
            }
            Item {
                id: footer
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                height: 24
                Text {
                    x: 14
                    anchors.verticalCenter: parent.verticalCenter
                    text: row.state === "failed" ? "发送失败" : row.state === "sending"
                          ? (row.progress > 0 ? "直传中  " + Math.floor(row.progress * 100) + "%" : "正在连接…")
                          : "TomChat"
                    color: row.state === "failed" ? Theme.red : Theme.text3
                    font.pixelSize: 11
                }
                Rectangle {
                    anchors.left: parent.left
                    anchors.top: parent.top
                    height: 2
                    color: Theme.green
                    visible: row.state === "sending" && row.progress >= 0
                    width: parent.width * Math.max(0, Math.min(1, row.progress))
                    Behavior on width { NumberAnimation { duration: Theme.quick } }
                }
            }
            HoverHandler { id: fhover }
            MouseArea {
                anchors.fill: parent
                cursorShape: Qt.PointingHandCursor
                onClicked: row.chat.openAttachment(row.key)
            }
        }
    }
}
