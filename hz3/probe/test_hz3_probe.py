#!/usr/bin/env python3
"""hz3_probe の実機なしテスト。合成データと recgvmvp のテストベクタで照合する。

実行: python3 -m unittest -v test_hz3_probe  (probe/ ディレクトリで)
純正バイナリは使わない。
"""

import struct
import unittest

import hz3_probe as hz


def build_synthetic_firmware() -> bytes:
    """HZ3 と同じコンテナ形式の縮小版を合成する (本体はダミーパターン)。"""
    version = 0x00021D12
    # stage1: firm=0x20 ブロック (本体 0x1f0 + トレーラ 16), bsl=0
    body1 = bytes((i * 7 + 1) & 0xFF for i in range(0x20 * 16 - 16))
    trailer1 = b"\x00" * 12 + struct.pack("<I", sum(body1) & 0xFFFFFFFF)
    stage1 = struct.pack("<IIII", 0x20, 0, 0, version) + body1 + trailer1
    # stage2: firm=0x40 ブロック, bsl=0x19 ブロック (400B、HZ3 と同じ)
    bsl = bytearray(0x19 * 16)
    bsl[0:8] = b"HEADER00"
    bsl[0x20:0x24] = struct.pack("<HH", hz.VID, hz.PID)
    s = b"I-O DATA GV-MC7/HZ3"
    bsl[0x40:0x40 + len(s)] = s
    bsl[0x80:0x84] = struct.pack("<HH", hz.VID, hz.PID)
    body2 = bytes((i * 13 + 3) & 0xFF for i in range(0x40 * 16 - 16))
    trailer2 = b"\x00" * 12 + struct.pack("<I", sum(body2) & 0xFFFFFFFF)
    stage2 = (struct.pack("<IIII", 0x40, 0x19, 0x20000000, version)
              + bytes(bsl) + body2 + trailer2)
    total = 16 + len(stage1) + len(stage2)
    container = struct.pack("<IIII", 0, 0, total // 16, 3)
    return container + stage1 + stage2


class TestMessage(unittest.TestCase):
    def test_recgvmvp_message_test_vector(self):
        # recgvmvp internal/saa7164usb/message_test.go TestMarshalRoundTrip の want
        h = hz.Header(id=0, flags=0, size=4, command=hz.CMD_GET_CUR,
                      selector=hz.SEL_FW_VERSION, seq=1)
        b = h.marshal(bytes(4))
        want = bytes([0x00, 0x00, 0x04, 0x00, 0x81, 0x00, 0x00, 0x00,
                      0x09, 0x00, 0x01, 0, 0, 0, 0])
        self.assertEqual(b, want)
        got, data = hz.Header.unmarshal(b)
        self.assertEqual(got, h)
        self.assertEqual(len(data), 4)

    def test_size_mismatch_rejected(self):
        with self.assertRaises(ValueError):
            hz.Header(0, 0, 3, hz.CMD_GET_CUR, 0, 1).marshal(bytes(4))

    def test_oversize_rejected(self):
        with self.assertRaises(ValueError):
            hz.Header(0, 0, 257, hz.CMD_GET_CUR, 0, 1).marshal(bytes(257))

    def test_short_frame_rejected(self):
        with self.assertRaises(ValueError):
            hz.Header.unmarshal(b"\x00" * 10)

    def test_command_chunking_400(self):
        # unit0 デスクリプタ 400 バイト要求の分割 (client.go Command 準拠)
        frames = hz.build_command_frames(0, hz.CMD_GET_CUR, 1, bytes(400), seq=7)
        self.assertEqual(len(frames), 2)
        h0, d0 = hz.Header.unmarshal(frames[0])
        h1, d1 = hz.Header.unmarshal(frames[1])
        self.assertEqual((h0.flags, len(d0)), (0x12, 256))  # interrupt|continue
        self.assertEqual((h1.flags, len(d1)), (0x02, 144))
        self.assertEqual((h0.seq, h1.seq), (7, 7))
        self.assertEqual((h0.id, h0.selector), (0, 1))

    def test_empty_command_rejected(self):
        with self.assertRaises(ValueError):
            hz.build_command_frames(0, hz.CMD_GET_CUR, 1, b"", seq=1)

    def test_reassemble_continued_and_skip_mismatch(self):
        payload = bytes(range(256)) + b"tail"
        f_other = hz.Header(9, 0, 4, hz.CMD_GET_CUR, 1, 7).marshal(bytes(4))
        f0 = hz.Header(0, hz.RESP_FLAG_CONTINUED, 256,
                       hz.CMD_GET_CUR, 1, 7).marshal(payload[:256])
        f1 = hz.Header(0, 0, 4, hz.CMD_GET_CUR, 1, 7).marshal(payload[256:])
        r = hz.reassemble_response([f_other, f0, f1], unit=0, selector=1, seq=7)
        self.assertEqual(r.data, payload)
        self.assertFalse(r.is_error)
        self.assertEqual(r.frames, 2)

    def test_reassemble_error_flag(self):
        f = hz.Header(0, hz.RESP_FLAG_ERROR, 4, hz.CMD_GET_CUR, 1, 3).marshal(
            struct.pack("<I", 0x26))
        r = hz.reassemble_response([f], unit=0, selector=1, seq=3)
        self.assertTrue(r.is_error)
        self.assertEqual(r.data, struct.pack("<I", 0x26))

    def test_reassemble_incomplete(self):
        f = hz.Header(0, hz.RESP_FLAG_CONTINUED, 4,
                      hz.CMD_GET_CUR, 1, 3).marshal(bytes(4))
        with self.assertRaises(ValueError):
            hz.reassemble_response([f], unit=0, selector=1, seq=3)


class TestVersionAndState(unittest.TestCase):
    def test_decode_version_hz3(self):
        self.assertEqual(hz.decode_version(0x00021D12), "7.8.18.2")

    def test_parse_version_string(self):
        v = hz.parse_version_string("0300021d12")
        self.assertEqual(v.support_mask, 0x03)
        self.assertEqual(v.version, 0x00021D12)
        self.assertEqual(v.version_str, "7.8.18.2")

    def test_parse_version_string_recgvmvp_examples(self):
        self.assertEqual(hz.parse_version_string("0300011d07").version, 0x00011D07)
        self.assertEqual(hz.parse_version_string("0300021d14").version, 0x00021D14)

    def test_parse_version_string_garbage(self):
        v = hz.parse_version_string("I-O DATA GV-MC7/HZ3")
        self.assertIsNone(v.version)

    def test_classify_warm(self):
        r = hz.classify_state(0x0100, "I-O DATA GV-MC7/HZ3", "0300021d12", False)
        self.assertEqual(r["state"], "warm-like")

    def test_classify_hz_style_dfu_despite_bcd0100(self):
        # HZ 前例: DFU 中でも bcdDevice=0x0100。文字列/DFU IF で cold 側になること
        r = hz.classify_state(0x0100, "7164 CAP Boot2 High Speed - DFU ",
                              "0100021d0f", True)
        self.assertEqual(r["state"], "cold/dfu-like")

    def test_classify_vz_style_cold_bcd_only(self):
        r = hz.classify_state(0x0001, None, None, False)
        self.assertTrue(r["state"].startswith("cold-like"))

    def test_parse_string_descriptor(self):
        s = "I-O DATA GV-MC7/HZ3"
        body = s.encode("utf-16-le")
        raw = bytes([2 + len(body), 3]) + body
        self.assertEqual(hz.parse_string_descriptor(raw), s)


class TestFirmwareParser(unittest.TestCase):
    def setUp(self):
        self.fw = build_synthetic_firmware()
        self.rep = hz.parse_firmware(self.fw)

    def test_synthetic_ok(self):
        self.assertTrue(self.rep.ok, hz.format_firmware_report(self.rep))
        self.assertEqual(len(self.rep.stages), 2)

    def test_stage_ranges(self):
        s1, s2 = self.rep.stages
        self.assertEqual(s1.image_offset, 0x10)
        self.assertEqual(s1.image_len, (0x20 + 0 + 1) * 16)
        self.assertEqual(s2.header_offset, 0x10 + s1.image_len)
        self.assertEqual(s2.image_len, (0x40 + 0x19 + 1) * 16)
        self.assertEqual(s2.header_offset + s2.image_len, len(self.fw))
        self.assertEqual(s2.bsl_len, 400)
        self.assertEqual(s2.body_offset, s2.bsl_offset + 400)
        self.assertEqual(s2.body_len, 0x40 * 16 - 16)

    def test_checksums(self):
        for st in self.rep.stages:
            self.assertTrue(st.checksum_ok)
            self.assertEqual(st.stored_checksum, st.computed_checksum)

    def test_checksum_tamper_detected(self):
        bad = bytearray(self.fw)
        bad[self.rep.stages[1].body_offset + 10] ^= 0xFF
        rep = hz.parse_firmware(bytes(bad))
        self.assertFalse(rep.ok)
        self.assertFalse(rep.stages[1].checksum_ok)
        self.assertTrue(rep.stages[0].checksum_ok)

    def test_bsl_strings_and_vid_pid(self):
        self.assertIn("HEADER00", self.rep.bsl_strings)
        self.assertIn("I-O DATA GV-MC7/HZ3", self.rep.bsl_strings)
        self.assertEqual(len(self.rep.bsl_vid_pid_offsets), 2)

    def test_dfu_plan(self):
        plan = self.rep.stages[1].dfu_plan()
        self.assertEqual(plan["chunk"], 0x1000)
        self.assertEqual(plan["blocks"],
                         -(-self.rep.stages[1].image_len // 0x1000))
        self.assertTrue(1 <= plan["last_chunk_len"] <= 0x1000)

    def test_known_mismatch_is_warning_not_error(self):
        # 合成データは既知ハッシュと違うが、形式としては OK のはず
        warns = [c for c in self.rep.checks
                 if c["name"].startswith("known_") and not c["ok"]]
        self.assertTrue(warns)
        self.assertTrue(all(c["level"] == "warning" for c in warns))
        self.assertTrue(self.rep.ok)

    def test_truncated(self):
        rep = hz.parse_firmware(self.fw[:0x40])
        self.assertFalse(rep.ok)

    def test_tiny(self):
        rep = hz.parse_firmware(b"\x00" * 8)
        self.assertFalse(rep.ok)

    def test_recgvmvp_firmware_test_vector_lengths(self):
        # recgvmvp firmware_test.go の合成バッファと長さ式が一致すること
        buf = bytearray(0x20000 + 1024)
        struct.pack_into("<I", buf, 0x10, 0x10)
        struct.pack_into("<I", buf, 0x14, 0x10)
        struct.pack_into("<I", buf, 0x1C, 0x00011D07)
        rep = hz.parse_firmware(bytes(buf))
        len1_recgvmvp = (0x10 + 0x10 + 1) << 4
        self.assertEqual(rep.stages[0].image_len, len1_recgvmvp)
        self.assertEqual(rep.stages[0].version, 0x00011D07)


class TestUnit0Scan(unittest.TestCase):
    def test_scan_offsets(self):
        data = bytearray(64)
        data[10] = 0x8D
        struct.pack_into("<I", data, 20, 0x100)
        struct.pack_into("<I", data, 32, 0x40)
        r = hz.scan_unit0_descriptor(bytes(data))
        self.assertEqual(r["tuner_id_byte_offsets"]["0x8d"], [10])
        self.assertEqual(r["devicetype_u32le_offsets"]["0x100"], [20])
        self.assertEqual(r["devicetype_u32le_offsets"]["0x40"], [32])


class TestAtrScan(unittest.TestCase):
    def test_atr_t0_only_with_historical(self):
        # TS=3B, T0=0x04 (インターフェースバイト無し、ヒストリカル 4 バイト)
        atr = bytes([0x3B, 0x04]) + b"BCAS"
        r = hz.parse_atr(atr)
        self.assertIsNotNone(r)
        self.assertEqual(r["length"], 6)
        self.assertEqual(r["historical_hex"], b"BCAS".hex())
        self.assertEqual(r["protocols"], [])
        self.assertIsNone(r["tck_ok"])

    def test_atr_with_td_protocol1_and_tck(self):
        # T0=0x80 (TD1 あり, K=0), TD1=0x01 (T=1, 続き無し), TCK=XOR(T0,TD1)
        atr = bytes([0x3B, 0x80, 0x01, 0x80 ^ 0x01])
        r = hz.parse_atr(atr)
        self.assertIsNotNone(r)
        self.assertEqual(r["protocols"], [1])
        self.assertTrue(r["tck_ok"])

    def test_atr_bad_tck_rejected(self):
        self.assertIsNone(hz.parse_atr(bytes([0x3B, 0x80, 0x01, 0x00])))

    def test_atr_truncated_rejected(self):
        self.assertIsNone(hz.parse_atr(bytes([0x3B, 0x04, 0x41])))
        self.assertIsNone(hz.parse_atr(bytes([0x00, 0x04]) + b"BCAS"))

    def test_scan_and_summarize(self):
        payload = bytes(16) + bytes([0x3B, 0x04]) + b"BCAS" + bytes(8)
        r = hz.summarize_card_payload(payload)
        self.assertFalse(r["all_zero"])
        self.assertEqual(len(r["atr_candidates"]), 1)
        self.assertEqual(r["atr_candidates"][0]["offset"], 16)
        self.assertIn("BCAS", r["strings"])

    def test_summarize_all_zero(self):
        r = hz.summarize_card_payload(bytes(262))
        self.assertTrue(r["all_zero"])
        self.assertEqual(r["atr_candidates"], [])
        self.assertEqual(r["nonzero_ranges"], [])


if __name__ == "__main__":
    unittest.main()
