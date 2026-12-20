import QtQuick
import QtQuick.Effects

Item {
    id: root
    property alias source: picture.source
    property alias status: picture.status
    property alias sourceSize: picture.sourceSize
    property alias fillMode: picture.fillMode
    property alias cache: picture.cache
    property alias asynchronous: picture.asynchronous
    property alias paintedWidth: picture.paintedWidth
    property alias paintedHeight: picture.paintedHeight
    property real radius: 4

    Image {
        id: picture
        anchors.fill: parent
        visible: false
        fillMode: Image.PreserveAspectCrop
        asynchronous: true
        smooth: true
        mipmap: true
    }

    Rectangle {
        id: mask
        anchors.fill: parent
        radius: root.radius
        visible: false
        layer.enabled: true
        layer.smooth: true
    }

    MultiEffect {
        anchors.fill: parent
        source: picture
        maskEnabled: true
        maskSource: mask
        maskThresholdMin: 0.5
        maskSpreadAtMin: 1.0
        visible: picture.status === Image.Ready
    }
}
