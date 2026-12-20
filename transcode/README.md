# FZ2 / XZ2 ハードウェアトランスコード制御 調査レポート

対象: GV-MVP/FZ2（MB86M03A）、GV-MVP/XZ2（MB86H58）。
材料: `~/workspace/xz2-analysis/README.md`、`~/workspace/fz2-bondriver/`（knowledge.md、board/fz2.json、tools/fz2_tune.c）、`~/memory/topics/gv-mvp-fz2.md`、公開情報（I-O DATA公式仕様、富士通/Socionextチップ資料）。
純正バイナリ・シリアル番号は含めない。平文TS経路の実装、鍵抽出、復号回避手順は扱わない。

## 結論（先に要点）

1. **両機種ともハードウェアトランスコードを内蔵する（確定）。** FZ2は最大約12倍（HR18、約1.3Mbps）、XZ2は最大15倍（HR15、約1.6Mbps、BS約24Mbps基準）。
2. **ただし出力保護の方式が、ユーザーの前提（MULTI2暗号化のまま取り出し、Pi側B-CASで処理）と両立しない見込みが強い。**
   - MB86H58のセキュリティ仕様は「MULTI2（Decrypt only）／AES・3DES（暗号化）」と明記されている。つまりチップはMULTI2で**復号はできても再暗号化はできない**。トランスコード出力の再保護はAES/3DES側になる。
   - MB86M01/02/03もブロック図上「MULTI2/AES Decryption → … → AES Encryption」で、出口はAES暗号化。MULTI2再暗号化の経路は見当たらない。
   - したがってトランスコード後のストリームは、放送波のECM＋MULTI2スクランブルという形にはならない。Pi側B-CASカードで処理できる形（ECMを残したMULTI2暗号化TS）には**ならない**、というのが現時点の結論（H58は仕様明文で確定寄り、M03はブロック図からの強い推定）。
3. **制御経路の入口は分かっているが、モード切替のコマンド値は未確定。** 純正側はBDAフィルタ（M03系は `MB86M01/02/03 TransCoder(n)` フィルタが別立て、H58系はチューナーフィルタ内蔵と推定）＋KsProperty（`KSPROPERTY_MB86M01_LSI_REG` / `SYS_CMD` / `PID_CMD`、`KSPROPSETID_MB86M01_CAS`）で話す。どのSYS_CMD値・レジスタ値がHRモード選択に対応するかは、ドライバsys実物か実機観測なしには分からない。
4. **現在のselene-fz2にトランスコードを足す見込みは、技術的入口（CFWのPEEK/POKE・I2C・STREAM制御は既にある）としてはあるが、実用上の意味が前提と衝突する。** 足せたとしても出てくるのはAES再保護された（あるいは保護なしの）H.264ストリームで、「MULTI2暗号化のまま」という現在の出力前提を満たさない。平文で出る形になるなら、それはユーザーが明示した境界の外である。
5. XZ2を買った場合、自作側でトランスコードを使うまでの道筋は「フルサポートソフト（ドライバ入り）解析 → 実機列挙・ローダ確認 → モード切替コマンド特定 → 出力保護形式の実測」の順で、壁はコマンド値の特定と出力保護形式の両方。純正mAgicTV GTで使うだけなら当然そのまま使える。

## 1. トランスコードモード一覧

### FZ2（公式仕様、確定）

地上波のみ。DRは約17Mbps。HR系は解像度維持（最大1440×1080）、SR系は720×480。

| モード | 形式 | ビットレート | 備考 |
|---|---|---|---|
| DR | MPEG2-TS | 約17Mbps | 放送のまま |
| HR2 | H.264 | 12Mbps | |
| HR3 | H.264 | 8Mbps | |
| HR5 | H.264 | 4.8Mbps | |
| HR7 | H.264 | 3.4Mbps | |
| HR10 | H.264 | 2.4Mbps | |
| HR12 | H.264 | 2Mbps | |
| HR15 | H.264 | 1.6Mbps | |
| HR18 | H.264 | 1.3Mbps | 最大約12倍 |
| SR4 | H.264 720×480 | 6Mbps | |
| SR8 | H.264 720×480 | 3Mbps | |
| SR16 | H.264 720×480 | 1.5Mbps | |
| SR24 | H.264 720×480 | 1Mbps | |

転送用モード（約2.0Mbps〜512kbps）も別にある。

### XZ2（公式仕様＋同世代機の公開資料）

3波（地上・BS・CS）。DRはBS約24Mbps／地上約17Mbps。トランスコード記録は約12Mbps〜1Mbps、最大1920×1080。HR15は約1.6MbpsでBS基準15倍。HR10以上では字幕データが保存されない。Netbook SDモード（視聴時にSDへリアルタイム変換）もある。

モードの段数・各ビットレートの完全な表は、XZ2単体の公式ページでは「mAgicTVで録る」へのリンク先に委ねられていて今回確定できていない。同チップ・同世代のGV-MVP/XSW・XSではHR2/HR3/HR5/HR10/HR12/HR15（12/8/4.8/2.4/2/1.6Mbps）とSR4〜SR24が確認でき、XZ2もほぼ同じ表と推定するが、**XZ2固有の表としては未確定**。

## 2. 制御経路（既存資料から分かる範囲）

確定（XZ2アップデータ解析より）:
- ホスト側はDirectShow/BDAフィルタ群（Corel/InterVideo TVX系）。制御中心は `IviAvCtl.dll`、選局は `FMDI_SetChannel(handle, Frequency, ONID, TSID, SID)`。
- ドライバとは `IKsControl` のKsProperty経由。プロパティ名はH58機でも `MB86M01` 名義で共通:
  - `KSPROPERTY_MB86M01_LSI_REG`（Get/Set）— LSIレジスタ読み書き
  - `KSPROPERTY_MB86M01_SYS_CMD` — システムコマンド
  - `KSPROPERTY_MB86M01_PID_CMD` — PID関連（EMM PID設定ログと併記）
  - `KSPROPERTY_MB86M01_STREAM_FIXED_SIZE`
  - `KSPROPSETID_MB86M01_CAS` — CAS用プロパティセット
- フィルタ名表に `MB86M01/02/03 (n) ISDB-T/S Tuner(1)/(2)` と **`MB86M01/02/03 TransCoder(n)`** が並ぶ。M03世代ではトランスコーダがチューナーと別フィルタとして露出する。
- H57/58側にTransCoderフィルタ名が無い。H58はトランスコード内蔵で別フィルタ化されていないためと推定（XZ2解析レポートの推定を踏襲）。

推定:
- 録画モード（DR/HR/SR）選択は、アプリ→IviAvCtl→（TransCoderフィルタ or チューナーフィルタ）→KsProperty（SYS_CMDないしLSI_REG）→ドライバ→チップ、という経路で、チップ側のパイプライン構成（復号→トランスコード→再暗号化→出力）を切り替える。
- PID_CMDは、トランスコード対象PID（映像・音声・字幕）の選別にも使われている可能性がある（EMM PIDの痕跡しか確認できていないため推定止まり）。

未確定:
- モード切替に対応するSYS_CMDの値、LSIレジスタアドレスと値、初期化列。
- トランスコード開始・停止のシーケンス、出力ストリームの形式（TSか、固定サイズ区切りか。`STREAM_FIXED_SIZE` の意味）。
- これらはドライバsys実物（フルサポートソフト）か、純正動作中のUSBキャプチャ／実機観測がないと特定できない。XZ2の6.15アップデータにはドライバが入っておらず、ここが現在の最大の材料不足。

## 3. selene-fz2にトランスコードを足せるか

現在のselene-fz2（確定、knowledge.mdより）:
- CFWをRAM投入し、hook経由でPEEK/POKE/I2CXFER/START/STOPを叩く。FE電源ビット、MJ111初期化、選局、TS入口値（`ts.in0=0x06070000`、`ts.in1=0x04000000`）まで実測済み。
- 出力はMULTI2暗号化のままのTS（scrambled多数、ECM残存）。トランスコーダは一切起動していない。

足す場合に既にあるもの:
- チップ内レジスタ・メモリへの読み書き口（POKE/PEEK）と、ストリーム開始・停止の制御。つまり「コマンド値を知っていれば送れる」土台はある。

足りないもの:
- トランスコーダ有効化・モード設定のコマンド／レジスタ値一式（純正ドライバの送信列か実機観測が要る。FZ2純正手順の再現はdiag62までTSが出なかった経緯があり、純正列の完全再現は容易でないことが実証済み）。
- トランスコード入力として、復号済み映像をチップ内部でどう供給するか（純正はTRMPモジュール＋descramble設定と一体とみられ、CFW経路ではTRMP自体を消す方針と衝突する）。
- 出力側の受け口（H.264ストリームの形式、AES再保護の鍵管理。`KsMethod Release ContentsKey` の痕跡から、純正はコンテンツ鍵で保護する設計）。

そして決定的な点として、**足せたとしても出力は前提を満たさない**（次節）。したがって「selene-fz2にHRモードを追加する」ことは、現在の方針の範囲では推奨できない。やるなら方針変更（出力保護の扱いをどうするか）の決定が先になる。

## 4. 出力保護の評価（確定／推定／未確定）

確定:
- MB86H58（XZ2）のセキュリティ仕様は「AES、3DES、MULTI2（Decrypt only）」。ブロック図も入口「MULTI2/AES/3DES Decryption」→出口「AES/3DES Encryption」。MULTI2再暗号化機能はチップに無い。
- トランスコードは映像を復号して再エンコードする処理であり、放送波のMULTI2スクランブルをそのまま引き継ぐことは原理的にできない（スクランブルは元のMPEG2ペイロードに対するもの）。
- 純正録画ファイルはContentsKey等の保護下にあり、ムーブ／ダビングの枠組み（TRMP、B-CAS）で管理される。HR録画番組も編集・BD保存は純正ソフト経由で、素のファイルとして自由に扱える形ではない。

強い推定:
- MB86M03A（FZ2）も同型。ブロック図は入口「MULTI2/AES Decryption」→出口「AES Encryption」で、MULTI2再暗号化の経路が無い。FZ2純正のHR録画もAES系の再保護下にある。
- したがって両機種とも、トランスコード出力が「ECM付きMULTI2暗号化TS」になることはなく、Pi側B-CASカードで処理する現在の下流構成とは両立しない。

未確定:
- AES再保護の正確な形式（鍵の生成・受け渡し、TSパケット単位かファイル単位か）。純正FW／ドライバの内部であり、静的解析の材料が不足している。
- 保護なし（平文H.264）で出すモードがチップ設定として存在するか。存在したとしても、それを使うことはユーザーの明示境界（復号済みTSを出さない）の外であり、本レポートでは手順化しない。

## 5. XZ2を買った場合の道筋と壁

自作側でトランスコードを使えるようにするまでの順序:
1. フルサポートソフト（ドライバsys/inf入り）入手と静的解析。KsPropertyの実装、SYS_CMD値表、初期化列の抽出が目的。6.15アップデータでは材料不足が確定している。
2. 実機のUSB列挙確認（VID/PID、ローダ文字列、selene系かどうか）。FZ2方式のCFW RAM投入が効くかの判定はここ。
3. DR経路（暗号化TS取得）の確立。ここまではFZ2と同系統で見込みがある（未確定だが追い風）。
4. トランスコードのモード切替コマンド特定と出力形式の実測。ここが最大の壁で、純正動作の観測（USBキャプチャ等）かドライバ解析の深掘りが要る。
5. 出力保護形式の判定。AES再保護である以上、Pi側B-CAS前提とは両立しないため、「何のためにトランスコードを使うか」の方針決定が必須。容量節約だけが目的なら、DR暗号化TSをPi側で受けてから、復号後の下流でソフトウェア／別ハードウェア変換する方が前提と矛盾しない。

壁のまとめ:
- コマンド値が公開情報に無い（データシート非公開、ドライバ解析か実機観測が必須）。
- 出力保護がAES再保護で、MULTI2前提と両立しない（仕様上ほぼ確定）。
- XZ2はB-CASカード機であり、純正トランスコードはカード＋TRMPの枠組みと一体。カードをPi側に置く現在の構成では、純正経路の再現自体が前提とずれる。

## 6. 代替案（前提と両立する容量節約）

- 現行どおりFZ2/XZ2からはDRのMULTI2暗号化TSを取り出し、Pi側B-CASで処理した後の下流で変換する。Pi 5のCPU変換は遅いが、録画後のバッチ変換や、PC側（Core Ultra 5 245K、内蔵グラフィックのQSV等）での変換なら実用的。
- トランスコード内蔵チューナーの機能自体を活かしたい場合は、純正ソフトでのHR録画（保護付きファイルとして管理される形）として使うのが、境界内での正直な使い方になる。

## 出典

- I-O DATA GV-MVP/FZ2 仕様（モード一覧）: https://www.iodata.jp/product/av/tidegi/gv-mvpfz2/spec.htm
- I-O DATA GV-MVP/XZ2 製品・仕様: https://www.iodata.jp/product/av/tidegi/gv-mvpxz2/ 、https://www.iodata.jp/product/av/tidegi/gv-mvpxz2/spec.htm
- MB86H57/MB86H58 ファクトシート（Security: AES, 3DES, MULTI2(Decrypt only)）: https://pdf.dzsc.com/99999/201011110390808.pdf
- MB86M01/M02/M03 資料（ブロック図: MULTI2/AES Decryption → AES Encryption）: https://socionextus.com/wp-content/uploads/2015/10/SPBG_H264_Placeshifting_TB-web.pdf
- 同世代機のモード表（GV-MVP/XSW）: https://www.itmedia.co.jp/pcuser/articles/1102/09/news022_2.html
- 既存解析: `~/workspace/xz2-analysis/README.md`、`~/workspace/fz2-bondriver/docs/knowledge.md`
