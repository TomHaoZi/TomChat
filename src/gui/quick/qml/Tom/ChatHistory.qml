import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Popup {
    id: root
    objectName: "chatHistory"
    required property QtObject model
    required property int count
    signal jump(int index)
    property var results: []
    width: Math.min(360, parent.width - 30)
    height: parent.height
    x: parent.width - width
    focus: true
    padding: 0
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
    enter: Transition {
        NumberAnimation { property: "x"; from: root.parent.width; to: root.parent.width - root.width; duration: Theme.slide; easing.type: Easing.OutCubic }
    }
    exit: Transition {
        NumberAnimation { property: "x"; to: root.parent.width; duration: Theme.quick; easing.type: Easing.InQuad }
    }
    onAboutToShow: {
        tabs.current = 0
        search.clear()
        refresh()
    }
    onOpened: search.activate()
    onClosed: results = []
    onCountChanged: if (opened) filterDelay.restart()
    Connections {
        target: root.model
        enabled: root.opened
        function onModelReset() { filterDelay.restart() }
        function onDataChanged() { if (!filterDelay.running) filterDelay.start() }
    }
    Timer { id: filterDelay; interval: 100; onTriggered: if (root.visible) root.refresh() }

    function refresh() {
        const needle = search.text.trim().toLowerCase()
        const found = []
        for (let i = count - 1; i >= 0; --i) {
            const row = model.get(i)
            if (row.kind !== "message") continue
            const media = row.media
            if (tabs.current === 1 && media !== "image" && media !== "video") continue
            if (tabs.current === 2 && media !== "file") continue
            if (tabs.current === 3 && !/https?:\/\//i.test(row.body)) continue
            if (tabs.current === 4 && media !== "voice") continue
            if (tabs.current === 5 && media !== "call") continue
            let label = row.body || row.fileName
            if (media === "voice") label = "[语音] " + row.durationText
            if (media === "call") label = (row.fileName === "video" ? "[视频通话] " : "[语音通话] ") + row.body
            if (media === "image") label = "[图片] " + label
            if (media === "video") label = "[视频] " + label
            if (media === "file") label = "[文件] " + row.fileName + (row.body ? " · " + row.body : "")
            if (needle && ![row.sender, row.senderName, label, row.fileName, row.historyTime].join(" ").toLowerCase().includes(needle)) continue
            found.push({ index: i, key: row.key, who: row.senderName, time: row.historyTime, label: label })
        }
        results = found
    }
    function locate(hit) {
        if (model.get(hit.index).key !== hit.key) {
            refresh()
            return
        }
        close()
        jump(hit.index)
    }
    background: Rectangle {
        color: Theme.cardBg
        Rectangle { width: 1; height: parent.height; color: Theme.lineStrong }
    }
    contentItem: ColumnLayout {
        spacing: 0
        RowLayout {
            Layout.fillWidth: true
            Layout.preferredHeight: Theme.headerHeight
            Layout.leftMargin: 18
            Layout.rightMargin: 10
            Text { text: "聊天记录"; font.pixelSize: 16; font.weight: Font.Medium; color: Theme.text; Layout.fillWidth: true }
            IconButton { iconName: "close"; tip: "关闭"; onClicked: root.close() }
        }
        SearchBox {
            id: search
            objectName: "historySearch"
            Layout.fillWidth: true
            Layout.leftMargin: 16
            Layout.rightMargin: 16
            Layout.bottomMargin: 12
            placeholder: "搜索已加载的消息、成员或日期"
            onEscaped: root.close()
            onEdited: filterDelay.restart()
            onAccepted: {
                root.refresh()
                if (root.results.length) root.locate(root.results[0])
            }
        }
        CategoryTabs {
            id: tabs
            objectName: "historyTabs"
            Layout.fillWidth: true
            Layout.leftMargin: 8; Layout.rightMargin: 8
            labels: ["全部", "图片与视频", "文件", "链接", "语音", "通话"]
            onCurrentChanged: if (root.opened) root.refresh()
        }
        Rectangle { Layout.fillWidth: true; height: 1; color: Theme.line }
        ListView {
            id: list
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: WxScrollBar {}
            model: root.results
            delegate: AbstractButton {
                required property var modelData
                width: list.width
                height: 66
                hoverEnabled: true
                onClicked: root.locate(modelData)
                background: Rectangle { color: parent.hovered ? Theme.menuHover : "transparent" }
                contentItem: ColumnLayout {
                    spacing: 4
                    RowLayout {
                        Layout.leftMargin: 18; Layout.rightMargin: 18; Layout.topMargin: 10
                        Text {
                            Layout.fillWidth: true; text: modelData.who; color: Theme.text2
                            font.pixelSize: 12; textFormat: Text.PlainText; elide: Text.ElideRight
                        }
                        Text { text: modelData.time; color: Theme.text3; font.pixelSize: 11 }
                    }
                    Text {
                        Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18
                        text: modelData.label; textFormat: Text.PlainText; color: Theme.text
                        elide: Text.ElideRight; maximumLineCount: 1; font.pixelSize: 14
                    }
                    Rectangle { Layout.fillWidth: true; Layout.leftMargin: 18; Layout.topMargin: 7; height: 1; color: Theme.line }
                }
            }
            Text {
                anchors.centerIn: parent
                text: search.text ? "没有匹配的聊天记录" : "暂无聊天记录"
                visible: list.count === 0
                color: Theme.text2
                font.pixelSize: 13
            }
        }
    }
}
