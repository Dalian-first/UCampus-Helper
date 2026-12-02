import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// 底部店铺广告条：横向滚动的商品卡，点一张跳该商品页。
// 商品由 Python 侧（unipus_helper/promo.py）拉好塞进 accounts.promos，
// 这里只负责画；拉不到就是空数组，整条自动隐藏，不占地方。
Item {
    id: bar
    property var items: accounts.promos
    implicitHeight: visible ? 108 : 0
    visible: items.length > 0
    Accessible.name: "店铺推荐"

    Rectangle {
        anchors.fill: parent
        radius: 12
        color: Theme.surface
        border.color: Theme.subtleLine
        clip: true

        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: 14; anchors.rightMargin: 14
            anchors.topMargin: 10; anchors.bottomMargin: 10
            spacing: 12

            ColumnLayout {
                Layout.preferredWidth: 92
                spacing: 4
                UiText { text: "小店推荐"; font.pixelSize: 13; font.weight: Font.DemiBold }
                UiText {
                    text: "点商品开网页"
                    color: Theme.muted; font.pixelSize: 11
                }
                Item { Layout.fillHeight: true }
            }

            Item {
                // ListView 的 implicitWidth 等于全部卡片的总宽（十张就两千多像素），
                // 直接放进 RowLayout 会把它一路顶出去，把右边的「逛店铺」挤出窗口。
                // 套一层 width 明确的 Item，再把 ListView 锚进去就老实了。
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.minimumWidth: 0
                clip: true

                ListView {
                    id: strip
                    anchors.fill: parent
                    orientation: ListView.Horizontal
                    clip: true
                    spacing: 10
                    boundsBehavior: Flickable.StopAtBounds
                    model: bar.items

                    delegate: Rectangle {
                        id: card
                        required property var modelData
                        width: 216
                        height: strip.height
                        radius: 9
                        color: cardHover.hovered ? Theme.hover : Theme.raised
                        border.color: Theme.subtleLine
                        opacity: modelData.soldOut ? 0.55 : 1

                        HoverHandler { id: cardHover; cursorShape: Qt.PointingHandCursor }
                        TapHandler { onTapped: accounts.openExternal(card.modelData.link) }

                        RowLayout {
                            anchors.fill: parent
                            anchors.margins: 8
                            spacing: 9

                            Rectangle {
                                Layout.preferredWidth: 52; Layout.preferredHeight: 52
                                radius: 7
                                color: Theme.canvas
                                clip: true
                                Image {
                                    anchors.fill: parent
                                    asynchronous: true
                                    cache: true
                                    fillMode: Image.PreserveAspectCrop
                                    source: card.modelData.cover
                                }
                            }

                            ColumnLayout {
                                Layout.fillWidth: true
                                Layout.minimumWidth: 0
                                spacing: 3
                                UiText {
                                    Layout.fillWidth: true
                                    text: card.modelData.title
                                    font.pixelSize: 12
                                    font.weight: Font.Medium
                                    maximumLineCount: 2
                                    wrapMode: Text.WordWrap
                                    elide: Text.ElideRight
                                }
                                UiText {
                                    text: "¥" + card.modelData.price
                                          + "　已售 " + card.modelData.sold
                                    color: Theme.warning
                                    font.pixelSize: 11
                                }
                                UiText {
                                    text: card.modelData.soldOut ? "已售罄" : card.modelData.stock
                                    color: card.modelData.soldOut ? Theme.error : Theme.muted
                                    font.pixelSize: 11
                                }
                            }
                        }
                    }
                }
            }

            ActionButton {
                text: "逛店铺"
                hint: "在浏览器里打开 dalilong.top"
                onClicked: accounts.openExternal("https://dalilong.top")
            }
        }
    }
}
