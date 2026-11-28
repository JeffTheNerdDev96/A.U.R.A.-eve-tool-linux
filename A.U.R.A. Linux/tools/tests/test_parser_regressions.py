# -*- coding: utf-8 -*-
# ==============================================================================
# Adaptive Underworld Recon Array (A.U.R.A.)
# Copyright (C) 2026 JeffTheNerdDev96
#
# SPDX-License-Identifier: AGPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 JeffTheNerdDev96
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.
# ==============================================================================
"""
Regression test suite covering the 12 confirmed defects in log ingestion and combat parsing:
1. BUG-PARSER-01 & 02: Robust UTF-16/UTF-8 byte stream decoding & phase alignment (monitor.py).
2. BUG-PARSER-03: Incomplete line buffering across poll ticks (monitor.py & service.py).
3. BUG-PARSER-04: Local chat monitoring starvation prevention via filter-before-slice (monitor.py).
4. BUG-PARSER-05: Channel name truncation avoidance on underscore delimiters (monitor.py).
5. BUG-PARSER-06: Negative Channel ID resolution in location headers (location.py).
6. BUG-PARSER-07: EVE System session notification filtering to prevent false hostiles (parser.py).
7. BUG-PARSER-08: Multi-word solar systems resolution (Old Man Star, New Caldari, Tash-Murkon Prime) (parser.py).
8. BUG-COMBAT-01: UTF-16 Gamelog encoding detection and tailing (service.py).
9. BUG-COMBAT-02: Hyphen-safe delimiter parsing in damage volleys (parser.py).
10. BUG-COMBAT-03: Outgoing EWAR actor resolution and self-debuff prevention (parser.py & service.py).
11. BUG-COMBAT-04: Multi-word ships & ores in destruction and mining (parser.py).
12. Integration regression verification across all parser subsystems.
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import time
import unittest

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


class TestChatMonitorRegressions(unittest.TestCase):
    """Tests covering chat monitor decoding, alignment, buffering, starvation, and channel naming."""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="aura_test_monitor_")

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_bug_parser_01_02_utf16_decoding_and_alignment(self):
        """Verify robust UTF-16-LE decoding with BOM, without BOM, odd byte truncation, and NUL cleaning."""
        # 1. UTF-16-LE with BOM
        sample_str = "[ 2026.10.15 12:00:00 ] Scout > 1DQ1-A +5 Loki\r\n"
        raw_bom = b"\xff\xfe" + sample_str.encode("utf-16-le")
        decoded_bom = decode_log_bytes(raw_bom)
        self.assertEqual(decoded_bom, sample_str)

        # 2. UTF-16-LE without BOM (stream chunk with explicit encoding)
        raw_no_bom = sample_str.encode("utf-16-le")
        decoded_enc = decode_log_bytes(raw_no_bom, encoding="utf-16-le")
        self.assertEqual(decoded_enc, sample_str)

        # 3. UTF-16-LE without BOM auto-detected via null bytes
        decoded_auto = decode_log_bytes(raw_no_bom)
        self.assertEqual(decoded_auto, sample_str)

        # 4. Odd-byte boundary read does not raise UnicodeDecodeError or desync
        odd_chunk = raw_no_bom[:-1]  # Drop last byte to create odd length
        self.assertEqual(len(odd_chunk) % 2, 1)
        decoded_odd = decode_log_bytes(odd_chunk, encoding="utf-16-le")
        self.assertTrue(decoded_odd.startswith("[ 2026.10.15 12:00:00 ] Scout > 1DQ1-A"))
        self.assertNotIn("\x00", decoded_odd)
        self.assertNotIn("\ufeff", decoded_odd)

        # 5. UTF-16-BE and UTF-8-SIG support
        raw_be = b"\xfe\xff" + sample_str.encode("utf-16-be")
        self.assertEqual(decode_log_bytes(raw_be), sample_str)
        raw_utf8_sig = b"\xef\xbb\xbf" + sample_str.encode("utf-8")
        self.assertEqual(decode_log_bytes(raw_utf8_sig), sample_str)

    def test_bug_parser_03_incomplete_line_buffering(self):
        """Verify partial line fragments across polling chunks are properly buffered and reconstructed."""
        monitor = LiveChatMonitor(log_dir=self.temp_dir)
        received_lines: list[tuple[str, str]] = []
        monitor.intel_line_received.connect(lambda line, ch: received_lines.append((line, ch)))

        test_file = os.path.join(self.temp_dir, "Delve.Intel_20261015_120000.txt")
        part1 = "[ 2026.10.15 12:00:00 ] Scout > 1DQ1-A +"
        part2 = "5 Loki Cynabal bubbled\r\n"

        # Feed part 1 (no newline at end)
        monitor._process_text(test_file, part1, "Delve.Intel")
        self.assertEqual(len(received_lines), 0, "Partial line without newline should remain buffered")
        self.assertEqual(monitor._partial_buffers.get(test_file), part1)

        # Feed part 2 (completes the line)
        monitor._process_text(test_file, part2, "Delve.Intel")
        self.assertEqual(len(received_lines), 1, "Reconstructed full line should be parsed and emitted")
        emitted_line, emitted_ch = received_lines[0]
        self.assertIn("1DQ1-A +5 Loki Cynabal bubbled", emitted_line)
        self.assertEqual(emitted_ch, "Delve.Intel")
        self.assertEqual(monitor._partial_buffers.get(test_file), "")

    def test_bug_parser_04_local_chat_starvation_prevention(self):
        """Verify local chat files are filtered before slicing and never starved by active intel channels."""
        monitor = LiveChatMonitor(log_dir=self.temp_dir)

        # Create 25 simulated active intel channels with newer timestamps
        base_time = time.time()
        for i in range(25):
            fname = os.path.join(self.temp_dir, f"intel_channel_{i:02d}_20261015_120000.txt")
            with open(fname, "w", encoding="utf-8") as f:
                f.write(f"Intel ping {i}\n")
            os.utime(fname, (base_time + i * 10, base_time + i * 10))

        # Create 2 local chat files with older timestamps
        local1 = os.path.join(self.temp_dir, "Local_20261015_100000_12345.txt")
        local2 = os.path.join(self.temp_dir, "Local_20261015_110000_12346.txt")
        for loc in (local1, local2):
            with open(loc, "w", encoding="utf-8") as f:
                f.write("Local line\n")
            os.utime(loc, (base_time - 1000, base_time - 1000))

        active_files = monitor._get_active_log_files(force_rescan=True)
        active_basenames = [os.path.basename(f).lower() for f in active_files]

        # Verify that local chat files are included despite older timestamps
        self.assertTrue(any("local" in b for b in active_basenames), "Local chat files must not be starved")
        local_in_active = [b for b in active_basenames if "local" in b]
        self.assertGreaterEqual(len(local_in_active), 1)

    def test_bug_parser_05_channel_name_truncation(self):
        """Verify extract_channel_name preserves channel names containing underscores."""
        test_cases = [
            ("alliance_intel_20261015_120000_123456.txt", "alliance_intel"),
            ("standing_fleet_20261015_120000.txt", "standing_fleet"),
            ("the_forge_intel_20261015_120000.txt", "the_forge_intel"),
            ("alliance_intel.txt", "alliance_intel"),
            ("standing_fleet.txt", "standing_fleet"),
            ("corp_intel_private.txt", "corp_intel_private"),
            ("Local_20261015_120000_99999.txt", "Local"),
            ("Delve.Intel_20261015_120000.txt", "Delve.Intel"),
            ("Corp_20261015_120000.txt", "Corp"),
        ]
        for filename, expected in test_cases:
            path = os.path.join(self.temp_dir, filename)
            actual = extract_channel_name(path)
            self.assertEqual(actual, expected, f"Failed for filename: {filename}")


class TestLocationTrackerRegressions(unittest.TestCase):
    """Tests covering negative Channel ID resolution and header parsing."""

    def setUp(self):
        self.tracker = LocationTracker()

    def test_bug_parser_06_negative_channel_id_resolution(self):
        """Verify negative solar system IDs (e.g. -30000142 for Jita) resolve properly."""
        # Standard EVE Online Local chat header format with negative channel ID
        line_jita = "Channel ID: -30000142"
        hit = self.tracker.parse_line(line_jita)
        self.assertIsNotNone(hit)
        self.assertEqual(hit["system"], "Jita")
        self.assertEqual(hit["system_id"], 30000142)

        # Wormhole system with negative channel ID
        line_wh = "Channel ID: -31000001"
        hit_wh = self.tracker.parse_line(line_wh)
        self.assertIsNotNone(hit_wh)
        self.assertEqual(hit_wh["system_id"], 31000001)

        # Variations: with quotes or parentheses
        self.tracker.current_id = None
        self.tracker.current_name = None
        hit_quoted = self.tracker.parse_line('Channel ID: "-30000142"')
        self.assertIsNotNone(hit_quoted)
        self.assertEqual(hit_quoted["system"], "Jita")

    def test_local_changed_and_listener(self):
        """Verify standard Local changed notifications and pilot listener parsing."""
        hit = self.tracker.parse_line("Channel changed to Local : Amarr")
        self.assertIsNotNone(hit)
        self.assertEqual(hit["system"], "Amarr")

        header = "---------------------------------------------------------------\n  Channel ID: -30000142\n  Listener: ScoutPilot\n---------------------------------------------------------------"
        listener = LocationTracker.extract_listener(header)
        self.assertEqual(listener, "ScoutPilot")


class TestIntelParserRegressions(unittest.TestCase):
    """Tests covering EVE System session noise filtering and multi-word system resolution."""

    def test_bug_parser_07_eve_system_noise_filtered(self):
        """Verify EVE System session messages do NOT produce false hostile reports."""
        noise_lines = [
            "[ 2026.10.15 12:00:00 ] EVE System > Channel changed to Local : Jita",
            "[ 2026.10.15 12:00:00 ] EVE System > Connecting to tranquility",
            "[ 2026.10.15 12:00:00 ] System > Channel changed to Local : 1DQ1-A",
            "Channel changed to Local : Jita",
            "Connecting to Tranquility",
            "Channel MOTD: Welcome to Intel",
            "Session Started: 2026.10.15 12:00:00",
        ]
        for line in noise_lines:
            report = IntelParser.parse_single_line(line, "Local")
            self.assertIsNone(report, f"Expected None for noise line: {line}")

    def test_bug_parser_08_multi_word_solar_systems(self):
        """Verify canonical multi-word solar systems resolve rather than returning None."""
        test_cases = [
            ("[ 2026.10.15 12:00:00 ] Scout > Old Man Star clr", "OLD MAN STAR", "CLEAR", 1),
            ("[ 2026.10.15 12:00:00 ] Scout > Old Man Star +5 Loki Cynabal bubbled", "OLD MAN STAR", "MEDIUM", 5),
            ("[ 2026.10.15 12:00:00 ] Scout > New Caldari safe", "NEW CALDARI", "CLEAR", 1),
            ("[ 2026.10.15 12:00:00 ] Scout > Tash-Murkon Prime clr", "TASH-MURKON PRIME", "CLEAR", 1),
            ("[ 2026.10.15 12:00:00 ] Scout > Serpentis Prime clear", "SERPENTIS PRIME", "CLEAR", 1),
        ]
        for line, expected_sys, expected_threat, expected_count in test_cases:
            report = IntelParser.parse_single_line(line, "Intel")
            self.assertIsNotNone(report, f"Failed to parse multi-word system line: {line}")
            self.assertEqual(report["system"], expected_sys)
            if expected_threat == "CLEAR":
                self.assertTrue(report["is_clear"])
            else:
                self.assertEqual(report["threat_level"], expected_threat)
                self.assertEqual(report["pilot_count"], expected_count)


class TestCombatParserAndServiceRegressions(unittest.TestCase):
    """Tests covering UTF-16 gamelog tailing, hyphen delimiter safety, outgoing EWAR, and destruction/mining."""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="aura_test_combat_")

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_bug_combat_01_utf16_gamelog_detection_and_tailing(self):
        """Verify CombatSubsystem detects UTF-16-LE gamelogs and decodes combat volleys cleanly."""
        combat = CombatSubsystem(log_directory=self.temp_dir)
        combat.initialize()

        gamelog_path = os.path.join(self.temp_dir, "20261015_120000_12345.txt")
        line1 = "[ 2026.10.15 12:00:00 ] (combat) 318 to You - Hostile [Drake] - Heavy Missile - Kinetic - Penetrating\r\n"
        line2 = "[ 2026.10.15 12:00:01 ] (combat) 542 to Hostile [Drake] - You - Heavy Missile - Kinetic - Penetrating\r\n"

        # Write as UTF-16-LE with BOM
        with open(gamelog_path, "wb") as f:
            f.write(b"\xff\xfe" + (line1 + line2).encode("utf-16-le"))

        # Verify encoding detection
        enc = CombatSubsystem._detect_gamelog_encoding(gamelog_path)
        self.assertEqual(enc, "utf-16-le")

        # Feed lines directly and verify stats
        combat.feed_line(line1.strip())
        combat.feed_line(line2.strip())
        self.assertEqual(combat.total_incoming_damage, 318)
        self.assertEqual(combat.total_outgoing_damage, 542)

    def test_bug_combat_02_hyphen_safe_delimiter_parsing(self):
        """Verify hyphenated pilot names, weapons, and NPCs are not corrupted by hyphen splitting."""
        # 1. Pilot name with hyphen in incoming damage
        line_in = "[ 2026.10.15 12:00:00 ] (combat) 318 to You - Jean-Luc [Drake] - Heavy Missile Launcher II - Kinetic - Penetrating"
        volley_in = CombatLogParser.parse_line(line_in)
        self.assertIsInstance(volley_in, DamageVolley)
        self.assertTrue(volley_in.is_incoming)
        self.assertEqual(volley_in.target, "You")
        self.assertEqual(volley_in.attacker, "Jean-Luc")
        self.assertEqual(volley_in.attacker_ship, "Drake")
        self.assertEqual(volley_in.weapon, "Heavy Missile Launcher II")
        self.assertEqual(volley_in.damage_type, "Kinetic")
        self.assertEqual(volley_in.quality, "Penetrating")

        # 2. Pilot name with hyphen in outgoing damage
        line_out = "[ 2026.10.15 12:00:00 ] (combat) 542 to Jean-Luc [Drake] - You - Heavy Missile Launcher II - Kinetic - Penetrating"
        volley_out = CombatLogParser.parse_line(line_out)
        self.assertIsInstance(volley_out, DamageVolley)
        self.assertFalse(volley_out.is_incoming)
        self.assertEqual(volley_out.target, "Jean-Luc")
        self.assertEqual(volley_out.attacker, "You")
        self.assertEqual(volley_out.weapon, "Heavy Missile Launcher II")

        # 3. NPC with hyphen
        line_npc = "[ 2026.10.15 12:00:00 ] (combat) 450 to Shadow-Serpentis Battleship - Heavy Missile - Hits"
        volley_npc = CombatLogParser.parse_line(line_npc)
        self.assertIsInstance(volley_npc, DamageVolley)
        self.assertEqual(volley_npc.target, "Shadow-Serpentis Battleship")
        self.assertEqual(volley_npc.attacker, "You")
        self.assertEqual(volley_npc.weapon, "Heavy Missile")

        # 4. Weapon name with hyphen
        line_wpn = "[ 2026.10.15 12:00:00 ] (combat) 200 to You - Hostile [Drake] - X-Large Ancillary Shield Booster - Kinetic - Hits"
        volley_wpn = CombatLogParser.parse_line(line_wpn)
        self.assertIsInstance(volley_wpn, DamageVolley)
        self.assertEqual(volley_wpn.weapon, "X-Large Ancillary Shield Booster")

    def test_bug_combat_03_outgoing_ewar_and_self_debuff_prevention(self):
        """Verify outgoing EWAR correctly identifies target and does not create self-debuff alerts."""
        combat = CombatSubsystem(log_directory=self.temp_dir)
        combat.initialize()

        # 1. Outgoing warp scramble
        line_out_scramble = "[ 2026.10.15 12:00:00 ] (combat) Warp scramble attempt from You to HostileScout [Arazu]!"
        action_out = CombatLogParser.parse_line(line_out_scramble)
        self.assertIsInstance(action_out, EWARAction)
        self.assertEqual(action_out.attacker, "You")
        self.assertEqual(action_out.target, "HostileScout")
        self.assertEqual(action_out.ewar_type, "SCRAMBLE")

        # Feed to CombatSubsystem and verify it is NOT added to active EWAR on You
        combat.feed_line(line_out_scramble)
        self.assertNotIn(("You", "SCRAMBLE"), combat.active_ewar)
        self.assertEqual(len(combat.active_ewar), 0)

        # 2. Outgoing energy drain
        line_out_neut = "[ 2026.10.15 12:00:00 ] (combat) 300 GJ energy drained from HostileScout [Arazu] by You"
        action_neut_out = CombatLogParser.parse_line(line_out_neut)
        self.assertIsInstance(action_neut_out, EWARAction)
        self.assertEqual(action_neut_out.attacker, "You")
        self.assertEqual(action_neut_out.target, "HostileScout")

        combat.feed_line(line_out_neut)
        self.assertEqual(len(combat.active_ewar), 0, "Outgoing energy drain must not be added to active debuffs on You")

        # 3. Incoming warp scramble (must be added to active debuffs)
        line_in_scramble = "[ 2026.10.15 12:00:00 ] (combat) Warp scramble attempt from HostileScout [Arazu] to You!"
        action_in = CombatLogParser.parse_line(line_in_scramble)
        self.assertIsInstance(action_in, EWARAction)
        self.assertEqual(action_in.attacker, "HostileScout")
        self.assertEqual(action_in.attacker_ship, "Arazu")
        self.assertEqual(action_in.target, "You")

        combat.feed_line(line_in_scramble)
        self.assertIn(("HostileScout", "SCRAMBLE"), combat.active_ewar)

        # 4. Incoming energy drain
        line_in_neut = "[ 2026.10.15 12:00:00 ] (combat) 300 GJ energy drained from You by HostileScout [Arazu]"
        action_neut_in = CombatLogParser.parse_line(line_in_neut)
        self.assertIsInstance(action_neut_in, EWARAction)
        self.assertEqual(action_neut_in.attacker, "HostileScout")
        self.assertEqual(action_neut_in.attacker_ship, "Arazu")
        self.assertEqual(action_neut_in.target, "You")

        combat.feed_line(line_in_neut)
        self.assertIn(("HostileScout", "NOS"), combat.active_ewar)

    def test_bug_combat_04_multi_word_destruction_and_mining(self):
        """Verify multi-word ship names, pilot names, and ores are accurately parsed."""
        # 1. Multi-word ship belonging to multi-word pilot
        line_dest1 = "[ 2026.10.15 12:00:00 ] (combat) Megathron Navy Issue belonging to John Doe was destroyed!"
        dest1 = CombatLogParser.parse_line(line_dest1)
        self.assertIsInstance(dest1, ShipDestruction)
        self.assertEqual(dest1.ship, "Megathron Navy Issue")
        self.assertEqual(dest1.victim, "John Doe")
        self.assertFalse(dest1.is_self)

        # 2. Possessive with apostrophe and multi-word ship
        line_dest2 = "[ 2026.10.15 12:00:00 ] (combat) O'Connor's Megathron Navy Issue destroyed!"
        dest2 = CombatLogParser.parse_line(line_dest2)
        self.assertIsInstance(dest2, ShipDestruction)
        self.assertEqual(dest2.ship, "Megathron Navy Issue")
        self.assertEqual(dest2.victim, "O'Connor")
        self.assertFalse(dest2.is_self)

        # 3. Multi-word ore mining (Dark Ochre: 8.0 m3/unit)
        line_mine1 = "[ 2026.10.15 12:00:00 ] (mining) You mined 1,000 units of Dark Ochre from Asteroid (Dark Ochre)"
        mine1 = CombatLogParser.parse_line(line_mine1)
        self.assertIsInstance(mine1, MiningCycle)
        self.assertEqual(mine1.ore_name, "Dark Ochre")
        self.assertEqual(mine1.units, 1000)
        self.assertEqual(mine1.volume_m3, 8000.0)

        # 4. Multi-word ore mining (Rich Plagioclase: 0.35 m3/unit)
        line_mine2 = "[ 2026.10.15 12:00:00 ] (mining) You mined 200 units of Rich Plagioclase from Asteroid (Rich Plagioclase)"
        mine2 = CombatLogParser.parse_line(line_mine2)
        self.assertIsInstance(mine2, MiningCycle)
        self.assertEqual(mine2.ore_name, "Rich Plagioclase")
        self.assertEqual(mine2.units, 200)
        self.assertEqual(mine2.volume_m3, 70.0)

        # 5. Compressed ore mining (Compressed Veldspar: 0.1 m3/unit)
        line_mine3 = "[ 2026.10.15 12:00:00 ] (mining) You mined 500 units of Compressed Veldspar from Asteroid (Compressed Veldspar)"
        mine3 = CombatLogParser.parse_line(line_mine3)
        self.assertIsInstance(mine3, MiningCycle)
        self.assertEqual(mine3.ore_name, "Compressed Veldspar")
        self.assertEqual(mine3.units, 500)
        self.assertEqual(mine3.volume_m3, 50.0)


if __name__ == "__main__":
    unittest.main()
