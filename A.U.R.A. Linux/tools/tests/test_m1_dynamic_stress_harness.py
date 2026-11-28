# -*- coding: utf-8 -*-
# ==============================================================================
# Adaptive Underworld Recon Array (A.U.R.A.)
# Copyright (C) 2026 JeffTheNerdDev96
#
# SPDX-License-Identifier: AGPL-3.0-or-later
# ==============================================================================
"""
Dynamic Empirical Stress Test Harness for Milestone 1:
Simulates and tests:
1. Odd-byte-length UTF-16 stream chunks across all byte boundaries.
2. Initial 1-byte write phase-desynchronization vulnerability in LiveChatMonitor and CombatSubsystem.
3. Torn lines split across reads (CRLF splits, token splits, speaker splits).
4. Alternating multibox files across concurrent active EVE clients.
5. Rapid log file truncation and rotation recovery.
6. Corrupted byte sequences and isolated surrogate resilience.
7. Signature deduplication side-effects on concurrent identical drone/turret hits.
"""
from __future__ import annotations

import os
import sys
import tempfile
import time
import random
import unittest
from typing import List

_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
_TOOLS_DIR = os.path.dirname(_TESTS_DIR)
_APP_ROOT = os.path.dirname(_TOOLS_DIR)
if _APP_ROOT not in sys.path:
    sys.path.insert(0, _APP_ROOT)

from bootstrap import configure_qt_paths
configure_qt_paths()

from subsystems.intel.monitor import (
    LiveChatMonitor,
    decode_log_bytes,
    detect_log_encoding,
)
from subsystems.combat.service import CombatSubsystem


class TestMilestone1DynamicStressHarness(unittest.TestCase):
    """Dynamic empirical stress test harness for M1 log parsing and ingestion."""

    # =========================================================================
    # 1. EMPIRICAL DEFECT: UTF-16 Phase Desynchronization in LiveChatMonitor
    # =========================================================================
    def test_reproduce_live_chat_monitor_odd_byte_phase_lock(self):
        """
        VERIFY DEFECT RESOLUTION:
        If a new UTF-16 chat log is polled when only 1 byte has flushed to disk:
        1. detect_log_encoding defaults to 'utf-8', consuming 1 byte.
        2. file_positions is advanced to 1 (odd).
        3. On the next poll, encoding is detected as 'utf-16-le', seek offset is rolled back
           to even boundary (0), preventing phase shift desync.
        4. Lines decode cleanly without CJK ideograph corruption.
        """
        test_line = "[ 2026.10.15 12:00:01 ] ScoutAlpha > Jita +5 Cynabal gate camp\n"
        encoded = b"\xff\xfe" + test_line.encode("utf-16-le")

        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "intel_20261015_120000_1001.txt")
            open(p, "wb").close()
            m = LiveChatMonitor(log_dir=td)
            m.channel_filter = "all"
            m._scan_and_seek_to_end()

            recv: List[str] = []
            m.intel_line_received.connect(lambda line, ch: recv.append(line))

            # Step 1: Write first byte of BOM
            with open(p, "ab") as f:
                f.write(encoded[:1])
            m._check_for_new_data()

            # Confirm pos advanced to 1 under UTF-8 assumption
            self.assertEqual(m.file_positions.get(p), 1)

            # Step 2: Write remainder of valid UTF-16 stream
            with open(p, "ab") as f:
                f.write(encoded[1:])
            m._check_for_new_data()

            # Confirm defect resolution:
            # - 1 line parsed cleanly (no loss)
            # - file position aligned on even offset
            # - partial buffer contains no corrupted Chinese ideographs
            self.assertEqual(len(recv), 1, "Line should be cleanly parsed after UTF-16 realignment")
            self.assertEqual(m.file_positions.get(p) % 2, 0, "Position is aligned to even offset")
            self.assertNotIn("\u5bfe", m._partial_buffers.get(p, ""), "No corrupted ideograph in buffer")
            self.assertIn("Jita +5 Cynabal gate camp", recv[0])

    # =========================================================================
    # 2. EMPIRICAL DEFECT: UTF-16 Phase Desynchronization in CombatSubsystem
    # =========================================================================
    def test_reproduce_combat_subsystem_odd_byte_phase_lock(self):
        """
        VERIFY DEFECT RESOLUTION:
        Identical test in CombatSubsystem._tail_worker:
        If polled after 1 byte of BOM is written, _detect_gamelog_encoding defaults to
        'utf-8', advancing _file_positions to 1. When remainder arrives, encoding is
        re-detected as 'utf-16-le', seek offset is rolled back to 0/even boundary,
        gamelog decodes cleanly and damage events are recorded.
        """
        line = "[ 2026.10.15 12:00:00 ] (combat) 300 to Hostile - Heavy Missile - Hits\n"
        encoded = b"\xff\xfe" + line.encode("utf-16-le")

        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "20261015_120000.txt")
            open(p, "wb").close()
            cs = CombatSubsystem(log_directory=td)
            self.assertTrue(cs.initialize())
            self.assertTrue(cs.start())
            time.sleep(0.2)

            # Write 1 byte and wait for tailer
            with open(p, "ab") as f:
                f.write(encoded[:1])
            time.sleep(0.4)

            # Write remainder
            with open(p, "ab") as f:
                f.write(encoded[1:])
            time.sleep(0.4)
            self.assertTrue(cs.stop())

            # Confirm defect resolution:
            self.assertEqual(cs._total_outgoing_damage, 300, "Outgoing damage credited after UTF-16 realignment")
            self.assertEqual(cs._file_positions.get(p) % 2, 0, "Position aligned to even offset")
            self.assertNotIn("\u5bfe", cs._partial_buffers.get(p, ""), "No corrupted ideograph in buffer")

    # =========================================================================
    # 3. STRESS TEST: Multi-Byte Even Chunk Ingestion and Reassembly
    # =========================================================================
    def test_even_chunk_stream_and_torn_lines(self):
        """
        Verify that when UTF-16 streams are chunked on even boundaries,
        LiveChatMonitor buffers torn lines across polling ticks and recovers
        complete lines without loss or corruption.
        """
        test_lines = [
            "[ 2026.10.15 12:00:01 ] ScoutAlpha > Jita +5 Cynabal gate camp\n",
            "[ 2026.10.15 12:00:02 ] ScoutBeta > Perimeter clr\n",
            "[ 2026.10.15 12:00:03 ] FleetCommander > Old Man Star warp to 0 bubbled\n",
            "[ 2026.10.15 12:00:04 ] ReconLead > New Caldari cyno up hostile dreadnought\n",
        ]
        full_stream_text = "".join(test_lines)
        encoded_stream = b"\xff\xfe" + full_stream_text.encode("utf-16-le")

        for chunk_step in (2, 4, 8, 16, 32):
            with tempfile.TemporaryDirectory() as temp_dir:
                log_file = os.path.join(temp_dir, "intel_20261015_120000_1001.txt")
                open(log_file, "wb").close()

                monitor = LiveChatMonitor(log_dir=temp_dir)
                monitor.channel_filter = "all"
                monitor._scan_and_seek_to_end()

                received_lines: List[str] = []
                monitor.intel_line_received.connect(lambda line, ch: received_lines.append(line))

                offset = 0
                while offset < len(encoded_stream):
                    chunk = encoded_stream[offset:offset + chunk_step]
                    with open(log_file, "ab") as f:
                        f.write(chunk)
                    offset += len(chunk)
                    monitor._check_for_new_data()

                self.assertEqual(
                    len(received_lines),
                    len(test_lines),
                    f"Even chunk step {chunk_step} resulted in lost lines!"
                )
                for orig, recv in zip(test_lines, received_lines):
                    self.assertEqual(orig.strip(), recv.strip())
                    self.assertNotIn("\x00", recv)
                    self.assertNotIn("\ufffd", recv)

    # =========================================================================
    # 4. STRESS TEST: Split CRLF and Extreme Mid-Token Torn Lines
    # =========================================================================
    def test_split_crlf_and_mid_token_torn_lines(self):
        """
        Verify that splitting exactly across \\r and \\n or splitting inside
        words/speakers never produces phantom lines, corrupted strings, or lost events.
        """
        with tempfile.TemporaryDirectory() as temp_dir:
            log_file = os.path.join(temp_dir, "intel_20261015_130000_2002.txt")
            with open(log_file, "wb") as f:
                f.write(b"\xff\xfe")

            monitor = LiveChatMonitor(log_dir=temp_dir)
            monitor.channel_filter = "all"
            monitor._scan_and_seek_to_end()

            received_lines: List[str] = []
            monitor.intel_line_received.connect(lambda line, ch: received_lines.append(line))

            # Split between \r and \n
            part_a1 = "[ 2026.10.15 13:00:00 ] Scout > Jita +3 Loki\r".encode("utf-16-le")
            part_a2 = "\n[ 2026.10.15 13:00:01 ] Scout > Amarr clr\r\n".encode("utf-16-le")

            with open(log_file, "ab") as f:
                f.write(part_a1)
            monitor._check_for_new_data()

            with open(log_file, "ab") as f:
                f.write(part_a2)
            monitor._check_for_new_data()

            self.assertEqual(len(received_lines), 2)
            self.assertIn("Jita +3 Loki", received_lines[0])
            self.assertIn("Amarr clr", received_lines[1])

            # Multi-piece torn line (4 fragments)
            received_lines.clear()
            frag1 = "[ 2026.10.15 13:05:00 ] Sc".encode("utf-16-le")
            frag2 = "out > Old ".encode("utf-16-le")
            frag3 = "Man Star +10 ".encode("utf-16-le")
            frag4 = "Cerberus hostile\r\n".encode("utf-16-le")

            for frag in (frag1, frag2, frag3, frag4):
                with open(log_file, "ab") as f:
                    f.write(frag)
                monitor._check_for_new_data()

            self.assertEqual(len(received_lines), 1)
            self.assertIn("Old Man Star +10 Cerberus hostile", received_lines[0])

    # =========================================================================
    # 5. STRESS TEST: Concurrent Alternating Multibox Gamelog Tailing
    # =========================================================================
    def test_concurrent_alternating_multibox_tailing(self):
        """
        Simulate 4 concurrent active EVE clients writing combat gamelogs with
        interleaved chunks, torn lines, and different encodings (UTF-16 and UTF-8).
        """
        with tempfile.TemporaryDirectory() as temp_dir:
            combat_sub = CombatSubsystem(log_directory=temp_dir)
            self.assertTrue(combat_sub.initialize())

            c1_path = os.path.join(temp_dir, "20261015_140001_c1.txt")
            c2_path = os.path.join(temp_dir, "20261015_140002_c2.txt")
            c3_path = os.path.join(temp_dir, "20261015_140003_c3.txt")
            c4_path = os.path.join(temp_dir, "20261015_140004_c4.txt")

            with open(c1_path, "wb") as f:
                f.write(b"\xff\xfe")
            with open(c2_path, "wb") as f:
                f.write("Header: Gamelog Client 2\r\n".encode("utf-16-le"))
            with open(c3_path, "wb") as f:
                f.write(b"Header: Gamelog Client 3\r\n")
            with open(c4_path, "wb") as f:
                f.write(b"\xff\xfe")

            self.assertTrue(combat_sub.start())
            time.sleep(0.3)

            t0 = time.time()
            t_str = time.strftime("%Y.%m.%d %H:%M:%S", time.localtime(t0))
            c1_events = [
                f"[ {t_str} ] (combat) {100 + i * 50} to Hostile_{i} [Megathron] - You - Heavy Missile Launcher II - Kinetic - Penetrating\r\n"
                for i in range(1, 6)
            ]
            c2_events = [
                f"[ {t_str} ] (combat) 250 to You - HostileLogi [Guardian] - Medium Pulse Laser II - EM - Penetrating\r\n",
                f"[ {t_str} ] (combat) Warp scramble attempt from HostileTackle [Stiletto] to You!\r\n",
                f"[ {t_str} ] (combat) Energy neutralizer attempt from HostileNeut [Bhaalgorn] to You!\r\n",
            ]
            c3_events = [
                f"[ {t_str} ] (combat) Megathron Navy Issue belonging to HostileLeader was destroyed!\r\n",
                f"[ {t_str} ] (combat) Warp scramble attempt from You to HostileScout [Arazu]!\r\n",
            ]
            c4_events = [
                f"[ {t_str} ] (mining) You mined 500 units of Dark Ochre from Asteroid (Dark Ochre)\r\n",
                f"[ {t_str} ] (mining) You mined 1,200 units of Veldspar from Asteroid (Veldspar)\r\n",
            ]

            c1_bytes = "".join(c1_events).encode("utf-16-le")
            with open(c1_path, "ab") as f:
                f.write(c1_bytes[:36])
            time.sleep(0.1)

            with open(c3_path, "ab") as f:
                f.write(c3_events[0].encode("utf-8"))
            time.sleep(0.1)

            with open(c4_path, "ab") as f:
                f.write("".join(c4_events).encode("utf-16-le"))
            time.sleep(0.1)

            with open(c2_path, "ab") as f:
                f.write("".join(c2_events).encode("utf-16-le"))
            time.sleep(0.1)

            with open(c1_path, "ab") as f:
                f.write(c1_bytes[36:120])
            time.sleep(0.1)

            with open(c3_path, "ab") as f:
                f.write(c3_events[1].encode("utf-8"))
            time.sleep(0.1)

            with open(c1_path, "ab") as f:
                f.write(c1_bytes[120:])

            time.sleep(1.2)
            self.assertTrue(combat_sub.stop())

            summary = combat_sub.get_combat_summary()
            self.assertEqual(summary["dps"]["total_outgoing"], 1250)
            self.assertEqual(summary["dps"]["total_incoming"], 250)
            self.assertEqual(len(summary["active_ewar"]), 2)
            self.assertEqual(len(combat_sub._recent_kills), 1)

            mining_events = [e for e in summary["recent_events"] if e.get("type") == "mining"]
            self.assertEqual(len(mining_events), 2)
            total_m3 = sum(e["m3"] for e in mining_events)
            self.assertAlmostEqual(total_m3, 4120.0, places=1)

    # =========================================================================
    # 6. STRESS TEST: Truncation and Rotation Recovery
    # =========================================================================
    def test_truncation_and_rotation_recovery(self):
        """Verify LiveChatMonitor detects truncation and recovers."""
        with tempfile.TemporaryDirectory() as temp_dir:
            p = os.path.join(temp_dir, "intel_20261015_150000_3003.txt")
            with open(p, "wb") as f:
                f.write(b"\xff\xfe" + "[ 2026.10.15 15:00:00 ] Scout > Jita clr\r\n".encode("utf-16-le"))

            monitor = LiveChatMonitor(log_dir=temp_dir)
            monitor.channel_filter = "all"
            monitor._scan_and_seek_to_end()

            with open(p, "ab") as f:
                f.write("[ 2026.10.15 15:01:00 ] Scout > Amarr clr\r\n".encode("utf-16-le"))
            monitor._check_for_new_data()

            # Truncate completely
            with open(p, "wb") as f:
                f.write(b"\xff\xfe" + "[ 2026.10.15 15:05:00 ] Scout > 1DQ1-A clr\r\n".encode("utf-16-le"))

            received_after_trunc: List[str] = []
            monitor.intel_line_received.connect(lambda line, ch: received_after_trunc.append(line))
            monitor._check_for_new_data()

            with open(p, "ab") as f:
                f.write("[ 2026.10.15 15:06:00 ] Scout > Jita clr\r\n".encode("utf-16-le"))
            monitor._check_for_new_data()

            self.assertTrue(any("Jita" in l for l in received_after_trunc))

    # =========================================================================
    # 7. STRESS TEST: Fuzzing Malformed Bytes and Half-Surrogates
    # =========================================================================
    def test_malformed_bytes_and_surrogate_resilience(self):
        """Verify decode_log_bytes handles arbitrary random bytes and half surrogates."""
        rng = random.Random(42)
        for _ in range(50):
            corrupt_len = rng.randint(1, 100)
            corrupt_bytes = bytes(rng.getrandbits(8) for _ in range(corrupt_len))
            res = decode_log_bytes(corrupt_bytes)
            self.assertIsInstance(res, str)
            self.assertNotIn("\x00", res)

        half_surrogate = b"\x00\xd8"
        res_surrogate = decode_log_bytes(half_surrogate, encoding="utf-16-le")
        self.assertIsInstance(res_surrogate, str)
        self.assertNotIn("\x00", res_surrogate)

    # =========================================================================
    # 8. STRESS TEST: Volley Signature Deduplication Trade-off
    # =========================================================================
    def test_duplicate_volley_tradeoff(self):
        """Demonstrate deduplication behavior on identical concurrent hits."""
        cs = CombatSubsystem()
        line1 = "[ 2026.10.15 12:00:00 ] (combat) 200 to Hostile - You - Hobgoblin II - Thermal - Hits"
        line2 = "[ 2026.10.15 12:00:00 ] (combat) 200 to Hostile - You - Hobgoblin II - Thermal - Hits"
        cs.feed_line(line1)
        cs.feed_line(line2)
        self.assertEqual(cs._total_outgoing_damage, 200, "Second identical hit was deduplicated")


if __name__ == "__main__":
    unittest.main()
