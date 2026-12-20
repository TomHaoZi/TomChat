import QtQuick

// 微信式的黑色半透明提示，居中出现，两秒后淡出。
Item {
    id: root
    anchors.fill: parent
    z: 1000
    property string message: ""
    property bool error: false

    function show(text, isError) {
        message = text
        error = isError
        box.opacity = 1
        timer.restart()
    }

    Rectangle {
        id: box
        anchors.centerIn: parent
        anchors.verticalCenterOffset: -40
        width: Math.min(root.width - 80, Math.max(120, row.implicitWidth + 36))
        height: Math.max(44, row.implicitHeight + 24)
        radius: 8
        color: Theme.toastBg
        opacity: 0
        visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: Theme.slide } }

        Row {
            id: row
            anchors.centerIn: parent
            spacing: 8
            width: Math.min(implicitWidth, box.width - 36)
            Icon {
                visible: root.error
                name: "alert"
                size: 18
                color: "#FFFFFF"
                anchors.verticalCenter: parent.verticalCenter
            }
            Text {
                text: root.message
                color: "white"
                font.pixelSize: 14
                wrapMode: Text.Wrap
                width: Math.min(implicitWidth, root.width - 140)
                anchors.verticalCenter: parent.verticalCenter
            }
        }
    }

    Timer {
        id: timer
        interval: root.error ? 3200 : 2000
        onTriggered: box.opacity = 0
    }
}
