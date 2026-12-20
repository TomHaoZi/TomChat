import QtQuick

Image {
    property string name: ""
    property color color: Theme.iconGray
    property int size: 20
    width: size
    height: size
    sourceSize: Qt.size(size * 2, size * 2)
    source: name ? Theme.icon(name, color) : ""
    fillMode: Image.PreserveAspectFit
    smooth: true
    mipmap: true
    asynchronous: false
}
