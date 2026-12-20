import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import QtQuick.Window
import QtQuick.Dialogs
import QtMultimedia

// 播放聊天里的视频：底部进度条、播放暂停、音量，加密视频可导出成 .evideo。
Window {
    id: win
    property QtObject chat
    property string fileId: ""
    property string caption: ""
    width: 860
    height: 560
    color: "black"
    title: caption || "视频"

    function play(url, name, id) {
        caption = name
        fileId = id
        player.source = url
        show()
        raise()
        requestActivate()
        player.play()
    }

    onVisibleChanged: if (!visible) player.stop()

    MediaPlayer {
        id: player
        videoOutput: output
        audioOutput: AudioOutput { id: audio; volume: 0.9 }
        onErrorOccurred: (error, text) => errorText.text = text || "这个视频放不了"
    }

    VideoOutput {
        id: output
        anchors.fill: parent
        anchors.bottomMargin: bar.height
        TapHandler {
            onTapped: player.playbackState === MediaPlayer.PlayingState ? player.pause() : player.play()
            onDoubleTapped: win.visibility === Window.FullScreen ? win.showNormal() : win.showFullScreen()
        }
    }

    Text {
        id: errorText
        anchors.centerIn: output
        color: "#DDDDDD"
        font.pixelSize: 14
    }

    Rectangle {
        id: bar
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        height: 48
        color: "#1A1A1A"
        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: 12
            anchors.rightMargin: 12
            spacing: 10
            IconButton {
                iconName: player.playbackState === MediaPlayer.PlayingState ? "pause" : "play"
                tint: "#FFFFFF"
                onClicked: player.playbackState === MediaPlayer.PlayingState ? player.pause() : player.play()
            }
            Text {
                color: "#CCCCCC"
                font.pixelSize: 12
                font.family: Theme.mono
                text: {
                    const fmt = (ms) => {
                        const s = Math.floor(ms / 1000)
                        return Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0")
                    }
                    return fmt(player.position) + " / " + fmt(player.duration)
                }
            }
            Slider {
                id: seek
                Layout.fillWidth: true
                from: 0
                to: Math.max(1, player.duration)
                value: player.position
                onMoved: player.position = value
                background: Rectangle {
                    x: seek.leftPadding
                    y: seek.topPadding + seek.availableHeight / 2 - 2
                    width: seek.availableWidth
                    height: 4
                    radius: 2
                    color: "#444444"
                    Rectangle { width: seek.visualPosition * parent.width; height: 4; radius: 2; color: Theme.green }
                }
                handle: Rectangle {
                    x: seek.leftPadding + seek.visualPosition * (seek.availableWidth - width)
                    y: seek.topPadding + seek.availableHeight / 2 - 6
                    width: 12
                    height: 12
                    radius: 6
                    color: "white"
                }
            }
            IconButton {
                iconName: audio.muted ? "mic-off" : "speaker"
                tint: "#FFFFFF"
                onClicked: audio.muted = !audio.muted
            }
            IconButton {
                visible: win.fileId !== ""
                iconName: "download"
                tint: "#FFFFFF"
                tip: "导出加密视频"
                onClicked: exportDialog.open()
            }
        }
    }

    FileDialog {
        id: exportDialog
        title: "导出加密视频"
        fileMode: FileDialog.SaveFile
        nameFilters: ["加密视频 (*.evideo)"]
        onAccepted: if (win.chat) win.chat.exportVideo(win.fileId, selectedFile.toString())
    }

    Shortcut { sequence: "Esc"; onActivated: win.visibility === Window.FullScreen ? win.showNormal() : win.close() }
    Shortcut { sequence: "Space"; onActivated: player.playbackState === MediaPlayer.PlayingState ? player.pause() : player.play() }
}
