#!/usr/bin/env python3
"""GV-MC7/HZ3 (USB 04bb:052f) 実機確認スクリプト。

範囲は記述子・unit・DFU 形式の確認まで:
  - USB デバイス/設定/インタフェース/エンドポイント記述子の表示
  - 文字列 index 0x20 の版数取得 (コールド/ウォーム判定材料)
  - unit 0 デスクリプタ読み取り (recgvmvp のメッセージ形式、読み取り専用 GET)
  - ファームウェア .bin 形式パーサ (ヘッダ・BSL・本体範囲・チェックサム検証)

やらないこと:
  - DFU 転送そのもの (形式確認と転送計画の表示まで)
  - TS 受信、復号、鍵関連の処理
  - 本体カード初期化・APDU 中継 (内蔵 miniB-CAS リーダーをホスト側から
    カードリーダーとして使う下調べとして、--card-probe でカード有無と
    ATR 取得可否の応答観察だけ行う。物理カード前提)
  - I2C / GPIO 操作 (初期化前 I2CRead でロックする前例が HZ にあるため)

pyusb は USB を触る経路でのみ遅延 import する。ファームウェアパーサと
メッセージ組み立ては pyusb なしで動く (テスト対象)。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import struct
import sys
from dataclasses import asdict, dataclass, field

VID = 0x04BB
PID = 0x052F

# 解析済み HZ3 ファームウェアの既知値 (非公開の作業メモ)。照合用で、必須条件ではない。
KNOWN_FW_SIZE = 1_107_792
KNOWN_FW_SHA256 = "bff976680abdb4a9da80c3b0e30611dc7a9cdc1d0fddb2888a641a7ec7f6babb"
KNOWN_FW_VERSION = 0x00021D12

# --- recgvmvp internal/saa7164usb (message.go / client.go) 準拠の定数 ---
HEADER_SIZE = 11
MAX_MESSAGE = 0x10B          # 267
MAX_PAYLOAD = MAX_MESSAGE - HEADER_SIZE  # 256
CMD_SET_CUR = 0x01
CMD_GET_CUR = 0x81
CMD_GET_LEN = 0x85
CMD_FLAG_INTERRUPT = 0x02
CMD_FLAG_CONTINUE = 0x10
RESP_FLAG_ERROR = 0x01
RESP_FLAG_CONTINUED = 0x10
SEL_FW_STATUS = 0x08         # unit 0
SEL_FW_VERSION = 0x09        # unit 0
SEL_UNIT0_DESCRIPTOR = 0x01  # unit 0 (HZ 実機: GetLen size=4 -> 400 バイト)
UNIT_CAS = 9
SEL_CAS_CARD_INFO = 0x1E     # GetCardInfo 262 バイト (観察用のみ)
SEL_CAS_CARD_STATUS = 0x1F   # GetCardStatus 4 バイト (観察用のみ)
SEL_CAS_EVENT = 0x20         # GetEvent 540 バイト (観察用のみ、イベントを消費しうる)
# sel 0x21 CompleteEvent / 0x22 CardAccessSetRequest は送らない (APDU 中継は実装しない)


# ---------------------------------------------------------------------------
# メッセージ組み立て / 解析 (recgvmvp message.go + client.go Command 準拠)
# ---------------------------------------------------------------------------

@dataclass
class Header:
    id: int
    flags: int
    size: int
    command: int
    selector: int
    seq: int

    def marshal(self, data: bytes) -> bytes:
        if self.size != len(data):
            raise ValueError(f"頭の size ({self.size}) とデータの長さ ({len(data)}) が合わない")
        if HEADER_SIZE + len(data) > MAX_MESSAGE:
            raise ValueError(f"命令が長すぎる ({HEADER_SIZE + len(data)} バイト)")
        return struct.pack(
            "<BBHIHB", self.id, self.flags, self.size,
            self.command, self.selector, self.seq,
        ) + data

    @classmethod
    def unmarshal(cls, frame: bytes) -> tuple["Header", bytes]:
        if len(frame) < HEADER_SIZE:
            raise ValueError("返事が頭より短い")
        id_, flags, size, command, selector, seq = struct.unpack_from("<BBHIHB", frame)
        data = frame[HEADER_SIZE:]
        if size < len(data):
            data = data[:size]
        return cls(id_, flags, size, command, selector, seq), data


def build_command_frames(unit: int, command: int, selector: int,
                         data: bytes, seq: int) -> list[bytes]:
    """recgvmvp Client.Command と同じ分割: 256 バイトずつ、flags=0x02 (+継続 0x10)。"""
    if not data:
        raise ValueError("中身の無い命令は送れない (recgvmvp と同じ制約)")
    frames = []
    for off in range(0, len(data), MAX_PAYLOAD):
        part = data[off:off + MAX_PAYLOAD]
        flags = CMD_FLAG_INTERRUPT
        if off + MAX_PAYLOAD < len(data):
            flags |= CMD_FLAG_CONTINUE
        frames.append(Header(unit, flags, len(part), command, selector, seq).marshal(part))
    return frames


@dataclass
class Response:
    header: Header
    data: bytes
    is_error: bool
    frames: int


def reassemble_response(frames: list[bytes], unit: int, selector: int,
                        seq: int) -> Response:
    """継続フラグが消えるまでつなげる。unit/sel/seq 不一致のフレームは読み飛ばす
    (recgvmvp Client.Command の照合と同じ)。"""
    data = b""
    last: Header | None = None
    used = 0
    for frame in frames:
        h, d = Header.unmarshal(frame)
        if h.id != unit or h.selector != selector or h.seq != seq:
            continue
        used += 1
        last = h
        data += d
        if h.flags & RESP_FLAG_ERROR:
            return Response(h, data, True, used)
        if not (h.flags & RESP_FLAG_CONTINUED):
            return Response(h, data, False, used)
    if last is None:
        raise ValueError("一致する返事が無い")
    raise ValueError("続きの返事が途中で終わった (継続フラグが残っている)")


# ---------------------------------------------------------------------------
# 版数文字列 (index 0x20) とコールド/ウォーム判定材料
# ---------------------------------------------------------------------------

def decode_version(v: int) -> str:
    """純正ドライバの分解 (非公開の作業メモ §5): a.b.c.d。"""
    a = (v >> 10) & 0x3F
    b = (v >> 5) & 0x1F
    c = v & 0x1F
    d = v >> 16
    return f"{a}.{b}.{c}.{d}"


@dataclass
class VersionString:
    raw: str
    support_mask: int | None
    version: int | None

    @property
    def version_str(self) -> str | None:
        return decode_version(self.version) if self.version is not None else None


def parse_version_string(s: str) -> VersionString:
    """文字列 index 0x20: 先頭2文字=16進 support mask、次8文字=16進32bit版数。
    例 recgvmvp: "0300011d07" / "0300021d14"、DFU 中は "01..." で始まる前例。"""
    s = s.strip()
    mask = version = None
    if len(s) >= 10 and re.fullmatch(r"[0-9a-fA-F]{10,}", s):
        mask = int(s[0:2], 16)
        version = int(s[2:10], 16)
    return VersionString(s, mask, version)


def classify_state(bcd_device: int | None, i_product: str | None,
                   version_raw: str | None, has_dfu_interface: bool) -> dict:
    """コールド/ウォームの判定材料を並べ、推定を返す (HZ3 では未確定)。

    前例: VZ は bcdDevice!=0x0100 がコールド。HZ は DFU 中でも bcdDevice=0x0100
    なので bcd 単独では判定できず、文字列 (DFU/Boot、index 0x20 の "01" 始まり)
    と DFU インタフェース有無を併用する (recgvmvp IsDFUDevice と同じ観点)。
    """
    reasons: list[str] = []
    dfu_like = False
    if has_dfu_interface:
        dfu_like = True
        reasons.append("DFU クラス (0xFE/0x01) のインタフェースがある")
    for label, s in (("iProduct", i_product),):
        if s and ("DFU" in s or "Boot" in s):
            dfu_like = True
            reasons.append(f"{label} に DFU/Boot を含む: {s!r}")
    if version_raw and version_raw.startswith("01"):
        dfu_like = True
        reasons.append(f"文字列 0x20 が '01' で始まる: {version_raw!r}")
    if bcd_device is not None:
        reasons.append(f"bcdDevice=0x{bcd_device:04x}"
                       + (" (ウォーム前例値)" if bcd_device == 0x0100 else " (VZ ではコールド側)"))
    if dfu_like:
        state = "cold/dfu-like"
    elif bcd_device == 0x0100:
        state = "warm-like"
    elif bcd_device is not None:
        state = "cold-like (bcd のみ、文字列で裏取りできていない)"
    else:
        state = "unknown"
    return {"state": state, "reasons": reasons,
            "note": "HZ3 実機での確定判定ではない。材料の記録が目的"}


def parse_string_descriptor(raw: bytes) -> str:
    """USB 文字列記述子 (bLength, bDescriptorType=3, UTF-16LE...) を文字列化。"""
    if len(raw) < 2:
        return ""
    body = raw[2:raw[0]] if raw[0] <= len(raw) else raw[2:]
    return body.decode("utf-16-le", errors="replace").rstrip("\x00")


# ---------------------------------------------------------------------------
# ファームウェア .bin 形式パーサ (非公開の作業メモ のコンテナ形式)
# ---------------------------------------------------------------------------

@dataclass
class StageInfo:
    name: str
    header_offset: int
    firm_blocks: int
    bsl_blocks: int
    reserved: int
    version: int
    image_offset: int        # ホストが無加工で送る範囲の開始 (= header_offset)
    image_len: int           # (firm+bsl+1)*16
    bsl_offset: int
    bsl_len: int
    body_offset: int
    body_len: int            # firm*16 - 16 (トレーラ分を除く)
    trailer_offset: int
    stored_checksum: int | None
    computed_checksum: int | None
    trailer_leading_zeros: bool | None

    @property
    def checksum_ok(self) -> bool:
        return (self.stored_checksum is not None
                and self.stored_checksum == self.computed_checksum
                and bool(self.trailer_leading_zeros))

    def dfu_plan(self, chunk: int = 0x1000) -> dict:
        """転送計画のみ (送らない)。recgvmvp は最終チャンクを 4096 に 0 埋めし、
        純正ドライバは min(wTransferSize, 0x1000) チャンク + 長さ0 DNLOAD で完了。"""
        blocks = -(-self.image_len // chunk)
        return {"image_offset": self.image_offset, "image_len": self.image_len,
                "chunk": chunk, "blocks": blocks,
                "last_chunk_len": self.image_len - (blocks - 1) * chunk}


@dataclass
class FirmwareReport:
    size: int
    sha256: str
    container: dict
    stages: list[StageInfo]
    bsl_strings: list[str]
    bsl_vid_pid_offsets: list[int]
    checks: list[dict] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return all(c["ok"] for c in self.checks if c["level"] == "error")

    def to_dict(self) -> dict:
        d = asdict(self)
        for s, stage in zip(d["stages"], self.stages):
            s["version_str"] = decode_version(stage.version)
            s["checksum_ok"] = stage.checksum_ok
            s["dfu_plan"] = stage.dfu_plan()
        d["ok"] = self.ok
        return d


def _u32x4(data: bytes, off: int) -> tuple[int, int, int, int]:
    return struct.unpack_from("<IIII", data, off)


def _parse_stage(data: bytes, name: str, header_offset: int) -> StageInfo:
    firm, bsl, reserved, version = _u32x4(data, header_offset)
    image_len = (firm + bsl + 1) * 16
    bsl_offset = header_offset + 16
    bsl_len = bsl * 16
    body_offset = bsl_offset + bsl_len
    body_len = firm * 16 - 16 if firm >= 1 else 0
    trailer_offset = body_offset + body_len
    stored = computed = None
    zeros = None
    if firm >= 1 and trailer_offset + 16 <= len(data):
        trailer = data[trailer_offset:trailer_offset + 16]
        zeros = trailer[:12] == b"\x00" * 12
        stored = struct.unpack_from("<I", trailer, 12)[0]
        computed = sum(data[body_offset:body_offset + body_len]) & 0xFFFFFFFF
    return StageInfo(name, header_offset, firm, bsl, reserved, version,
                     header_offset, image_len, bsl_offset, bsl_len,
                     body_offset, body_len, trailer_offset, stored, computed, zeros)


def parse_firmware(data: bytes) -> FirmwareReport:
    """コンテナ形式を検証する。本体は暗号化されている前提で、復号はしない。
    チェックサムは暗号文に対する単純バイト和なので復号なしで検証できる。"""
    checks: list[dict] = []

    def check(name: str, ok: bool, detail: str, level: str = "error") -> None:
        checks.append({"name": name, "ok": bool(ok), "detail": detail, "level": level})

    check("size_multiple_of_16", len(data) % 16 == 0, f"size={len(data)}")
    if len(data) < 0x20:
        check("minimum_size", False, f"size={len(data)} < 0x20")
        return FirmwareReport(len(data), hashlib.sha256(data).hexdigest(),
                              {}, [], [], [], checks)

    c_firm, c_bsl, c_reserved, c_version = _u32x4(data, 0)
    container = {"firm_blocks": c_firm, "bsl_blocks": c_bsl,
                 "reserved": c_reserved, "version": c_version}
    check("container_header", c_firm == 0 and c_bsl == 0 and c_version == 3,
          f"firm={c_firm} bsl={c_bsl} version={c_version} (期待 0/0/3)", "warning")
    check("container_total_blocks", c_reserved * 16 == len(data),
          f"reserved*16={c_reserved * 16} size={len(data)}", "warning")

    stage1 = _parse_stage(data, "stage1_bootloader", 0x10)
    off2 = 0x10 + stage1.image_len
    stages = [stage1]
    check("stage1_within_file", off2 + 16 <= len(data),
          f"stage1 image 0x10..0x{off2:x}, size=0x{len(data):x}")
    if off2 + 16 <= len(data):
        stage2 = _parse_stage(data, "stage2_main", off2)
        stages.append(stage2)
        check("stage2_ends_at_eof", off2 + stage2.image_len == len(data),
              f"stage2 end=0x{off2 + stage2.image_len:x} size=0x{len(data):x}", "warning")
        check("stage_versions_match", stage1.version == stage2.version,
              f"stage1=0x{stage1.version:x} ({decode_version(stage1.version)}) "
              f"stage2=0x{stage2.version:x} ({decode_version(stage2.version)})", "warning")
    for st in stages:
        check(f"{st.name}_checksum", st.checksum_ok,
              f"stored={st.stored_checksum} computed={st.computed_checksum} "
              f"trailer_zeros={st.trailer_leading_zeros}")

    # BSL 平文 (stage2 側): 文字列と VID/PID の出現位置だけ拾う。内部構造は未確定。
    bsl_strings: list[str] = []
    vid_pid_offsets: list[int] = []
    if len(stages) == 2 and stages[1].bsl_len:
        bsl = data[stages[1].bsl_offset:stages[1].bsl_offset + stages[1].bsl_len]
        bsl_strings = [m.group().decode("ascii")
                       for m in re.finditer(rb"[\x20-\x7e]{4,}", bsl)]
        needle = struct.pack("<HH", VID, PID)  # bb04 2f05
        start = 0
        while (i := bsl.find(needle, start)) >= 0:
            vid_pid_offsets.append(stages[1].bsl_offset + i)
            start = i + 1

    digest = hashlib.sha256(data).hexdigest()
    check("known_hz3_size", len(data) == KNOWN_FW_SIZE,
          f"size={len(data)} known={KNOWN_FW_SIZE}", "warning")
    check("known_hz3_sha256", digest == KNOWN_FW_SHA256, f"sha256={digest}", "warning")
    check("known_hz3_version",
          bool(stages) and stages[0].version == KNOWN_FW_VERSION,
          f"version=0x{stages[0].version:x}" if stages else "no stage", "warning")

    return FirmwareReport(len(data), digest, container, stages,
                          bsl_strings, vid_pid_offsets, checks)


def format_firmware_report(rep: FirmwareReport) -> str:
    lines = [f"size={rep.size} sha256={rep.sha256}",
             f"container={rep.container}"]
    for st in rep.stages:
        lines.append(
            f"{st.name}: header@0x{st.header_offset:x} firm={st.firm_blocks} "
            f"bsl={st.bsl_blocks} reserved=0x{st.reserved:x} "
            f"version=0x{st.version:x} ({decode_version(st.version)})")
        lines.append(
            f"  image 0x{st.image_offset:x}..0x{st.image_offset + st.image_len:x} "
            f"({st.image_len} B, 無加工転送範囲) dfu_plan={st.dfu_plan()}")
        if st.bsl_len:
            lines.append(f"  BSL 0x{st.bsl_offset:x}..0x{st.bsl_offset + st.bsl_len:x} "
                         f"({st.bsl_len} B, 平文)")
        lines.append(
            f"  body 0x{st.body_offset:x}..0x{st.body_offset + st.body_len:x} "
            f"({st.body_len} B) trailer@0x{st.trailer_offset:x} "
            f"checksum stored={st.stored_checksum} computed={st.computed_checksum} "
            f"ok={st.checksum_ok}")
    if rep.bsl_strings:
        lines.append(f"BSL strings: {rep.bsl_strings}")
    if rep.bsl_vid_pid_offsets:
        lines.append("BSL VID/PID offsets: "
                     + ", ".join(f"0x{o:x}" for o in rep.bsl_vid_pid_offsets))
    for c in rep.checks:
        mark = "OK " if c["ok"] else ("NG " if c["level"] == "error" else "WARN")
        lines.append(f"[{mark}] {c['name']}: {c['detail']}")
    lines.append(f"overall (error-level): {'OK' if rep.ok else 'NG'}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# unit 0 デスクリプタのヒューリスティック走査 (レコード形式は実機で確定する)
# ---------------------------------------------------------------------------

def scan_unit0_descriptor(data: bytes) -> dict:
    """既知の値の出現位置だけを列挙する。構造の断定はしない。
    TunerID: 0x8b=Saigawa(HZ), 0x8c/0x8d=Sony系。devicetype 前例: 0x40/0x100。"""
    def find_all(needle: bytes) -> list[int]:
        out, start = [], 0
        while (i := data.find(needle, start)) >= 0:
            out.append(i)
            start = i + 1
        return out

    return {
        "length": len(data),
        "tuner_id_byte_offsets": {f"0x{v:02x}": find_all(bytes([v]))
                                  for v in (0x8B, 0x8C, 0x8D)},
        "devicetype_u32le_offsets": {f"0x{v:x}": find_all(struct.pack("<I", v))
                                     for v in (0x40, 0x100)},
        "note": "出現位置の列挙のみ。レコード境界・意味は実機データで確定すること",
    }


def hexdump(data: bytes, base: int = 0) -> str:
    lines = []
    for off in range(0, len(data), 16):
        chunk = data[off:off + 16]
        hexs = " ".join(f"{b:02x}" for b in chunk)
        text = "".join(chr(b) if 0x20 <= b < 0x7F else "." for b in chunk)
        lines.append(f"{base + off:08x}  {hexs:<47}  |{text}|")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# カード応答の観察補助 (ATR 候補走査。APDU 中継はしない)
# ---------------------------------------------------------------------------

def parse_atr(data: bytes, offset: int = 0) -> dict | None:
    """ISO/IEC 7816 ATR として offset から読めるか検証する (汎用パーサ)。
    TS=0x3B/0x3F、T0 の上位ニブルで TA/TB/TC/TD の有無、下位ニブルが
    ヒストリカルバイト数。プロトコル T!=0 を含む場合は末尾 TCK の XOR も検証。"""
    if offset + 2 > len(data) or data[offset] not in (0x3B, 0x3F):
        return None
    t0 = data[offset + 1]
    y, k = t0 >> 4, t0 & 0x0F
    pos = offset + 2
    protocols: list[int] = []
    while True:
        td = None
        for bit in (0x1, 0x2, 0x4, 0x8):  # TA, TB, TC, TD
            if y & bit:
                if pos >= len(data):
                    return None
                if bit == 0x8:
                    td = data[pos]
                pos += 1
        if td is None:
            break
        protocols.append(td & 0x0F)
        y = td >> 4
        if len(protocols) > 8:
            return None
    if pos + k > len(data):
        return None
    historical = data[pos:pos + k]
    pos += k
    tck_ok = None
    if any(p != 0 for p in protocols):
        if pos >= len(data):
            return None
        x = 0
        for b in data[offset + 1:pos + 1]:  # T0..TCK の XOR が 0
            x ^= b
        tck_ok = x == 0
        if not tck_ok:
            return None
        pos += 1
    return {"offset": offset, "length": pos - offset,
            "hex": data[offset:pos].hex(), "protocols": protocols,
            "historical_hex": historical.hex(), "tck_ok": tck_ok}


def scan_atr_candidates(data: bytes) -> list[dict]:
    """ペイロード中の ATR らしい並びを列挙する (誤検出ありうるヒューリスティック)。"""
    out = []
    for i, b in enumerate(data):
        if b in (0x3B, 0x3F):
            atr = parse_atr(data, i)
            if atr:
                out.append(atr)
    return out


def summarize_card_payload(data: bytes) -> dict:
    """カード関連応答の要約: 非ゼロ範囲・文字列・ATR 候補。意味の断定はしない。"""
    ranges: list[list[int]] = []
    start = None
    for i, b in enumerate(data + b"\x00"):
        if b and start is None:
            start = i
        elif not b and start is not None:
            ranges.append([start, i])
            start = None
    return {
        "length": len(data),
        "all_zero": not any(data),
        "nonzero_ranges": ranges,
        "strings": [m.group().decode("ascii")
                    for m in re.finditer(rb"[\x20-\x7e]{4,}", data)],
        "atr_candidates": scan_atr_candidates(data),
    }


# ---------------------------------------------------------------------------
# USB 実機経路 (pyusb、遅延 import)
# ---------------------------------------------------------------------------

EP_TYPE_NAMES = {0: "control", 1: "isochronous", 2: "bulk", 3: "interrupt"}


def _import_usb():
    try:
        import usb.core
        import usb.util
    except ImportError as e:
        raise SystemExit(
            "pyusb が無い。`pip install pyusb` と libusb が必要 "
            f"(import error: {e})") from e
    return usb.core, usb.util


def read_string_raw(dev, index: int) -> str | None:
    """文字列記述子を直接読む (recgvmvp readStringDescASCII 相当、UTF-16LE 対応)。"""
    for lang in (0x0409, 0x0000):
        try:
            raw = bytes(dev.ctrl_transfer(0x80, 0x06, 0x0300 | index, lang, 255, 2000))
        except Exception:
            continue
        if len(raw) >= 2:
            s = parse_string_descriptor(raw)
            if s:
                return s
    return None


def dump_descriptors(dev) -> dict:
    info: dict = {
        "idVendor": f"0x{dev.idVendor:04x}",
        "idProduct": f"0x{dev.idProduct:04x}",
        "bcdUSB": f"0x{dev.bcdUSB:04x}",
        "bcdDevice": f"0x{dev.bcdDevice:04x}",
        "bDeviceClass": dev.bDeviceClass,
        "bDeviceSubClass": dev.bDeviceSubClass,
        "bDeviceProtocol": dev.bDeviceProtocol,
        "bMaxPacketSize0": dev.bMaxPacketSize0,
        "iManufacturer": dev.iManufacturer,
        "iProduct": dev.iProduct,
        "iSerialNumber": dev.iSerialNumber,
        "bus": getattr(dev, "bus", None),
        "address": getattr(dev, "address", None),
        "speed": getattr(dev, "speed", None),
        "strings": {},
        "configurations": [],
    }
    for idx in sorted({1, 2, 3, 0x20, dev.iManufacturer, dev.iProduct,
                       dev.iSerialNumber} - {0}):
        info["strings"][f"0x{idx:02x}"] = read_string_raw(dev, idx)
    has_dfu = False
    for cfg in dev:
        cfg_info = {"bConfigurationValue": cfg.bConfigurationValue,
                    "bmAttributes": f"0x{cfg.bmAttributes:02x}",
                    "bMaxPower_mA": cfg.bMaxPower * 2,
                    "interfaces": []}
        for intf in cfg:
            if intf.bInterfaceClass == 0xFE and intf.bInterfaceSubClass == 0x01:
                has_dfu = True
            intf_info = {
                "bInterfaceNumber": intf.bInterfaceNumber,
                "bAlternateSetting": intf.bAlternateSetting,
                "bInterfaceClass": f"0x{intf.bInterfaceClass:02x}",
                "bInterfaceSubClass": f"0x{intf.bInterfaceSubClass:02x}",
                "bInterfaceProtocol": f"0x{intf.bInterfaceProtocol:02x}",
                "iInterface": intf.iInterface,
                "endpoints": [{
                    "bEndpointAddress": f"0x{ep.bEndpointAddress:02x}",
                    "direction": "IN" if ep.bEndpointAddress & 0x80 else "OUT",
                    "type": EP_TYPE_NAMES.get(ep.bmAttributes & 0x03, "?"),
                    "wMaxPacketSize": ep.wMaxPacketSize,
                    "bInterval": ep.bInterval,
                } for ep in intf],
            }
            cfg_info["interfaces"].append(intf_info)
        info["configurations"].append(cfg_info)
    version = parse_version_string(info["strings"].get("0x20") or "")
    info["version_string_0x20"] = {
        "raw": version.raw, "support_mask": version.support_mask,
        "version": (f"0x{version.version:x}" if version.version is not None else None),
        "version_str": version.version_str,
    }
    info["state_classification"] = classify_state(
        dev.bcdDevice, info["strings"].get(f"0x{dev.iProduct:02x}"),
        version.raw or None, has_dfu)
    return info


class MessageClient:
    """IF0 の bulk OUT / interrupt IN で recgvmvp 形式の命令をやりとりする。"""

    def __init__(self, dev, iface: int, ep_out: int, ep_in: int,
                 timeout_ms: int = 1000, detach: bool = False):
        _, usb_util = _import_usb()
        self.dev, self.iface = dev, iface
        self.ep_out, self.ep_in = ep_out, ep_in
        self.timeout_ms = timeout_ms
        self.seq = 1
        self._util = usb_util
        try:
            if dev.is_kernel_driver_active(iface):
                if not detach:
                    raise SystemExit(
                        f"interface {iface} にカーネルドライバが付いている。"
                        "切り離してよい場合のみ --detach を付けること")
                dev.detach_kernel_driver(iface)
        except NotImplementedError:
            pass
        usb_util.claim_interface(dev, iface)

    def close(self) -> None:
        try:
            self._util.release_interface(self.dev, self.iface)
        finally:
            self._util.dispose_resources(self.dev)

    def drain(self, rounds: int = 4) -> list[bytes]:
        """溜まっている通知を捨てる (gvmvp-probe と同じ)。内容は記録用に返す。"""
        got = []
        for _ in range(rounds):
            try:
                got.append(bytes(self.dev.read(self.ep_in, MAX_MESSAGE, 100)))
            except Exception:
                break
        return got

    def command(self, unit: int, command: int, selector: int,
                data: bytes) -> Response:
        seq = self.seq
        self.seq = (self.seq + 1) & 0xFF
        for frame in build_command_frames(unit, command, selector, data, seq):
            self.dev.write(self.ep_out, frame, self.timeout_ms)
        frames: list[bytes] = []
        for _ in range(64):
            frames.append(bytes(self.dev.read(self.ep_in, MAX_MESSAGE,
                                              self.timeout_ms)))
            try:
                return reassemble_response(frames, unit, selector, seq)
            except ValueError as e:
                if "続き" not in str(e) and "一致する" not in str(e):
                    raise
                continue
        raise ValueError("返事が 64 フレーム以内に完結しない")


def find_message_endpoints(dev, iface: int) -> tuple[int, int]:
    """記述子から bulk OUT と interrupt IN を探す (純正ドライバも動的選択)。
    見つからなければ recgvmvp 前例の 0x01 / 0x81。"""
    ep_out = ep_in = None
    for cfg in dev:
        for intf in cfg:
            if intf.bInterfaceNumber != iface or intf.bAlternateSetting != 0:
                continue
            for ep in intf:
                typ = ep.bmAttributes & 0x03
                if typ == 2 and not (ep.bEndpointAddress & 0x80):
                    ep_out = ep.bEndpointAddress
                if typ == 3 and (ep.bEndpointAddress & 0x80):
                    ep_in = ep.bEndpointAddress
    return (ep_out if ep_out is not None else 0x01,
            ep_in if ep_in is not None else 0x81)


def probe_unit0(client: MessageClient) -> dict:
    """読み取り専用 GET のみ。失敗しても材料として記録して続ける。"""
    result: dict = {"drained_notifications": [d.hex() for d in client.drain()]}
    for name, sel, size in (("fw_version_sel9", SEL_FW_VERSION, 4),
                            ("fw_status_sel8", SEL_FW_STATUS, 32)):
        try:
            r = client.command(0, CMD_GET_CUR, sel, bytes(size))
            result[name] = {"error_flag": r.is_error, "data_hex": r.data.hex()}
            if name == "fw_version_sel9" and len(r.data) >= 4:
                v = struct.unpack_from("<I", r.data)[0]
                result[name]["version"] = f"0x{v:x} ({decode_version(v)})"
        except Exception as e:  # 実機依存の失敗は材料として残す
            result[name] = {"exception": repr(e)}

    # unit 0 デスクリプタ: GetLen(sel=1, size=4) -> 長さ -> GetCur(sel=1)
    try:
        r = client.command(0, CMD_GET_LEN, SEL_UNIT0_DESCRIPTOR, bytes(4))
        result["unit0_getlen"] = {"error_flag": r.is_error, "data_hex": r.data.hex()}
        length = None
        if len(r.data) >= 4:
            v32 = struct.unpack_from("<I", r.data)[0]
            v16 = struct.unpack_from("<H", r.data)[0]
            length = v32 if 0 < v32 <= 8192 else (v16 if 0 < v16 <= 8192 else None)
            result["unit0_getlen"]["length_candidates"] = {"u32le": v32, "u16le": v16}
        if length:
            r = client.command(0, CMD_GET_CUR, SEL_UNIT0_DESCRIPTOR, bytes(length))
            result["unit0_descriptor"] = {
                "error_flag": r.is_error, "length": len(r.data),
                "data_hex": r.data.hex(), "scan": scan_unit0_descriptor(r.data),
            }
        else:
            result["unit0_descriptor"] = {"skipped": "GetLen から妥当な長さが取れない"}
    except Exception as e:
        result["unit0_descriptor"] = {"exception": repr(e)}
    return result


def _card_command(client: MessageClient, command: int, selector: int,
                  size: int, note: str) -> dict:
    try:
        r = client.command(UNIT_CAS, command, selector, bytes(size))
        return {"error_flag": r.is_error, "data_hex": r.data.hex(),
                "summary": summarize_card_payload(r.data), "note": note}
    except Exception as e:
        return {"exception": repr(e), "note": note}


def probe_card_status(client: MessageClient) -> dict:
    """カード有無の観察のみ。初期化・イベント処理はしない。
    recgvmvp GetCardStatus は形式上 SET_CUR (unit 9 sel 0x1f, 4 バイト)。"""
    out = _card_command(client, CMD_SET_CUR, SEL_CAS_CARD_STATUS, 4,
                        "挿入/未挿入で何が返るかの観察。1=挿入/0=未挿入は VZ/HZ 前例")
    if out.get("data_hex") and len(bytes.fromhex(out["data_hex"])) >= 4:
        out["status_u32le"] = struct.unpack_from(
            "<I", bytes.fromhex(out["data_hex"]))[0]
    return out


def probe_card(client: MessageClient, info_set: bool = False,
               event: bool = False) -> dict:
    """内蔵 miniB-CAS リーダーをホスト側カードリーダーとして見えるようにする
    ための下調べ。カード有無と ATR 取得可否の観点で応答を記録するだけ。

    物理カード前提。APDU 中継 (sel 0x22 CardAccessSetRequest)、
    CompleteEvent (sel 0x21)、カード初期化列は送らない。
    - status: sel 0x1f (常時)
    - card_info_get: sel 0x1e を GET_CUR 262 バイトで試す (読み取り形式)
    - card_info_set: sel 0x1e を SET_CUR ゼロ埋め 262 バイトで試す
      (recgvmvp/純正はこの形式だが状態を変える可能性があるため opt-in)
    - event: sel 0x20 GET_CUR 540 バイト (イベントを消費しうるため opt-in)
    応答ペイロードは ATR 候補・文字列・非ゼロ範囲で要約する。
    """
    result: dict = {"status": probe_card_status(client)}
    result["card_info_get"] = _card_command(
        client, CMD_GET_CUR, SEL_CAS_CARD_INFO, 262,
        "GetCardInfo を読み取り形式で試行。ATR/カード情報が含まれるか観察")
    if info_set:
        result["card_info_set"] = _card_command(
            client, CMD_SET_CUR, SEL_CAS_CARD_INFO, 262,
            "GetCardInfo を純正/recgvmvp と同じ SET_CUR 形式で試行 (ゼロ埋め)。"
            "状態変化の可能性あり")
    if event:
        result["event"] = _card_command(
            client, CMD_GET_CUR, SEL_CAS_EVENT, 540,
            "GetEvent 1 回分。イベント消費の可能性あり。ATR が含まれるか観察")
    result["note"] = ("APDU 中継・CompleteEvent・初期化列は未送信。"
                      "挿入時/未挿入時の両方で取って比較すること")
    return result


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--fw", metavar="PATH",
                   help="ファームウェア .bin の形式確認のみ (USB 不要)")
    p.add_argument("--vid", type=lambda s: int(s, 0), default=VID)
    p.add_argument("--pid", type=lambda s: int(s, 0), default=PID)
    p.add_argument("--unit0", action="store_true",
                   help="unit 0 の版数/状態/デスクリプタを読む (読み取り専用 GET)")
    p.add_argument("--card-status", action="store_true",
                   help="unit 9 sel 0x1f を 1 回だけ送りカード有無の応答を観察する")
    p.add_argument("--card-probe", action="store_true",
                   help="カード関連 unit/selector の応答確認 (有無・ATR 取得可否)。"
                        "APDU 中継はしない")
    p.add_argument("--card-info-set", action="store_true",
                   help="--card-probe に sel 0x1e の SET_CUR 形式試行を足す (状態変化の可能性あり)")
    p.add_argument("--card-event", action="store_true",
                   help="--card-probe に sel 0x20 GetEvent 1 回を足す (イベント消費の可能性あり)")
    p.add_argument("--iface", type=int, default=0)
    p.add_argument("--ep-out", type=lambda s: int(s, 0), default=None)
    p.add_argument("--ep-in", type=lambda s: int(s, 0), default=None)
    p.add_argument("--timeout-ms", type=int, default=1000)
    p.add_argument("--detach", action="store_true",
                   help="カーネルドライバが付いていたら切り離す")
    p.add_argument("--json-out", metavar="PATH", help="結果全体を JSON で保存")
    p.add_argument("--raw-out", metavar="PATH",
                   help="unit 0 デスクリプタ生データを保存")
    args = p.parse_args(argv)

    result: dict = {}

    if args.fw:
        with open(args.fw, "rb") as f:
            rep = parse_firmware(f.read())
        print(format_firmware_report(rep))
        result["firmware"] = rep.to_dict()
        if args.json_out:
            with open(args.json_out, "w", encoding="utf-8") as f:
                json.dump(result, f, ensure_ascii=False, indent=2)
        return 0 if rep.ok else 1

    usb_core, _ = _import_usb()
    dev = usb_core.find(idVendor=args.vid, idProduct=args.pid)
    if dev is None:
        print(f"機器 {args.vid:04x}:{args.pid:04x} が見つからない", file=sys.stderr)
        return 2

    result["descriptors"] = dump_descriptors(dev)
    print(json.dumps(result["descriptors"], ensure_ascii=False, indent=2))

    if args.unit0 or args.card_status or args.card_probe:
        ep_out, ep_in = find_message_endpoints(dev, args.iface)
        ep_out = args.ep_out if args.ep_out is not None else ep_out
        ep_in = args.ep_in if args.ep_in is not None else ep_in
        print(f"message endpoints: iface={args.iface} "
              f"OUT=0x{ep_out:02x} IN=0x{ep_in:02x}", file=sys.stderr)
        client = MessageClient(dev, args.iface, ep_out, ep_in,
                               args.timeout_ms, args.detach)
        try:
            if args.unit0:
                result["unit0"] = probe_unit0(client)
                print(json.dumps(result["unit0"], ensure_ascii=False, indent=2))
                desc = result["unit0"].get("unit0_descriptor", {})
                if desc.get("data_hex"):
                    raw = bytes.fromhex(desc["data_hex"])
                    print("unit0 descriptor hexdump:\n" + hexdump(raw))
                    if args.raw_out:
                        with open(args.raw_out, "wb") as f:
                            f.write(raw)
            if args.card_status:
                result["card_status"] = probe_card_status(client)
                print(json.dumps(result["card_status"], ensure_ascii=False, indent=2))
            if args.card_probe:
                result["card_probe"] = probe_card(
                    client, info_set=args.card_info_set, event=args.card_event)
                print(json.dumps(result["card_probe"], ensure_ascii=False, indent=2))
        finally:
            client.close()

    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
