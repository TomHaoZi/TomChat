import QtQuick
import QtQuick.Controls.Basic

// 微信左侧的深色竖栏：头像、聊天、通讯录、朋友圈、文件、会议，底部是"更多"菜单。
Rectangle {
    id: root
    required property QtObject chat
    signal openSettings()
    signal openProfile()
    signal browse(int page)
    implicitWidth: 64
    color: Theme.navBg

    Column {
        anchors.top: parent.top
        anchors.topMargin: Qt.platform.os === "osx" ? 40 : 26
        anchors.horizontalCenter: parent.horizontalCenter
        spacing: 8

        Avatar {
            anchors.horizontalCenter: parent.horizontalCenter
            size: 36
            image: root.chat.myAvatar.image || ""
            label: root.chat.myAvatar.text || ""
            tint: root.chat.myAvatar.color || "#65AADD"
            ring: Theme.navBg
            online: false
            MouseArea {
                anchors.fill: parent
                cursorShape: Qt.PointingHandCursor
                onClicked: root.openProfile()
            }
        }

        Item { width: 1; height: 12 }

        NavItem { objectName: "navChats"; page: 0; iconName: "nav-chat"; activeIcon: "nav-chat-fill"; tip: "聊天"; badge: root.chat.unreadTotal }
        NavItem { objectName: "navContacts"; page: 1; iconName: "nav-contacts"; activeIcon: "nav-contacts-fill"; tip: "通讯录"; badge: root.chat.contactBadge }
        NavItem { objectName: "navFavorites"; page: 5; iconName: "nav-favorites"; activeIcon: "nav-favorites-fill"; tip: "收藏" }
        NavItem { page: 2; iconName: "nav-moments"; activeIcon: "nav-moments"; tip: "朋友圈" }
        NavItem { page: 3; iconName: "nav-files"; activeIcon: "nav-files"; tip: "文件" }
        NavItem { page: 4; iconName: "nav-room"; activeIcon: "nav-room"; tip: "会议" }
    }

    Column {
        anchors.bottom: parent.bottom
        anchors.bottomMargin: 18
        anchors.horizontalCenter: parent.horizontalCenter
        spacing: 8
        IconButton {
            id: menuButton
            width: 40
            height: 40
            iconName: "nav-menu"
            iconSize: 26
            tint: Theme.navIcon
            hoverTint: Theme.navIconHover
            tip: "更多"
            onClicked: more.popup(menuButton, menuButton.width + 6, menuButton.height - more.implicitHeight)
        }
    }

    WxMenu {
        id: more
        WxMenuItem { text: "设置"; onTriggered: root.openSettings() }
        WxMenuItem { text: "检查更新"; onTriggered: { root.chat.checkUpdate(); root.openSettings() } }
        WxMenuItem { text: "刷新好友和朋友圈"; onTriggered: root.chat.refreshSocial() }
        MenuSeparator {
            contentItem: Rectangle { implicitHeight: 1; color: Theme.line }
        }
        WxMenuItem { text: "退出登录"; enabled: !root.chat.update.busy; danger: true; onTriggered: app.logout() }
    }

    component NavItem: AbstractButton {
        id: item
        property int page: 0
        property string iconName: ""
        property string activeIcon: ""
        property string tip: ""
        property int badge: 0
        readonly property bool current: root.chat.page === page
        width: 40
        height: 40
        hoverEnabled: true
        focusPolicy: Qt.NoFocus
        onClicked: root.browse(page)
        scale: pressed ? 0.91 : 1
        Behavior on scale { NumberAnimation { duration: Theme.quick; easing.type: Easing.OutCubic } }
        Accessible.name: tip
        background: Item {}
        contentItem: Item {
            Icon {
                anchors.centerIn: parent
                name: item.current ? item.activeIcon : item.iconName
                size: 28
                color: item.current ? Theme.green : (item.hovered ? Theme.navIconHover : Theme.navIcon)
            }
            Badge {
                count: item.badge
                anchors.right: parent.right
                anchors.top: parent.top
                anchors.rightMargin: -5
                anchors.topMargin: 0
            }
        }
        WxTip { shown: parent.hovered; text: parent.tip; x: parent.width + 4; y: Math.round((parent.height - implicitHeight) / 2) }
    }
}
