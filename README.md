# tuner-notes

他にも色々なチューナーを送っていただければ、こちらで検証して新しいものを作ります。対応機種を増やしたいので、未解析のチューナーの情報提供も歓迎です。送る際は、まずIssueを作ってください。

日本のテレビチューナー（主にUSB接続・ISDB-T/S/C）の解析メモ置き場です。実機確認・静的解析・公開情報調査で分かったことを、**確定／推定／未確定**を区別して記録します。

## 方針

- 目標は、MULTI2暗号化がかかったままの放送TSを取り出し、カード処理はホスト側の正規カードリーダーで行う構成です。
- 鍵抽出・復号回避・復号済みTSを出す経路は扱いません。
- 純正ドライバ展開物・純正ファームウェア・キャプチャ・シリアル番号・TS・CFWバイナリは含めません。
- 価格や出品情報は時点依存のため、原則として記録しません。

## 機種メモ

| 機種 | 状態 | メモ |
|---|---|---|
| I-O DATA GV-MVP/FZ2 | 実機動作確認済み | [models/gv-mvp-fz2.md](models/gv-mvp-fz2.md) |
| I-O DATA GV-MC7/HZ3 | 静的解析済み・実機未確認 | [hz3/analysis.md](hz3/analysis.md) |
| I-O DATA GV-MVP/XZ2 | 公開情報・搭載チップ確認 | [models/gv-mvp-xz2.md](models/gv-mvp-xz2.md) |
| MyGica S270 | 実機運用中 | [models/mygica-s270.md](models/mygica-s270.md) |
| J:COM LINK XA401 | 公開情報調査 | [models/xa401.md](models/xa401.md) |
| ISDB-C対応USBチューナー | 調査メモ | [models/isdb-c-usb.md](models/isdb-c-usb.md) |
| mAgicVISION対応機種 | 調査メモ | [models/magicvision.md](models/magicvision.md) |

関連: FZ2向け実装は [toromame8373/selene-fz2](https://github.com/toromame8373/selene-fz2) にあります。

## 情報提供のお願い

未解析チューナーの型番、USB ID（`lsusb` 出力）、基板写真、ドライバのファイル名・バージョンなどをIssueで教えてください。シリアル番号や鍵素材は送らないでください。

## ライセンス

MIT（[LICENSE](LICENSE)）
