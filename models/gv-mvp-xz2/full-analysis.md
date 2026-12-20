# GV-MVP/XZ2 ドライバ入りフルサポートソフト Ver.6.03A 静的解析レポート

対象: `gvmvpx3_603a.exe`（250,356,528バイト、SHA-256 `8fbfd871383939e19aa4045feac508c95a15e82455cf06d0b3c599c7fc1744fb`）。
**実行・インストールはしていない。** InstallShield自己展開CABを7zで展開し、静的解析のみ行った。純正バイナリ・シリアル番号は本レポートに含めず、展開物は解析後に削除する。

前提・境界: ユーザー方針はMULTI2暗号化のままのTS取り出し、B-CASはPi側カードリーダー。平文TS経路の実装、鍵抽出、復号回避手順は扱わない。構造把握まで。

既存レポート: `README.md`（6.15アップデータ解析）、`~/workspace/transcode-control/README.md`（トランスコード制御調査）。

## 結論（先に要点）

1. **この6.03AはX3シリーズ用フルサポートソフトのX2対応版で、ドライバ・FWが入っている（確定）。** ただし同梱ドライバの機種名はXZ3/XS3/XS3W表記で、XZ2という文字列はパッケージ内に無い。XZ2が使えるのは、XZ系が同一USB ID・同一ドライバ（`gvmvpxz`）を共有するためとみられる。
2. **XZ系USB IDは `04bb:0530`（INF・Products.xmlで確定）。** ドライバはBDA/KSカーネルドライバ `gvmvpxz_x64.sys`（501,752B、Ver.1.8.3.38、2012-12-04、署名付き、難読化なし）。
3. **ファームウェアは4種の `.bin` で、全て先頭 `MB8AC018` の暗号化ペイロード（確定）。** FZ2の `MB8AC031` と同系統のMB8ACファミリ。`idle`（232,000B）とトランスコード用3種（`trc` 834,944B、`h_m_trc` 782,368B、`m_m_trc` 702,208B）。ドライバが `system32\drivers` から読み、状態遷移 `E_SCE_BOOT → E_SCE_DL_FIRM` でチップへダウンロードする。つまり純正動作自体がRAM投入型であり、不揮発書き換えではない（強い推定）。
4. **フロントエンドはSony系（確定）。** sysに `SONY SMT-LJ100/LJ101/MJ110/MJ111/MJ500/LJ500`、`CXD2831WR CXD2838/CXD2828` の表があり、XZ用INFはtmccキーで `SMT_LJ100` と `SMT_LJ101` だけを有効化する。XZ2実搭載はLJ100/LJ101系の可能性が高い（推定）。FZ2のMJ111とは別世代。
5. **制御はスクリプト／パラメータ方式（確定中心）。** sys内に `E_SCE_*` 状態名表と、`descramble_mode`、`scramble_mode`、`v_bitrate` 等のパラメータ名表が平文で並ぶ。`SCRIPTMODE` レジストリ値もあり、ドライバはチップ側スクリプトエンジンへパラメータを渡す作りとみられる。KsPropertyの実体GUIDも特定できた（後述）。
6. **トランスコードはFW差し替え＋パラメータ設定（確定中心）。** モード値で `m_m_trc` / `h_m_trc` / `trc` のFWファイルが選ばれる分岐をsys逆アセンブルで確認。ホスト側は `FMDI_SetTranscodeFormat(handle, mode, flag)` → KsProperty（GUID `cef6f34a-3c3f-48b0-af02-9837ffaf0e76`、プロパティID 1、8バイト）でドライバへ渡す。HR/SRモード名と数値の対応表そのものは今回確定できていない。
7. **XZ2で暗号化TS取得ができるかは「見込みは上がったが未確定」。** MB8ACファミリ共通、RAM投入型FW、スクリプトパラメータに `descramble_mode`/`scramble_mode` が露出する点は追い風。ただしローダ（selene系か）、メモリマップ、hook位置、TS入口は実機なしには分からない。FZ2のCFWがそのまま効くとは言えない。

## 1. 展開結果と全ファイル構成（確定）

外側はInstallShield自己展開PE32、CAB（MSZIP、216ファイル、展開後約278MB）。主な構成:

| 区分 | 内容 | 役割 |
|---|---|---|
| `gvmSetup.exe`（4,792,112B） | セットアップランチャ | 機種判定（Products.xmlのHardwareID）と各インストーラ起動 |
| `Drivers/XZ3/` | XZ系USBドライバ一式 | 後述 |
| `Drivers/XS3/`、`Drivers/XS3W/` | PCIe版ドライバ一式 | `PCI\VEN_10CF&DEV_2036`、SUBSYSでXS/XSW判別 |
| `mAgicTV/` | mAgicTV GT本体インストーラ（InstallShield data1/data2.cab）、TVX_SDK、hotfix/TVX（IviAvCtl.dll等）、SD-VideoSDK | アプリ・DirectShowフィルタ群 |
| `DiXiM Media Server 3/` | DLNAサーバ | 配信 |
| `DokoMTV/` | どこでもTV系クライアント／サーバ | 配信 |
| Readme 3件、Products.xml、アップグレード説明PDF | 説明 | XZ3/XS3/XS3W名義 |

拡張子別ではcab 61、bin 31、exe 25、dll 14、ax 12、sys 6、cat 6、inf 7（AUTORUN含む）。mAgicTV本体のdata1/data2.cabはInstallShield形式で7zでは展開できず、アプリ本体DLLの全量は未解析。hotfix配下の `IviAvCtl.dll`（3,717,592B）は展開できたため解析対象にした。

### XZ系ドライバ一式（x64、x86も同構成）

| ファイル | サイズ | 役割 |
|---|---|---|
| `gvmvpxz_x64.inf` | - | `USB\VID_04BB&PID_0530`、DriverVer 12/04/2012,1.8.3.38、BDA登録、レジストリ既定値 |
| `gvmvpxz_x64.cat` | 12,138B | 署名カタログ |
| `x64/gvmvpxz_x64.sys` | 501,752B | カーネルドライバ本体（PE32+、署名付き） |
| `gvmvpxz_idle.bin` | 232,000B | FW（アイドル用） |
| `gvmvpxz_trc.bin` | 834,944B | FW（トランスコード用） |
| `gvmvpxz_h_m_trc.bin` | 782,368B | FW（トランスコード用） |
| `gvmvpxz_m_m_trc.bin` | 702,208B | FW（トランスコード用） |
| `FmdiPushSource.ax` | 133,752B | DirectShowプッシュソース（オフライントランスコード入力） |
| `ioOutputCallBackFilter.ax` | 121,464B | 出力コールバックフィルタ |
| `dpinst.exe` / `dpinst.xml` | - | ドライバインストーラ |

INFの要点:
- デバイス名は「I-O DATA GV-MVP/XZ」、フィルタ名は `MB86H57/58 (1〜8) ISDB-T/S Tuner(1)/(2)`（最大8台分登録）。
- FW 4種とsysは `system32\drivers` へ、ax 2種はsyswow64へ配置。
- レジストリ既定値: `READDMA=106`、`READDMAPACKETNUM=697`、`READDMALOWRATE=32`、`READDMALOWRATEPACKETNUM=5`、`WRITEDMA=4`、`WRITEDMAPACKETNUM=360`、`READUSERPACKETNUM=1394`、`WRITEUSERPACKETNUM=1394`、`CMDTIMER=2000`、`BCASEXIST=1`、`TUNEREXIST=1`、`SCRIPTMODE=0`、`RECOVERY=1`。
- tmccキーは `SMT_LJ100` と `SMT_LJ101` のみ有効化（XS3も同じ、XS3Wは `SMT_LJ500` のみ）。

XS3（PCIe単体）のFW 4種はXZ系とSHA-256完全一致（同一バイナリ）。XS3W（PCIeダブル）は `idle_m`/`idle_s` を含む別バイナリ。つまりFWは接続方式（USB/PCIe）ではなくチップ側プログラムであり、XZ2/XZ3/XS2/XS3で共通とみられる。

## 2. ドライバsys解析（確定中心）

`gvmvpxz_x64.sys`: PE32+、9セクション、2012-12-04ビルド、PDBパス `c:\next\1.8.3.x\source_io\fmb_driver\build_gvmvpxz\...gvmvpxz.pdb`。**難読化なし**（HZ3のXOR 0x5Aのような加工は無く、文字列・インポートが平文で読める）。署名証明書オーバーレイあり。

インポート: ntoskrnl（約60件、ZwCreateFile/ZwReadFileでFW読み込み、PsCreateSystemThread、IoBuildDeviceIoControlRequest等）、HAL（KeStallExecutionProcessor）、ks.sys（24件）、BdaSup.SYS（10件）、USBD.SYS（3件: CreateConfigurationRequestEx、ParseConfigurationDescriptorEx、GetUSBDIVersion）。

USB転送:
- URB提出は `IOCTL_INTERNAL_USB_SUBMIT_URB`（0x220003）経由が4箇所、`IOCTL_INTERNAL_USB_GET_PORT_STATUS` 相当（0x220007）が1箇所（逆アセンブルで確認）。
- INFのDMAバッファ設定（READDMA 106バッファ×697パケット等）から、TS受信は大きなバッファの連続転送であり、bulk転送が本命（推定）。isochronousの痕跡は文字列・インポートからは見つからなかったが、エンドポイント構成そのものは実機列挙なしには確定できない（未確定）。

文字列で確定した構造:
- 状態遷移 `E_SCE_*`: IDLE、BOOT、DL_FIRM、START、STOP、HW_STOPPED、INITIALIZE、START_WITHOUT_INIT、STOP_WITHOUT_IDLE、SXRESET、DMA_START/STOP、PID_RESET、PID_SET_LIST、BCAS_INIT/POWER_OFF/WATCH_CREATE/WATCH_REMOVE/CARD_NOT_INSERT/CARD_INVALID/CARD_VALIDATING/CARD_VALID/CARD_COMMUNICATION_ERROR/CARD_ATR_UNRECEPTION、TUNER_INIT/START/STOP/IDLE/RUN/SET/WATCH_CREATE/WATCH_IDLE/WATCH_REMOVE/CLOSE、SECURE_CERTIFICATE、SECURE_REALTIME_CREATE/REMOVE、各種 `_SCRIPT` 版、SECURE_CURRENT_TIME_SET、SECURE_COMMON_KEY_CREATE、FORCE_RESET_SCRIPT、RESET_PREPARE_SCRIPT、RECOVERY_IDLE、STOP_PREP、ACT、SLEEP。
- パラメータ名表: `tsin_packet_size`、`tsout_packet_size`、`auto_pid_mode`、`program_number`、`v_stream_type`、`a_stream_type`、`descramble_type`、`descramble_mode`、`remux_mode`、`force_pmt_through_mode`、`payload_unit_start_disable_mode`、`system_rate`、`auto_null`、`scramble_mode`、`pmt_mode`、`pmt_ca_mode`、TS-OUT2系（`system_rate_ts_out2`、`scramble_mode_ts_out2`、`thumbnail_pid_out_ts_out2` 等）、映像系（`v_bitrate`、`v_max_bitrate`、`v_ave_bitrate`、`v_hsize_out`、`v_vsize_out`、`v_h264_profile/level`、`v_gop_size/struct`、SD系 `_sd`、低遅延系 `_bl`）、音声系（`a_bitrate`、`e_aac_*`、`e_ac3_*`、`e_mpeg_*`）。
- フロントエンド名表: `SONY SMT-LJ100`（ISDB-T）、`SONY SMT-LJ101`、`SONY SMT-MJ111`、`SONY SMT-MJ500`、`SONY SMT-LJ500`、`SONY SMT-MJ110`、`SONY CXD2831WR CXD2838`、`SONY CXD2831WR CXD2828`。
- FWパス文字列: `\SystemRoot\system32\drivers\gvmvpxz_idle.bin` 等4種。相対パス解決用の `\SystemRoot\`、`\??\` もあり。
- tmccレジストリパス: `FslDriver\tmcc\SMT_LJ100\ISDBT` 等、FE 8種分。
- `MULTI2`、`B-CAS`（ハイフン付き）の明示文字列は無い。`BCAS` は状態名としてのみ登場。

KsPropertyの実体:
- ホスト側 `IviAvCtl.dll`（6.03A同梱hotfix版）のログ文字列は `KSPROPERTY_MB86H57_PID_CMD`（6.15版では `MB86M01` 名義だった点と異なる。世代で名前が変わっている）。
- トランスコード設定はGUID `cef6f34a-3c3f-48b0-af02-9837ffaf0e76` のプロパティセット、プロパティID 1、8バイトデータで `IKsPropertySet::Set` するコードを確認。このGUIDはsysのPAGECONSセクションにも存在し、ドライバ側が受け口であることを確認した。
- 近傍GUIDとして `d045f9a6-0bab-421f-95c5-8a35b3c48a73`、`b0f1c300-871e-414f-8717-3ee10c169978`、`75adad48-def6-448c-9aa3-94b1aa11fbd3` 等がsysとDLLの両方に並ぶ。LSI_REG / SYS_CMD / PID_CMD / CAS のどれに対応するかは、今回の静的解析では1対1に確定できていない（未確定）。

フロントエンド初期化・選局列:
- sys内にFE名表とtmccレジストリ参照はあるが、初期化レジスタ列そのものは文字列・表として抽出できなかった。初期化はチップ側FW（スクリプト）の担当と推定する。HZ3のようにホストドライバから初期化列を機械抽出できる形ではない。
- 選局はホスト側 `FMDI_SetChannel(handle, Frequency, ONID, TSID, SID)` からBDA経由でドライバへ渡り、最終段はFW側とみられる。

## 3. ファームウェア形式と投入方式

4種とも共通形式:
- 先頭8バイトがASCII `MB8AC018`。続くヘッダ領域の後に高エントロピー（約7.98）本体が続き、末尾はゼロ埋め。
- 16バイトブロックの重複が多数（`trc` で最頻ブロック1,704回）あり、ECB相当のブロック暗号で暗号化されたペイロードと推定する（HZ3 FWと同型の観測）。平文の命令列・文字列は `MB8AC018` 以外ほぼ無い。
- サイズは全て256バイト境界。`idle` 232,000B、`m_m_trc` 702,208B、`h_m_trc` 782,368B、`trc` 834,944B。

投入方式:
- ドライバが `system32\drivers` のbinを読み（ZwCreateFile/ZwReadFileインポート＋パス文字列）、状態遷移BOOT→DL_FIRMでチップへ送る。
- モードに応じて使うFWが切り替わる。sys逆アセンブルで、内部フィールド値1→`gvmvpxz_m_m_trc.bin`、2→`gvmvpxz_h_m_trc.bin`、それ以外→`gvmvpxz_trc.bin` を選ぶ分岐を確認した。`idle` はアイドル／初期状態用とみられる。
- これはFZ2と同じ「ホストからRAMへプログラムを投入して動かす」方式であり、チップ内不揮発領域への書き込みではない（強い推定）。FZ2のCFW RAM投入は、この純正投入経路の横取り・差し替えに相当する。

FZ2との関係:
- FZ2のFW系統は `MB8AC031`、XZ2系は `MB8AC018`。同じMB8ACファミリで世代が違う。
- FZ2の常駐ローダはselene family（V13012900、2013年）。XZ2系（2011〜2012年）のローダがselene系かどうかは、このパッケージからは分からない（未確定）。ローダ自体はチップ側常駐であり、ホスト側ファイルには含まれない。
- したがって「FZ2のCFWがXZ2でそのまま動く」とは言えない。投入経路の考え方は共通だが、ローダ仕様・メモリマップ・hook位置は実機確認が必須。

## 4. B-CAS / TRMP / MULTI2 / TS経路

確定:
- B-CAS状態管理はドライバ側状態遷移（`E_SCE_BCAS_*`）として実装され、カード有無・有効性・ATR受信までドライバが監視する。
- ホスト側にはB-CASスレッドと `FMDI_SendBCASCommand` 等のAPIがあり、カードコマンド中継がユーザー空間まで露出する（6.15解析と一致）。
- パラメータ表に `descramble_type`、`descramble_mode`、`scramble_mode`、`pmt_ca_mode` があり、復号／再スクランブルのモード設定がドライバ→FWへ渡る設計である。
- TS出力はSTREAM-OUTとSTREAM-OUT2の2系統（ピン名・パラメータ名で確定）。OUT2はサムネイルPID等の付加出力を持つ。

推定:
- MULTI2演算はチップ内セキュリティブロック担当で、ホスト・ドライバに演算コードは無い（文字列・インポートに痕跡なし）。MB86H58仕様「MULTI2 Decrypt only」とも整合する（transcode-controlレポート参照）。
- TRMPの非同期処理はホスト側スレッド、鍵管理の実体はチップ側という分担が本命。

未確定:
- USB区間でTSが再暗号化されるか（HZ3のIVDRM相当の有無）。パラメータ名 `scramble_mode` の存在は、出力スクランブル方式を設定できることを示すが、値の意味は不明。
- ECM/EMM処理の正確な分担。

## 5. トランスコードモード切替の手がかり

確定:
- ホストAPIは `FMDI_SetTranscodeFormat(handle, mode, flag)` / `FMDI_GetTranscodeFormat`。
- 設定はKsProperty（GUID `cef6f34a-…`、ID 1、8バイト）でドライバへ渡る。
- ドライバはモードに応じてFWファイル（`m_m_trc` / `h_m_trc` / `trc`）を選び替える。つまりトランスコードの種類切替は、パラメータ変更だけでなくFW差し替えを伴う。
- パラメータ名表に映像・音声の詳細設定（ビットレート、解像度、H.264プロファイル／レベル、GOP、SD系、低遅延系）が揃っており、HR/SRモードはこれらの組み合わせで表現されるとみられる。
- オフライントランスコード（録画済みファイルの変換）はDirectShowグラフ `FmdiPushSource → Tunerフィルタ → ioOutputCallBackFilter` で、チップを変換エンジンとして使う形。ログ文字列で確認。

未確定:
- HR2/HR3/HR5/HR10/HR12/HR15、SR系のモード名と、`mode` 数値・パラメータ値・FW選択の対応表。mAgicTV本体（InstallShield cab内）が未展開のため、アプリ側のモード表は今回抽出できていない。
- `m_m` / `h_m` の意味（解像度区分と推定するが確定不可）。

なお出力保護については既存結論が変わらない。MB86H58はMULTI2再暗号化ができず、トランスコード出力はAES/3DES再保護になるため、MULTI2暗号化のままPi側B-CASで処理する前提とは両立しない見込みが強い。

## 6. FZ2（MB86M03A）との共通点・相違点

共通点:
- 富士通MB86系、MB8ACファミリFWをホストからRAM投入する方式。
- BDAフィルタ＋KsProperty制御、ホスト側にMULTI2演算なし、B-CASコマンド中継が露出。
- Sony系フロントエンド、トランスコード内蔵、STREAM-OUT/OUT2の2系統出力という構図。

相違点:
- XZ2は3波（地上・BS・CS）＋B-CASカード、MB86H58（2011年）、FW `MB8AC018`、FEはLJ100/LJ101系と推定。
- FZ2は地上波のみ、カードスロットなし地上RMP、MB86M03A（2013年）、FW `MB8AC031`、FEはMJ111、ローダはselene V13012900。
- XZ2系ドライバはスクリプト／パラメータ方式の色が濃く、FE初期化列はホスト側に出てこない。

XZ2で暗号化TS取得の評価:
- 確定: USB ID `04bb:0530`、ドライバ・FW実物、RAM投入型、パラメータ表の存在。
- 推定: bulk転送、FEはLJ100/LJ101、MULTI2はチップ内、FWはECB相当暗号化。
- 未確定: ローダ種別とhook可否、メモリマップ、TS入口、USB区間再暗号化の有無、初期化列。
- 結論: FZ2方式の考え方（投入経路を押さえて暗号化TSを取る）が通用する土台はあるが、実機のUSB列挙とローダ確認なしには「できそう」とまでは言えない。次の一手は実機を挿して列挙（VID/PID、文字列、インタフェース）と、純正FW投入前後の状態変化を見ることである。

## 7. 未確定一覧

- XZ2実機のUSB列挙（インタフェース構成、エンドポイント、転送方式の確定）
- ローダの種類（selene系か）、常駐位置、RAM投入の受け口仕様
- FE実搭載型番（LJ100/LJ101のどちらか、個体差の有無）
- KsProperty GUIDとLSI_REG/SYS_CMD/PID_CMD/CASの対応
- HR/SRモード名と数値・パラメータ・FW選択の対応表
- USB区間のTS再暗号化の有無と `scramble_mode` の値の意味
- mAgicTV本体cab内のアプリ側モード表（未展開）

いずれも実機か、InstallShield cab展開手段の追加が無いと進まない。今回で「ドライバとFWの実物が手に入り、構造がFZ2と同系統であること」までは確定した。
