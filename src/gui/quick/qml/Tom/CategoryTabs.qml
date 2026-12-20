import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

RowLayout {
    id: bar
    required property var labels
    property int current: 0
    spacing: 2
    Repeater {
        model: bar.labels
        AbstractButton {
            id: tab
            required property string modelData
            required property int index
            objectName: bar.objectName + index
            Layout.fillWidth: true
            Layout.preferredWidth: Math.max(30, label.implicitWidth + 8)
            implicitHeight: 34
            hoverEnabled: true
            onClicked: bar.current = index
            Accessible.name: modelData
            contentItem: Text {
                id: label
                text: tab.modelData
                horizontalAlignment: Text.AlignHCenter
                verticalAlignment: Text.AlignVCenter
                color: bar.current === tab.index ? Theme.green : Theme.text
                font.pixelSize: 13
            }
            background: Rectangle {
                color: tab.hovered ? Theme.hover : "transparent"
                radius: 3
                Rectangle {
                    anchors.horizontalCenter: parent.horizontalCenter
                    anchors.bottom: parent.bottom
                    width: Math.min(26, parent.width)
                    height: 2
                    color: Theme.green
                    visible: bar.current === tab.index
                }
            }
        }
    }
}
