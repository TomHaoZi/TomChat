import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import QtQuick.Window

// 照着微信 Mac 版的登录小窗：窄窗口、居中 Logo、一颗绿色大按钮。
Window {
    id: win
    width: 320
    height: registering ? 540 : 460
    minimumWidth: 320
    maximumWidth: 320
    minimumHeight: height
    maximumHeight: height
    title: "TomChat"
    color: Theme.cardBg
    property bool registering: false
    property bool showServer: false

    function submit() {
        if (app.busy)
            return
        app.connectAccount(user.text, pass.text, confirm.text, host.text, registering)
    }

    Behavior on height { NumberAnimation { duration: 160; easing.type: Easing.OutCubic } }

    ColumnLayout {
        anchors.fill: parent
        anchors.leftMargin: 40
        anchors.rightMargin: 40
        spacing: 0

        Item { Layout.preferredHeight: 44 }

        Rectangle {
            Layout.alignment: Qt.AlignHCenter
            width: 72
            height: 72
            radius: 16
            color: Theme.green
            Icon {
                anchors.centerIn: parent
                name: "nav-chat-fill"
                size: 42
                color: "#FFFFFF"
            }
        }

        Text {
            Layout.alignment: Qt.AlignHCenter
            Layout.topMargin: 14
            text: win.registering ? "注册 TomChat 账号" : "TomChat"
            color: Theme.text
            font.pixelSize: 18
            font.weight: Font.Medium
        }

        Item { Layout.preferredHeight: 28 }

        LineField {
            id: user
            Layout.fillWidth: true
            placeholder: "账号"
            focus: true
            onAccepted: pass.forceActiveFocus()
        }
        LineField {
            id: pass
            Layout.fillWidth: true
            Layout.topMargin: 4
            placeholder: win.registering ? "设置密码（至少 6 位）" : "密码"
            secret: true
            onAccepted: win.registering ? confirm.forceActiveFocus() : win.submit()
        }
        LineField {
            id: confirm
            Layout.fillWidth: true
            Layout.topMargin: 4
            visible: win.registering
            placeholder: "再输一次密码"
            secret: true
            onAccepted: win.submit()
        }
        LineField {
            id: host
            Layout.fillWidth: true
            Layout.topMargin: 4
            visible: win.showServer
            placeholder: "服务器地址，默认 " + app.defaultHost
            onAccepted: win.submit()
        }

        Text {
            Layout.fillWidth: true
            Layout.topMargin: 10
            Layout.preferredHeight: 34
            text: app.error !== "" ? app.error : app.status
            color: app.error !== "" ? Theme.red : Theme.text2
            font.pixelSize: 12
            wrapMode: Text.Wrap
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignTop
            maximumLineCount: 2
            elide: Text.ElideRight
        }

        WxButton {
            id: go
            Layout.alignment: Qt.AlignHCenter
            Layout.preferredWidth: 200
            Layout.preferredHeight: 38
            kind: "primary"
            text: app.busy ? "" : (win.registering ? "注册并登录" : "登录")
            enabled: !app.busy && user.text.trim() !== "" && pass.text !== ""
            onClicked: win.submit()
            BusyDots {
                anchors.centerIn: parent
                visible: app.busy
            }
        }

        Text {
            Layout.alignment: Qt.AlignHCenter
            Layout.topMargin: 10
            visible: app.busy
            text: "取消"
            color: Theme.link
            font.pixelSize: 12
            MouseArea {
                anchors.fill: parent
                cursorShape: Qt.PointingHandCursor
                onClicked: app.cancelLogin()
            }
        }

        Item { Layout.fillHeight: true }

        RowLayout {
            Layout.alignment: Qt.AlignHCenter
            Layout.bottomMargin: 22
            spacing: 18
            LinkText {
                text: win.registering ? "已有账号，去登录" : "注册账号"
                onClicked: win.registering = !win.registering
            }
            Rectangle { width: 1; height: 10; color: Theme.line }
            LinkText {
                text: win.showServer ? "收起连接设置" : "连接设置"
                onClicked: {
                    win.showServer = !win.showServer
                    if (win.showServer)
                        host.forceActiveFocus()
                }
            }
        }
    }

    Text {
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.margins: 6
        text: "v" + app.version
        color: Theme.text3
        font.pixelSize: 10
    }

    component LineField: FocusScope {
        id: lf
        property alias text: input.text
        property string placeholder: ""
        property bool secret: false
        signal accepted()
        implicitHeight: 44
        TextInput {
            id: input
            focus: true
            Accessible.role: Accessible.EditableText
            Accessible.name: lf.placeholder
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            font.pixelSize: 15
            color: Theme.text
            echoMode: lf.secret ? TextInput.Password : TextInput.Normal
            passwordCharacter: "●"
            selectByMouse: true
            clip: true
            selectionColor: Theme.dark ? "#2E5E43" : "#B5E7C8"
            onAccepted: lf.accepted()
            Text {
                visible: !input.text
                text: lf.placeholder
                color: Theme.text3
                font.pixelSize: 15
                anchors.verticalCenter: parent.verticalCenter
            }
        }
        Rectangle {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            height: input.activeFocus ? 1.5 : 1
            color: input.activeFocus ? Theme.green : Theme.line
        }
    }

    component LinkText: Text {
        signal clicked()
        Accessible.role: Accessible.Button
        Accessible.name: text
        Accessible.onPressAction: clicked()
        color: Theme.link
        font.pixelSize: 12
        MouseArea {
            anchors.fill: parent
            anchors.margins: -4
            cursorShape: Qt.PointingHandCursor
            onClicked: parent.clicked()
        }
    }

    component BusyDots: Row {
        spacing: 5
        Repeater {
            model: 3
            Rectangle {
                required property int index
                width: 6
                height: 6
                radius: 3
                color: "white"
                SequentialAnimation on opacity {
                    loops: Animation.Infinite
                    running: app.busy
                    PauseAnimation { duration: index * 150 }
                    NumberAnimation { from: 0.3; to: 1; duration: 300 }
                    NumberAnimation { from: 1; to: 0.3; duration: 300 }
                    PauseAnimation { duration: (2 - index) * 150 }
                }
            }
        }
    }
}
