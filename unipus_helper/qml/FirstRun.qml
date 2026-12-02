import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ApplicationWindow {
    id: window
    objectName: "firstRunWindow"
    title: "UCampus helper 首次配置"
    width: 760; height: 880
    minimumWidth: 560; minimumHeight: 520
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
        let shared = {"debug_mode": debugCheck.checked, "screenshot": screenshotCheck.checked}
        for (let i = 0; i < fields.count; ++i) {
            let row = fields.itemAt(i)
            shared[row.fieldKey] = row.value
        }
        // 只存公共配置；公共配置存成功后由下面 sharedConfig.onSaved 接着存登录信息
        sharedConfig.save(shared)
    }
    onClosing: function(close) { window.editorClosing(); close.accepted = true }
    Connections {
        target: sharedConfig
        function onSaved(message, ok) {
            window.notice = message; window.noticeOk = ok
            if (!ok) return
            // 公共配置存好后继续保存登录信息；都成功再关窗
            let values = {"username": userInput.text, "password": passInput.text,
                          "token_full": tokenInput.text}
            if ((values.username && values.password) || values.token_full)
                accountConfig.save(values)
            else
                window.close()
        }
    }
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
        spacing: 16

        ColumnLayout {
            Layout.fillWidth: true
            spacing: 5
            UiText { text: "首次配置"; font.pixelSize: 24; font.weight: Font.DemiBold }
            UiText {
                text: "登录信息只有这个账号有；下面的模型与接口设置是公共配置，所有账号共用一份"
                color: Theme.muted; font.pixelSize: 12
                wrapMode: Text.WordWrap; Layout.fillWidth: true
            }
        }

        Rectangle {
            Layout.fillWidth: true
            implicitHeight: loginForm.implicitHeight + 32
            radius: 10; color: Theme.surface; border.color: Theme.subtleLine
            ColumnLayout {
                id: loginForm
                anchors.fill: parent; anchors.margins: 16
                spacing: 10
                UiText { text: "登录信息"; font.pixelSize: 15; font.weight: Font.DemiBold }
                RowLayout {
                    Layout.fillWidth: true; spacing: 14
                    UiText { Layout.preferredWidth: 92; text: "账号 *"; color: Theme.secondary; font.pixelSize: 13 }
                    TextField {
                        id: userInput; objectName: "field_username"
                        Layout.fillWidth: true; implicitHeight: 36
                        text: accountConfig.values.username || ""
                        placeholderText: "U校园AI版账号"; placeholderTextColor: Theme.muted
                        color: Theme.ink; selectionColor: Theme.accentFill
                        font.family: Theme.fontFamily; font.pixelSize: 14
                        background: Rectangle { radius: 7; color: Theme.canvas; border.color: userInput.activeFocus ? Theme.accent : Theme.line }
                    }
                }
                RowLayout {
                    Layout.fillWidth: true; spacing: 14
                    UiText { Layout.preferredWidth: 92; text: "密码 *"; color: Theme.secondary; font.pixelSize: 13 }
                    TextField {
                        id: passInput; objectName: "field_password"
                        Layout.fillWidth: true; implicitHeight: 36
                        text: accountConfig.values.password || ""
                        echoMode: TextInput.Password
                        placeholderText: "U校园AI版密码"; placeholderTextColor: Theme.muted
                        color: Theme.ink; selectionColor: Theme.accentFill
                        font.family: Theme.fontFamily; font.pixelSize: 14
                        background: Rectangle { radius: 7; color: Theme.canvas; border.color: passInput.activeFocus ? Theme.accent : Theme.line }
                    }
                }
            }
        }

        ScrollView {
            id: scroll
            Layout.fillWidth: true; Layout.fillHeight: true
            clip: true
            contentWidth: availableWidth
            ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
            ColumnLayout {
                width: scroll.availableWidth
                spacing: 12
                Rectangle {
                    Layout.fillWidth: true
                    implicitHeight: sharedForm.implicitHeight + 36
                    radius: 10; color: Theme.surface; border.color: Theme.subtleLine
                    ColumnLayout {
                        id: sharedForm
                        anchors.fill: parent; anchors.margins: 18
                        spacing: 12
                        UiText { text: "公共配置（所有账号共用）"; font.pixelSize: 15; font.weight: Font.DemiBold }
                        Repeater {
                            id: fields
                            model: [
                                { key: "api_key", label: "API Key *", hint: "输入 API Key", secret: true },
                                { key: "base_url", label: "API 地址 *", hint: "兼容 OpenAI 的接口地址", secret: false },
                                { key: "model", label: "模型名称 *", hint: "输入模型名称", secret: false },
                                { key: "max_tokens", label: "最大 Token 数", hint: "32768", secret: false },
                                { key: "temperature", label: "温度（0–2）", hint: "0.3", secret: false },
                                { key: "record_score_threshold", label: "录音、朗读达标分", hint: "70（0–100）", secret: false },
                                { key: "score_threshold", label: "其余题型达标分", hint: "80（0–100）", secret: false },
                                { key: "browser", label: "浏览器", hint: "edge（默认）/ chrome", secret: false }
                            ]
                            delegate: RowLayout {
                                required property var modelData
                                property string fieldKey: modelData.key
                                property alias value: input.text
                                Layout.fillWidth: true
                                spacing: 14
                                UiText { Layout.preferredWidth: 150; text: modelData.label; color: Theme.secondary; font.pixelSize: 13 }
                                TextField {
                                    id: input
                                    objectName: "field_" + modelData.key
                                    Layout.fillWidth: true; implicitHeight: 36
                                    text: sharedConfig.values[modelData.key] == null ? "" : String(sharedConfig.values[modelData.key])
                                    echoMode: modelData.secret ? TextInput.Password : TextInput.Normal
                                    placeholderText: modelData.hint; placeholderTextColor: Theme.muted
                                    color: Theme.ink; selectionColor: Theme.accentFill
                                    font.family: Theme.fontFamily; font.pixelSize: 13
                                    background: Rectangle { radius: 7; color: Theme.canvas; border.color: input.activeFocus ? Theme.accent : Theme.line }
                                }
                            }
                        }
                        UiCheck { id: screenshotCheck; text: "题目截图发给模型（需支持识图）"; checked: !!sharedConfig.values.screenshot; Layout.fillWidth: true }
                        UiCheck { id: debugCheck; text: "开启调试输出"; checked: !!sharedConfig.values.debug_mode; Layout.fillWidth: true }
                    }
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            UiText { text: window.notice; color: window.noticeOk ? Theme.success : Theme.error; Layout.fillWidth: true; font.pixelSize: 13; wrapMode: Text.WordWrap }
            ActionButton { objectName: "saveButton"; text: "保存并开始"; primary: true; onClicked: window.saveSettings() }
        }
    }
}
