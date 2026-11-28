# -*- coding: utf-8 -*-
# ==============================================================================
# Adaptive Underworld Recon Array (A.U.R.A.)
# Copyright (C) 2026 JeffTheNerdDev96
#
# Empirical Challenger Verification Suite for Milestone 1 Iteration 2
# Tests:
# 1. EWAR-named NPCs damage interception vs actual EWAR parsing
# 2. Dark Ochre enhanced variants (Onyx Ochre, Obsidian Ochre) 8.0 m3/unit volume
# 3. UTF-16 stream 1-byte flushes and odd-byte phase recovery in Monitor and Combat
# ==============================================================================
from __future__ import annotations

import os
import sys
import tempfile
import time
import unittest
from typing import List

_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
_TOOLS_DIR = os.path.dirname(_TESTS_DIR)
_APP_ROOT = os.path.dirname(_TOOLS_DIR)
if _APP_ROOT not in sys.path:
    sys.path.insert(0, _APP_ROOT)

from bootstrap import configure_qt_paths
configure_qt_paths()

from subsystems.combat.parser import (
    CombatLogParser,
    DamageVolley,
    EWARAction,
    MiningCycle,
    _ORE_VOLUMES,
)
from subsystems.combat.service import CombatSubsystem
from subsystems.intel.monitor import LiveChatMonitor


class TestM1ChallengerEmpiricalVerification(unittest.TestCase):
    """Empirical adversarial verification harness for M1 it2 defects."""

    # =========================================================================
    # TASK 2: EWAR-NAMED NPCS DAMAGE VS EWAR PARSING
    # =========================================================================
    def test_ewar_named_npcs_incoming_damage_parsed_as_damage(self):
        """Verify that incoming damage lines from EWAR-named NPCs are NOT intercepted by EWAR."""
        ewar_npcs = [
            ("Guristas Warp Scrambler", "Cruiser", "Scourge Heavy Missile", 318, "Kinetic", "Penetrating"),
            ("Guristas Webifier", "Frigate", "Rocket Launcher", 145, "Kinetic", "Hits"),
            ("Serpentis Sensor Dampener", "Cruiser", "200mm Railgun", 210, "Thermal", "Glancing"),
            ("Blood Raider Energy Neutralizer", "Cruiser", "Heavy Beam Laser", 350, "EM", "Wrecking"),
            ("Sansha Target Painter", "Frigate", "Small Pulse Laser", 95, "EM", "Hits"),
            ("Arch Angel Tracking Disruptor", "Cruiser", "425mm AutoCannon", 280, "Explosive", "Penetrating"),
            ("Dire Pithi Demolisher", "Frigate", "Light Missile", 120, "Kinetic", "Hits"),
            ("Corpii Stasis Webifier", "Frigate", "Small Laser", 80, "EM", "Glancing"),
            ("Centii Energy Neutralizer", "Frigate", "Medium Pulse Laser", 115, "EM", "Hits"),
            ("Shadow Serpentis Warp Disruptor", "Cruiser", "Heavy Neutron Blaster", 420, "Thermal", "Wrecking"),
        ]

        for npc, ship, wpn, dmg, dtype, qual in ewar_npcs:
            # Format 1: <dmg> to You - <NPC> [<Ship>] - <Weapon> - <DamageType> - <Quality>
            line1 = f"[ 2026.10.15 12:00:00 ] (combat) {dmg} to You - {npc} [{ship}] - {wpn} - {dtype} - {qual}"
            ev1 = CombatLogParser.parse_line(line1)
            self.assertIsInstance(ev1, DamageVolley, f"Failed Format 1 for {npc}: got {type(ev1)}")
            self.assertEqual(ev1.amount, dmg)
            self.assertEqual(ev1.attacker, npc)
            self.assertEqual(ev1.attacker_ship, ship)
            self.assertEqual(ev1.target, "You")
            self.assertTrue(ev1.is_incoming)

            # Format 2: <dmg> to You - <NPC> - <Weapon> - <Quality> (no ship tag)
            line2 = f"[ 2026.10.15 12:00:00 ] (combat) {dmg} to You - {npc} - {wpn} - {qual}"
            ev2 = CombatLogParser.parse_line(line2)
            self.assertIsInstance(ev2, DamageVolley, f"Failed Format 2 for {npc}: got {type(ev2)}")
            self.assertEqual(ev2.amount, dmg)
            self.assertEqual(ev2.attacker, npc)
            self.assertEqual(ev2.target, "You")
            self.assertTrue(ev2.is_incoming)

            # Format 3: <dmg> from <NPC> - <Weapon> - <Quality>
            line3 = f"[ 2026.10.15 12:00:00 ] (combat) {dmg} from {npc} - {wpn} - {qual}"
            ev3 = CombatLogParser.parse_line(line3)
            self.assertIsInstance(ev3, DamageVolley, f"Failed Format 3 for {npc}: got {type(ev3)}")
            self.assertEqual(ev3.amount, dmg)
            self.assertEqual(ev3.attacker, npc)
            self.assertEqual(ev3.target, "You")
            self.assertTrue(ev3.is_incoming)

            # Format 4: <dmg> damage from <NPC> - <Weapon> - <Quality>
            line4 = f"[ 2026.10.15 12:00:00 ] (combat) {dmg} damage from {npc} - {wpn} - {qual}"
            ev4 = CombatLogParser.parse_line(line4)
            self.assertIsInstance(ev4, DamageVolley, f"Failed Format 4 for {npc}: got {type(ev4)}")
            self.assertEqual(ev4.amount, dmg)
            self.assertEqual(ev4.attacker, npc)
            self.assertEqual(ev4.target, "You")
            self.assertTrue(ev4.is_incoming)

    def test_ewar_named_npcs_outgoing_damage_parsed_as_damage(self):
        """Verify that outgoing damage to EWAR-named NPCs is NOT intercepted by EWAR."""
        ewar_npcs = [
            ("Guristas Warp Scrambler", "Cruiser", "Heavy Missile Launcher II", 542, "Kinetic", "Penetrating"),
            ("Guristas Webifier", "Frigate", "Heavy Assault Missile Launcher II", 410, "Kinetic", "Hits"),
            ("Blood Raider Energy Neutralizer", "Cruiser", "Mega Pulse Laser II", 620, "EM", "Wrecking"),
            ("Serpentis Sensor Dampener", "Cruiser", "425mm AutoCannon II", 380, "Explosive", "Hits"),
            ("Sansha Target Painter", "Frigate", "Small Focused Beam Laser II", 195, "EM", "Glancing"),
        ]

        for npc, ship, wpn, dmg, dtype, qual in ewar_npcs:
            # Format 1: <dmg> to <NPC> [<Ship>] - You - <Weapon> - <DamageType> - <Quality>
            line1 = f"[ 2026.10.15 12:00:00 ] (combat) {dmg} to {npc} [{ship}] - You - {wpn} - {dtype} - {qual}"
            ev1 = CombatLogParser.parse_line(line1)
            self.assertIsInstance(ev1, DamageVolley, f"Failed outgoing Format 1 for {npc}: got {type(ev1)}")
            self.assertEqual(ev1.amount, dmg)
            self.assertEqual(ev1.target, npc)
            self.assertEqual(ev1.attacker, "You")
            self.assertFalse(ev1.is_incoming)

            # Format 2: <dmg> to <NPC> - You - <Weapon> - <DamageType> - <Quality>
            line2 = f"[ 2026.10.15 12:00:00 ] (combat) {dmg} to {npc} - You - {wpn} - {dtype} - {qual}"
            ev2 = CombatLogParser.parse_line(line2)
            self.assertIsInstance(ev2, DamageVolley, f"Failed outgoing Format 2 for {npc}: got {type(ev2)}")
            self.assertEqual(ev2.amount, dmg)
            self.assertEqual(ev2.target, npc)
            self.assertEqual(ev2.attacker, "You")
            self.assertFalse(ev2.is_incoming)

            # Format 3: <dmg> to <NPC> - <Weapon> - <Quality> (no 'You' token)
            line3 = f"[ 2026.10.15 12:00:00 ] (combat) {dmg} to {npc} - {wpn} - {qual}"
            ev3 = CombatLogParser.parse_line(line3)
            self.assertIsInstance(ev3, DamageVolley, f"Failed outgoing Format 3 for {npc}: got {type(ev3)}")
            self.assertEqual(ev3.amount, dmg)
            self.assertEqual(ev3.target, npc)
            self.assertEqual(ev3.attacker, "You")
            self.assertFalse(ev3.is_incoming)

    def test_actual_ewar_actions_involving_ewar_named_npcs(self):
        """Verify that genuine EWAR actions to/from EWAR-named NPCs are parsed correctly."""
        # 1. Incoming EWAR
        line_in_scramble = "[ 2026.10.15 12:00:00 ] (combat) Warp scramble attempt from Guristas Warp Scrambler to You!"
        e1 = CombatLogParser.parse_line(line_in_scramble)
        self.assertIsInstance(e1, EWARAction)
        self.assertEqual(e1.attacker, "Guristas Warp Scrambler")
        self.assertEqual(e1.target, "You")
        self.assertEqual(e1.ewar_type, "SCRAMBLE")

        line_in_web = "[ 2026.10.15 12:00:00 ] (combat) Stasis web attempt by Guristas Webifier [Cruiser] to You!"
        e2 = CombatLogParser.parse_line(line_in_web)
        self.assertIsInstance(e2, EWARAction)
        self.assertEqual(e2.attacker, "Guristas Webifier")
        self.assertEqual(e2.target, "You")
        self.assertEqual(e2.ewar_type, "WEB")

        line_in_neut = "[ 2026.10.15 12:00:00 ] (combat) 300 GJ energy neutralizer attempt from Blood Raider Energy Neutralizer to You!"
        e3 = CombatLogParser.parse_line(line_in_neut)
        self.assertIsInstance(e3, EWARAction)
        self.assertEqual(e3.attacker, "Blood Raider Energy Neutralizer")
        self.assertEqual(e3.target, "You")
        self.assertEqual(e3.ewar_type, "NEUT")

        # 2. Outgoing EWAR
        line_out_scramble = "[ 2026.10.15 12:00:00 ] (combat) Warp scramble attempt from You to Guristas Warp Scrambler!"
        e4 = CombatLogParser.parse_line(line_out_scramble)
        self.assertIsInstance(e4, EWARAction)
        self.assertEqual(e4.attacker, "You")
        self.assertEqual(e4.target, "Guristas Warp Scrambler")
        self.assertEqual(e4.ewar_type, "SCRAMBLE")

        line_out_web = "[ 2026.10.15 12:00:00 ] (combat) Stasis web attempt from You to Serpentis Sensor Dampener [Cruiser]!"
        e5 = CombatLogParser.parse_line(line_out_web)
        self.assertIsInstance(e5, EWARAction)
        self.assertEqual(e5.attacker, "You")
        self.assertEqual(e5.target, "Serpentis Sensor Dampener")
        self.assertEqual(e5.ewar_type, "WEB")

    def test_combat_subsystem_state_with_ewar_named_npcs(self):
        """Verify CombatSubsystem correctly credits damage and does not create false debuffs."""
        with tempfile.TemporaryDirectory() as td:
            cs = CombatSubsystem(log_directory=td)

            # 1. Incoming damage from Guristas Warp Scrambler
            dmg_in = "[ 2026.10.15 12:00:01 ] (combat) 318 to You - Guristas Warp Scrambler [Cruiser] - Heavy Missile - Kinetic - Penetrating"
            cs.feed_line(dmg_in)
            self.assertEqual(cs._total_incoming_damage, 318)
            self.assertEqual(cs._total_outgoing_damage, 0)
            self.assertEqual(len(cs._active_ewar), 0, "No false scramble debuff should be on player!")

            # 2. Outgoing damage to Guristas Warp Scrambler
            dmg_out = "[ 2026.10.15 12:00:02 ] (combat) 650 to Guristas Warp Scrambler [Cruiser] - You - Heavy Missile - Kinetic - Penetrating"
            cs.feed_line(dmg_out)
            self.assertEqual(cs._total_incoming_damage, 318)
            self.assertEqual(cs._total_outgoing_damage, 650)
            self.assertEqual(len(cs._active_ewar), 0, "Shooting EWAR NPC must not add debuff to player!")

            # 3. Outgoing EWAR from You to Guristas Warp Scrambler
            ewar_out = "[ 2026.10.15 12:00:03 ] (combat) Warp scramble attempt from You to Guristas Warp Scrambler!"
            cs.feed_line(ewar_out)
            self.assertEqual(len(cs._active_ewar), 0, "Outgoing EWAR must not debuff player!")

            # 4. Actual Incoming EWAR from Guristas Warp Scrambler
            ewar_in = "[ 2026.10.15 12:00:04 ] (combat) Warp scramble attempt from Guristas Warp Scrambler to You!"
            cs.feed_line(ewar_in)
            self.assertIn(("Guristas Warp Scrambler", "SCRAMBLE"), cs._active_ewar, "Actual incoming EWAR should be tracked!")

    # =========================================================================
    # TASK 3: ONYX OCHRE AND OBSIDIAN OCHRE VOLUME (8.0 m3/unit)
    # =========================================================================
    def test_dark_ochre_and_enhanced_variants_volume_calculations(self):
        """Empirically verify 8.0 m3/unit across Dark Ochre and all its variants."""
        cases = [
            ("You mined 1,000 units of Onyx Ochre from Asteroid (Onyx Ochre)", "Onyx Ochre", 1000, 8000.0),
            ("You mined 1,000 units of Obsidian Ochre from Asteroid (Obsidian Ochre)", "Obsidian Ochre", 1000, 8000.0),
            ("You mined 500 units of Dark Ochre from Asteroid (Dark Ochre)", "Dark Ochre", 500, 4000.0),
            ("1,250 units of Onyx Ochre mined from Asteroid (Onyx Ochre)", "Onyx Ochre", 1250, 10000.0),
            ("2,500 units of Obsidian Ochre mined.", "Obsidian Ochre", 2500, 20000.0),
            ("You mined 100 units of Compressed Onyx Ochre from Asteroid (Compressed Onyx Ochre)", "Compressed Onyx Ochre", 100, 800.0),
            ("You mined 200 units of Compressed Obsidian Ochre from Asteroid (Compressed Obsidian Ochre)", "Compressed Obsidian Ochre", 200, 1600.0),
            ("You mined 100 units of ONYX OCHRE from Asteroid (ONYX OCHRE)", "ONYX OCHRE", 100, 800.0),
            ("You mined 100 units of obsidian ochre from Asteroid (obsidian ochre)", "obsidian ochre", 100, 800.0),
        ]

        for line_body, exp_ore, exp_units, exp_vol in cases:
            full_line = f"[ 2026.10.15 12:00:00 ] (mining) {line_body}"
            m = CombatLogParser.parse_line(full_line)
            self.assertIsInstance(m, MiningCycle, f"Failed to parse mining line: {full_line}")
            self.assertEqual(m.ore_name, exp_ore)
            self.assertEqual(m.units, exp_units)
            self.assertEqual(
                m.volume_m3,
                exp_vol,
                f"Volume error for {exp_ore}: expected {exp_vol} m3, got {m.volume_m3} m3"
            )

    # =========================================================================
    # TASK 4: INITIAL 1-BYTE FLUSHES AND UTF-16 PHASE DESYNCHRONIZATION
    # =========================================================================
    def test_live_chat_monitor_initial_1byte_flush_recovery(self):
        """Stress-test LiveChatMonitor: 1-byte initial flush does not corrupt UTF-16 stream."""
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

            self.assertEqual(m.file_positions.get(p), 1, "Pos advances to 1 under UTF-8 fallback")

            # Step 2: Write remainder of UTF-16 stream
            with open(p, "ab") as f:
                f.write(encoded[1:])
            m._check_for_new_data()

            # Assert clean recovery:
            self.assertEqual(len(recv), 1, "Line received cleanly")
            self.assertEqual(m.file_positions.get(p) % 2, 0, "Position is aligned to even offset")
            self.assertNotIn("\u5bfe", m._partial_buffers.get(p, ""), "No corrupted CJK ideographs")
            self.assertNotIn("\ufffd", recv[0], "No replacement characters in decoded text")
            self.assertIn("Jita +5 Cynabal gate camp", recv[0])

    def test_live_chat_monitor_two_step_1byte_flushes(self):
        """Stress-test LiveChatMonitor: write byte 0, poll, write byte 1, poll, write remainder, poll."""
        test_line = "[ 2026.10.15 12:00:02 ] ScoutBeta > Amarr Local: 12 neuts in local\n"
        encoded = b"\xff\xfe" + test_line.encode("utf-16-le")

        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "intel_20261015_120000_1002.txt")
            open(p, "wb").close()
            m = LiveChatMonitor(log_dir=td)
            m.channel_filter = "all"
            m._scan_and_seek_to_end()

            recv: List[str] = []
            m.intel_line_received.connect(lambda line, ch: recv.append(line))

            # Byte 0
            with open(p, "ab") as f:
                f.write(encoded[:1])
            m._check_for_new_data()

            # Byte 1 (BOM completed)
            with open(p, "ab") as f:
                f.write(encoded[1:2])
            m._check_for_new_data()

            # Remainder of line
            with open(p, "ab") as f:
                f.write(encoded[2:])
            m._check_for_new_data()

            self.assertEqual(len(recv), 1, "Line received cleanly after 2-step single-byte flushes")
            self.assertEqual(m.file_positions.get(p) % 2, 0, "Position is aligned to even offset")
            self.assertIn("Amarr Local: 12 neuts in local", recv[0])

    def test_combat_subsystem_initial_1byte_flush_recovery(self):
        """Stress-test CombatSubsystem: 1-byte initial flush does not corrupt gamelog stream."""
        line = "[ 2026.10.15 12:00:00 ] (combat) 450 to Hostile Drake - Heavy Missile - Hits\n"
        encoded = b"\xff\xfe" + line.encode("utf-16-le")

        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "20261015_120000.txt")
            open(p, "wb").close()
            cs = CombatSubsystem(log_directory=td)
            self.assertTrue(cs.initialize())
            self.assertTrue(cs.start())
            time.sleep(0.2)

            # Write 1 byte of BOM
            with open(p, "ab") as f:
                f.write(encoded[:1])
            time.sleep(0.4)

            # Write remainder
            with open(p, "ab") as f:
                f.write(encoded[1:])
            time.sleep(0.4)
            self.assertTrue(cs.stop())

            self.assertEqual(cs._total_outgoing_damage, 450, "Outgoing damage credited cleanly")
            self.assertEqual(cs._file_positions.get(p) % 2, 0, "Position aligned to even offset")
            self.assertNotIn("\u5bfe", cs._partial_buffers.get(p, ""), "No corrupted CJK ideographs in buffer")

    def test_combat_subsystem_two_step_1byte_flushes(self):
        """Stress-test CombatSubsystem: byte 0, sleep, byte 1, sleep, remainder, sleep."""
        line = "[ 2026.10.15 12:00:00 ] (combat) 320 to Hostile Raven - Cruise Missile - Penetrating\n"
        encoded = b"\xff\xfe" + line.encode("utf-16-le")

        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "20261015_120001.txt")
            open(p, "wb").close()
            cs = CombatSubsystem(log_directory=td)
            self.assertTrue(cs.initialize())
            self.assertTrue(cs.start())
            time.sleep(0.2)

            # Byte 0
            with open(p, "ab") as f:
                f.write(encoded[:1])
            time.sleep(0.3)

            # Byte 1
            with open(p, "ab") as f:
                f.write(encoded[1:2])
            time.sleep(0.3)

            # Remainder
            with open(p, "ab") as f:
                f.write(encoded[2:])
            time.sleep(0.4)
            self.assertTrue(cs.stop())

            self.assertEqual(cs._total_outgoing_damage, 320, "Outgoing damage credited after two 1-byte flushes")
            self.assertEqual(cs._file_positions.get(p) % 2, 0, "Position aligned to even offset")

    def test_live_chat_monitor_initial_3byte_flush(self):
        """Stress-test: 3 bytes written initially (BOM + 1 byte of character '[')."""
        test_line = "[ 2026.10.15 12:00:03 ] ScoutGamma > Dodixie Local: clear\n"
        encoded = b"\xff\xfe" + test_line.encode("utf-16-le")

        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "intel_20261015_120000_1003.txt")
            open(p, "wb").close()
            m = LiveChatMonitor(log_dir=td)
            m.channel_filter = "all"
            m._scan_and_seek_to_end()

            recv: List[str] = []
            m.intel_line_received.connect(lambda line, ch: recv.append(line))

            # Write 3 bytes
            with open(p, "ab") as f:
                f.write(encoded[:3])
            m._check_for_new_data()

            # Position should be aligned to 2 (even)
            self.assertEqual(m.file_positions.get(p), 2, "Position aligned to 2 on 3-byte read")

            # Write remainder
            with open(p, "ab") as f:
                f.write(encoded[3:])
            m._check_for_new_data()

            self.assertEqual(len(recv), 1, "Line parsed cleanly")
            self.assertIn("Dodixie Local: clear", recv[0])
            self.assertEqual(m.file_positions.get(p) % 2, 0)

    def test_live_chat_monitor_bootstrap_odd_file_size(self):
        """Stress-test: File already has odd size when discovered at monitor bootstrap."""
        test_line = "[ 2026.10.15 12:00:04 ] ScoutDelta > Rens Local: hostile in local\n"
        encoded = b"\xff\xfe" + test_line.encode("utf-16-le")

        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "intel_20261015_120000_1004.txt")
            # Write 15 bytes initially (odd size)
            with open(p, "wb") as f:
                f.write(encoded[:15])

            m = LiveChatMonitor(log_dir=td)
            m.channel_filter = "all"
            m._scan_and_seek_to_end()

            # Bootstrap position must be aligned to even boundary (14, not 15)
            self.assertEqual(m.file_positions.get(p), 14, "Bootstrap position aligned to even (14)")

            recv: List[str] = []
            m.intel_line_received.connect(lambda line, ch: recv.append(line))

            # Now append next line cleanly
            next_line = "[ 2026.10.15 12:00:05 ] ScoutDelta > Rens Local: cyno up!\n"
            with open(p, "ab") as f:
                f.write(encoded[15:] + next_line.encode("utf-16-le"))
            m._check_for_new_data()

            self.assertTrue(len(recv) >= 1)
            self.assertIn("Rens Local: cyno up!", recv[-1])
            self.assertEqual(m.file_positions.get(p) % 2, 0)

    def test_ewar_named_npcs_complex_titles_and_weapons(self):
        """Adversarial stress-test: NPC names with apostrophes/numerals + EWAR in weapon name."""
        complex_cases = [
            # NPC with Roman numerals and EWAR in weapon
            ("[ 2026.10.15 12:00:00 ] (combat) 210 to You - Sansha's True-Demon III [Cruiser] - Warp Scrambler I - EM - Hits",
             210, "Sansha's True-Demon III", "You", True),
            # Outgoing damage to NPC with apostrophe and Roman numeral
            ("[ 2026.10.15 12:00:00 ] (combat) 780 to Guristas Demolisher IV [Battleship] - You - 425mm AutoCannon II - Explosive - Wrecking",
             780, "You", "Guristas Demolisher IV", False),
            # Incoming damage from NPC named 'Warp Scrambler' using weapon 'Scourge Heavy Missile'
            ("[ 2026.10.15 12:00:00 ] (combat) 318 to You - Dire Pithi Warp Scrambler [Frigate] - Scourge Heavy Missile - Kinetic - Penetrating",
             318, "Dire Pithi Warp Scrambler", "You", True),
        ]

        for line, exp_dmg, exp_att, exp_tgt, exp_in in complex_cases:
            ev = CombatLogParser.parse_line(line)
            self.assertIsInstance(ev, DamageVolley, f"Failed on complex line: {line}")
            self.assertEqual(ev.amount, exp_dmg)
            self.assertEqual(ev.attacker, exp_att)
            self.assertEqual(ev.target, exp_tgt)
            self.assertEqual(ev.is_incoming, exp_in)


if __name__ == "__main__":
    unittest.main()

