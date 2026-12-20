import QtQuick
import QtQml
import Tom

QtObject {
    id: root

    property var login: LoginWindow {
        visible: !app.loggedIn
    }

    property var main: Instantiator {
        active: app.loggedIn
        model: 1
        delegate: MainWindow {
            chat: app.chat
            Component.onCompleted: {
                if (startGeometry.length === 4) {
                    x = startGeometry[0]
                    y = startGeometry[1]
                    width = startGeometry[2]
                    height = startGeometry[3]
                }
                show()
                raise()
                requestActivate()
            }
        }
    }
}
