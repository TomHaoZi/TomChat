import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import QtQuick.Window

// 微信式通话窗口：深色背景，中间大头像，底部一排圆形按钮；视频时对方画面铺满、自己在右上角小窗。
Window {
    id: win
    required property QtObject chat
    readonly property var call: chat.call
    readonly property bool video: call.media === "video"
    readonly property bool active: call.phase === "active"
    property int remoteFrame: 0
    property int localFrame: 0
    property bool hasRemote: false
    property bool hasLocal: false
    property bool swap: false

    width: video ? 760 : 380
    height: video ? 560 : 640
    minimumWidth: 340
    minimumHeight: 480
    color: "#1E1E1E"
    readonly property bool mac: Qt.platform.os === "osx"
    title: mac ? "" : (call.title || "") + (video ? " · 视频通话" : " · 语音通话")
    visible: call.phase !== "idle" && call.phase !== undefined
    flags: mac
        ? (Qt.Window | Qt.WindowStaysOnTopHint | (Qt.ExpandedClientAreaHint || 0) | (Qt.NoTitleBarBackgroundHint || 0))
        : (Qt.Window | Qt.WindowStaysOnTopHint)

    onVisibleChanged: {
        if (visible) {
            hasRemote = false
            hasLocal = false
            swap = false
            raise()
            requestActivate()
        }
    }

    Connections {
        target: win.chat
        function onCallFrame(name, n) {
            if (name === "remote") {
                win.remoteFrame = n
                win.hasRemote = true
            } else {
                win.localFrame = n
                win.hasLocal = !win.call.cameraOff
            }
        }
    }

    readonly property string statusText: {
        if (call.phase === "outgoing")
            return video ? "正在等待对方接受视频通话邀请…" : "正在等待对方接受邀请…"
        if (call.phase === "incoming")
            return video ? "邀请你视频通话" : "邀请你语音通话"
        if (active)
            return call.clock || "00:00"
        return ""
    }

    // ---------------------------------------------------------------- 背景：语音模糊头像 / 视频对方画面
    Rectangle {
        anchors.fill: parent
        color: "#262626"
        DragHandler {
            target: null
            onActiveChanged: if (active) win.startSystemMove()
        }
    }

    Image {
        id: bigFrame
        anchors.fill: parent
        visible: win.video && win.active && (win.swap ? win.hasLocal : win.hasRemote)
        source: visible ? "image://tc/frame/" + (win.swap ? "local/" + win.localFrame : "remote/" + win.remoteFrame) : ""
        cache: false
        asynchronous: false
        fillMode: win.call.remoteSharing && !win.swap ? Image.PreserveAspectFit : Image.PreserveAspectCrop
        smooth: true
    }

    // 顶部渐变，让白字在画面上可读
    Rectangle {
        anchors.left: parent.left
        anchors.right: parent.right
        height: 110
        visible: bigFrame.visible
        gradient: Gradient {
            GradientStop { position: 0; color: "#99000000" }
            GradientStop { position: 1; color: "#00000000" }
        }
    }
    Rectangle {
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        height: 170
        visible: bigFrame.visible
        gradient: Gradient {
            GradientStop { position: 0; color: "#00000000" }
            GradientStop { position: 1; color: "#99000000" }
        }
    }

    // 语音通话或视频还没画面：头像 + 名字 + 状态
    Column {
        anchors.horizontalCenter: parent.horizontalCenter
        y: win.height * 0.16
        spacing: 14
        visible: !bigFrame.visible
        Avatar {
            anchors.horizontalCenter: parent.horizontalCenter
            size: 96
            image: win.call.avatarImage || ""
            label: win.call.avatarText || ""
            tint: win.call.avatarColor || "#65AADD"
            ring: "#262626"
        }
        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            text: win.call.title || ""
            color: "white"
            font.pixelSize: 22
            font.weight: Font.Medium
        }
        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            text: win.active && win.video ? "等待对方画面…" : win.statusText
            color: "#B3B3B3"
            font.pixelSize: 14
        }
        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            visible: win.active && win.video
            text: win.call.clock || ""
            color: "#B3B3B3"
            font.pixelSize: 13
        }
    }

    // 视频时顶部名字和计时
    Column {
        visible: bigFrame.visible
        x: 20
        y: win.mac ? 40 : 18
        spacing: 4
        Text { text: win.call.title || ""; color: "white"; font.pixelSize: 16; font.weight: Font.Medium }
        Text { text: win.call.clock || ""; color: "#DDDDDD"; font.pixelSize: 12 }
    }

    Row {
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.margins: 14
        spacing: 6
        visible: win.active
        Rectangle {
            height: 22
            width: pathText.implicitWidth + 16
            radius: 11
            color: "#66000000"
            Text {
                id: pathText
                anchors.centerIn: parent
                text: win.call.path === "direct" ? "直连" : "中转"
                color: win.call.path === "direct" ? "#7BE0A3" : "#F5C26B"
                font.pixelSize: 11
            }
        }
    }

    // 自己的小窗
    Rectangle {
        id: pip
        visible: win.video && win.active
        width: Math.round(win.width * 0.24)
        height: Math.round(width * 4 / 3)
        x: win.width - width - 16
        y: 50
        radius: 6
        color: "#333333"
        clip: true
        Image {
            anchors.fill: parent
            visible: win.swap ? win.hasRemote : (win.hasLocal && !win.call.cameraOff)
            source: visible ? "image://tc/frame/" + (win.swap ? "remote/" + win.remoteFrame : "local/" + win.localFrame) : ""
            cache: false
            asynchronous: false
            fillMode: Image.PreserveAspectCrop
            mirror: !win.swap
        }
        Column {
            anchors.centerIn: parent
            width: parent.width - 20
            spacing: 6
            visible: !win.swap && (win.call.cameraOff || !win.hasLocal)
            Icon { anchors.horizontalCenter: parent.horizontalCenter; name: "camera-off"; size: 22; color: "#AAAAAA" }
            Text {
                width: parent.width
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.Wrap
                text: win.call.cameraOff ? "摄像头已关闭" : (win.call.cameraNote || "正在打开摄像头")
                color: win.call.cameraNote && !win.call.cameraOff ? "#F5C26B" : "#AAAAAA"
                font.pixelSize: 11
            }
        }
        MouseArea {
            anchors.fill: parent
            cursorShape: Qt.PointingHandCursor
            onClicked: win.swap = !win.swap
        }
    }

    // ---------------------------------------------------------------- 底部按钮
    RowLayout {
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom
        anchors.bottomMargin: 36
        spacing: win.video ? 34 : 44

        CallButton {
            visible: win.active
            iconName: win.call.muted ? "mic-off" : "mic"
            label: win.call.muted ? "麦克风已关" : "麦克风已开"
            on: !win.call.muted
            onClicked: win.chat.toggleCallMute()
        }
        CallButton {
            visible: win.active && win.video
            iconName: win.call.cameraOff ? "camera-off" : "video"
            label: win.call.cameraOff ? "摄像头已关" : "摄像头已开"
            on: !win.call.cameraOff
            onClicked: win.chat.toggleCamera()
        }
        CallButton {
            visible: win.active
            iconName: "screen"
            label: win.call.sharing ? "停止共享" : "共享屏幕"
            on: win.call.sharing === true
            onClicked: win.chat.toggleShare()
        }
        CallButton {
            visible: win.call.phase === "incoming"
            iconName: "hangup"
            label: "拒绝"
            danger: true
            onClicked: win.chat.rejectCall()
        }
        CallButton {
            visible: win.call.phase === "incoming"
            iconName: win.video ? "video" : "phone-fill"
            label: "接听"
            accept: true
            onClicked: win.chat.acceptCall()
        }
        CallButton {
            visible: win.call.phase !== "incoming"
            iconName: "hangup"
            label: win.active ? "挂断" : "取消"
            danger: true
            onClicked: win.chat.hangup()
        }
    }

    component CallButton: AbstractButton {
        id: cb
        property string iconName: ""
        property string label: ""
        property bool danger: false
        property bool accept: false
        property bool on: false
        hoverEnabled: true
        Accessible.name: label
        implicitWidth: 64
        implicitHeight: 92
        background: Item {}
        contentItem: Column {
            spacing: 10
            Rectangle {
                anchors.horizontalCenter: parent.horizontalCenter
                width: 60
                height: 60
                radius: 30
                color: cb.danger ? (cb.pressed ? "#D93E3E" : "#FA5151")
                    : cb.accept ? (cb.pressed ? Theme.greenPress : Theme.green)
                    : cb.on ? (cb.pressed ? "#DDDDDD" : "#FFFFFF")
                    : (cb.pressed ? "#555555" : (cb.hovered ? "#4A4A4A" : "#404040"))
                Icon {
                    anchors.centerIn: parent
                    name: cb.iconName
                    size: 26
                    color: cb.on && !cb.danger && !cb.accept ? "#1E1E1E" : "#FFFFFF"
                }
            }
            Text {
                anchors.horizontalCenter: parent.horizontalCenter
                text: cb.label
                color: "#D0D0D0"
                font.pixelSize: 12
            }
        }
    }
}
