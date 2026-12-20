# GV-MC7/HZ3 実機確認スクリプト (probe)

実機が来たらすぐ試せる確認用。範囲は**記述子・unit・DFU 形式の確認まで**。
DFU 転送そのもの、TS 受信・復号・鍵関連、本体カード初期化、APDU 中継は
実装していない。内蔵 miniB-CAS リーダーをホスト側 (Raspberry Pi) から
カードリーダーとして見えるようにする下調べとして、物理カード前提で
カード有無と ATR 取得可否の応答観察だけを行う。

## ファイル

| ファイル | 内容 |
|---|---|
| `hz3_probe.py` | 本体 (Python 3、USB 経路のみ pyusb 必須) |
| `test_hz3_probe.py` | 実機なしテスト (合成データ + recgvmvp テストベクタ照合) |
| `test-results.txt` | テスト実行結果 (34 件 OK) |

## 準備

```bash
pip install pyusb   # + libusb (Debian/Raspberry Pi OS: sudo apt install libusb-1.0-0)
```

権限: root で実行するか、udev ルールで `04bb:052f` へのアクセスを許可する。
ファームウェア形式確認 (`--fw`) とテストは pyusb なしで動く。

## 使い方

```bash
cd ~/workspace/hz3-analysis/probe

# 1. まず記述子だけ (claim しない、状態を変えない)
python3 hz3_probe.py --json-out cold.json

# 2. ウォーム状態らしいことを確認してから unit 0 を読む (読み取り専用 GET のみ)
python3 hz3_probe.py --unit0 --json-out warm.json --raw-out unit0.bin

# 3. カード関連の応答観察 (任意。挿入時/未挿入時の両方で取って比較)
python3 hz3_probe.py --card-probe --json-out card.json
# 状態変化・イベント消費の可能性がある試行は明示 opt-in
python3 hz3_probe.py --card-probe --card-info-set --card-event --json-out card2.json

# 4. ファームウェア .bin の形式確認 (USB 不要、転送はしない)
python3 hz3_probe.py --fw /path/to/NXP7164F_052F04BB.bin
```

オプション: `--iface` (既定 0)、`--ep-out` / `--ep-in` (既定は記述子から
bulk OUT / interrupt IN を自動選択、無ければ recgvmvp 前例の 0x01/0x81)、
`--timeout-ms` (既定 1000)、`--detach` (カーネルドライバが付いている場合に
切り離す。既定では切り離さずエラーで止まる)。

## 何が見えるか

- **USB 記述子**: VID/PID (`04bb:052f`)、bcdUSB/bcdDevice、クラス、
  全設定・インタフェース (クラス/サブクラス/プロトコル)・エンドポイント
  (方向/種別/wMaxPacketSize/bInterval)、文字列 index 1/2/3/0x20 と
  iManufacturer/iProduct/iSerialNumber。
- **文字列 0x20 の版数**: 先頭2文字 = support mask、次8文字 = 32bit 版数
  (純正ドライバ方式)。`0x21d12` なら `7.8.18.2` と分解表示する。
- **コールド/ウォーム判定材料**: DFU インタフェース有無、iProduct の
  DFU/Boot 文字列、文字列 0x20 の `01` 始まり、bcdDevice を並べ、
  `cold/dfu-like` / `warm-like` 等の推定と理由を出す。HZ 前例では DFU 中でも
  bcdDevice=0x0100 だったため、bcd 単独では判定しない。
  **コールド直後とウォーム後の両方で `--json-out` を取って比べるのが本命。**
- **unit 0** (`--unit0`): recgvmvp 形式 (11 バイトヘッダ + 最大 256 バイト分割、
  flags 0x02/継続 0x10) で読み取り専用 GET のみ送る。
  - sel 9: FW 版数 (4 バイト)、sel 8: FW 状態 (32 バイト)
  - sel 1: `GET_LEN` (size=4) で長さを取り、`GET_CUR` でデスクリプタ本体を読む
    (HZ 実機では 400 バイト)。生データの hexdump と、TunerID
    (0x8b/0x8c/0x8d)・devicetype (0x40/0x100) の出現位置スキャンを出す。
    レコード形式は断定せず、出現位置の列挙に留める。
  - 送る前に溜まった通知は読み捨てて記録する (gvmvp-probe と同じ)。
- **カード関連** (`--card-probe`、有無だけなら `--card-status`):
  内蔵 miniB-CAS リーダーをホスト側カードリーダーとして使うための下調べ。
  - sel 0x1f `GetCardStatus` (4 バイト、形式上 SET_CUR): カード有無。
    1=挿入/0=未挿入は VZ/HZ 前例で、HZ3 では未確定。
  - sel 0x1e `GetCardInfo` (262 バイト): まず GET_CUR の読み取り形式で試す。
    `--card-info-set` 指定時のみ純正/recgvmvp と同じ SET_CUR 形式 (ゼロ埋め)
    でも試す (状態を変える可能性あり)。
  - sel 0x20 `GetEvent` (540 バイト): `--card-event` 指定時のみ 1 回。
    イベントを消費する可能性あり。
  - 各応答は生 hex に加え、非ゼロ範囲・文字列・ATR 候補
    (ISO/IEC 7816 ATR として長さ/TCK まで検証する汎用走査) で要約する。
    ATR がどの応答に含まれるか、そもそも取れるかは実機で確定する。
  - APDU 中継 (sel 0x22)、CompleteEvent (sel 0x21)、カード初期化列は送らない。
- **ファームウェア形式** (`--fw`): コンテナヘッダ、stage1 (ブートローダ) /
  stage2 (メイン) のヘッダ・BSL 範囲・本体範囲・トレーラ、
  暗号文に対するバイト和チェックサム検証、BSL 平文の文字列と VID/PID 出現位置、
  無加工転送範囲と DFU チャンク計画 (0x1000 単位のブロック数) を表示する。
  既知の HZ3 値 (サイズ 1,107,792 / SHA-256 / 版 0x21d12) との不一致は
  警告として出し、形式エラーとは分ける。本体の復号はしない。

## テスト (実機なしで検証済み)

```bash
python3 -m unittest -v test_hz3_probe
```

34 件 OK (`test-results.txt`)。内容:

- メッセージ組み立て: recgvmvp `message_test.go` のテストベクタと完全一致、
  400 バイト要求の 256+144 分割、継続応答の再構成、不一致フレーム読み飛ばし、
  エラーフラグ、長さ不一致/過大/短小の拒否。
- 版数文字列・分解、コールド/ウォーム分類 (VZ 型・HZ 型 DFU・ウォーム)、
  文字列記述子パース。
- ファームウェアパーサ: HZ3 と同形式の合成データで範囲・チェックサム・BSL・
  DFU 計画を検証、1 バイト改変でチェックサム不一致を検出、切り詰め検出、
  recgvmvp `firmware_test.go` 合成バッファとの長さ式一致。

## 実機でしか分からない点

- コールド列挙の実物: bcdDevice、iProduct 文字列、インタフェース構成
  (DFU インタフェースの有無・クラス)、エンドポイント番号。
  HZ3 が VZ 型 (bcd で判定可) か HZ 型 (bcd=0x0100 のまま DFU) か。
- 文字列 0x20 の実値 (コールド/ウォーム両方)。support mask の bit3
  (ブートローダ先行転送の要否) はここで決まる。
- unit 0 デスクリプタの実長とレコード形式。unit 一覧、devicetype、
  TunerID (0x8c/0x8d のどちらか) がここで確定する想定。
- メッセージ用エンドポイントが IF0 の bulk OUT / interrupt IN で合っているか
  (記述子から自動選択するが、応答が返るかは実機確認)。
- unit 9 が存在するか、カード挿入時/未挿入時で sel 0x1f/0x1e/0x20 が
  何を返すか。ATR が応答に含まれるか (含まれない場合、ホスト側
  カードリーダー化には別の取得経路が要る)。
- DFU 転送が recgvmvp 方式 (制御転送で長さ + bulk OUT 0x03、最終チャンク
  4096 ゼロ埋め) で通るか。本スクリプトは転送しないので、形式確認の次段階。
- GPIO 値による MJ110/MJ111 判別、フロントエンド初期化値 (本スクリプトの範囲外。
  初期化前 I2CRead は HZ でロック前例があるため意図的に触らない)。
