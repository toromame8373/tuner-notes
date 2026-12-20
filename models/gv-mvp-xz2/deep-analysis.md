# GV-MVP/XZ2 未確定項目 深掘り静的解析レポート

対象: `gvmvpx3_603a.exe`（250,356,528バイト）同梱 `gvmvpxz_x64.sys`（501,752B、Ver.1.8.3.38）、FW 4種、mAgicTV本体 InstallShield cab。
**実行・インストールはしていない。静的解析のみ。** 純正バイナリ・シリアル番号は含めず、展開物は解析後に削除した。
境界: 平文TS経路の実装、鍵抽出、復号回避、FWペイロード復号は行っていない。構造・制御経路の確定まで。
前提レポート: `README.md`、`README-full.md`、`~/workspace/transcode-control/README.md`。

分類凡例: **確定**=バイナリ実物で直接確認 / **強い推定**=複数痕跡が一致するが実機未確認 / **実機必須**=静的解析では原理的に決まらない。

## 結論要約

1. FWヘッダはFZ2 `MB8AC031` と同構造（確定寄り）。ロードアドレス候補 `0x380000`、種別・長さフィールドまで一致する。ただし常駐ローダ自体がselene系かは実機必須。
2. `E_SCE_*` 状態表53件を全量抽出し、数値対応を確定した。
3. TSはbulk転送が本命（強い推定）。**重要訂正: sys内にAES実装（S-box/逆S-box/Rcon/T-table＋鍵スケジュール/暗号化/復号コード）が存在する。** ただし用途は0x110/0x1f0バイトの制御コマンド／応答バッファの暗号化・復号で、TSストリーム経路ではない（確定中心）。既存レポートの「ホスト側に暗号演算痕跡なし」は誤りで、本レポートで訂正する。
4. mAgicTV本体cabを `unshield` で展開し169ファイルを取得した。HR/SRの全対応表は依然確定できないが、オフライントランスコード値 5〜8 と、アプリ側が `descramble_mode` 等を数値で扱うログ文字列を確認した。
5. FE初期化列はホスト側に出てこず、FW（スクリプト）側担当が強い推定。XZ系はLJ100/LJ101のみ有効化（確定）。
6. `descramble_mode` は1ビット、`scramble_mode` は2ビット等のビット幅を確定した。値の意味そのものは実機必須。

---

## 1. ローダ種別・FWヘッダ・投入経路

### 確定
- XZ2系FW 4種（`idle` 232,000B / `m_m_trc` 702,208B / `h_m_trc` 782,368B / `trc` 834,944B）は全て先頭8バイト `MB8AC018`。XS3とXZ系は同一バイナリ。
- ヘッダは32バイト＋ペイロード＋末尾512バイトのゼロ埋め。ビッグエンディアンu32で解釈でき、FZ2系 `MB8AC031` と同構造:
  - +8: 個体／種別らしき値（XZ idle/trc系=0、XS3W idle_s=1、idle_m=2）
  - +12: `0xa0`（両系統共通）
  - +16: `0x380000`（ロードアドレス候補、両系統共通）
  - +20: 種別（XZ idle=9、XZ trc系=2、FZ2 idle=`0x14`、FZ2 trc系=2）
  - +24: ペイロード長。「値+544=ファイルサイズ」が全ファイルで一致する
- ペイロードは8バイト／16バイトブロックの重複が多く、ECB相当のブロック暗号ペイロードとみられる（復号はしていない）。
- ドライバは `system32\drivers` のbinを読み、状態遷移 `E_SCE_BOOT(1) → E_SCE_DL_FIRM(2)` で投入する。モード値1→`m_m_trc`、2→`h_m_trc`、それ以外→`trc` の選択分岐を逆アセンブルで確認済み（README-full）。

### 強い推定
- 純正動作自体がRAM投入型で、不揮発領域の書き換えではない。FZ2のCFW RAM投入はこの投入経路の差し替えに相当する。
- ヘッダ構造・ロードアドレス候補・種別値（trc系=2）がFZ2と共通することから、ローダの受け口仕様はMB8ACファミリ共通の作りである可能性が高い。

### 実機必須
- 常駐ローダがselene family（FZ2は V13012900、`0xE9000` 開始、hook `0xEA6FC`）と同一か／互換か。ローダはチップ側常駐でホスト側ファイルに含まれないため、静的解析では決まらない。
- 投入先アドレス `0x380000` が実際にそのまま使われるか、投入時のUSB転送形式（チャンクサイズ、ヘッダ付与の有無）。

## 2. メモリマップの手がかり・パラメータ表・状態表

### 確定: `E_SCE_*` 状態表 全量（53件、状態名→文字列関数 VA `0x48854` より機械抽出）

| 値 | 名前 | 値 | 名前 |
|---|---|---|---|
| 0 | IDLE | 27 | TUNER_STOP |
| 1 | BOOT | 28 | TUNER_IDLE |
| 2 | DL_FIRM | 29 | TUNER_RUN |
| 3 | START | 30 | TUNER_SET |
| 4 | STOP | 31 | TUNER_CLOSE |
| 5 | HW_STOPPED | 32 | TUNER_WATCH_CREATE |
| 6 | INITIALIZE | 33 | TUNER_WATCH_IDLE |
| 7 | START_WITHOUT_INIT | 34 | TUNER_WATCH_REMOVE |
| 8 | STOP_WITHOUT_IDLE | 35 | SECURE_CERTIFICATE |
| 9 | SXRESET | 36 | SECURE_REALTIME_CREATE |
| 10 | STOP_PREP | 37 | SECURE_REALTIME_REMOVE |
| 11 | DMA_START | 38 | IDLE_SCRIPT |
| 12 | DMA_STOP | 39 | BOOT_SCRIPT |
| 13 | PID_RESET | 40 | SXRESET_SCRIPT |
| 14 | PID_SET_LIST | 41 | SECURE_CERTIFICATE_SCRIPT |
| 15 | BCAS_INIT | 42 | SECURE_REALTIME_CREATE_SCRIPT |
| 16 | BCAS_POWER_OFF | 43 | SECURE_REALTIME_REMOVE_SCRIPT |
| 17 | BCAS_WATCH_CREATE | 44 | SECURE_CURRENT_TIME_SET |
| 18 | BCAS_WATCH_REMOVE | 45 | SECURE_COMMON_KEY_CREATE |
| 19 | BCAS_CARD_NOT_INSERT | 46 | RESET_PREPARE_SCRIPT |
| 20 | BCAS_CARD_INVALID | 47 | FORCE_RESET_SCRIPT |
| 21 | BCAS_CARD_VALIDATING | 48 | RECOVERY_IDLE |
| 22 | BCAS_CARD_VALID | 49 | ACT |
| 23 | BCAS_CARD_COMMUNICATION_ERROR | 50 | SLEEP |
| 24 | BCAS_CARD_ATR_UNRECEPTION | 51 | ACT_SCRIPT |
| 25 | TUNER_INIT | 52 | SLEEP_SCRIPT |
| 26 | TUNER_START | | |

（全て接頭辞 `E_SCE_` 付き。範囲外は `### Invalid ###`。）
状態遷移の発行箇所では、BOOT/DL_FIRMだけでなく TUNER_CLOSE(31)、FORCE_RESET_SCRIPT(47)、SECURE系、ACT/SLEEP 等が実際に使われることを確認した。

### 確定: パラメータ記述子表
- コンストラクタ VA `0x5ab88` 付近。エントリは0x18バイト stride で `[value_ptr, bit_width, name_ptr]`、間に `[0,0,0]` 区切り。値はオブジェクト+`0x38` から2バイト刻みのu16スロット列。
- 総エントリ196件、うち区切り8件、実パラメータ約188件。
- 主要パラメータの値スロットとビット幅:
  - `descramble_type`: +`0x44`、2ビット
  - `descramble_mode`: +`0x46`、1ビット
  - `scramble_mode`: +`0x56`、2ビット
  - `scramble_mode_ts_out2`: 2ビット
  - `pmt_mode`: 3ビット、`pmt_ca_mode`: 2ビット
  - PID系: 13ビット
- パラメータ名文字列はsys内にのみ存在し、`IviAvCtl.dll` 側には `descramble_mode` 文字列が無い。

### 強い推定
- ホストは数値コマンド／構造体で渡し、ドライバがスクリプトパラメータへ変換してチップ側スクリプトエンジンへ渡す形。
- sys内にチップ物理アドレスらしい定数（FZ2の `ts.in0=0x06070000` 等に相当するもの）は見つからなかった。メモリマップはFW側に閉じている。

### 実機必須
- チップ側メモリマップ、TS入口アドレス、hook位置。ホスト側バイナリには現れない。

## 3. TS入口・USB転送・USB区間再暗号化

### 確定
- USB転送はURB function 9（BULK_OR_INTERRUPT_TRANSFER）のみ確認でき、isochronous用function 0x0Aの痕跡は無い。URB長 `0x80`、INはflags=3、OUTはflags=2、転送長は `0x10000` または `0x200`。
- INパイプはインターフェース構造体オフセット+`0x20` と+`0x68`、OUTは+`0x38`。パイプstride 0x18とみると pipe0=IN、pipe1=OUT、pipe3=IN で、pipe2は未使用の可能性がある。
- **AES実装がsys内に存在する（既存レポート訂正）。** ファイルオフセット `0x5bd60`（VA `0x6bd60`）にAES S-box、`0x5be60` に逆S-box、近傍にRcon列とT-table（Te0/Td0等、ビッグエンディアン格納）がある。`IviAvCtl.dll` にもAESテーブルがある。MD5定数は見つからなかった。
- AESコードの呼び出し経路を追跡した結果、用途は制御コマンド／応答バッファである:
  - 暗号化ラッパ VA `0x34820`、復号ラッパ VA `0x34b64`。プールタグ `'Crpt'`／`'Ccmd'`、鍵はオブジェクト+`0x8c` の16バイト、鍵スケジュール VA `0x67f70`、暗号化 VA `0x6807c`、復号 VA `0x681a4`。
  - 対象バッファは `0x110` バイトまたは `0x1f0` バイト固定で、バイトスワップを伴う。長さは16バイトブロック単位（`>>4`）。
  - 呼び出しはオブジェクト+`0x88`==1 やフラグ bit9/bit10 でゲートされる。呼び出し箇所は VA `0x31e89`、`0x323cb`（暗号化）、`0x32abf`、`0x32fdf`、`0x33258`（復号）の5箇所のみ。
  - TS受信の大きな転送（`0x10000`）経路にAES呼び出しは無い。

### 強い推定
- TSはbulk転送。エンドポイントアドレス／種別の実値は実機列挙なしには確定できないが、URB種別と転送長からbulkが本命。
- USB区間の再暗号化はTSストリームではなく、制御コマンドチャネルに掛かる。つまり「TSがUSB区間でAES再暗号化されて平文TSが取れない」形ではない見込み。ただし `scramble_mode`（2ビット）によるチップ側出力スクランブル設定の意味は別途未確定（第6項）。
- `KSPROPERTY_MB86H57_PID_CMD` はホスト側ログ文字列として存在する。PID設定は `E_SCE_PID_RESET(13)`／`E_SCE_PID_SET_LIST(14)` 状態と `auto_pid_mode` 等パラメータ経由とみられる。

### 実機必須
- エンドポイント構成の実値、TSパケット形式（188/192/204バイト等の実測）、PID_CMDの実データ形式。
- 制御コマンドAESが有効化される条件（+`0x88` フラグが立つタイミング）と、鍵交換の手順。鍵そのものの抽出は境界外のため行っていない。

## 4. トランスコードモード値とHR/SR対応表

### 確定
- 未展開だったmAgicTV本体 InstallShield cab（`data1.cab`）を `unshield` で展開し、169ファイルを取得した（展開物は削除済み）。
- `mtvTv.dll` にモード名文字列 `HR10`、`HR12`、`HR15`、`SR16`、`SR24` と `ioMI_GetQualityTranscodeProfile` 等の品質プロファイルAPIが存在する。
- オフライントランスコード側（`mtvOsgMsDubbing.exe`、`iMoveToolMT.dll`）には `transcode=%d, must be 5,6,7 or 8` の検証文字列があり、オフライン変換のモード値は5〜8の範囲である。
- 同ツール群には `input descramble_mode:%d`、`input descramble_type:%d`、`scramble_mode:%d`、`scramble_mode_ts_out2:%d` のログ文字列があり、アプリ側がこれらを数値で設定・表示する経路が存在する。
- ドライバ側FW選択はモード値1→`m_m_trc`、2→`h_m_trc`、それ以外→`trc`（README-fullで確認済み）。
- ホストAPI `FMDI_SetTranscodeFormat(handle, mode, flag)` → KsProperty（GUID `cef6f34a-3c3f-48b0-af02-9837ffaf0e76`、ID 1、8バイト）。

### 強い推定
- HR/SRモードは単一の数値ではなく、`v_bitrate`／解像度／H.264プロファイル等のパラメータ組み合わせ＋FW選択で表現される。`mtvTv.dll` の品質プロファイルがその対応表を持つ。

### 実機必須／未確定
- HR2/HR3/HR5/HR10/HR12/HR15、SR系の全モード名と、`mode` 数値・パラメータ値・FW選択の1対1対応表。cab展開後も表そのものは平文で抽出できなかった（コード内の即値・分岐に分散している見込み）。
- `m_m`／`h_m` の意味（解像度区分と推定）。

なお出力保護の既存結論は不変: MB86H58はMULTI2再暗号化ができず、トランスコード出力はMULTI2暗号化のままPi側B-CASで処理する前提と両立しない見込みが強い。

## 5. FE初期化とLJ100/101

### 確定
- sys内にFE名表 `SONY SMT-LJ100`、`SMT-LJ101`、`SMT-MJ110`、`SMT-MJ111`、`SMT-MJ500`、`SMT-LJ500`、`CXD2831WR CXD2838`、`CXD2831WR CXD2828` の8種と、対応するtmccレジストリパス（`FslDriver\tmcc\<FE名>\ISDBT`）8種が存在する。
- XZ用INFはtmccキーで `SMT_LJ100` と `SMT_LJ101` だけを有効化する（XS3も同じ、XS3Wは `SMT_LJ500` のみ）。
- FE名文字列への直接コード参照・ポインタ参照は見つからなかった。初期化レジスタ列もホスト側に表として存在しない。

### 強い推定
- FE初期化・選局の実処理はチップ側FW（スクリプト）の担当で、ホストは `E_SCE_TUNER_INIT/START/SET` 等の状態遷移とパラメータを渡すだけ。HZ3のようにホストドライバから初期化列を機械抽出できる形ではない。
- XZ2実搭載FEはLJ100/LJ101系。FZ2のMJ111とは別世代。

### 実機必須
- LJ100とLJ101のどちらが実搭載か、個体差の有無。基板確認か実機の識別応答が必要。

## 6. `descramble_mode`／`scramble_mode` の意味と設定経路

### 確定
- ビット幅: `descramble_type` 2ビット（0〜3）、`descramble_mode` 1ビット（0/1）、`scramble_mode` 2ビット（0〜3）、`scramble_mode_ts_out2` 2ビット、`pmt_mode` 3ビット、`pmt_ca_mode` 2ビット。
- パラメータ名はsys内のみ。ただしアプリ側オフライン変換ツールには同名のログ文字列があり、数値として扱われる。
- 設定経路は ホストAPI／KsProperty → ドライバのパラメータスロット → チップ側スクリプト、という形が構造から読める。

### 強い推定
- `descramble_mode`（1ビット）は復号の有効／無効または方式の二択、`descramble_type`（2ビット）は復号方式の種別、`scramble_mode`（2ビット）は出力側スクランブル方式（無し／MULTI2系／AES・3DES系等）の選択とみられる。MB86H58仕様「MULTI2 Decrypt only／AES・3DES暗号化」と整合する。

### 実機必須
- 各値の正確な意味、誰が（どのアプリ動作で）どの値を設定するか、カード有無で値がどう変わるか。値の意味を誤ると平文TS経路に触れるため、本レポートでは意味の確定を実機確認に委ね、設定手順の実装は行わない。

---

## 実機でしか分からない残り（まとめ）

1. 常駐ローダがselene系か、投入受け口の実仕様、メモリマップ、TS入口、hook位置
2. USB列挙の実値（インターフェース／エンドポイント構成、TSパケット形式）
3. 制御コマンドAESの有効化条件と鍵交換手順（鍵抽出は境界外）
4. HR/SR全モードと数値・パラメータ・FW選択の対応表
5. FE実搭載型番（LJ100/LJ101）
6. `descramble_mode`／`scramble_mode` 各値の意味と設定主体

## 評価の更新

既存評価「土台はあるが、実機なしに『できそう』とは言えない」は維持する。ただし今回で次が前進した:
- FWヘッダがFZ2と同構造でロードアドレス候補まで共通（確定寄り）
- 状態表53件・パラメータビット幅の全量確定
- USB区間AESは制御コマンド用であり、TSストリーム再暗号化ではないことの確認（既存レポートの誤り訂正を含む）
- mAgicTV本体cab展開によるアプリ側経路の確認

次の一手は実機を挿してUSB列挙（VID/PID、文字列、インターフェース、エンドポイント）と、純正FW投入前後の状態変化を見ることである。
