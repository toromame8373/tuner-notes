# I-O DATA GV-MC7/HZ3

静的解析メモ一式。対象バイナリは実行していない。純正バイナリは含めない。

- [analysis.md](analysis.md) — サポートソフト静的解析レポート（結論・確定/推定/未確定）
- [encrypted-ts-path.md](encrypted-ts-path.md) — 暗号化TS経路の評価
- [device-table.md](device-table.md) — recgvmvp形式の機種テーブル案
- [internal-card-reader.md](internal-card-reader.md) — 内蔵miniB-CASリーダーの仮想CCID化評価
- [custom-firmware.md](custom-firmware.md) — SAA7164向け自作ファームウェアの実現可能性
- [probe/](probe/README.md) — 実機確認スクリプト（未実施）

要点: ブリッジはNXP SAA7164 USB版で確定、フロントエンドはSony SMT-MJ110/111系と推定。本体カードなしで暗号化TSが素通しされるかは実機確認必須。内蔵リーダーの仮想CCID化と自作ファームウェアはどちらも現実的でない見込み。
