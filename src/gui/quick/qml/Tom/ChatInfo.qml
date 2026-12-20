import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

// 点标题栏"…"从右侧滑出的聊天信息：成员、免打扰、置顶、安全码。
Popup {
    id: root
    required property QtObject chat
    signal showPerson(string name)
    readonly property var header: chat.header
    readonly property string conv: header.conv || ""
    width: 270
    padding: 0
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside

    enter: Transition { NumberAnimation { property: "x"; from: root.parent ? root.parent.width : 0; to: root.parent ? root.parent.width - root.width : 0; duration: Theme.slide; easing.type: Easing.OutCubic } }
    exit: Transition { NumberAnimation { property: "x"; to: root.parent ? root.parent.width : 0; duration: Theme.quick; easing.type: Easing.InQuad } }

    background: Rectangle {
        color: Theme.dark ? "#262626" : "#F7F7F7"
        Rectangle { width: 1; height: parent.height; color: Theme.lineStrong }
    }

    contentItem: Flickable {
        contentHeight: body.implicitHeight + 24
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: WxScrollBar {}
        ColumnLayout {
            id: body
            width: parent.width
            spacing: 0

            Text {
                Layout.leftMargin: 20
                Layout.topMargin: Qt.platform.os === "osx" ? 40 : 20
                text: root.header.kind === "group" ? "群聊成员 · " + (root.header.members || []).length : "聊天信息"
                color: Theme.text2
                font.pixelSize: 12
            }

            GridLayout {
                Layout.fillWidth: true
                Layout.leftMargin: 16
                Layout.rightMargin: 16
                Layout.topMargin: 12
                columns: 4
                columnSpacing: 6
                rowSpacing: 10
                Repeater {
                    model: root.header.members || []
                    ColumnLayout {
                        required property var modelData
                        Layout.preferredWidth: 52
                        spacing: 4
                        Avatar {
                            Layout.alignment: Qt.AlignHCenter
                            size: 44
                            image: modelData.image || ""
                            label: modelData.text || ""
                            tint: modelData.color || "#65AADD"
                            MouseArea {
                                anchors.fill: parent
                                cursorShape: Qt.PointingHandCursor
                                onClicked: {
                                    root.close()
                                    root.showPerson(modelData.name)
                                }
                            }
                        }
                        Text {
                            Layout.preferredWidth: 52
                            text: modelData.display || modelData.name
                            color: Theme.text2
                            font.pixelSize: 11
                            elide: Text.ElideRight
                            horizontalAlignment: Text.AlignHCenter
                        }
                    }
                }
            }

            Rectangle { Layout.fillWidth: true; Layout.topMargin: 16; height: 1; color: Theme.line }

            SettingRow {
                text: "消息免打扰"
                checked: root.header.muted === true
                onToggled: root.chat.toggleMute(root.conv)
            }
            SettingRow {
                text: "置顶聊天"
                checked: root.header.pinned === true
                onToggled: root.chat.togglePin(root.conv)
            }

            Rectangle { Layout.fillWidth: true; height: 1; color: Theme.line }

            ActionRow {
                visible: root.header.kind === "dm"
                text: "查看安全码"
                onClicked: {
                    root.close()
                    root.chat.showFingerprint()
                }
            }
            ActionRow {
                visible: root.header.kind === "dm" && !root.header.secret
                text: "开启私密聊天"
                onClicked: {
                    root.close()
                    root.chat.openSecretChat(root.header.peer || "")
                }
            }
            ActionRow {
                text: "不显示该聊天"
                danger: true
                onClicked: {
                    const key = root.conv
                    root.close()
                    root.chat.hideConversation(key)
                }
            }
        }
    }

    component SettingRow: Item {
        id: setting
        property string text: ""
        property bool checked: false
        signal toggled()
        Layout.fillWidth: true
        Layout.preferredHeight: 48
        Text {
            x: 20
            anchors.verticalCenter: parent.verticalCenter
            text: setting.text
            color: Theme.text
            font.pixelSize: 14
        }
        WxSwitch {
            anchors.right: parent.right
            anchors.rightMargin: 20
            anchors.verticalCenter: parent.verticalCenter
            checked: setting.checked
            onClicked: setting.toggled()
        }
    }

    component ActionRow: AbstractButton {
        id: action
        property bool danger: false
        Layout.fillWidth: true
        Layout.preferredHeight: visible ? 46 : 0
        hoverEnabled: true
        background: Rectangle { color: action.hovered ? Theme.listHover : "transparent" }
        contentItem: Text {
            leftPadding: 20
            text: action.text
            color: action.danger ? Theme.red : Theme.text
            font.pixelSize: 14
            verticalAlignment: Text.AlignVCenter
        }
    }
}
