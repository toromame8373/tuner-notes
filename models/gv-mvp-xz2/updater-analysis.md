# GV-MVP/XZ2 サポートソフト Ver.6.15 静的解析レポート

対象: `gvmvpx3w10_615.exe`（14,097,440バイト、SHA-256 `339a878631bdd9e57ebcde3b91788c3ddb793adc8a6d721043f5226424306e45`）。
**対象バイナリは一切実行・インストールしていない。** 展開と静的解析のみ。純正バイナリ・シリアル番号は本レポートに含めない。

## 結論（先に要点）

1. **このファイルはXZ2のフルサポートソフトではない。** README自身が「GV-MVP/X3シリーズ Windows10アップデーター Version 6.15」「mAgicTV GTをWindows10に対応させるアップデーター」と明記する、既存インストールへのパッチである。
2. そのため **ドライバsys、INF、ファームウェアは一切含まれていない**（後述の全37ファイルに無し）。USB VID/PID、USB転送方式、ファームウェア形式・投入方式、選局・初期化レジスタ列は、このファイルからは確定できない。
3. 代わりに、ユーザー空間の制御構造はよく分かる。ホスト側はDirectShow/BDAフィルタ（Corel/InterVideo製TVX系）で、ドライバとは `IKsControl` のKsProperty経由で話す。プロパティ名は `KSPROPERTY_MB86M01_LSI_REG` / `KSPROPERTY_MB86M01_SYS_CMD` / `KSPROPERTY_MB86M01_PID_CMD` / `KSPROPERTY_MB86M01_STREAM_FIXED_SIZE`、`KSPROPSETID_MB86M01_CAS`。
4. BDAフィルタ名として `MB86H57/58 (n) ISDB-T Tuner(1)`、`MB86H57/58 (n) ISDB-T/S Tuner(1)/(2)` が並び、`MB86M01/02/03` 系（FZ2のMB86M03Aを含む世代）と同じDLL・同じプロパティ体系で扱われている。**H58世代とM03世代でドライバ／制御アーキテクチャが共通**である強い証拠。
5. B-CAS/TRMPはホスト側にスレッドとAPI（`FMDI_SendBCASCommand`、`FMDI_GetBCASInfo/Status`、`FMDI_GetTRMPStatus` 等）があり、カードコマンドの中継口がユーザー空間まで露出している。ただしMULTI2演算そのものがどこかはこのファイルでは確定不可（FZ2知見からはチップ内セキュリティブロックが本命）。
6. 分類は **torne型でもHZ3型でもなく中間**。torneのようにホストが復調器を直接叩く形ではなく、HZ3のように暗号化FWのメッセージAPIに閉じてもいない。BDAドライバ越しにLSIレジスタ／システムコマンドのプロパティが露出する形で、FZ2と同じ富士通MB86系の作りである。
7. FZ2のCFW RAM投入方式がXZ2でも効くかは **未確定**。同系統・共通制御体系は追い風だが、ブートローダ（FZ2はselene family）の有無・メモリマップ・hook位置は実機かドライバsys／FW実物なしには分からない。

## 1. 展開結果（確定）

外側はInstallShield自己展開形式のPE32（GUI、x86）。PEセクション終端 `0x4c000` 以降がオーバーレイで、`0x4c06c` からMicrosoft CAB（MSCF、MSZIP圧縮、10フォルダ／37ファイル、展開後合計約36MB）が入っている。CABを自前パースして全ファイルを展開し、サイズ一致を確認した。

| 区分 | ファイル | 役割 |
|---|---|---|
| アップデータ本体 | `mAgicTV Updater.exe`（1,688,080B） | パッチ適用プログラム。PDBパス `mAgicTVPatch\v100 614\Release\mAgicTVPatch.pdb`、対象はmAgicTV GT 6.12/6.13/6.14→6.15 |
| 補助DLL | `ioSetup.dll`（66,048B） | `FindGVMVPDriver`、`ShutdownmAgicTV`、`ModifyProductCodeForUpdater` 等9エクスポート。既存インストール検出・終了処理 |
| 補助DLL | `utilslib.dll`（223,232B） | ファイル／レジストリ操作の汎用ライブラリ |
| 説明 | `README.TXT`（1,344B、CP932） | 上記のとおりWindows10対応アップデータである旨 |
| パッチ実体 | `TVXPatch\` 以下32ファイル | Corel/InterVideo TVX系DirectShowフィルタ群（下記） |
| パッチ定義 | `TVXPATCH.FPK`（35,657B） | 先頭 `INFOSUM3`。差し替え対象ファイルのチェックサム表と推定 |
| 証明書データ | `TVXPatch\epid_paramcert.dat`（876B） | EPIDパラメータ証明書とみられるバイナリ（内容は解析対象外） |

TVXPatch内訳（主なもの）:
- 制御系: `IviAvCtl.dll`（3,742,016B、BDAチューナー制御・選局・B-CAS/TRMP APIの中心）、`IviAvSrc.dll`、`rcTV.ocx`（ActiveX制御、チャンネル／B-CAS APIを公開）
- ストリーム系: `IviAsync.ax` / `IviAsync2.ax`（非同期ソース、KsPropertyでチューナーフィルタへ接続）、`IvMpgDmx.ax`（デマルチプレクサ）、`MpgTsRdr.ax`、`Parser.dll`、`StmRite.ax`
- デコーダ系: `IVIVIDEO.ax`、`iviaudio.ax`、`H264VDec.dll`、`MP2VDec.dll`、`BmlCCDec.ax`（BML/字幕）、`IvDecEpg.ax`、`IvDecVbi.ax`、`OneSegSk.ax`
- 保護・移動系: `IviCP.dll`、`IVIhddbdk.dll`（HDD録画／TRMP非同期処理）、`Move\MoveSDK.dll`、`Move\MpgXitRdr.ax`、`Move\MpgXurRdr.ax`（ダビング／ムーブ）
- 表示・その他: `DispSvr.dll`、`GPIProxy.dll`、`GPUCPService.dll`、`HVDService.dll`、`IVIUMA.dll`、`SkinPlus.dll`、`SQPlus.dll`、`BasePrx.dll`

**含まれていないもの（確定）**: `.sys`、`.inf`、`.cat`、ファームウェアらしき `.bin`、ドライバインストーラ。文字列検索でも `04bb`、`VID_` の実値、`XZ2` という文字列自体が存在しない（機種名はREADMEの「X3シリーズ」止まりで、XZ2はX2シリーズ対応版として対象に含まれる位置づけ）。

## 2. ブリッジ／フロントエンドの手がかり（確定中心）

- `IviAvCtl.dll`、`IviAvSrc.dll`、`rcTV.ocx` にチューナーフィルタ名表があり、`MB86H57/58` と `MB86M01/02/03` が同列に並ぶ。XZ2搭載のMB86H58はこの表の対象である。
- `IviAsync2.ax`、`IVIhddbdk.dll`、`Move\MpgXitRdr.ax` には台数分（1〜8）のフィルタ名が列挙される:
  - `MB86H57/58 (n) ISDB-T Tuner(1)`、`MB86H57/58 (n) ISDB-T/S Tuner(1)`、`MB86H57/58 (n) ISDB-T/S Tuner(2)`
  - `MB86M01/02/03 (n) ISDB-T/S Tuner(1)/(2)`、`MB86M01/02/03 TransCoder(n)`
  - H57/58側にTransCoderフィルタ名が無いのは、H58がトランスコード内蔵で別フィルタ化されていないためと推定。
- フロントエンド（復調器／チューナーIC）の型番を示す文字列は無い。Sony系かどうかもこのファイルでは不明。
- 公開情報ではXZ2はUSB 2.0接続シングルチューナー、3波対応、MB86H58によるハードウェアトランスコード（最大15倍録画）が売りで、最大4台接続可。FZ2（地上波のみ、カードスロットなし）と違い、XZ2はB-CASカードを使う3波機である。

## 3. 制御体系（確定中心）

ホスト側の層は次の形である。

```
mAgicTV GT（アプリ）
  └ rcTV.ocx / IviAvCtl.dll（選局・チャンネル管理・B-CAS/TRMPスレッド）
      └ FMDI_* API（FMDI_SetChannel / FMDI_SendBCASCommand / FMDI_GetTRMPStatus 等）
          └ BDAチューナーフィルタ（MB86H57/58 ... Tuner）
              └ IKsControl / KsProperty
                  └ カーネルドライバ（このパッケージには無い）
                      └ USB → MB86H58
```

確認できたプロパティ／コマンド名（文字列として確定）:
- `KSPROPERTY_MB86M01_LSI_REG`（Get/Set両方）— LSIレジスタ読み書きの口
- `KSPROPERTY_MB86M01_SYS_CMD` — システムコマンド
- `KSPROPERTY_MB86M01_PID_CMD` — PID関連コマンド（EMM PID設定のログ `PID EMM:0x%x` と併記）
- `KSPROPERTY_MB86M01_STREAM_FIXED_SIZE`
- `KSPROPSETID_MB86M01_CAS` — CAS用プロパティセット
- 標準BDA側: `KSPROPSETID_BdaDigitalDemodulator`、`KSPROPSETID_BdaTableSection`、`KSPROPSETID_BdaFrequencyFilter`、`IBDA_DeviceControl`、`IBDA_SignalStatistics`（DemodLocked判定）

重要な点:
- プロパティ名がH58機でも `MB86M01` 名義である。ドライバとユーザー空間の約束事が世代を跨いで共通化されている。
- 選局は `FMDI_SetChannel(handle, Frequency, ONID, TSID, SID)` の形で、周波数だけでなくONID/TSID/SIDまで渡す。チャンネルスキャンはISDB-T/ISDB-Sともホスト側ロジック（周波数表、ロック判定、IOData方式スキャンの分岐文字列あり）。
- 初期化レジスタ列そのものはホスト側DLLに文字列・表として見当たらない。初期化はドライバsysかチップ側FWの担当と推定。

## 4. B-CAS / TRMP / MULTI2 / TS経路

確定:
- `IviAvCtl.dll` に `=== BCAS Thread Start`、`=== TRMP Thread Start`、AsyncTRMPの生成・MASK/RESET FACTOR設定・非同期情報（MessageID/TSID/SystemNumber）受信のログ文字列がある。TRMPの非同期イベント処理はホスト側スレッドが担う。
- B-CAS APIは `FMDI_GetBCASInfo`、`FMDI_GetBCASStatus`、`FMDI_SendBCASCommand(CommandSize, DataSize)`＋応答サイズ取得の形で、カードコマンドの中継がユーザー空間まで露出している。`rcTV.ocx` 側にも `SendBCASCommand`、`GetBCASResponse`、`GetCardID` が公開されている。
- TRMP APIは `FMDI_GetTRMPMakerID`、`FMDI_GetTRMPTVSetID`、`FMDI_GetTRMPStatus`、`FMDI_DeleteTRMPBroadcastOfficeData`。
- `MULTI2` という文字列は制御系DLLに無い（DispSvr/SkinPlusの1件はDirectXの `D3DFMT_MULTI2_ARGB8` 等の無関係なもの）。ホスト側にMULTI2演算コードの痕跡なし。
- TSはBDAキャプチャフィルタ→デマルチプレクサ（`IvMpgDmx.ax`）→デコーダのDirectShowグラフで流れる。`IviAsync2.ax` には `KsMethod Release ContentsKey` の文字列があり、コンテンツ鍵の解放がKsMethod経由であることが分かる。

推定:
- MULTI2演算はFZ2と同様にチップ内セキュリティブロック担当で、ホストはECM/EMM中継・鍵管理制御・descrambleモード設定まで。XZ2はB-CASカード機なので、カードとのAPDU交換はホスト側スレッドが中継し、鍵の受け渡し先はチップ側、という分担が本命。
- 録画ファイルの保護（ContentsKey、Move系）はTRMPの枠組みでホスト側ファイルに紐づく。

未確定:
- チップへダウンロードされるモジュール／FWの有無と形式、ECM処理の正確な分担、TSがUSB区間で再暗号化されるかどうか（HZ3のIVDRM相当があるか）。ドライバsysとFW実物なしには切り分け不可。

## 5. FZ2との共通点・相違点

共通点（確定〜強い推定）:
- 同じ富士通MB86系で、ユーザー空間の制御DLL・フィルタ名表・KsProperty体系（`MB86M01`名義）が共通。
- ホスト側にMULTI2演算が無く、保護処理の実体はチップ側という構図が同じとみられる。
- BDAフィルタ越しの制御で、torne型の直接制御ではない点も同じ。

相違点（確定）:
- XZ2は3波（地上・BS・CS）＋B-CASカード＋ハードウェアトランスコード。FZ2は地上波のみ、カードスロットなし、地上RMP方式。
- 世代が前（MB86H58、2011年）で、FZ2（MB86M03A、2013年）のseleneローダ（`V13012900`）がそのままあるとは限らない。
- XZ2は最大4台接続可で、フィルタ名に台数・Tuner(1)/(2)の区別がある。

XZ2でFZ2方式（CFW RAM投入でMULTI2暗号化TS取得）が効くか:
- 追い風: 同系統チップ、共通の制御アーキテクチャ、LSIレジスタ／システムコマンドの口がドライバに存在する設計。
- 壁: ブートローダの種類・常駐位置・hook可能点・メモリマップ・TS入口値・FE電源／I2C経路がすべて未知。FZ2では実機プローブでこれらを1つずつ確定した。XZ2でも同じ実機確認が必須で、このパッチファイルからは1つも確定できない。
- 結論: **可能性はあるが未確定**。判断材料として次に必要なのは、(1) フルサポートソフト（ドライバsys/inf入り）の入手と静的解析、(2) 実機のUSB列挙（VID/PID、ローダ文字列の有無）である。

## 6. torne型かHZ3型か

中間、ただしFZ2寄り。

- torne型ではない: ホストが復調器レジスタを直接叩く構造ではなく、BDAドライバとチップ側処理を挟む。LED GPIOのような直接制御の痕跡も無い。
- HZ3型でもない: HZ3は暗号化FWのunit/selectorメッセージAPIに閉じ、B-CASもTS復号もFW内部で完結していた。XZ2系はLSIレジスタ・システムコマンド・B-CASコマンド中継がホスト側まで露出しており、開き方が大きい。
- FZ2と同じ富士通MB86系の作りであり、解析の入口は「ドライバsysのKsProperty実装」と「実機のローダ確認」になる。

## 7. このファイルで分からなかったこと（未確定一覧）

- USB VID/PID、インタフェース構成、転送方式（bulk/isochronous）、エンドポイント
- ドライバsysの文字列・インポート・難読化有無
- ファームウェアの有無・形式（平文/暗号化）・投入方式
- フロントエンドICの型番、初期化列、選局レジスタ
- ブートローダの種類とRAM投入可否
- USB区間のTS再暗号化の有無

いずれもフルサポートソフト（ドライバ入り）か実機が無いと進まない。本パッケージはWindows10対応パッチであり、解析素材としては「ユーザー空間の制御構造の確認」までが限界である。
