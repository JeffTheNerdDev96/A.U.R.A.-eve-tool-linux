# -*- coding: utf-8 -*-
# ==============================================================================
# Adaptive Underworld Recon Array (A.U.R.A.)
# Adversarial Empirical Challenge Suite - Milestone 1 (Log Ingestion & Parsing)
# ==============================================================================
"""
Adversarial test suite designed to challenge and find edge-case failures in:
1. High-throughput fragmented byte streams (1-byte, 3-byte, 7-byte chunks).
2. Unusual Unicode characters, mixed BOMs, zero-width chars, and surrogate splits.
3. Rapid log file creation / rotation and high-frequency Local chat channel switches.
4. Bizarre combat damage lines (multi-hyphen names, apostrophes, extreme values).
5. Complex EWAR interactions with multiple debuffs and attempts.
6. Multi-word destruction and mining volume lookups.
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import time
import unittest
import random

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
    extract_channel_name,
)
from subsystems.intel.location import LocationTracker
from subsystems.intel.parser import IntelParser
from subsystems.intel.service import IntelSubsystem
from subsystems.combat.parser import (
    CombatLogParser,
    DamageVolley,
    EWARAction,
    MiningCycle,
    ShipDestruction,
)
from subsystems.combat.service import CombatSubsystem


class TestAdversarialByteStreams(unittest.TestCase):
    """Adversarial testing of byte stream fragmentation and unusual Unicode."""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="aura_adv_stream_")

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_single_byte_chunk_stream_utf16(self):
        """Feed a complete UTF-16-LE chat log byte-by-byte into LiveChatMonitor."""
        monitor = LiveChatMonitor(log_dir=self.temp_dir)
        received_lines: list[tuple[str, str]] = []
        monitor.intel_line_received.connect(lambda line, ch: received_lines.append((line, ch)))

        test_file = os.path.join(self.temp_dir, "Delve.Intel_20261015_120000.txt")
        full_text = (
            "[ 2026.10.15 12:00:00 ] ScoutPilot > 1DQ1-A +5 Loki Cynabal bubbled\r\n"
            "[ 2026.10.15 12:00:05 ] ScoutPilot > 1DQ1-A clr gate\r\n"
            "[ 2026.10.15 12:00:10 ] ScoutPilot > K-6K16 +10 Drake Fleet cyno\r\n"
        )
        raw_bytes = b"\xff\xfe" + full_text.encode("utf-16-le")

        # Create empty file first
        with open(test_file, "wb") as f:
            pass

        # Simulate monitor discovering the file
        monitor._check_for_new_data()

        # Write byte-by-byte with simulated monitor polling
        with open(test_file, "ab") as f:
            for b in raw_bytes:
                f.write(bytes([b]))
                f.flush()
                monitor._check_for_new_data()

        # Verify all 3 lines were received cleanly
        self.assertEqual(len(received_lines), 3, f"Expected 3 lines, got {len(received_lines)}")
        self.assertIn("1DQ1-A +5 Loki Cynabal bubbled", received_lines[0][0])
        self.assertIn("1DQ1-A clr gate", received_lines[1][0])
        self.assertIn("K-6K16 +10 Drake Fleet cyno", received_lines[2][0])

    def test_odd_chunk_sizes_fuzzing_utf16(self):
        """Feed UTF-16-LE streams in odd chunk sizes: 3, 7, 11, 13 bytes."""
        monitor = LiveChatMonitor(log_dir=self.temp_dir)
        received_lines: list[tuple[str, str]] = []
        monitor.intel_line_received.connect(lambda line, ch: received_lines.append((line, ch)))

        test_file = os.path.join(self.temp_dir, "Fountain.Intel_20261015_130000.txt")
        lines_source = [
            f"[ 2026.10.15 13:00:{i:02d} ] Scout_{i} > J5A-IX +{i+1} Ishtar\r\n"
            for i in range(15)
        ]
        full_text = "".join(lines_source)
        raw_bytes = b"\xff\xfe" + full_text.encode("utf-16-le")

        with open(test_file, "wb") as f:
            pass
        monitor._check_for_new_data()

        # Slice in alternating odd chunk sizes
        chunk_sizes = [3, 7, 11, 13, 1, 5, 9]
        pos = 0
        idx = 0
        with open(test_file, "ab") as f:
            while pos < len(raw_bytes):
                sz = chunk_sizes[idx % len(chunk_sizes)]
                chunk = raw_bytes[pos:pos+sz]
                f.write(chunk)
                f.flush()
                pos += len(chunk)
                idx += 1
                monitor._check_for_new_data()

        self.assertEqual(len(received_lines), 15, f"Expected 15 lines, got {len(received_lines)}")
        for i in range(15):
            self.assertIn(f"J5A-IX +{i+1} Ishtar", received_lines[i][0])

    def test_surrogate_and_extreme_unicode_safety(self):
        """Verify decoder resilience when encountering surrogate pairs, zero-width chars, and mixed BOMs."""
        # 1. Zero-width spaces, LTR marks, RTL marks, non-breaking spaces
        dirty_intel = "[ 2026.10.15 12:00:00 ] Scout\u200b > \u200e1DQ1-A\u200f \u00a0+2\ufeff Loki\r\n"
        decoded = decode_log_bytes(dirty_intel.encode("utf-8"))
        self.assertNotIn("\ufeff", decoded)
        parsed = IntelParser.parse_single_line(dirty_intel, "Intel")
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["system"], "1DQ1-A")
        self.assertEqual(parsed["pilot_count"], 2)

        # 2. Multi-byte Unicode outside BMP (emoji / supplementary characters) in UTF-16
        text_with_emoji = "[ 2026.10.15 12:00:00 ] Scout > 1DQ1-A 🛡️ +1 Carrier 💥\r\n"
        raw_emoji = text_with_emoji.encode("utf-16-le")

        # Split directly in the middle of a surrogate pair (odd offset or between surrogate halves)
        for split_pos in range(1, len(raw_emoji), 3):
            part1 = raw_emoji[:split_pos]
            part2 = raw_emoji[split_pos:]
            # Must not crash
            dec1 = decode_log_bytes(part1, encoding="utf-16-le")
            dec2 = decode_log_bytes(part2, encoding="utf-16-le")
            self.assertIsInstance(dec1, str)
            self.assertIsInstance(dec2, str)
            self.assertNotIn("\x00", dec1)
            self.assertNotIn("\x00", dec2)

    def test_file_shrinkage_and_truncation(self):
        """Simulate a log file being truncated to 0 or overwritten mid-tailing."""
        monitor = LiveChatMonitor(log_dir=self.temp_dir)
        received_lines: list[tuple[str, str]] = []
        monitor.intel_line_received.connect(lambda line, ch: received_lines.append((line, ch)))

        test_file = os.path.join(self.temp_dir, "Catch.Intel_20261015_140000.txt")
        # Initialize empty file and discover it
        with open(test_file, "wb") as f:
            pass
        monitor._check_for_new_data()

        # Append first line
        line1 = "[ 2026.10.15 14:00:00 ] Scout > V-3YG7 +1 Sabre\r\n"
        with open(test_file, "wb") as f:
            f.write(b"\xff\xfe" + line1.encode("utf-16-le"))

        monitor._check_for_new_data()
        self.assertEqual(len(received_lines), 1)

        # Truncate file to 0 bytes
        with open(test_file, "wb") as f:
            pass

        # Check monitor does not crash or throw
        monitor._check_for_new_data()
        self.assertEqual(monitor.file_positions.get(test_file), 0)

        # Append new data after truncation
        line2 = "[ 2026.10.15 14:00:10 ] Scout > V-3YG7 clr\r\n"
        with open(test_file, "wb") as f:
            f.write(b"\xff\xfe" + line2.encode("utf-16-le"))

        monitor._check_for_new_data()
        self.assertEqual(len(received_lines), 2)
        self.assertIn("V-3YG7 clr", received_lines[1][0])


class TestAdversarialChannelRotation(unittest.TestCase):
    """Stress-test rapid file churn and Local chat rotation under channel flooding."""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="aura_adv_churn_")

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_high_volume_channel_flooding_with_rapid_local_switches(self):
        """Ensure Local chat channel is never starved even with 40 rapidly updating intel channels."""
        monitor = LiveChatMonitor(log_dir=self.temp_dir)
        locations: list[tuple[str, int]] = []
        monitor.location_changed.connect(lambda s, sid: locations.append((s, sid)))

        now = time.time()
        # Create 40 noisy intel channels
        intel_files = []
        for i in range(40):
            fn = os.path.join(self.temp_dir, f"alliance_intel_{i:02d}_20261015_120000.txt")
            with open(fn, "w", encoding="utf-8") as f:
                f.write(f"Intel message from channel {i}\n")
            intel_files.append(fn)

        # Initial scan
        monitor._get_active_log_files(force_rescan=True)

        # Simulate player jumping between systems every 50ms: Jita -> Amarr -> 1DQ1-A -> Dodixie
        systems = [
            ("Local_20261015_120001_11111.txt", "Jita", -30000142),
            ("Local_20261015_120002_22222.txt", "Amarr", -30002187),
            ("Local_20261015_120003_33333.txt", "1DQ1-A", -30004759),
            ("Local_20261015_120004_44444.txt", "Dodixie", -30002659),
        ]

        for idx, (loc_fname, sys_name, sys_id) in enumerate(systems):
            loc_path = os.path.join(self.temp_dir, loc_fname)
            content = (
                "---------------------------------------------------------------\n"
                f"  Channel ID: {sys_id}\n"
                f"  Channel Name: Local : {sys_name}\n"
                "  Listener: CombatScout\n"
                "---------------------------------------------------------------\n"
            )
            with open(loc_path, "wb") as f:
                f.write(b"\xff\xfe" + content.encode("utf-16-le"))

            # Also update 10 intel channels with newer timestamps
            for k in range(10):
                target_intel = intel_files[(idx * 10 + k) % len(intel_files)]
                with open(target_intel, "a", encoding="utf-8") as f:
                    f.write(f"Update tick {idx}_{k}\n")
                os.utime(target_intel, (now + 100 + idx * 10 + k, now + 100 + idx * 10 + k))

            # Trigger scan & update (reset last_dir_scan_time to simulate interval tick)
            monitor.last_dir_scan_time = 0.0
            monitor._check_for_new_data()

        # Verify all 4 locations were resolved without starvation
        resolved_names = [loc[0] for loc in locations]
        self.assertIn("Jita", resolved_names)
        self.assertIn("Amarr", resolved_names)
        self.assertIn("1DQ1-A", resolved_names)
        self.assertIn("Dodixie", resolved_names)


class TestAdversarialIntelParsing(unittest.TestCase):
    """Stress-test multi-word systems, false positive resistance, and malformed inputs."""

    def test_multi_word_systems_complex_contexts(self):
        """Multi-word systems embedded in unusual punctuation and casing."""
        test_cases = [
            ("[ 2026.10.15 12:00:00 ] Scout > (Old Man Star) clear", "OLD MAN STAR", True, 1),
            ("[ 2026.10.15 12:00:00 ] Scout > ***New Caldari*** +3 Tengu", "NEW CALDARI", False, 3),
            ("[ 2026.10.15 12:00:00 ] Scout > Tash-Murkon Prime safe", "TASH-MURKON PRIME", True, 1),
            ("[ 2026.10.15 12:00:00 ] Scout > Serpentis Prime nv", "SERPENTIS PRIME", True, 0),
            ("[ 2026.10.15 12:00:00 ] Scout > [Old Man Star] gate camp +7 Loki", "OLD MAN STAR", False, 7),
            ("[ 2026.10.15 12:00:00 ] Scout > new caldari nv", "NEW CALDARI", True, 0),
        ]
        for line, expected_sys, is_clear, expected_count in test_cases:
            report = IntelParser.parse_single_line(line, "Intel")
            self.assertIsNotNone(report, f"Failed on line: {line}")
            self.assertEqual(report["system"], expected_sys)
            if is_clear:
                self.assertTrue(report["is_clear"] or "NO VISUAL / NV" in report["status_flags"])
            else:
                self.assertFalse(report["is_clear"])
                self.assertEqual(report["pilot_count"], expected_count)

    def test_false_positive_adversarial_noise(self):
        """Ensure tricky session lines, MOTDs, and system notifications NEVER produce threat reports."""
        noise_lines = [
            "[ 2026.10.15 12:00:00 ] EVE System > Channel changed to Local : Old Man Star",
            "[ 2026.10.15 12:00:00 ] EVE System > Channel changed to Local : New Caldari",
            "[ 2026.10.15 12:00:00 ] EVE System > Connecting to tranquility",
            "[ 2026.10.15 12:00:00 ] EVE System > Connection lost to server",
            "[ 2026.10.15 12:00:00 ] System > Channel changed to Local : Jita",
            "Channel changed to Local : Old Man Star",
            "Channel MOTD: Report all hostiles in Old Man Star",
            "Session Started: 2026.10.15 12:00:00",
            "Listener: Old Man Star",
            "Channel Name: Local : New Caldari",
            "Channel ID: -30000142",
            "[ 2026.10.15 12:00:00 ] EVE System > You have entered Jita",
        ]
        for line in noise_lines:
            report = IntelParser.parse_single_line(line, "Local")
            self.assertIsNone(report, f"False positive generated for noise line: {line}")

    def test_extreme_malformed_lines(self):
        """Extremely long, malformed, or binary-polluted intel lines."""
        # 1. 20,000-character line
        huge_line = "[ 2026.10.15 12:00:00 ] Scout > " + ("A" * 20000)
        report_huge = IntelParser.parse_single_line(huge_line, "Intel")
        self.assertIsNone(report_huge)

        # 2. Control characters & escape sequences
        ctrl_line = "[ 2026.10.15 12:00:00 ] \x07\x1b[31mScout\x1b[0m > Jita \x00\x08+2 Caracal"
        report_ctrl = IntelParser.parse_single_line(ctrl_line, "Intel")
        self.assertIsNotNone(report_ctrl)
        self.assertEqual(report_ctrl["system"], "JITA")
        self.assertEqual(report_ctrl["pilot_count"], 2)

        # 3. Non-existent system names
        fake_line = "[ 2026.10.15 12:00:00 ] Scout > Atlantis Prime +10 Titan"
        report_fake = IntelParser.parse_single_line(fake_line, "Intel")
        self.assertIsNone(report_fake)


class TestAdversarialCombatParserAndService(unittest.TestCase):
    """Stress-test combat parsing against unusual delimiters, bizarre actor names, and complex EWAR."""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="aura_adv_combat_")

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_multi_hyphenated_pilot_and_weapon_names(self):
        """Test names with multiple hyphens and apostrophes in both incoming and outgoing damage."""
        # Incoming damage with multi-hyphen pilot and multi-hyphen weapon
        line_in = (
            "[ 2026.10.15 12:00:00 ] (combat) 745 to You - Jean-Luc-Picard [Drake-Navy-Issue] "
            "- Heavy-Duty Missile Launcher II - Kinetic - Wrecking"
        )
        volley_in = CombatLogParser.parse_line(line_in)
        self.assertIsInstance(volley_in, DamageVolley)
        self.assertTrue(volley_in.is_incoming)
        self.assertEqual(volley_in.target, "You")
        self.assertEqual(volley_in.attacker, "Jean-Luc-Picard")
        self.assertEqual(volley_in.attacker_ship, "Drake-Navy-Issue")
        self.assertEqual(volley_in.weapon, "Heavy-Duty Missile Launcher II")
        self.assertEqual(volley_in.damage_type, "Kinetic")
        self.assertEqual(volley_in.quality, "Wrecking")
        self.assertEqual(volley_in.amount, 745)

        # Outgoing damage with apostrophe and hyphen
        line_out = (
            "[ 2026.10.15 12:00:00 ] (combat) 1250 to D'Artagnan-Smith [Megathron-Navy] "
            "- You - 425mm AutoCannon II - Explosive - Penetrating"
        )
        volley_out = CombatLogParser.parse_line(line_out)
        self.assertIsInstance(volley_out, DamageVolley)
        self.assertFalse(volley_out.is_incoming)
        self.assertEqual(volley_out.target, "D'Artagnan-Smith")
        self.assertEqual(volley_out.attacker, "You")
        self.assertEqual(volley_out.weapon, "425mm AutoCannon II")
        self.assertEqual(volley_out.damage_type, "Explosive")
        self.assertEqual(volley_out.quality, "Penetrating")
        self.assertEqual(volley_out.amount, 1250)

    def test_extreme_damage_amounts(self):
        """Test boundary damage amounts: 0, 1, 999999999."""
        amounts = [0, 1, 999999, 999999999]
        for amt in amounts:
            line = f"[ 2026.10.15 12:00:00 ] (combat) {amt} to You - Hostile - Laser"
            v = CombatLogParser.parse_line(line)
            self.assertIsInstance(v, DamageVolley)
            self.assertEqual(v.amount, amt)

    def test_full_ewar_grammar_matrix(self):
        """Adversarially test all 6 EWAR grammar patterns for both Incoming and Outgoing debuffs."""
        combat = CombatSubsystem(log_directory=self.temp_dir)
        combat.initialize()

        test_cases = [
            # 1. Warp Scramble incoming
            (
                "[ 2026.10.15 12:00:00 ] (combat) Warp scramble attempt from Hostile-Scout [Arazu] to You!",
                "SCRAMBLE", "Hostile-Scout", "Arazu", "You", True
            ),
            # 2. Warp Scramble outgoing
            (
                "[ 2026.10.15 12:00:00 ] (combat) Warp scramble attempt from You to Hostile-Scout [Arazu]!",
                "SCRAMBLE", "You", "", "Hostile-Scout", False
            ),
            # 3. Warp Disruption incoming
            (
                "[ 2026.10.15 12:00:00 ] (combat) Warp disruption attempt from Interceptor-Pilot [Claw] to You!",
                "DISRUPT", "Interceptor-Pilot", "Claw", "You", True
            ),
            # 4. Warp Disruption outgoing
            (
                "[ 2026.10.15 12:00:00 ] (combat) Warp disruption attempt from You to Interceptor-Pilot [Claw]!",
                "DISRUPT", "You", "", "Interceptor-Pilot", False
            ),
            # 5. Energy drain incoming
            (
                "[ 2026.10.15 12:00:00 ] (combat) 450 GJ energy drained from You by Heavy-Neuter [Bhaalgorn]",
                "NOS", "Heavy-Neuter", "Bhaalgorn", "You", True
            ),
            # 6. Energy drain outgoing
            (
                "[ 2026.10.15 12:00:00 ] (combat) 450 GJ energy drained from Heavy-Neuter [Bhaalgorn] by You",
                "NOS", "You", "", "Heavy-Neuter", False
            ),
            # 7. Stasis web incoming (attempt form)
            (
                "[ 2026.10.15 12:00:00 ] (combat) Web-Master [Huginn] attempts to stasis webify You!",
                "WEB", "Web-Master", "Huginn", "You", True
            ),
            # 8. Stasis web outgoing (attempt form)
            (
                "[ 2026.10.15 12:00:00 ] (combat) You attempt to stasis webify Web-Master [Huginn]!",
                "WEB", "You", "", "Web-Master", False
            ),
            # 9. Target painter incoming
            (
                "[ 2026.10.15 12:00:00 ] (combat) Target painter attempt from Painter-Scout [Vigil] to You!",
                "PAINT", "Painter-Scout", "Vigil", "You", True
            ),
            # 10. Sensor damp incoming
            (
                "[ 2026.10.15 12:00:00 ] (combat) Sensor dampening attempt from Damper-Pilot [Celestis] to You!",
                "DAMP", "Damper-Pilot", "Celestis", "You", True
            ),
            # 11. ECM incoming
            (
                "[ 2026.10.15 12:00:00 ] (combat) Jammer-Hostile [Falcon] attempts to ecm You!",
                "ECM", "Jammer-Hostile", "Falcon", "You", True
            ),
        ]

        for line, expected_type, exp_attacker, exp_ship, exp_target, is_incoming in test_cases:
            action = CombatLogParser.parse_line(line)
            self.assertIsInstance(action, EWARAction, f"Failed to parse EWAR line: {line}")
            self.assertEqual(action.ewar_type, expected_type)
            self.assertEqual(action.attacker, exp_attacker)
            self.assertEqual(action.target, exp_target)
            if exp_ship:
                self.assertEqual(action.attacker_ship, exp_ship)

            # Feed to CombatSubsystem (test in isolation)
            combat._active_ewar.clear()
            combat.feed_line(line)
            if is_incoming:
                self.assertIn((exp_attacker, expected_type), combat.active_ewar)
            else:
                self.assertNotIn(("You", expected_type), combat.active_ewar)
                self.assertNotIn((exp_target, expected_type), combat.active_ewar)

    def test_multi_word_destruction_and_mining_adversarial(self):
        """Test multi-word ships, multi-word victims with punctuation, and varied mining ore variants."""
        # 1. Destruction with apostrophes and hyphens in victim and ship
        line_dest = "[ 2026.10.15 12:00:00 ] (combat) O'Flaherty-Smith's Megathron Navy Issue destroyed!"
        dest = CombatLogParser.parse_line(line_dest)
        self.assertIsInstance(dest, ShipDestruction)
        self.assertEqual(dest.victim, "O'Flaherty-Smith")
        self.assertEqual(dest.ship, "Megathron Navy Issue")
        self.assertFalse(dest.is_self)

        # 2. Destruction belonging to pilot
        line_dest2 = "[ 2026.10.15 12:00:00 ] (combat) Archon Carrier belonging to Jean-Luc Picard was destroyed!"
        dest2 = CombatLogParser.parse_line(line_dest2)
        self.assertIsInstance(dest2, ShipDestruction)
        self.assertEqual(dest2.victim, "Jean-Luc Picard")
        self.assertEqual(dest2.ship, "Archon Carrier")

        # 3. Mining variants
        mining_tests = [
            ("You mined 500 units of Dark Ochre from Asteroid (Dark Ochre)", "Dark Ochre", 500, 4000.0),
            ("You mined 1,200 units of Compressed Dark Ochre from Asteroid", "Compressed Dark Ochre", 1200, 9600.0),
            ("5,000 units of Concentrated Veldspar mined from Asteroid", "Concentrated Veldspar", 5000, 500.0),
            ("You mined 100 units of Sparkling Plagioclase from Asteroid", "Sparkling Plagioclase", 100, 35.0),
            ("You mined 50 units of Mercoxit from Asteroid (Mercoxit)", "Mercoxit", 50, 2000.0),
        ]
        for line, exp_ore, exp_units, exp_vol in mining_tests:
            full_line = f"[ 2026.10.15 12:00:00 ] (mining) {line}"
            mine = CombatLogParser.parse_line(full_line)
            self.assertIsInstance(mine, MiningCycle, f"Failed on mining line: {line}")
            self.assertEqual(mine.ore_name, exp_ore)
            self.assertEqual(mine.units, exp_units)
            self.assertEqual(mine.volume_m3, exp_vol)

    def test_adversarial_all_ore_volumes(self):
        """Exhaustively verify unit volume calculations across canonical and enhanced ores."""
        ore_matrix = [
            ("Veldspar", 1000, 100.0),
            ("Compressed Veldspar", 1000, 100.0),
            ("Scordite", 1000, 150.0),
            ("Pyroxeres", 1000, 300.0),
            ("Plagioclase", 1000, 350.0),
            ("Rich Plagioclase", 1000, 350.0),
            ("Omber", 1000, 600.0),
            ("Kernite", 1000, 1200.0),
            ("Jaspet", 1000, 2000.0),
            ("Hemorphite", 1000, 3000.0),
            ("Hedbergite", 1000, 3000.0),
            ("Gneiss", 1000, 5000.0),
            ("Dark Ochre", 1000, 8000.0),
            ("Compressed Dark Ochre", 1000, 8000.0),
            ("Spodumain", 1000, 16000.0),
            ("Crokite", 1000, 16000.0),
            ("Bistot", 1000, 16000.0),
            ("Arkonor", 1000, 16000.0),
            ("Mercoxit", 1000, 40000.0),
        ]
        for ore_name, units, exp_vol in ore_matrix:
            line = f"[ 2026.10.15 12:00:00 ] (mining) You mined {units:,} units of {ore_name} from Asteroid"
            res = CombatLogParser.parse_line(line)
            self.assertIsInstance(res, MiningCycle, f"Failed to parse mining for {ore_name}")
            self.assertEqual(res.volume_m3, exp_vol, f"Volume mismatch for {ore_name}: {res.volume_m3} vs {exp_vol}")

    def test_adversarial_exotic_combat_damage_and_destruction(self):
        """Test extreme boundary damage values, exotic NPC actors, and self/possessive destruction."""
        # 1. Doomsday volley
        line_dd = "[ 2026.10.15 12:00:00 ] (combat) 12500000 to Avatar [Avatar] - You - Oblivion - EM - Wrecking"
        v_dd = CombatLogParser.parse_line(line_dd)
        self.assertIsInstance(v_dd, DamageVolley)
        self.assertEqual(v_dd.amount, 12500000)
        self.assertEqual(v_dd.attacker, "You")
        self.assertEqual(v_dd.target, "Avatar")
        self.assertEqual(v_dd.weapon, "Oblivion")
        self.assertEqual(v_dd.damage_type, "EM")
        self.assertEqual(v_dd.quality, "Wrecking")

        # 2. Zero-damage glancing hit
        line_zero = "[ 2026.10.15 12:00:00 ] (combat) 0 to You - Hostile Drake [Drake] - Scourge Heavy Missile - Kinetic - Glancing"
        v_zero = CombatLogParser.parse_line(line_zero)
        self.assertIsInstance(v_zero, DamageVolley)
        self.assertEqual(v_zero.amount, 0)
        self.assertTrue(v_zero.is_incoming)
        self.assertEqual(v_zero.attacker, "Hostile Drake")

        # 3. Exotic officer NPC
        line_officer = "[ 2026.10.15 12:00:00 ] (combat) 3500 to You - Officer Ahknor [Battleship] - Ahknor's Mega Pulse - EM - Penetrating"
        v_off = CombatLogParser.parse_line(line_officer)
        self.assertIsInstance(v_off, DamageVolley)
        self.assertEqual(v_off.attacker, "Officer Ahknor")
        self.assertEqual(v_off.weapon, "Ahknor's Mega Pulse")

        # 4. Self destruction
        line_self_dest = "[ 2026.10.15 12:00:00 ] (combat) Your Tengu was destroyed!"
        dest_self = CombatLogParser.parse_line(line_self_dest)
        self.assertIsInstance(dest_self, ShipDestruction)
        self.assertEqual(dest_self.victim, "You")
        self.assertEqual(dest_self.ship, "Tengu")
        self.assertTrue(dest_self.is_self)


class TestAdversarialLocationAndIntelAdvanced(unittest.TestCase):
    """Advanced adversarial challenge of location tracker IDs and multi-word system streams."""

    def setUp(self):
        self.tracker = LocationTracker()

    def test_adversarial_location_channel_ids_and_jumps(self):
        """Stress-test channel ID regex with whitespace, parentheses, quotes, and multi-word jumping."""
        cases = [
            ("Channel ID: -30000142", "Jita", 30000142),
            ("Channel ID:   -30004759", "1DQ1-A", 30004759),
            ("Channel ID: (-31000001)", None, 31000001),  # Wormhole system
            ('Channel ID: "-30000142"', "Jita", 30000142),
            ("Channel ID: '-30002187'", "Amarr", 30002187),
        ]
        for line, exp_name, exp_id in cases:
            self.tracker.current_id = None
            self.tracker.current_name = None
            hit = self.tracker.parse_line(line)
            self.assertIsNotNone(hit, f"Failed on line: {line}")
            self.assertEqual(hit["system_id"], exp_id)
            if exp_name:
                self.assertEqual(hit["system"], exp_name)

        # Negative IDs < 30000000 (e.g. Corp channel) must be rejected
        hit_corp = self.tracker.parse_line("Channel ID: -10000002")
        self.assertIsNone(hit_corp, "Corporate channel ID must be rejected as location")

        # Multi-word jumping
        self.tracker.current_id = None
        self.tracker.current_name = None
        hit_jump = self.tracker.parse_line("Jumping from Old Man Star to New Caldari")
        self.assertIsNotNone(hit_jump)
        self.assertEqual(hit_jump["system"], "New Caldari")

        # Multi-word Local changed
        self.tracker.current_id = None
        self.tracker.current_name = None
        hit_loc = self.tracker.parse_line("Channel changed to Local : Old Man Star")
        self.assertIsNotNone(hit_loc)
        self.assertEqual(hit_loc["system"], "Old Man Star")


if __name__ == "__main__":
    unittest.main()
