import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

// 居中白卡片对话框：标题、内容、底部按钮。
Popup {
    id: root
    property string title: ""
    property string okText: "确定"
    property string cancelText: "取消"
    property bool okEnabled: true
    property bool showCancel: true
    property bool danger: false
    default property alias content: body.data
    signal accepted()
    signal rejected()

    parent: Overlay.overlay
    modal: true
    focus: true
    width: 380
    padding: 0
    x: Math.round((parent ? parent.width - width : 0) / 2)
    y: Math.round((parent ? parent.height - height : 0) / 2)
    closePolicy: Popup.CloseOnEscape

    function accept() {
        root.accepted()
        root.close()
    }

    Overlay.modal: Rectangle { color: "#66000000" }

    background: Rectangle {
        radius: 8
        color: Theme.cardBg
        border.color: Theme.lineStrong
        border.width: Theme.dark ? 1 : 0
    }

    enter: Transition {
        ParallelAnimation {
            NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Theme.slide }
            NumberAnimation { property: "scale"; from: 0.96; to: 1; duration: Theme.slide; easing.type: Easing.OutCubic }
        }
    }
    exit: Transition { NumberAnimation { property: "opacity"; from: 1; to: 0; duration: Theme.quick } }

    contentItem: ColumnLayout {
        spacing: 0
        Text {
            Layout.fillWidth: true
            Layout.topMargin: 24
            Layout.leftMargin: 24
            Layout.rightMargin: 24
            visible: root.title !== ""
            text: root.title
            color: Theme.text
            font.pixelSize: 16
            font.weight: Font.DemiBold
            wrapMode: Text.Wrap
        }
        Item {
            id: body
            Layout.fillWidth: true
            Layout.topMargin: 16
            Layout.leftMargin: 24
            Layout.rightMargin: 24
            implicitHeight: childrenRect.height
        }
        RowLayout {
            Layout.fillWidth: true
            Layout.margins: 24
            Layout.topMargin: 24
            spacing: 12
            Item { Layout.fillWidth: true }
            WxButton {
                visible: root.showCancel
                text: root.cancelText
                kind: "plain"
                onClicked: {
                    root.rejected()
                    root.close()
                }
            }
            WxButton {
                text: root.okText
                kind: root.danger ? "danger" : "primary"
                enabled: root.okEnabled
                onClicked: root.accept()
            }
        }
    }
}
