import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Window

// 看大图：黑底，滚轮缩放，拖动平移，双击还原，Esc 关闭。
Window {
    id: win
    property url source
    property string caption: ""
    width: 900
    height: 680
    color: "#111111"
    title: caption || "图片"

    function show2(url, name) {
        source = url
        caption = name
        view.scale = 1
        view.x = 0
        view.y = 0
        show()
        raise()
        requestActivate()
    }

    Item {
        anchors.fill: parent
        clip: true
        Image {
            id: view
            width: parent.width
            height: parent.height
            source: win.source
            fillMode: Image.PreserveAspectFit
            asynchronous: true
            smooth: true
            mipmap: true
            transformOrigin: Item.Center
            Behavior on scale { NumberAnimation { duration: 90 } }
        }
        DragHandler {
            target: view
            enabled: view.scale > 1
        }
        WheelHandler {
            onWheel: (event) => {
                const factor = event.angleDelta.y > 0 ? 1.15 : 1 / 1.15
                view.scale = Math.max(0.5, Math.min(8, view.scale * factor))
                if (view.scale <= 1) {
                    view.x = 0
                    view.y = 0
                }
            }
        }
        TapHandler {
            onDoubleTapped: {
                view.scale = view.scale > 1 ? 1 : 2
                view.x = 0
                view.y = 0
            }
        }
        BusyIndicator {
            anchors.centerIn: parent
            running: view.status === Image.Loading
        }
    }

    Rectangle {
        anchors.bottom: parent.bottom
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottomMargin: 18
        radius: 18
        height: 36
        width: tools.implicitWidth + 20
        color: "#B0262626"
        Row {
            id: tools
            anchors.centerIn: parent
            spacing: 4
            IconButton { iconName: "plus"; tint: "#FFFFFF"; tip: "放大"; onClicked: view.scale = Math.min(8, view.scale * 1.25) }
            IconButton {
                iconName: "chevron"
                rotation: 90
                tint: "#FFFFFF"
                tip: "缩小"
                onClicked: view.scale = Math.max(0.5, view.scale / 1.25)
            }
            IconButton { iconName: "refresh"; tint: "#FFFFFF"; tip: "还原"; onClicked: { view.scale = 1; view.x = 0; view.y = 0 } }
        }
    }

    Shortcut { sequence: "Esc"; onActivated: win.close() }
}
