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
Comprehensive regression test suite for Milestone 1:
Verifies BUG-PARSER-01 through BUG-PARSER-08 and BUG-COMBAT-01 through BUG-COMBAT-04.
"""
from __future__ import annotations

import os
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

from subsystems.intel.location import LocationTracker
from subsystems.intel.parser import IntelParser
from subsystems.intel.monitor import (
    LiveChatMonitor,
    decode_log_bytes,
    extract_channel_name,
)
from subsystems.combat.parser import CombatLogParser
from subsystems.combat.service import CombatSubsystem


class TestMilestone1LogParsingAndCombat(unittest.TestCase):
    """Test suite covering the 12 Milestone 1 defect vectors."""

    # -------------------------------------------------------------------------
    # BUG-PARSER-01: Stateless incremental byte decoding in decode_log_bytes
    # -------------------------------------------------------------------------
    def test_bug_parser_01_stateless_incremental_byte_decoding(self):
        # 1. BOM-less UTF-16-LE chunk decoding without NUL pollution
        raw_u16 = "Scout > 1DQ1-A +5 Loki".encode("utf-16-le")
        decoded = decode_log_bytes(raw_u16)
        self.assertEqual(decoded, "Scout > 1DQ1-A +5 Loki")
        self.assertNotIn("\x00", decoded)

        # 2. Short 2-byte UTF-16 fragment
        short_u16 = "A".encode("utf-16-le")
        self.assertEqual(decode_log_bytes(short_u16), "A")

        # 3. Explicit encoding override removes any residual NULs
        raw_with_null = b"H\x00e\x00l\x00l\x00o\x00"
        self.assertEqual(decode_log_bytes(raw_with_null, encoding="utf-16-le"), "Hello")

    # -------------------------------------------------------------------------
    # BUG-PARSER-02: UTF-16 byte alignment phase desynchronization
    # -------------------------------------------------------------------------
    def test_bug_parser_02_utf16_byte_alignment_desynchronization(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            log_file = os.path.join(temp_dir, "intel_20261015_120000_123456.txt")
            monitor = LiveChatMonitor(log_dir=temp_dir)
            monitor.channel_filter = "all"

            # Create file with UTF-16 BOM and initial text
            initial_text = "[ 12:00:00 ] Scout > Jita clr\n"
            with open(log_file, "wb") as f:
                f.write(b"\xff\xfe" + initial_text.encode("utf-16-le"))

            # Seek to end as monitor bootstrap does
            monitor._scan_and_seek_to_end()
            self.assertEqual(monitor.file_positions[log_file], os.path.getsize(log_file))

            # Simulate an odd-byte partial append (write 3 bytes of UTF-16)
            append_text = "[ 12:01:00 ] Scout > Amarr clr\n"
            encoded_append = append_text.encode("utf-16-le")
            part1 = encoded_append[:3]  # 3 bytes: 1 full char + 1 stray byte
            part2 = encoded_append[3:]  # remainder starting from odd offset

            with open(log_file, "ab") as f:
                f.write(part1)

            # Check for new data: should consume only 2 bytes and NOT advance into odd offset
            monitor._check_for_new_data()
            last_pos_1 = monitor.file_positions[log_file]
            self.assertEqual(last_pos_1 % 2, 0, "File position desynchronized to odd byte!")

            # Write remainder
            with open(log_file, "ab") as f:
                f.write(part2)

            received_lines = []
            monitor.intel_line_received.connect(lambda line, ch: received_lines.append(line))
            monitor._check_for_new_data()
            last_pos_2 = monitor.file_positions[log_file]
            self.assertEqual(last_pos_2 % 2, 0)
            self.assertTrue(any("Amarr" in line for line in received_lines), "Failed to decode after odd byte write")

    # -------------------------------------------------------------------------
    # BUG-PARSER-03: Torn / partial line ingestion buffering
    # -------------------------------------------------------------------------
    def test_bug_parser_03_partial_line_buffering(self):
        monitor = LiveChatMonitor()
        path = "dummy_intel.txt"
        received_lines = []
        monitor.intel_line_received.connect(lambda line, ch: received_lines.append(line))

        # Part 1: line without trailing newline
        monitor._process_text(path, "[ 12:00:00 ] Scout > Jita +", "Intel")
        self.assertEqual(len(received_lines), 0)
        self.assertEqual(monitor._partial_buffers[path], "[ 12:00:00 ] Scout > Jita +")

        # Part 2: completion with trailing newline
        monitor._process_text(path, "5 Loki Cynabal bubbled\n", "Intel")
        self.assertEqual(len(received_lines), 1)
        self.assertIn("Jita +5 Loki Cynabal bubbled", received_lines[0])
        self.assertEqual(monitor._partial_buffers[path], "")

    # -------------------------------------------------------------------------
    # BUG-PARSER-04: Local chat monitoring starvation
    # -------------------------------------------------------------------------
    def test_bug_parser_04_local_chat_monitoring_starvation(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            monitor = LiveChatMonitor(log_dir=temp_dir)

            # Create an older Local file
            local_path = os.path.join(temp_dir, "Local_20261015_100000_123.txt")
            with open(local_path, "w", encoding="utf-8") as f:
                f.write("Channel ID: 30000142\n")
            os.utime(local_path, (time.time() - 3600, time.time() - 3600))

            # Create 15 newer intel channel files
            for i in range(15):
                p = os.path.join(temp_dir, f"intel_chan_{i}_20261015_120000_999.txt")
                with open(p, "w", encoding="utf-8") as f:
                    f.write("Intel line\n")
                os.utime(p, (time.time() - (15 - i) * 10, time.time() - (15 - i) * 10))

            active_files = monitor._get_active_log_files(force_rescan=True)
            self.assertIn(local_path, active_files, "Local chat file was starved by intel channel flood!")

    # -------------------------------------------------------------------------
    # BUG-PARSER-05: Channel name truncation on underscores
    # -------------------------------------------------------------------------
    def test_bug_parser_05_extract_channel_name_underscores(self):
        self.assertEqual(
            extract_channel_name("alliance_intel_20261015_120000_12345678.txt"),
            "alliance_intel"
        )
        self.assertEqual(
            extract_channel_name("standing_fleet_intel_20261015_120000.txt"),
            "standing_fleet_intel"
        )
        self.assertEqual(
            extract_channel_name("Local_20261015_120000_12345.txt"),
            "Local"
        )

    # -------------------------------------------------------------------------
    # BUG-PARSER-06: Negative Channel ID rejection in LocationTracker
    # -------------------------------------------------------------------------
    def test_bug_parser_06_negative_channel_id_resolution(self):
        tracker = LocationTracker()
        # EVE Local chat uses negative solarSystemID for channel ID
        hit = tracker.parse_line("Channel ID: -30000142")
        self.assertIsNotNone(hit)
        self.assertEqual(hit["system_id"], 30000142)
        self.assertEqual(hit["system"], "Jita")

        # Wormhole negative ID check
        hit_wh = tracker.parse_line("Channel ID: -31000001")
        self.assertIsNotNone(hit_wh)
        self.assertEqual(hit_wh["system_id"], 31000001)

    # -------------------------------------------------------------------------
    # BUG-PARSER-07: False hostile intel reports from EVE System notifications
    # -------------------------------------------------------------------------
    def test_bug_parser_07_eve_system_exclusion(self):
        res1 = IntelParser.parse_single_line(
            "[ 2026.10.15 12:00:00 ] EVE System > Channel changed to Local : Jita"
        )
        self.assertIsNone(res1, "EVE System notification generated a hostile report!")

        res2 = IntelParser.parse_single_line(
            "EVE System > Channel changed to Local : Amarr"
        )
        self.assertIsNone(res2, "EVE System notification without timestamp generated a hostile report!")

        # Genuine pilot report for Jita should still parse
        res3 = IntelParser.parse_single_line(
            "[ 2026.10.15 12:00:00 ] Scout > Jita +5 Loki"
        )
        self.assertIsNotNone(res3)
        self.assertEqual(res3["system"], "JITA")
        self.assertEqual(res3["speaker"], "Scout")

    # -------------------------------------------------------------------------
    # BUG-PARSER-08: Failure to resolve multi-word solar systems
    # -------------------------------------------------------------------------
    def test_bug_parser_08_multi_word_solar_systems(self):
        res1 = IntelParser.parse_single_line("Old Man Star clr")
        self.assertIsNotNone(res1, "Failed to resolve 3-word system Old Man Star")
        self.assertEqual(res1["system"], "OLD MAN STAR")
        self.assertEqual(res1["threat_level"], "CLEAR")

        res2 = IntelParser.parse_single_line("[ 12:00:00 ] Scout > New Caldari +5 Loki")
        self.assertIsNotNone(res2, "Failed to resolve 2-word system New Caldari")
        self.assertEqual(res2["system"], "NEW CALDARI")
        self.assertEqual(res2["est_count"], 5)

        res3 = IntelParser.parse_single_line("Scout > Cloud Ring cyno lit")
        # If Cloud Ring is a region or system:
        record = IntelParser._get_engine().eve_map.resolve_system_name("Cloud Ring")
        if record:
            self.assertIsNotNone(res3)

    # -------------------------------------------------------------------------
    # BUG-COMBAT-01: CombatSubsystem UTF-16 multi-encoding reader
    # -------------------------------------------------------------------------
    def test_bug_combat_01_gamelog_utf16_reader(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            combat_sub = CombatSubsystem(log_directory=temp_dir)
            self.assertTrue(combat_sub.initialize())

            gamelog_path = os.path.join(temp_dir, "20261015_120000.txt")
            # Write initial combat line in UTF-16-LE with BOM
            with open(gamelog_path, "wb") as f:
                f.write(b"\xff\xfe" + "[ 2026.10.15 12:00:00 ] (combat) 300 to Hostile - Heavy Missile - Hits\n".encode("utf-16-le"))

            self.assertTrue(combat_sub.start())
            time.sleep(0.3)

            # Append a second line in UTF-16-LE without BOM
            with open(gamelog_path, "ab") as f:
                f.write("[ 2026.10.15 12:00:01 ] (combat) 450 to Hostile - Heavy Pulse Laser II - Hits\n".encode("utf-16-le"))

            # Allow tail worker to read
            time.sleep(0.5)
            self.assertTrue(combat_sub.stop())

            snap = combat_sub.get_combat_summary()
            self.assertGreater(snap["dps"]["total_outgoing"], 0, "Failed to read UTF-16 gamelog events in _tail_worker!")

    # -------------------------------------------------------------------------
    # BUG-COMBAT-02: Damage volley parsing hyphenated pilot & weapon names
    # -------------------------------------------------------------------------
    def test_bug_combat_02_damage_volley_hyphenated_names(self):
        # Incoming with hyphenated pilot name and ship
        line_in = "[ 2026.10.15 12:00:00 ] (combat) 318 to You - Jean-Luc [Drake] - Heavy Missile Launcher II - Kinetic - Penetrating"
        v_in = CombatLogParser.parse_line(line_in)
        self.assertIsNotNone(v_in)
        self.assertEqual(v_in.attacker, "Jean-Luc")
        self.assertEqual(v_in.attacker_ship, "Drake")
        self.assertEqual(v_in.weapon, "Heavy Missile Launcher II")
        self.assertEqual(v_in.damage_type, "Kinetic")
        self.assertEqual(v_in.quality, "Penetrating")
        self.assertTrue(v_in.is_incoming)

        # Outgoing with hyphenated pilot name as target
        line_out = "[ 2026.10.15 12:00:00 ] (combat) 542 to Jean-Luc [Drake] - You - Heavy Missile Launcher II - Kinetic - Penetrating"
        v_out = CombatLogParser.parse_line(line_out)
        self.assertIsNotNone(v_out)
        self.assertEqual(v_out.target, "Jean-Luc")
        self.assertEqual(v_out.attacker, "You")
        self.assertEqual(v_out.weapon, "Heavy Missile Launcher II")
        self.assertFalse(v_out.is_incoming)

        # Hyphenated weapon name
        line_wpn = "[ 2026.10.15 12:00:00 ] (combat) 200 from Shadow-Serpentis Battleship - X-Large Ancillary Shield Booster - Hits"
        v_wpn = CombatLogParser.parse_line(line_wpn)
        self.assertIsNotNone(v_wpn)
        self.assertEqual(v_wpn.attacker, "Shadow-Serpentis Battleship")
        self.assertEqual(v_wpn.weapon, "X-Large Ancillary Shield Booster")

    # -------------------------------------------------------------------------
    # BUG-COMBAT-03: Differentiate incoming vs outgoing EWAR actions
    # -------------------------------------------------------------------------
    def test_bug_combat_03_ewar_incoming_vs_outgoing(self):
        # Incoming EWAR
        ewar_in = CombatLogParser.parse_line(
            "[ 2026.10.15 12:00:00 ] (combat) Warp scramble attempt from HostileScout [Arazu] to You!"
        )
        self.assertIsNotNone(ewar_in)
        self.assertEqual(ewar_in.attacker, "HostileScout")
        self.assertEqual(ewar_in.attacker_ship, "Arazu")
        self.assertEqual(ewar_in.target, "You")
        self.assertEqual(ewar_in.ewar_type, "SCRAMBLE")

        # Outgoing EWAR
        ewar_out = CombatLogParser.parse_line(
            "[ 2026.10.15 12:00:00 ] (combat) Warp scramble attempt from You to HostileScout [Drake]!"
        )
        self.assertIsNotNone(ewar_out)
        self.assertEqual(ewar_out.attacker, "You")
        self.assertEqual(ewar_out.target, "HostileScout")
        self.assertEqual(ewar_out.ewar_type, "SCRAMBLE")

        # Verify CombatSubsystem active EWAR tracks only incoming debuffs on You
        combat_sub = CombatSubsystem()
        combat_sub.feed_line("[ 2026.10.15 12:00:00 ] (combat) Warp scramble attempt from You to HostileScout [Drake]!")
        self.assertEqual(len(combat_sub._active_ewar), 0, "Outgoing EWAR was added as hostile debuff on You!")

        combat_sub.feed_line("[ 2026.10.15 12:00:00 ] (combat) Warp scramble attempt from HostileScout [Arazu] to You!")
        self.assertEqual(len(combat_sub._active_ewar), 1)
        self.assertIn(("HostileScout", "SCRAMBLE"), combat_sub._active_ewar)

    # -------------------------------------------------------------------------
    # BUG-COMBAT-04: Multi-word destruction and mining regexes
    # -------------------------------------------------------------------------
    def test_bug_combat_04_multi_word_destruction_and_mining(self):
        # Destruction: multi-word ship and pilot with space
        d1 = CombatLogParser.parse_line(
            "[ 2026.10.15 12:00:00 ] (combat) Megathron Navy Issue belonging to John Doe was destroyed!"
        )
        self.assertIsNotNone(d1)
        self.assertEqual(d1.victim, "John Doe")
        self.assertEqual(d1.ship, "Megathron Navy Issue")
        self.assertFalse(d1.is_self)

        # Destruction: pilot with apostrophe
        d2 = CombatLogParser.parse_line(
            "[ 2026.10.15 12:00:00 ] (combat) O'Connor's Megathron Navy Issue destroyed!"
        )
        self.assertIsNotNone(d2)
        self.assertEqual(d2.victim, "O'Connor")
        self.assertEqual(d2.ship, "Megathron Navy Issue")

        # Destruction: self ship
        d_self = CombatLogParser.parse_line(
            "[ 2026.10.15 12:00:00 ] (combat) Your Megathron Navy Issue was destroyed!"
        )
        self.assertIsNotNone(d_self)
        self.assertEqual(d_self.victim, "You")
        self.assertEqual(d_self.ship, "Megathron Navy Issue")
        self.assertTrue(d_self.is_self)

        # Mining: multi-word ore (Dark Ochre: 8.0 m3 per unit)
        m1 = CombatLogParser.parse_line(
            "[ 2026.10.15 12:00:00 ] (mining) You mined 1,000 units of Dark Ochre from Asteroid (Dark Ochre)"
        )
        self.assertIsNotNone(m1)
        self.assertEqual(m1.ore_name, "Dark Ochre")
        self.assertEqual(m1.units, 1000)
        self.assertEqual(m1.volume_m3, 8000.0)

    # -------------------------------------------------------------------------
    # CombatSubsystem Volley Deduplication
    # -------------------------------------------------------------------------
    def test_combat_subsystem_volley_deduplication(self):
        combat_sub = CombatSubsystem()
        line = "[ 2026.10.15 12:00:00 ] (combat) 500 from Hostile - Heavy Pulse Laser II - Hits"
        combat_sub.feed_line(line)
        self.assertEqual(combat_sub._total_incoming_damage, 500)

        # Feeding duplicate identical line
        combat_sub.feed_line(line)
        self.assertEqual(combat_sub._total_incoming_damage, 500, "Duplicate volley was not deduplicated!")


if __name__ == "__main__":
    unittest.main()
