import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ApplicationWindow {
    id: window
    objectName: "sharedConfigWindow"
    title: "公共配置 · 所有账号共用"
    width: 760; height: 820
    minimumWidth: 560; minimumHeight: 480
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
    property string probeText: ""
    property bool probeOk: false
    property bool probeFail: false
    property bool probing: false
    signal editorClosing()

    function collectValues() {
        let values = {"debug_mode": debugCheck.checked, "screenshot": screenshotCheck.checked,
                      "headless": headlessCheck.checked, "auto_start": autoStartCheck.checked,
                      "course_url": courseUrlField.text}
        for (let i = 0; i < fields.count; ++i) {
            let row = fields.itemAt(i)
            values[row.fieldKey] = row.value
        }
        return values
    }
    function saveSettings() {
        sharedConfig.save(collectValues())
    }
    function testConnection() {
        let values = collectValues()
        window.probing = true
        window.probeText = "正在测试…"
        window.probeOk = false
        window.probeFail = false
        let result = sharedConfig.testConnection(values["api_key"] || "",
                                                 values["base_url"] || "",
                                                 values["model"] || "")
        window.probing = false
        window.probeText = result["status"] || "没有返回结果"
        window.probeOk = !!result["ok"]
        window.probeFail = !result["ok"]
    }
    onClosing: function(close) { window.editorClosing(); close.accepted = true }
    Connections {
        target: sharedConfig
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
            UiText { text: "公共配置"; font.pixelSize: 24; font.weight: Font.DemiBold }
            UiText {
                text: "这里的设置所有账号共用一份，保存后立即写入每个账号；账号密码在各自行里单独填"
                color: Theme.muted; font.pixelSize: 12
                wrapMode: Text.WordWrap; Layout.fillWidth: true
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
                spacing: 16

                Rectangle {
                    Layout.fillWidth: true
                    implicitHeight: form.implicitHeight + 40
                    radius: 10; color: Theme.surface
                    border.color: Theme.subtleLine
                    ColumnLayout {
                        id: form
                        anchors.fill: parent; anchors.margins: 20
                        spacing: 14
                        UiText { text: "模型与接口"; font.pixelSize: 16; font.weight: Font.DemiBold }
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
                                { key: "url", label: "登录地址", hint: "U校园登录地址", secret: false },
                                { key: "tts_engine", label: "录音题 TTS 引擎", hint: "auto / edge / sapi / off", secret: false },
                                { key: "tts_voice", label: "TTS 音色", hint: "留空使用默认英语音色", secret: false },
                                { key: "tts_proxy", label: "TTS 代理", hint: "可选，例如 http://127.0.0.1:7890", secret: false },
                                { key: "browser", label: "浏览器", hint: "edge（默认）/ chrome", secret: false }
                            ]
                            delegate: RowLayout {
                                required property var modelData
                                property string fieldKey: modelData.key
                                property alias value: input.text
                                Layout.fillWidth: true
                                spacing: 16
                                UiText {
                                    Layout.preferredWidth: 150
                                    text: modelData.label; color: Theme.secondary
                                    font.pixelSize: 13
                                }
                                TextField {
                                    id: input
                                    objectName: "field_" + modelData.key
                                    Layout.fillWidth: true
                                    implicitHeight: 38
                                    text: sharedConfig.values[modelData.key] == null ? "" : String(sharedConfig.values[modelData.key])
                                    echoMode: modelData.secret ? TextInput.Password : TextInput.Normal
                                    placeholderText: modelData.hint
                                    placeholderTextColor: Theme.muted
                                    color: Theme.ink; selectionColor: Theme.accentFill
                                    font.family: Theme.fontFamily; font.pixelSize: 14
                                    Accessible.name: modelData.label
                                    background: Rectangle {
                                        radius: 7; color: Theme.canvas
                                        border.color: input.activeFocus ? Theme.accent : Theme.line
                                    }
                                }
                            }
                        }
                        RowLayout {
                            Layout.fillWidth: true; spacing: 16
                            UiText { Layout.preferredWidth: 150; text: "调试模式"; color: Theme.secondary; font.pixelSize: 13 }
                            UiCheck { id: debugCheck; objectName: "field_debug_mode"; text: "开启调试输出"; checked: !!sharedConfig.values.debug_mode; Layout.fillWidth: true }
                        }
                        RowLayout {
                            Layout.fillWidth: true; spacing: 16
                            UiText { Layout.preferredWidth: 150; text: "识图模式"; color: Theme.secondary; font.pixelSize: 13 }
                            ColumnLayout {
                                Layout.fillWidth: true; spacing: 4
                                UiCheck { id: screenshotCheck; objectName: "field_screenshot"; text: "题目截图发给模型（需支持识图）"; checked: !!sharedConfig.values.screenshot; Layout.fillWidth: true }
                                UiText { text: "开启后发送练习截图，消耗较多 token。依赖图片的口语题需要使用支持识图的模型。"; color: Theme.muted; font.pixelSize: 12; wrapMode: Text.WordWrap; Layout.fillWidth: true }
                            }
                        }
                    }
                }

                Rectangle {
                    Layout.fillWidth: true
                    implicitHeight: bgForm.implicitHeight + 40
                    radius: 10; color: Theme.surface
                    border.color: Theme.subtleLine
                    ColumnLayout {
                        id: bgForm
                        anchors.fill: parent; anchors.margins: 20
                        spacing: 14
                        UiText { text: "后台运行"; font.pixelSize: 16; font.weight: Font.DemiBold }
                        RowLayout {
                            Layout.fillWidth: true; spacing: 16
                            UiText { Layout.preferredWidth: 150; text: "运行方式"; color: Theme.secondary; font.pixelSize: 13 }
                            ColumnLayout {
                                Layout.fillWidth: true; spacing: 4
                                UiCheck {
                                    id: headlessCheck; objectName: "field_headless"
                                    text: "后台运行（不弹工作台；登录后浏览器窗口自动隐藏）"
                                    checked: sharedConfig.values.headless === true
                                    Layout.fillWidth: true
                                }
                                UiText {
                                    text: "开启后每个账号不弹工作台。浏览器窗口只在登录阶段露出来——"
                                          + "图形验证码得有人点，登录一成功就自动收起，之后全程在后台跑，"
                                          + "进度、得分实时写进该账号的日志，面板账号行上能直接看到。"
                                          + "浏览器配置目录固定为 accounts/<账号>/profile，登录一次就能一直复用。"
                                    color: Theme.muted; font.pixelSize: 12
                                    wrapMode: Text.WordWrap; Layout.fillWidth: true
                                }
                            }
                        }
                        RowLayout {
                            Layout.fillWidth: true; spacing: 16
                            UiText { Layout.preferredWidth: 150; text: "课程目录地址"; color: Theme.secondary; font.pixelSize: 13 }
                            TextField {
                                id: courseUrlField
                                objectName: "field_course_url"
                                Layout.fillWidth: true
                                implicitHeight: 38
                                text: sharedConfig.values.course_url || ""
                                placeholderText: "https://ucloud.unipus.cn/app/cmgt/resource-detail/课程ID"
                                placeholderTextColor: Theme.muted
                                color: Theme.ink; selectionColor: Theme.accentFill
                                font.family: Theme.fontFamily; font.pixelSize: 14
                                background: Rectangle {
                                    radius: 7; color: Theme.canvas
                                    border.color: courseUrlField.activeFocus ? Theme.accent : Theme.line
                                }
                            }
                        }
                        RowLayout {
                            Layout.fillWidth: true; spacing: 16
                            UiText { Layout.preferredWidth: 150; text: "自动开始"; color: Theme.secondary; font.pixelSize: 13 }
                            ColumnLayout {
                                Layout.fillWidth: true; spacing: 4
                                UiCheck {
                                    id: autoStartCheck; objectName: "field_auto_start"
                                    text: "后台启动后自动扫描并答题"
                                    checked: sharedConfig.values.auto_start === true
                                    Layout.fillWidth: true
                                }
                                UiText {
                                    text: "关掉后只登录并扫描任务，等你点面板上的「启动」再动手。"
                                    color: Theme.muted; font.pixelSize: 12
                                    wrapMode: Text.WordWrap; Layout.fillWidth: true
                                }
                            }
                        }
                    }
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 3
                UiText {
                    text: window.probeText
                    visible: window.probeText.length > 0
                    color: window.probeOk ? Theme.success : Theme.error
                    font.pixelSize: 12; wrapMode: Text.WordWrap; Layout.fillWidth: true
                }
                UiText {
                    text: window.notice
                    visible: window.notice.length > 0
                    color: window.noticeOk ? Theme.success : Theme.error
                    font.pixelSize: 13; wrapMode: Text.WordWrap; Layout.fillWidth: true
                }
            }
            ActionButton {
                objectName: "testButton"; text: "测试连接"
                enabled: !window.probing
                onClicked: window.testConnection()
            }
            ActionButton { objectName: "saveButton"; text: "保存公共配置"; primary: true; onClicked: window.saveSettings() }
        }
    }
}
