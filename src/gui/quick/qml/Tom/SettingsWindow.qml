import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import QtQuick.Window
import QtQuick.Dialogs

// 设置窗口：左边分类，右边内容。账号资料、隐私、通用（更新）、关于。
Window {
    id: win
    required property QtObject chat
    property int section: 0
    width: 640
    height: 520
    minimumWidth: 560
    minimumHeight: 440
    title: "设置"
    color: Theme.paneBg

    function openAt(index) {
        section = index
        show()
        raise()
        requestActivate()
    }

    onVisibleChanged: {
        if (visible) {
            nameField.text = win.chat.profile.display_name || win.chat.me
            bioField.text = win.chat.profile.bio || ""
            approval.checked = win.chat.privacy.require_approval !== false
            online.checked = win.chat.privacy.show_online !== false
            searchable.checked = win.chat.privacy.searchable !== false
            const vis = win.chat.privacy.moments_visibility || "friends"
            momentsRange.currentIndex = vis === "three_days" ? 1 : (vis === "none" ? 2 : 0)
        }
    }

    RowLayout {
        anchors.fill: parent
        spacing: 0

        Rectangle {
            Layout.preferredWidth: 150
            Layout.fillHeight: true
            color: Theme.listBg
            Column {
                y: 20
                width: parent.width
                Repeater {
                    model: ["账号与资料", "隐私", "通用", "关于"]
                    AbstractButton {
                        required property int index
                        required property string modelData
                        width: parent.width
                        height: 40
                        hoverEnabled: true
                        background: Rectangle {
                            color: win.section === index ? Theme.listSelected : (parent.hovered ? Theme.listHover : "transparent")
                        }
                        contentItem: Text {
                            leftPadding: 22
                            text: modelData
                            color: win.section === index ? Theme.green : Theme.text
                            font.pixelSize: 14
                            verticalAlignment: Text.AlignVCenter
                        }
                        onClicked: win.section = index
                    }
                }
            }
            Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: Theme.line }
        }

        StackLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            currentIndex: win.section

            // ------------------------------------------------------------ 账号
            Item {
                ColumnLayout {
                    x: 32
                    y: 28
                    width: parent.width - 64
                    spacing: 14
                    RowLayout {
                        spacing: 18
                        Avatar {
                            size: 64
                            image: win.chat.myAvatar.image || ""
                            label: win.chat.myAvatar.text || ""
                            tint: win.chat.myAvatar.color || "#65AADD"
                        }
                        ColumnLayout {
                            spacing: 6
                            Text { text: win.chat.myName; color: Theme.text; font.pixelSize: 18; font.weight: Font.Medium }
                            Text { text: "账号：" + win.chat.me; color: Theme.text2; font.pixelSize: 13 }
                        }
                    }
                    Text { text: "头像"; color: Theme.text2; font.pixelSize: 12; Layout.topMargin: 6 }
                    Row {
                        spacing: 8
                        Repeater {
                            model: win.chat.presetColors
                            Rectangle {
                                required property int index
                                required property string modelData
                                width: 28
                                height: 28
                                radius: 4
                                color: modelData
                                MouseArea {
                                    anchors.fill: parent
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: win.chat.setAvatarPreset(index)
                                }
                            }
                        }
                        WxButton {
                            text: "选择图片…"
                            implicitHeight: 28
                            fontSize: 12
                            onClicked: avatarDialog.open()
                        }
                    }
                    Text { text: "昵称"; color: Theme.text2; font.pixelSize: 12; Layout.topMargin: 6 }
                    WxField { id: nameField; Layout.fillWidth: true; maximumLength: 24 }
                    Text { text: "个性签名"; color: Theme.text2; font.pixelSize: 12 }
                    WxField { id: bioField; Layout.fillWidth: true; maximumLength: 80 }
                    WxButton {
                        Layout.topMargin: 8
                        text: "保存"
                        kind: "primary"
                        onClicked: win.chat.saveProfile(nameField.text, bioField.text)
                    }
                }
            }

            // ------------------------------------------------------------ 隐私
            Item {
                ColumnLayout {
                    x: 32
                    y: 28
                    width: parent.width - 64
                    spacing: 0
                    PrivacyRow { label: "加我为朋友时需要验证"; WxSwitch { id: approval } }
                    PrivacyRow { label: "向朋友显示我在线"; WxSwitch { id: online } }
                    PrivacyRow { label: "允许别人通过账号搜到我"; WxSwitch { id: searchable } }
                    PrivacyRow {
                        label: "朋友圈允许朋友查看的范围"
                        ComboBox {
                            id: momentsRange
                            implicitWidth: 130
                            model: ["全部", "最近三天", "不让看"]
                        }
                    }
                    WxButton {
                        Layout.topMargin: 20
                        text: "保存"
                        kind: "primary"
                        onClicked: win.chat.savePrivacy(
                            approval.checked,
                            ["friends", "three_days", "none"][momentsRange.currentIndex],
                            online.checked,
                            searchable.checked)
                    }
                }
            }

            // ------------------------------------------------------------ 通用
            Item {
                ColumnLayout {
                    x: 32
                    y: 28
                    width: parent.width - 64
                    spacing: 12
                    RowLayout {
                        Layout.fillWidth: true
                        Text { text: "减少动态效果"; color: Theme.text; font.pixelSize: 14; Layout.fillWidth: true }
                        WxSwitch {
                            Accessible.name: "减少动态效果"
                            checked: Theme.layout.reduceMotion
                            onToggled: Theme.layout.reduceMotion = checked
                        }
                    }
                    Rectangle { Layout.fillWidth: true; height: 1; color: Theme.line }
                    Text { text: "版本更新"; color: Theme.text; font.pixelSize: 15; font.weight: Font.Medium }
                    Text { text: "当前版本 " + win.chat.version; color: Theme.text2; font.pixelSize: 13 }
                    Text {
                        objectName: "updateStatus"
                        Layout.fillWidth: true
                        wrapMode: Text.Wrap
                        textFormat: Text.PlainText
                        visible: (win.chat.update.status || "") !== ""
                        text: win.chat.update.status || ""
                        color: win.chat.update.error ? Theme.red : win.chat.update.available ? Theme.green : Theme.text2
                        font.pixelSize: 13
                    }
                    Text {
                        visible: (win.chat.update.notes || "") !== ""
                        Layout.fillWidth: true
                        text: win.chat.update.notes || ""
                        textFormat: Text.PlainText
                        color: Theme.text2
                        font.pixelSize: 12
                        wrapMode: Text.Wrap
                    }
                    RowLayout {
                        spacing: 10
                        WxButton { text: "检查更新"; enabled: !win.chat.update.busy; onClicked: win.chat.checkUpdate() }
                        WxButton {
                            objectName: "installUpdate"
                            visible: win.chat.update.available === true
                            enabled: !win.chat.update.busy
                            text: win.chat.update.busy ? "正在更新…" : "立即更新"
                            kind: "primary"
                            onClicked: win.chat.installUpdate()
                        }
                    }
                    Text {
                        Layout.topMargin: 16
                        text: "外观会跟随系统的浅色 / 深色模式。"
                        color: Theme.text3
                        font.pixelSize: 12
                    }
                }
            }

            // ------------------------------------------------------------ 关于
            Item {
                Column {
                    anchors.centerIn: parent
                    spacing: 12
                    Rectangle {
                        anchors.horizontalCenter: parent.horizontalCenter
                        width: 64
                        height: 64
                        radius: 14
                        color: Theme.green
                        Icon { anchors.centerIn: parent; name: "nav-chat-fill"; size: 38; color: "#FFFFFF" }
                    }
                    Text { anchors.horizontalCenter: parent.horizontalCenter; text: "TomChat " + win.chat.version; color: Theme.text; font.pixelSize: 16 }
                    Text {
                        anchors.horizontalCenter: parent.horizontalCenter
                        text: "端到端加密聊天 · 点对点直连传文件和通话"
                        color: Theme.text2
                        font.pixelSize: 12
                    }
                }
            }
        }
    }

    FileDialog {
        id: avatarDialog
        title: "选择头像"
        nameFilters: ["图片 (*.jpg *.jpeg *.png *.gif *.webp *.heic *.bmp)"]
        onAccepted: win.chat.setAvatarImage(selectedFile.toString())
    }

    component PrivacyRow: Item {
        id: pr
        property string label: ""
        default property alias control: holder.data
        Layout.fillWidth: true
        Layout.preferredHeight: 52
        Text {
            anchors.verticalCenter: parent.verticalCenter
            text: pr.label
            color: Theme.text
            font.pixelSize: 14
        }
        Item {
            id: holder
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            width: childrenRect.width
            height: childrenRect.height
        }
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.line }
    }
}
