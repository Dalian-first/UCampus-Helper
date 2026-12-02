import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ApplicationWindow {
    id: window
    objectName: "accountConfigWindow"
    title: accountConfig.accountLabel ? "账号登录信息 · " + accountConfig.accountLabel : "账号登录信息"
    width: 620; height: 480
    minimumWidth: 520; minimumHeight: 400
    visible: true
    color: Theme.canvas
    palette.window: Theme.surface
    palette.windowText: Theme.ink
    palette.base: Theme.canvas
    palette.text: Theme.ink
    palette.highlight: Theme.accentFill
    palette.highlightedText: "white"
    property string notice: ""
    property bool noticeOk: true
    signal editorClosing()

    function saveSettings() {
        accountConfig.save({"username": userInput.text,
                            "password": passInput.text,
                            "token_full": tokenInput.text})
    }
    onClosing: function(close) { window.editorClosing(); close.accepted = true }
    Connections {
        target: accountConfig
        function onSaved(message, ok) {
            window.notice = message; window.noticeOk = ok
            if (ok) window.close()
        }
    }
    Shortcut { sequences: [StandardKey.Save]; onActivated: window.saveSettings() }
    Shortcut { sequences: ["Escape", StandardKey.Close]; onActivated: window.close() }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 28
        spacing: 18

        ColumnLayout {
            Layout.fillWidth: true
            spacing: 5
            UiText { text: "登录信息"; font.pixelSize: 24; font.weight: Font.DemiBold }
            UiText {
                text: "只填这个账号的账号密码；模型、接口、阈值等在「公共配置」里统一设置，所有账号共用"
                color: Theme.muted; font.pixelSize: 12
                wrapMode: Text.WordWrap; Layout.fillWidth: true
            }
        }

        Rectangle {
            Layout.fillWidth: true
            implicitHeight: form.implicitHeight + 40
            radius: 10; color: Theme.surface
            border.color: Theme.subtleLine
            ColumnLayout {
                id: form
                anchors.fill: parent; anchors.margins: 20
                spacing: 14

                RowLayout {
                    Layout.fillWidth: true; spacing: 16
                    UiText { Layout.preferredWidth: 96; text: "账号 *"; color: Theme.secondary; font.pixelSize: 13 }
                    TextField {
                        id: userInput
                        objectName: "field_username"
                        Layout.fillWidth: true; implicitHeight: 38
                        text: accountConfig.values.username || ""
                        placeholderText: "U校园AI版账号"
                        placeholderTextColor: Theme.muted
                        color: Theme.ink; selectionColor: Theme.accentFill
                        font.family: Theme.fontFamily; font.pixelSize: 14
                        Accessible.name: "账号"
                        background: Rectangle { radius: 7; color: Theme.canvas; border.color: userInput.activeFocus ? Theme.accent : Theme.line }
                    }
                }
                RowLayout {
                    Layout.fillWidth: true; spacing: 16
                    UiText { Layout.preferredWidth: 96; text: "密码 *"; color: Theme.secondary; font.pixelSize: 13 }
                    TextField {
                        id: passInput
                        objectName: "field_password"
                        Layout.fillWidth: true; implicitHeight: 38
                        text: accountConfig.values.password || ""
                        echoMode: TextInput.Password
                        placeholderText: "U校园AI版密码"
                        placeholderTextColor: Theme.muted
                        color: Theme.ink; selectionColor: Theme.accentFill
                        font.family: Theme.fontFamily; font.pixelSize: 14
                        Accessible.name: "密码"
                        background: Rectangle { radius: 7; color: Theme.canvas; border.color: passInput.activeFocus ? Theme.accent : Theme.line }
                    }
                }
                RowLayout {
                    Layout.fillWidth: true; Layout.alignment: Qt.AlignTop; spacing: 16
                    UiText { Layout.preferredWidth: 96; Layout.topMargin: 8; text: "Token"; color: Theme.secondary; font.pixelSize: 13 }
                    ScrollView {
                        Layout.fillWidth: true; Layout.preferredHeight: 96
                        clip: true
                        background: Rectangle { radius: 7; color: Theme.canvas; border.color: tokenInput.activeFocus ? Theme.accent : Theme.line }
                        TextArea {
                            id: tokenInput
                            objectName: "field_token_full"
                            text: accountConfig.values.token_full || ""
                            placeholderText: "可选。留空就用账号密码登录；也可粘贴 __token 或 5.0 Authorization"
                            placeholderTextColor: Theme.muted
                            color: Theme.ink; selectionColor: Theme.accentFill
                            font.family: Theme.fontFamily; font.pixelSize: 13
                            wrapMode: TextEdit.Wrap
                            Accessible.name: "Token"
                        }
                    }
                }
            }
        }

        UiText {
            Layout.fillWidth: true
            text: "填了 Token 时可以先不填账号密码"
            color: Theme.muted; font.pixelSize: 12
        }

        Item { Layout.fillHeight: true }

        RowLayout {
            Layout.fillWidth: true
            UiText { text: window.notice; color: window.noticeOk ? Theme.success : Theme.error; Layout.fillWidth: true; font.pixelSize: 13; wrapMode: Text.WordWrap }
            ActionButton { objectName: "saveButton"; text: "保存"; primary: true; onClicked: window.saveSettings() }
        }
    }
}
