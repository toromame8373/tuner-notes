# GV-MC7/HZ3 機種テーブル案（recgvmvp形式）

前提（追加条件含む）:

- 静的解析のみ。対象バイナリ未実行。純正バイナリは含めない。レジスタ値は
  `（非公開の作業メモ）` の機械抽出と 非公開の作業メモ、`README.md` に基づく。
- **B-CASはHZ3本体スロットではなくRaspberry Piホスト側カードリーダーで読む（FZ2と同じ）。**
  目標はMULTI2暗号化がかかったままのTS取り出し。本体カード関連は「使わない前提」で分離する（§6）。
- 対応するGo下書き: `hz3-device.go.draft`（コンパイル対象外、未確定値はTODO）。

凡例: **確定**=sys抽出/既存コードで裏付けあり、**推定**=VZ/HZ共通性からの推論、
**未確定**=実機プローブ必須。

## 1. 機種基本テーブル

| 項目 | HZ3案 | 根拠・区分 |
|---|---|---|
| USB ID | `04bb:052f` | INF。確定 |
| 放送波 | ISDB-Tのみ（CATVパススルーのみ、トランスモジュレーション非対応） | マニュアル・Readme。確定 |
| ブリッジ | NXP SAA7164 USB版 | FW形式・sys。確定 |
| フロントエンド | Sony SMT-MJ110/111系、MJ111可能性高 | TunerID `0x8c/0x8d`、GPIO25/26判別。系は確定、型は推定 |
| TunerID | `0x8d`想定（`[Since GV-MVP/VZ]`経路）。`0x8c`ならLJ100/101+3波経路 | sys分岐は確定、実機値は未確定 |
| ファームウェア | `NXP7164F_052F04BB.bin`、1,107,792B、SHA-256 `bff97668…babb`、版`0x21d12`=7.8.18.2 | 確定。DFU 2ステージ形式はVZ/HZと一致（stage分割実測） |
| DFU判定 | HZ式（bcd＋文字列併用）を採用 | 推定。VZ式（bcdのみ）はHZで誤判定前例あり。HZ3コールド列挙は未確定 |
| ストリームEP | `0x83`、32×42,112B | VZ/HZ共通からの推定。sysはEP動的選択・bulk/interruptのみ確定 |
| メッセージEP | OUT`0x01`/IN`0x81`、11Bヘッダ+最大256B | sys確定（フレーム）、EP番号は推定 |
| 選局範囲 | 90–773MHz、分周値=周波数/15,625（=recgvmvp `FrequencyCode`と等価） | sys確定 |
| 初期周波数 | 473,142,857Hz（13ch）を初期化後に設定 | sys確定 |

## 2. unit割り当て案

sys側は構成記述子依存でunit番号を確定できない（report §4・§9）。下表はrecgvmvp既存2機種からの推定で、
実機でunit 0デスクリプタ（`unit 0, sel=1`、HZ実績400B）を読むまで全て**推定/未確定**。

| unit | VZ（Sony 3波） | HZ（Saigawa 地デジ） | HZ3案 | 区分・備考 |
|---|---|---|---|---|
| 0 | システム（FW版・DFU再起動） | 同左想定 | 同左 | 推定 |
| 2 | EEPROM/GPIO（リセット・電源） | システム/I2C（2,3） | GPIO候補① | 未確定。§3参照 |
| 3 | — | システム/I2C | 不明 | 未確定 |
| 4 | ISDB-S復調（devicetype`0x40`） | ISDB-Tチューナー（`0x40`, TunerID`0x8b`） | **正体不明**。S復調の残骸か、別物か、欠番か | 未確定。触らないのが初期方針 |
| 5 | ISDB-T復調（`0x100`）、チューナーはreg`0xFE`越しI2C`0xC0` | ISDB-T復調（`0x100`） | ISDB-T復調（Sony）、チューナーは`0xFE`越し`0xC0` | 推定（本命）。sysの宛先バイト`0x10`（T）/`0xc2`（S）と`[0xfe,0xc0,reg,val]`形式は確定 |
| 8 | TS出力ポート状態（Stop0/Acquire1/Pause2/Run3） | 同左 | 同左 | 推定。sysのsel3・値対応は確定 |
| 9 | IVDRM（sel`0x00–0x08`）＋B-CAS（sel`0x1e–0x22`） | 同左 | IVDRM部分のみ使用、B-CAS部分は不使用（§6） | 推定。MC7系で同一かは未確定 |

I2C/GPIOの最終段（SendCommandのunit/sel）はsys未追跡。recgvmvp形式では
`I2CWrite(unit, reg, data)`（sel`0x00`）/`SetGPIO(unit, pin, state)`（sel`0x01`）に写す前提。

## 3. GPIO・起床シーケンス

sys `ChannelDecoder_SonyLJxxx::Init`（report §6、ピン番号・順序は確定、遅延単位msは推定）:

| 順 | 操作 | 備考 |
|---|---|---|
| 1 | GPIO pin0 = 0、遅延10 | リセット開始 |
| 2 | pin24 = 1、遅延50 | **TunerID`0x8c`の場合のみ**。HZ3想定`0x8d`では実行しない |
| 3 | pin0 = 1、遅延1000 | リセット解除 |
| 4 | pin22（`0x16`）= 1 | 有効化と推定 |
| 5 | `InitIsdbtDemod`→`InitIsdbtTuner`（→Broadcast=1時のみS側。HZ3では実行しない想定） | |
| 6 | 473,142,857Hz設定、型別追加レジスタ | 型別追加の詳細は抽出範囲外・未確定 |

型判別（ID`0x8d`、確定）: GPIO26≠0かつ25≠0→MJ111、26≠0かつ25=0→MJ110、
26=0かつ25=0→LJ100、26=0かつ25≠0→LJ101。いずれもMJ系はISDB-T only扱い。
GPIO読み出しのunit/selは未確定（recgvmvpにGPIO読み出し実装なし）。

既存との差分:

- VZ `InitColdHardware`: `SetGPIO(unit2, 0, 0)`→15ms→`(2,0,1)`→800ms→`(2,22,1)`→50ms の後、
  `InitISDBT`内で再度 `SetGPIO(unit5, 0, 0)`→80ms→`(5,0,1)`→1000ms。二重リセットで、
  unit2とunit5の両方にGPIOを書く。HZ3 sys列はpin0/22の1系統のみで、**どちらのunitか未確定**。
  初期実装はVZ式二重を踏襲するか、sys列1系統をunit2・unit5どちらで送るか、実機で決める（TODO）。
- HZ（Saigawa）: `SetGPIO(unit5, 0, 0)`→10ms→`(5,0,1)`→2000ms。pin22なし。待ち時間も異なる。
- コールド判定: VZは復調reg`0x0f`（`0x34`=T起床/`0x1c`=S起床）読み、HZはロック読み失敗で判定。
  HZ3では初期化前I2CReadの安全性（HZ型I2Cロック）が未確定のため、**初期実装は常にコールド初期化**が無難（README方針）。

## 4. 初期化レジスタ列（sys抽出、recgvmvp `[][2]byte`形式へ写像）

全列は `hz3-device.go.draft` に収録。ここでは構成と分岐の読み方を示す。
抽出は線形で分岐ラベルがないため、**分岐境界はアドレスの跳びと既存コード照合による推定**。

### 4.1 ISDB-T復調 `InitIsdbtDemod`（117件）

- 前半89件（`0x01=0x00`〜`0xe4=0xf4`）: LJ100/101向け基本列。recgvmvp `sonylj.InitISDBT` の
  `demodInit` とほぼ一致（recgvmvp末尾の`0xec=0x00, 0xef=0x01`のうち`0xec`は抽出になく、
  `0xef=0x01`は後半末尾にある）。
- 後半28件（`0x03=0x80, 0x09=0x10, 0x11=0x26, … 0x7d=0x80, 0xef=0x01`）: MJ110/111向け差分上書きと推定
  （report「MJ110/111向けに差分上書き」）。HZ3（MJ系想定）は**基本列＋後半上書き**を書く案。
  ただし後半がMJ共通かMJ111専用かは未確定。
- 注意: 後半先頭`0x03=0x80`は、VZ `WakeISDBT`末尾の`0x03=0x00`や選局時の`0x01=0x40`と競合しうる。
  実行順序（初期化→Wake→選局）で最終値が決まるため、順序を変えないこと。

### 4.2 ISDB-Tチューナー `InitIsdbtTuner`（52件、2分岐と推定）

- 分岐A 23件: `reg不明=0xff, 0x2c=0x44, 0x4d=0x40, … 0xd8=0x18, 0x05=0x3f, 0x02=0x00, 0x03=0x98, 0x04=0x00`。
  VZ `WakeISDBT`内`tunerInit`（LJ100、末尾`0x05=0x01`）＋`InitColdHardware`追加列
  （`0x00=0x3f, 0x02=0x00, 0x03=0x98, 0x04=0x00`）と重なる。LJ100/MJ110系と推定。
- 分岐B 29件: `0x2c=0x34, … 0x35=0x0e, 0x7e=0x01, reg不明=0x3f, 0x02=0x00, 0x03=0x48, 0x04=0x00,
  0x05=0x04, 0x06=0x10, 0x2e=0x15, 0x30=0x10, 0x45=0x58, 0x48=0x19, 0x52=0x03, 0x53=0x44,
  0x6a=0x4b, 0x76=0x00, 0x78=0x18, 0x7a=0x17, 0x85=0x06, reg不明=0x01`。LJ101/MJ111系と推定（選局分岐と対応）。
- `reg=None` 3件は抽出でレジスタ番号が取れていない（値`0xff/0x3f/0x01`）。
  VZ照合では分岐A先頭は`0xff=0xff`、追加列先頭は`0x00=0x3f`が候補だが、**確定扱いしない（TODO）**。
- HZ3がMJ111なら分岐B、MJ110なら分岐Aが本命。型確定まで両方保持し、GPIO判別で切り替える設計にする。

### 4.3 ISDB-S側（HZ3では不使用）

`InitIsdbsDemod` 42件はrecgvmvp `InitISDBSDemod`と一致、`InitIsdbsTuner`は抽出1件のみ
（recgvmvpは複数バイト書き込みを含む）。HZ3地デジ専用では**どちらも実行しない**。
unit4がS復調として存在しても初期化しない前提。ただし「S側をスリープさせる必要があるか」は§5参照。

## 5. WakeISDBT・選局・ロック判定

### WakeISDBT（`EnableISDBS(0)`相当、sys抽出31件の前半）

HZ3案（S側スリープを除いた地デジ起床のみ）:

```
復調: 0x1c=0x2a → 0x0f=0x34 → 0x1c=<LNA/ATT値> → 0x1e=0xa2 → 0x1f=0x08
チューナー初期化（§4.2の型別分岐）
復調: 0x03=0x00   ※VZ WakeISDBT末尾。sys抽出のEnableISDBS前半には明示なし（InitIsdbtTuner側か要確認）
```

- LNA/ATT: sysはレジストリ`IsdbtLNA/IsdbtATT`から取得。VZ実装は`0x1c`を
  LNA有効`0x28`/無効`0x38`、ATT有効で`|0x0c`。抽出先頭の`0x1c=0x2a`は固定値の可能性があり、
  2回目の`0x1c`（値不明）がLNA/ATT反映と推定。既定値は未確定（VZは`lna=false, att=false`→`0x38`）。
- 差分（VZ）: VZ `WakeISDBT`は上記に加えBS側スリープ一式
  （S復調`0x1c=0xaa,0x1e=0x20,0x1f=0xaa`、Sチューナー`0x04=0x40,0x0e=0x2f,0x16=0x00,0x02=[0x0c,0xf6],0x19=0x40,0x20=0x08`、
  S復調`0x17=0x01`）を実行する。HZ3では**unit4の正体が分かるまでS側スリープを送らない**のが初期方針。
  もしunit4がS復調として生きていて干渉する場合は、スリープ列だけ追加する（条件付きTODO）。
- 差分（HZ）: SaigawaにWake概念なし。初期化1回＋選局のみ。

### 選局 `SetIsdbtFrequency`（sys確定、2型）

共通前段: 復調`0x25=0x00, 0x23=0x4d`。分周値`n=周波数/15,625`。

| 型 | チューナー書き込み | 備考 |
|---|---|---|
| LJ100/MJ110型 | `0x11=0x00, 0x13=0x15, 0x14=n下位, 0x15=n上位`（＋VZ実装は`0x11=0x02`追加。sys抽出にはなし） | VZ `TuneISDBT`と一致（`0x11=0x02`のみ差） |
| LJ101/MJ111型 | `0x0f=0x00, 0x0c=0x15, 0x0d=n下位, 0x0e=n上位, 0x1f=0x87, 0x20=0x1f, 0x21=0x87, 0x22=0x1f`、333MHz境界で`0x80=0x41/0x01`切替、`0x0f=0x01` | 境界の大小と値の対応はreport記載の範囲で推定（要実機確認） |

共通後段: 復調`0x01=0x40, 0x23=0x4c`。
HZ（Saigawa）は周波数テーブル15レジスタ方式で全く異なる。CATVパススルーは周波数表追加で対応可能（90–773MHz内）。

### ロック判定

- sys `GetIsdbtLockState`: 遅延100後、復調reg`0x80`ビット`0x28`=0 かつ reg`0xb0`下位ニブル≧8。確定。
- VZ現行 `LockISDBT`: `0x80 & 0x3f == 0`（BonDriver準拠に厳格化済み。`0x28`のみだと無信号chで誤ロックした前例）。
- HZ（Saigawa）`ReadLock`: sysと同じ`0x28`マスク。
- HZ3案: **VZ式`0x3f`マスクを初期値**とし、実機で無信号ch・有信号chの`0x80/0xb0`生値を記録して確定する。
  信号品質（reg`0xb3`, BER`0x9d/0xa0/0xa3`）、信号強度（reg`0x8b` 3バイト＋換算表101件）、
  C/N（VZ式`0x8b–0x8d`）は任意機能として後回し可。

## 6. 本体B-CAS不使用前提での必要／不要の切り分け（重要）

暗号化の層は2つある。混同しないこと。

1. **MULTI2（放送波）**: 残したい層。Pi側カードリーダー＋Mirakurun側で処理する。
2. **IVDRM（USB区間、AES-128-CBC）**: recgvmvpがunit9認証で鍵を受けてホスト側で復号する層。
   これを解かないとMULTI2暗号化TS自体が取り出せない見込み。**本体カード不使用でもIVDRMは必要**と推定。

| 部分 | 要否 | 根拠・備考 |
|---|---|---|
| DFUファーム転送 | 必要 | §1 |
| unit0デスクリプタ読み | 必要（初回プローブ） | unit割り当て確定のため |
| GPIO起床・復調/チューナー初期化・Wake・選局・ロック | 必要 | §3–5 |
| unit8状態遷移（Prepare/Run/Pause/Stop） | 必要 | VZ/HZ共通。`PrepareStreamUnit`末尾のunit9 sel`22`（8B）は意味不明のため**条件付き**（下記） |
| EP83受信（32×42,112B） | 必要 | 推定 |
| IVDRM認証（unit9 sel`0x00–0x05`）・WatchDog（sel`0x06–0x08`） | 必要と推定 | VZ/HZ完全共通。MC7系で同一か未確定。最大リスク |
| IVDRM TS復号（鍵パケット`FORIVFROMNXP`、AES-CBC） | 必要と推定 | 解いた先がMULTI2暗号化TSであることを実機で確認する |
| `InitInternalBCAS`一式 | **不要（実行しない）** | 本体カード初期イベント/リクエスト |
| unit9 B-CAS sel`0x1e`（GetCardInfo）/`0x1f`（GetCardStatus）/`0x20`（GetEvent）/`0x21`（CompleteEvent）/`0x22`（SetRequest） | **不要（実行しない）** | sysでもホスト側はB-CAS Id取得（sel`0x1e`, 262B）のみでカード処理はFW側と推定 |
| miniB-CAS・本体スロット | 不要 | カードはPi側リーダーへ |
| ISDB-S初期化/Wake/選局/TSID | 不要 | 地デジ専用 |
| `PrepareStreamUnit`内のunit9 sel`22`書き込み | 未確定・条件付き | B-CAS系sel`0x22`とは別番号（10進22=`0x16`）。ストリーム準備の一部か不明。初期実装ではVZ/HZ通り実行し、TSが出ない場合の切り分け対象にする |
| PIDフィルタ設定（`CasSetPID/ClearPID`と命名されたsel`0x00/0x01`） | 未確定 | 実体はIVDRM初期化と重なる番号。ECM PIDがFW側で落とされないか実機確認（PAT/PMT/ECMの有無、tscビット） |

**未確定の核心**: 本体カード未挿入・`InitInternalBCAS`未実行の状態で、FWが
(a) MULTI2暗号化TSをそのまま出すか、(b) TSを出さない/ヌル化するか、(c) ECM等を落とすか。
sys解析ではTS受信経路に復号・PIDフィルタはなく、カード処理はFW側と推定されるため、
ホスト側からは判定できない。実機での最初の確認項目とする（カード未挿入で認証→選局→EP83取得→
tsc/ECM PID確認）。ここが(b)なら難易度が跳ね上がる。

## 7. 既存VZ/HZとの差分まとめ

| 項目 | VZ | HZ | HZ3案 |
|---|---|---|---|
| フロントエンド | Sony LJ100/MJ110、3波 | Saigawa、地デジ | Sony MJ110/111系、地デジ |
| WakeISDBT | BSスリープ込み | なし | BSスリープなし（unit4不明のため） |
| GPIO | unit2＋unit5二重、pin0/22 | unit5、pin0、2000ms | sys列pin0/22（pin24は`0x8c`時のみ）、unit未確定、1000ms |
| 復調初期化 | 基本列89件相当 | Saigawa専用94件 | 基本列＋MJ上書き28件 |
| チューナー初期化 | 分岐A相当 | Saigawa専用 | MJ111なら分岐B、MJ110なら分岐A |
| 選局レジスタ | `0x11/0x13/0x14/0x15` | 周波数テーブル15件 | MJ111型は`0x0d/0x0e`＋`0x1f–0x22,0x80` |
| ロック判定 | `0x80&0x3f`（厳格化済み） | `0x80&0x28` | `0x3f`初期値、実機で確定 |
| コールド判定 | reg`0x0f`読み | ロック読み失敗 | 常にコールド初期化（初期実装） |
| DFU判定 | bcdのみ | bcd＋文字列 | HZ式を採用（推定） |
| B-CAS | 本体スロットで復号 | 本体スロットで復号 | **本体不使用、Pi側リーダー。MULTI2暗号化TSを出す** |
| IVDRM/WatchDog/EP83/unit8 | 共通 | 共通 | 共通と推定（要実機確認） |

## 8. 実機プローブ順序（推奨）

1. コールド/ウォーム両状態のUSB記述子（bcdDevice・iProduct・IF構成）とunit0デスクリプタ。
2. GPIO25/26読み出し可否と値（MJ110/MJ111確定）、GPIO書き込みunit（2か5か）の切り分け。
3. DFU転送→unit9 IVDRM認証・WatchDog（本体カード未挿入、`InitInternalBCAS`なし）。
4. GPIO起床→復調（基本＋上書き）→チューナー（型別分岐）→Wake（Sスリープなし）→13ch選局→ロック生値記録。
5. unit8 Run→EP83取得。IVDRM復号後のTSでtscビット・ECM PID・PAT/PMTを確認（MULTI2暗号化のままか）。
6. 無信号chでロック誤判定がないか（`0x28` vs `0x3f`マスク確定）。
