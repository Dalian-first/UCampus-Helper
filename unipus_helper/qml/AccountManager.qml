import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ApplicationWindow {
    id: window
    objectName: "accountManagerWindow"
    title: "UCampus helper 多账号管理"
    width: 1040; height: 760
    minimumWidth: 820; minimumHeight: 560
    visible: true
    color: Theme.canvas
    palette.window: Theme.surface
    palette.windowText: Theme.ink
    palette.base: Theme.canvas
    palette.text: Theme.ink
    palette.button: Theme.raised
    palette.buttonText: Theme.ink
    palette.highlight: Theme.accentFill
    palette.highlightedText: "white"

    property string renamingId: ""
    property string confirmDeleteId: ""

    header: Rectangle {
        height: 76
        color: Theme.canvas
        ColumnLayout {
            anchors.fill: parent
            anchors.leftMargin: 28; anchors.rightMargin: 28
            anchors.topMargin: 14; anchors.bottomMargin: 8
            spacing: 3
            UiText { text: "多账号管理"; font.pixelSize: 24; font.weight: Font.DemiBold }
            UiText {
                text: "共 " + accounts.accountCount + " 个账号 · 运行中 " + accounts.runningCount
                      + " / 并发上限 " + accounts.maxConcurrent
                      + "　每个账号独立浏览器，互不影响"
                color: Theme.muted; font.pixelSize: 12
            }
        }
    }

    footer: Rectangle {
        height: 60
        color: Theme.canvas
        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: 28; anchors.rightMargin: 28
            anchors.topMargin: 6; anchors.bottomMargin: 14
            spacing: 10
            UiText {
                Layout.fillWidth: true
                text: accounts.notice
                color: accounts.noticeOk ? Theme.success : Theme.error
                font.pixelSize: 13
            }
            ActionButton { text: "刷新"; iconName: "refresh"; onClicked: accounts.refresh() }
            ActionButton { text: "全部停止"; iconName: "stop"; onClicked: accounts.stopAll() }
            ActionButton {
                text: "启动配置好的账号"; iconName: "play"; primary: true
                onClicked: accounts.startAll()
            }
        }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.leftMargin: 28; anchors.rightMargin: 28
        anchors.topMargin: 4; anchors.bottomMargin: 8
        spacing: 14

        RowLayout {
            Layout.fillWidth: true
            spacing: 10
            ActionButton {
                text: "新增账号"; iconName: "account"; primary: true
                onClicked: accounts.addAccount("")
            }
            ActionButton {
                objectName: "sharedConfigButton"
                text: "公共配置"; iconName: "page"
                onClicked: accounts.openShared()
            }
            Rectangle {
                implicitWidth: sharedInfo.implicitWidth + 20; implicitHeight: 26
                radius: 6
                color: Theme.surface; border.color: accounts.sharedReady ? Theme.subtleLine : Theme.warning
                UiText {
                    id: sharedInfo
                    anchors.centerIn: parent
                    text: accounts.sharedSummary
                    color: accounts.sharedReady ? Theme.secondary : Theme.warning
                    font.pixelSize: 12
                }
            }
            Rectangle {
                implicitWidth: bgSwitch.implicitWidth + 20; implicitHeight: 26
                radius: 6
                color: accounts.backgroundMode ? Theme.accentFill : Theme.surface
                border.color: accounts.backgroundMode ? Theme.accentFill : Theme.subtleLine
                UiCheck {
                    id: bgSwitch
                    anchors.centerIn: parent
                    text: "后台运行"
                    checked: accounts.backgroundMode
                    onClicked: accounts.setBackgroundMode(checked)
                }
            }
            Item { Layout.fillWidth: true }
            UiText {
                // 这句是说明文字，长了就省略，别让它把整行（以及整个
                // ColumnLayout）撑得比窗口还宽 —— 那样右边的按钮会全被裁掉。
                Layout.maximumWidth: 380
                Layout.fillWidth: true
                text: accounts.backgroundMode
                      ? "后台模式：登录时浏览器窗口可见（过验证码），登录成功后自动隐藏，进度写日志"
                      : "账号密码各自填；模型、接口、阈值在「公共配置」里统一设置"
                color: Theme.muted; font.pixelSize: 12
                horizontalAlignment: Text.AlignRight
            }
        }

        PromoBar {
            Layout.fillWidth: true
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.fillHeight: true
            radius: 12
            color: Theme.surface
            border.color: Theme.subtleLine
            clip: true

            ScrollView {
                anchors.fill: parent
                anchors.margins: 1
                clip: true
                ScrollBar.horizontal.policy: ScrollBar.AlwaysOff

                ListView {
                    id: accountList
                    model: accounts.rows
                    spacing: 0
                    boundsBehavior: Flickable.StopAtBounds

                    delegate: Item {
                        id: rowItem
                        required property string accountId
                        required property string label
                        required property string username
                        required property bool configured
                        required property bool credentials
                        required property string status
                        required property bool running
                        required property string detail
                        required property string progress
                        required property real progressRatio
                        required property bool hasProgress
                        width: accountList.width
                        // 后台模式看得见进度时行高抬高一点，多一行进度
                        implicitHeight: rowItem.running && rowItem.progress !== "" ? 106 : 84

                        Rectangle {
                            anchors.fill: parent
                            anchors.leftMargin: 14; anchors.rightMargin: 14
                            anchors.topMargin: 6; anchors.bottomMargin: 6
                            radius: 9
                            color: rowHover.hovered ? Theme.hover : Theme.raised
                            border.color: Theme.subtleLine
                        }

                        HoverHandler { id: rowHover }

                        RowLayout {
                            anchors.fill: parent
                            anchors.leftMargin: 28; anchors.rightMargin: 26
                            spacing: 14

                            Rectangle {
                                Layout.preferredWidth: 10; Layout.preferredHeight: 10
                                radius: 5
                                color: rowItem.running
                                       ? (rowItem.status === "启动中" ? Theme.warning : Theme.success)
                                       : rowItem.status === "异常退出" ? Theme.error : Theme.track
                            }

                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 3
                                RowLayout {
                                    spacing: 10
                                    UiText {
                                        text: rowItem.label
                                        font.pixelSize: 15; font.weight: Font.DemiBold
                                    }
                                    Rectangle {
                                        visible: !rowItem.configured
                                        implicitWidth: badgeText.implicitWidth + 16; implicitHeight: 20; radius: 5
                                        color: Theme.surface; border.color: Theme.line
                                        UiText {
                                            id: badgeText
                                            anchors.centerIn: parent
                                            text: rowItem.credentials ? "缺公共配置" : "缺账号密码"
                                            color: Theme.warning; font.pixelSize: 11
                                        }
                                    }
                                }
                                UiText {
                                    text: rowItem.username + "　·　" + rowItem.status
                                          + (rowItem.detail ? "　·　" + rowItem.detail : "")
                                    color: Theme.muted; font.pixelSize: 12
                                }
                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: 10
                                    visible: rowItem.running && rowItem.progress !== ""
                                    UiText {
                                        objectName: "progress_" + rowItem.accountId
                                        text: rowItem.progress
                                        color: Theme.accent
                                        font.pixelSize: 12
                                        Layout.fillWidth: true
                                    }
                                    UiText {
                                        visible: rowItem.hasProgress
                                        text: Math.round(rowItem.progressRatio * 100) + "%"
                                        color: Theme.accent
                                        font.pixelSize: 12
                                    }
                                    ProgressTrack {
                                        visible: rowItem.hasProgress
                                        Layout.preferredWidth: 120
                                        value: rowItem.progressRatio
                                    }
                                    UiText {
                                        text: "看日志"
                                        color: Theme.muted
                                        font.pixelSize: 12
                                        font.underline: progressHover.hovered
                                    }
                                    HoverHandler { id: progressHover; cursorShape: Qt.PointingHandCursor }
                                    TapHandler {
                                        onTapped: accounts.openLogFolder(rowItem.accountId)
                                    }
                                }
                            }

                            ActionButton {
                                text: "账号密码"; iconName: "page"; enabled: !rowItem.running
                                onClicked: accounts.openConfig(rowItem.accountId)
                            }
                            ActionButton {
                                text: "首次登录"; enabled: !rowItem.running
                                hint: "以前台方式跑一次，手动过验证码；登录态会留给后台模式复用"
                                onClicked: accounts.loginOnce(rowItem.accountId)
                            }
                            ActionButton {
                                text: "改名"; enabled: !rowItem.running
                                onClicked: {
                                    window.renamingId = rowItem.accountId
                                    renameField.text = rowItem.label
                                    renameDialog.open()
                                }
                            }
                            ActionButton {
                                text: rowItem.running ? "停止" : "启动"
                                iconName: rowItem.running ? "stop" : "play"
                                destructive: rowItem.running
                                primary: !rowItem.running
                                onClicked: rowItem.running
                                           ? accounts.stopAccount(rowItem.accountId)
                                           : accounts.startAccount(rowItem.accountId)
                            }
                            ActionButton {
                                text: "删除"; destructive: true; enabled: !rowItem.running; quiet: true
                                onClicked: {
                                    window.confirmDeleteId = rowItem.accountId
                                    deleteDialog.open()
                                }
                            }
                        }
                    }
                }
            }

            ColumnLayout {
                anchors.centerIn: parent
                spacing: 12
                visible: accounts.accountCount === 0
                UiText { text: "还没有账号"; color: Theme.muted; font.pixelSize: 15; Layout.alignment: Qt.AlignHCenter }
                ActionButton {
                    text: "新增第一个账号"; iconName: "account"; primary: true
                    Layout.alignment: Qt.AlignHCenter
                    onClicked: accounts.addAccount("")
                }
            }
        }
    }

    Dialog {
        id: renameDialog
        title: "重命名账号"
        modal: true
        anchors.centerIn: parent
        width: 380
        standardButtons: Dialog.Ok | Dialog.Cancel
        background: Rectangle { radius: 12; color: Theme.surface; border.color: Theme.line }
        onAccepted: accounts.renameAccount(window.renamingId, renameField.text)
        contentItem: TextField {
            id: renameField
            implicitHeight: 40
            color: Theme.ink
            font.family: Theme.fontFamily; font.pixelSize: 14
            background: Rectangle { radius: 7; color: Theme.canvas; border.color: Theme.line }
        }
    }

    Dialog {
        id: deleteDialog
        title: "删除账号"
        modal: true
        anchors.centerIn: parent
        width: 440
        standardButtons: Dialog.Ok | Dialog.Cancel
        background: Rectangle { radius: 12; color: Theme.surface; border.color: Theme.line }
        onAccepted: accounts.removeAccount(window.confirmDeleteId)
        contentItem: UiText {
            width: 400
            text: "会同时删除该账号的登录信息和日志目录，无法恢复。确定删除？"
            color: Theme.secondary; font.pixelSize: 13
            wrapMode: Text.WordWrap
            height: 56
        }
    }
}
