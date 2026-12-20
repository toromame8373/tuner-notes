# GV-MC7/HZ3 サポートソフト Ver.1.08 静的解析レポート

対象: `gvmc7hz3_108.exe`（124,306,055バイト、InstallShield自己展開形式）を7zで展開した168ファイル。
**対象バイナリは一切実行していない。** 純正ファームウェア・ドライバのバイナリは本レポートに含めない。

## 結論

GV-MC7/HZ3（USB `04bb:052f`）は、ブリッジ **NXP SAA7164 USB版**、フロントエンド **Sony SMT-MJ110/111系**（MJ111の可能性が高いが実機GPIO値なしに確定不可）の地デジ専用チューナー。
前世代HZ/VZ向け [waya0125/recgvmvp](https://github.com/waya0125/recgvmvp) の共通層（SAA7164制御・DFU・IVDRM・カード・TS受信）が流用できる見込みが高く、HZ3対応の本体はフロントエンド初期化値の差し替えである。

重要な前提: recgvmvpの出力は「MULTI2暗号化のままの生TS」ではなく、本体B-CASで復号済み＋USB区間IVDRM（AES-128-CBC）復号済みの平文TSである。

## 1. 展開物の全ファイルと役割（確定）

168ファイル。ルート3、Driver 16（Win7_32/64各8）、AutoInstall 26（x86/x64各13、うち各8はDriverとMD5一致の複製）、DeviceMetadata 2、Manual.chm 1、Plugin/Burning 109（うちDirectX/VC前提81）、Plugin/DMS 9、Plugin/Hardware 2。

| 区分 | 主なファイル | 役割 |
|---|---|---|
| ドライバ | `PhilMAS64_052F04BB.sys` / `PhilMAS_052F04BB.sys` | 本体カーネルドライバ（BDA/KS、XOR 0x5A難読化） |
| ファームウェア | `NXP7164F_052F04BB.bin`（1,107,792B） | SAA7164投入用、4箇所に同一物 |
| INF/cat | `PhilMASx64_052F04BB.inf`（7.8.18.2） | HWID `Usb\vid_04BB&pid_052F` のみ、WHQL署名 |
| DLL | `NXPMV64.dll` | NXP Macrovision Plugin（アナログコピー保護、HZ3では未使用と推定） |
| DLL | `EncPropPage64.dll` | MPEGエンコーダ設定ページ（同上、未使用と推定） |
| インストーラ | `Gvmc7hz3.exe`、AutoInstall一式 | IOOCIワンクリックインストーラ、KB975053必須警告 |
| 補助制御 | Plugin/Hardware `setup.msi` | ioMceDeviceSetting一式（後述） |
| ダビング | Plugin/Burning | DDR Move（Corel/Ulead系）、DirectX再頒布 |
| その他 | Plugin/DMS、Manual.chm、Readme.txt | DTCP更新用、マニュアル |

INFにはチューナー種別等のパラメータもBDAインターフェース登録もなく、構成はsys/bin側固定と推定。sys+FW binは `system32\drivers`、両DLLは `system32` へ配置。

Plugin/Hardware（ioMceDeviceSetting）にはチューナー補助制御の実体がある:
- `ioMceDeviceAccess.dll`: BDAフィルタ名 "7164 BDA Main Device" / "7164 BDA ISDBT Tuner" / "7164 BDA ISDBS Tuner"、GPIO制御
- `Nxp716xDiag64.dll`: NXP Japan製、nxpRead/WriteI2C、nxpRead/WriteGPIO、nxpBCasCallback/nxpBCasInformation等11エクスポート
- `ioMceEmmMail.dll`: TVメール（EMM）処理

Readme/マニュアル要点: CATVトランスモジュレーション非対応（パススルーのみ）、同時使用4枚まで、録画再生は録画時の本製品+PC必須、HDCP/COPP必須。

## 2. ドライバsys解析（確定中心）

Ghidra/radare2は未導入のため、strings全量＋objdump逆アセンブル＋参照追跡で解析した。

- **XOR**: 64/32bitともファイル全体（証明書オーバーレイ含む）が単一バイトXOR `0x5A`。復号後PEチェックサムが格納値と一致（x64 `0x00137319`）。
- **PE**: x64はPE32+、Exportなし、インポート122件（ntoskrnl 86、ks.sys 27、BdaSup 7、USBD 1）。URBはIRP IOCTL `0x220003`。PDBパスに `191_pbda_rmp\misshudson`（開発コードネームMiss Hudson、PBDA=RMP系）。
- **文字列**: 実文字列429件。主要クラス `CMissHudsonDeviceUsb` / `UsbMessage` / `UsbDataStream` / `CDfuDevice` / `CTUNERID_8x_SONYLJxxx` / `ChannelDecoder_SonyLJxxx`。`MULTI2`・`B-CAS`・encrypt/decrypt等の明示文字列なし。`CLDRM Filter` とPBDA変数（`ISDB BCAS Id`、`PBDA Version`=`1.3`）あり。
- **USB転送**: エンドポイントはディスクリプタから動的選択、bulk×3・interrupt×3のみで**isochronous未使用確定**。IF0=Interrupt IN＋Bulk OUT（メッセージ、267B×16）、IF1=Interrupt IN（HW割り込み、4B×8）、IF2以降=Bulk IN（TS、最大64,000B、プール6個）。
- **コマンド体系**: `SendCommand`（RVA `0x47484`）はUVC風リクエスト（SET_CUR=`0x01`、GET_CUR=`0x81`、GET_LEN=`0x85`等）＋ユニット＋セレクタ。11バイトヘッダ＋最大256バイトペイロード、分割転送・トランザクションID対応。ストリーム制御はsel 3（Acquire=1/Run=3/Pause=2/Stop=0）。
- **ファームウェア投入**: バージョンはUSB文字列index `0x20` から取得。ファイルは `\SystemRoot\System32\drivers\NXP7164F_%4.4x%4.4x.bin`→旧形式 `NXP7164F.bin` の順。版数一致なら投入不要、別版なら再起動してブートローダへ。DFUはDNLOAD/UPLOAD/GETSTATUS/CLRSTATUS、チャンク最大`0x1000`、長さ0 DNLOADで完了。EPが2個以上ある場合の独自Bulk経路もあり。
- **Sony判別**: チューナーID `0x8c`/`0x8d` でSony経路。ID `0x8d` ではGPIO26/25でMJ111/MJ110/LJ100/LJ101を判別（GPIO26≠0かつGPIO25≠0→MJ111、ISDB-T only）。宛先バイトはISDB-T=`0x10`、ISDB-S=`0xc2`。初期化順序・レジスタ列は機械抽出済み（（非公開の作業メモ））。選局90–773MHz、分周値＝周波数/15,625。ロック判定は復調器reg `0x80` ビット`0x28`=0かつreg `0xb0` 下位ニブル≧8。
- **B-CAS/TS**: カード制御・APDU文字列はホストドライバになし。B-CAS IdはSendCommand（req `0x03`、sel `0x1e`、len 262）でファームウェアから取得。AES/DES/SHA/MD5/CRC32の既知テーブルなし、暗号系インポートなし。TS受信経路（RVA `0x44898`）はPIDフィルタ・整列・復号なしでそのまま渡す。**カード処理とTS復号の実体はファームウェア側**（推定）。

## 3. ファームウェアbin形式（確定中心）

`NXP7164F_052F04BB.bin`: 1,107,792B、SHA-256 `bff976680abdb4a9da80c3b0e30611dc7a9cdc1d0fddb2888a641a7ec7f6babb`。
エントロピー8.0の正体は「平文ヘッダ＋平文BSL設定＋128bitブロック暗号ECB相当の本体2つ」で、形式はPCIe版SAA7164ファームウェア（Linux `saa7164-fw.c` の `fw_header`）と同一。

| 位置 | 内容 |
|---|---|
| 0x0 | コンテナヘッダ（u32 LE×4、16Bブロック単位、version=3） |
| 0x10 | ブートローダヘッダ（version=`0x21d12`=7.8.18.2） |
| 0x20–0x1fd70 | ブートローダ本体A 130,384B（暗号化） |
| 0x1fd70 | Aトレーラ（バイト和チェックサム、暗号文に対する単純和） |
| 0x1fd80 | メインFWヘッダ（reserved=`0x20000000`） |
| 0x1fd90–0x1ff20 | BSL平文400B（USB記述子・ボード設定、`HEADER00`、VID/PID、"I-O DATA GV-MC7/HZ3"、"Stream 1/2"等） |
| 0x1ff20–0x10e740 | メイン本体B 976,928B（暗号化） |
| 0x10e740 | Bトレーラ（バイト和） |

- 本体A/BはECB相当のブロック暗号（推定、根拠強）: 16B整列ブロックの重複が1種類のみ22回出現し、両本体でゼロ埋めレイアウトが共通。CBC/CTR/ストリーム暗号は除外できる。単純XOR/加算/圧縮単体も否定。AES-ECBが第一候補だが暗号文だけでは確定不可、鍵はチップ側とみられる。
- ホスト側は復号・展開せず無加工で分割転送し、復号・検証はチップ側（PCIe版前例＋sys解析と整合）。
- サイズはPCIe版約4.0MBに対しUSB版約1.1MB。ブートローダ大きさはPCIe版ログと同一。

## 4. recgvmvpとの差分（HZ3対応に足りないもの）

recgvmvp対応はVZ（`04bb:052b`、Sony SMT-LJ100/MJ110、3波）とHZ（`04bb:0522`、Saigawa、地デジのみ）のみ。Go製、MIT、Linux usbfs直接操作。

### 機械的に足せる（難易度: 低）
- USB ID・機種分岐（`internal/gvmvphz3/device.go` 新設、`--model hz3`、udevルールに `052f`）
- ファームウェア名・SHA-256定数追加。**DFU 2ステージ転送コードはそのまま流用できる形式**（stage分割・サイズ一致を実測、版数 `0x21d12` はVZ/HZと同世代）

### 作業の本体（難易度: 中〜高）
- **unit割り当て未確定**: VZ型（unit 5=ISDB-T復調、チューナーは復調reg 0xFE越しI2C 0xC0）が推定本命だが、unit 4の正体は不明。実機でunit 0デスクリプタ（devicetype/TunerID一覧）を読むのが正規手順。
- **フロントエンド初期化**: 既存Sony経路はそのまま呼べない。`WakeISDBT` のBS側スリープ削除、GPIO起床ピン・待ち時間、復調/チューナー初期化レジスタ値が機種固有（Sony/Saigawa間で31レジスタ相違を実測）。HZ3用の正確な表は既存2機種から導出できず、sys解析で抽出した初期化列（（非公開の作業メモ））か実機プローブが必要。
- **選局レジスタ**: VZ Sony系はtuner reg 0x11/0x13/0x14/0x15、FZ2のMJ111は0x0d/0x0e/0x0fで不一致。MJ110型かMJ111型か未確定。
- コールド判定・初期化前I2CReadの安全性（HZ型のI2Cロックが起きるか）未確定。初期実装は「常にコールド初期化」側が無難。

### 流用可能性が高い（推定）
- IVDRM認証・WatchDog・`FORIVFROMNXP` 鍵パケット・EP83 32×42,112B・unit 8状態遷移（VZ/HZで完全共通、HZ3ファーム版数も同世代）。ただしMC7系（Media Center専用）で保護方式が同一かは実機確認まで未確定。
- miniB-CASによるホスト側コード変更は不要（カード外形のみの違い、ホストはunit 9 selector経由）。
- CATVパススルーは周波数表追加で対応可能（既存channel表にCATVなし、Sony選局は90–773MHz対応）。

### Sony SMT-MJ111公開情報
データシート・レジスタ仕様の公開なし。使える公開実装はrecgvmvpの `internal/sonylj/`（MJ110系）とFZ2実測実装（MJ111最小手順、初期化済み前提）のみ。コールド初期化列は公開情報だけでは確定できず、sys解析またはUSBキャプチャ照合が正規ルート。

## 5. 確定・推定・未確定のまとめ

### 確定
- ブリッジSAA7164 USB版、フロントエンドSony系（チューナーID 0x8c/0x8d、GPIO判別ロジック）、地デジ専用、CATVパススルーのみ。
- sysは全体XOR 0x5A、USBはbulk/interruptのみ（isochronousなし）、コマンドは11Bヘッダ＋UVC風リクエスト、DFU投入手順、版数7.8.18.2一致。
- ファームウェアbinはPCIe版と同一コンテナ形式、平文ヘッダ＋BSL＋暗号化本体2つ、ホスト無加工転送。
- recgvmvp共通層の構造と、HZ3ファームが既存DFUパーサ形式に完全一致すること。
- NXPMV/EncPropPageはアナログ系汎用同梱品でHZ3デジタル経路と無関係。

### 推定
- 実搭載フロントエンドはMJ111（GPIO値なしに確定不可）。
- 本体暗号はAES-ECB相当、鍵はチップ側。B-CAS処理・TS復号はファームウェア側。
- unit割り当てはVZ地デジ型、IVDRM/TS受信はVZ/HZ共通、miniB-CASでコード変更不要。

### 未確定
- 実機のコールド列挙（bcdDevice・iProduct・インタフェース構成）、unit一覧、GPIOピン割り当て。
- 復調/チューナー初期化レジスタの正確な値、周波数レジスタ型、ロック判定マスク。
- I2C/GPIO最終段のユニット/セレクタ、全コマンド意味表、割り込みID一覧。
- 暗号アルゴリズムと鍵、メインヘッダreserved=`0x20000000` の意味、BSL内部詳細。
- MC7系でIVDRMがMVP系と同一か。

## 6. HZ3対応の見通し・推奨着手順

1. 実機を挿し、コールド/ウォーム両状態のUSB記述子とunit 0デスクリプタを読む（`gvmvp-probe -pid 0x052f` 相当）。
2. HZ式DFU判定（bcd＋文字列併用）でファーム転送を通し、unit 9のカード状態とIVDRM認証まで確認する（フロントエンド初期化より先に共通層の流用可否を確定）。
3. sys解析で抽出した初期化・選局列をSony系地デジ専用版としてrecgvmvpへHZ3用テーブル追加する。

共通層が通れば残りはフロントエンド初期化値の合わせ込みが中心で、recgvmvp土台でのHZ3対応は現実的。最大のリスクはMC7系でIVDRMが異なる場合で、その場合は難易度が跳ね上がる。

## 7. 追加評価（2026-12-19夜、B-CASはPi側リーダー前提）

前提: B-CASはHZ3本体スロットではなくRaspberry Piのホスト側カードリーダーで読み、HZ3からはMULTI2暗号化のままのTSを取り出す。平文TS経路の実装はしていない。

- [encrypted-ts-path.md](encrypted-ts-path.md): 復号は2段。MULTI2復号はファームウェア内部＋本体内蔵B-CAS、その後IVDRM（AES-128-CBC）で再暗号化されEP83から出る。EP83生データはそのままではPi側B-CASで処理不可。本体カードなしでスクランブルTSが素通しされるかはファームウェア次第で、固定パイプライン構造からは「流れない/落とされる」が本命、素通しは可能性として残るがコードからは確定不可。既知unit/selectorに「復号しない」切替なし。
- [hz3-device-table.md](hz3-device-table.md) / [hz3-device.go.draft](hz3-device.go.draft): recgvmvp形式の機種テーブル案。初期化列（復調89+28件、チューナー分岐23/29件）、GPIO、unit案を整理。本体B-CAS関連は不使用前提として分離。未確定値はTODO明記。
- [probe/](probe/README.md): 実機確認スクリプト（Python/pyusb）。USB記述子・文字列0x20版数・unit 0デスクリプタ・カード有無/情報・FW bin形式パーサ。テスト34件全通過（合成データ・recgvmvpベクタ照合）。DFU転送・TS受信・APDU中継は未実装。
- [internal-card-reader.md](internal-card-reader.md): 内蔵miniB-CASリーダーの仮想CCID化評価。既知インターフェースではAPDU中継はできない見込み。カード処理はファームウェア内に閉じ、ホストには有無とID等の結果だけが出る設計。残る余地は不透明ペイロード内部と未使用selector帯のみで、実機観測が必要。

### 実機でしか分からない点（優先順）
1. コールド/ウォーム列挙、文字列0x20、unit 0デスクリプタ（TunerID・unit割り当て確定）
2. 本体カード未挿入でIVDRM認証/WatchDogが通るか、RUN後にEP83が流れるか、tsc分布とECM/CAT/PMT保持（暗号化TS素通しの可否判定）
3. DFU転送がrecgvmvp方式で通るか、MC7系でIVDRMがMVP系と同一か
4. GPIO25/26判別値（MJ110/MJ111確定）、初期化列の実効性、ロック判定
5. カード挿抜時のstatus値、GetEventペイロード（APDU中継の余地判定）
