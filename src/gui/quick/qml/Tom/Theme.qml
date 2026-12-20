pragma Singleton
import QtQuick
import QtCore

// 配色照着微信桌面版：深灰导航栏、浅灰会话列表、#F5F5F5 聊天区、#95EC69 自己的气泡。
QtObject {
    readonly property bool dark: Qt.styleHints.colorScheme === Qt.ColorScheme.Dark

    readonly property Settings layout: Settings {
        category: "ChatLayout"
        property bool reduceMotion: false
        property int listWidth: 252
        property int composerHeight: 164
    }
    readonly property int slide: layout.reduceMotion ? 0 : 175
    readonly property int quick: layout.reduceMotion ? 0 : 105
    readonly property int headerHeight: Qt.platform.os === "osx" ? 64 : 60
    readonly property int messageSize: 15
    readonly property color green: "#07C160"
    readonly property color greenHover: "#06AD56"
    readonly property color greenPress: "#059B4C"
    readonly property color red: "#FA5151"
    readonly property color link: dark ? "#7D90A9" : "#576B95"
    readonly property color warn: "#FA9D3B"

    readonly property color navBg: dark ? "#1B1B1B" : "#2B2B2B"
    readonly property color navIcon: dark ? "#7A7A7A" : "#A6A6A6"
    readonly property color navIconHover: "#D6D6D6"

    readonly property color listBg: dark ? "#262626" : "#EAEAEA"
    readonly property color listHover: dark ? "#2E2E2E" : "#DCDCDC"
    readonly property color listSelected: dark ? "#383838" : "#C9C9C9"
    readonly property color listPinned: dark ? "#2B2B2B" : "#DFDFDF"
    readonly property color searchBg: dark ? "#333333" : "#DCDCDC"
    readonly property color searchFocus: dark ? "#3A3A3A" : "#FFFFFF"

    readonly property color listHeader: dark ? "#252525" : "#F7F7F7"
    readonly property color listDivider: dark ? "#343434" : "#DADADA"
    readonly property color chatBg: dark ? "#1E1E1E" : "#F5F5F5"
    readonly property color paneBg: dark ? "#1E1E1E" : "#F5F5F5"
    readonly property color cardBg: dark ? "#2A2A2A" : "#FFFFFF"
    readonly property color bubbleMine: dark ? "#3EB575" : "#95EC69"
    readonly property color bubbleMineHover: dark ? "#38A86B" : "#89D961"
    readonly property color bubbleOther: dark ? "#2C2C2C" : "#FFFFFF"
    readonly property color bubbleOtherHover: dark ? "#333333" : "#EBEBEB"
    readonly property color bubbleMineText: dark ? "#0E0E0E" : "#191919"
    readonly property color quoteBg: dark ? "#2A2A2A" : "#E8E8E8"

    readonly property color text: dark ? "#D6D6D6" : "#191919"
    readonly property color text2: dark ? "#8C8C8C" : "#999999"
    readonly property color text3: dark ? "#666666" : "#9F9F9F"
    readonly property color line: dark ? "#303030" : "#E3E3E3"
    readonly property color lineStrong: dark ? "#3A3A3A" : "#D6D6D6"
    readonly property color iconGray: dark ? "#A3A3A3" : "#5F5F5F"
    readonly property color hover: dark ? "#2F2F2F" : "#E6E6E6"
    readonly property color press: dark ? "#3A3A3A" : "#D2D2D2"
    readonly property color fieldBg: dark ? "#2E2E2E" : "#FFFFFF"
    readonly property color fieldLine: dark ? "#3D3D3D" : "#E0E0E0"
    readonly property color buttonBg: dark ? "#333333" : "#F2F2F2"
    readonly property color buttonHover: dark ? "#3B3B3B" : "#E6E6E6"
    readonly property color menuBg: dark ? "#2C2C2C" : "#FFFFFF"
    readonly property color menuHover: dark ? "#3A3A3A" : "#F0F0F0"
    readonly property color shadow: dark ? "#80000000" : "#26000000"
    readonly property color toastBg: "#CC1E1E1E"
    readonly property color overlay: "#99000000"
    readonly property color callBg: "#2B2B2B"

    readonly property int radius: 4
    readonly property string mono: Qt.platform.os === "osx" ? "Menlo" : "Consolas"

    function icon(name, color) {
        return "image://tc/icon/" + name + "/" + String(color).replace("#", "")
    }
}
