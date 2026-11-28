# -*- coding: utf-8 -*-
# ==============================================================================
# Adaptive Underworld Recon Array (A.U.R.A.)
# Copyright (C) 2026 JeffTheNerdDev96
#
# SPDX-License-Identifier: AGPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 JeffTheNerdDev96
#
# Dynamic Adversarial Challenge Test Harness for Milestone 1
# Comprehensive empirical stress-testing for:
# 1. Hyphenated pilot names (incoming, outgoing, destruction, EWAR)
# 2. NPC names with hyphens, apostrophes, Roman numerals, and faction titles
# 3. Weapons and modules with hyphens
# 4. Multi-word solar systems across map database (3-word, 2-word, hyphenated)
# 5. Multi-word ship names across faction, navy, and pirate classes
# 6. Apostrophes in pilot names (possessive and embedded)
# 7. Incoming vs outgoing EWAR directionality and active debuff tracking
# 8. Multi-word mining ore calculations and enhanced variant resolution
# 9. Adversarial failure reproduction: EWAR-named NPCs and Dark Ochre variants
# ==============================================================================
from __future__ import annotations

import os
import sys
import unittest

_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
_TOOLS_DIR = os.path.dirname(_TESTS_DIR)
_APP_ROOT = os.path.dirname(_TOOLS_DIR)
if _APP_ROOT not in sys.path:
    sys.path.insert(0, _APP_ROOT)

from bootstrap import configure_qt_paths
configure_qt_paths()

from subsystems.intel.parser import IntelParser
from subsystems.combat.parser import (
    CombatLogParser,
    DamageVolley,
    EWARAction,
    ShipDestruction,
    MiningCycle,
    _ORE_VOLUMES,
)
from subsystems.combat.service import CombatSubsystem
from subsystems.map import get_eve_map


class AdversarialMilestone1ChallengeSuite(unittest.TestCase):
    """Adversarial challenge test harness for Milestone 1 parser implementations."""

    @classmethod
    def setUpClass(cls):
        cls.eve_map = get_eve_map()
        cls.intel_engine = IntelParser._get_engine()

    # =========================================================================
    # 1. HYPHENATED PILOT NAMES
    # =========================================================================
    def test_hyphenated_pilot_names_incoming_damage(self):
        """Verify incoming damage preserves single and multi-hyphenated pilot names."""
        test_cases = [
            ("Jean-Luc", "Drake", "Heavy Missile Launcher II", 318, "Kinetic", "Penetrating"),
            ("Mary-Jane-Watson", "Cerberus", "Heavy Assault Missile Launcher II", 420, "Kinetic", "Hits"),
            ("X-AE-A-12", "Stiletto", "200mm AutoCannon II", 85, "Explosive", "Glancing"),
            ("Alpha-1-Bravo", "Vagabond", "220mm Vulcan AutoCannon II", 290, "Explosive", "Wrecking"),
            ("D-Artagnan", "Eagle", "250mm Railgun II", 350, "Kinetic", "Hits"),
        ]

        for pilot, ship, wpn, dmg, dtype, qual in test_cases:
            line = f"[ 2026.10.15 12:00:00 ] (combat) {dmg} to You - {pilot} [{ship}] - {wpn} - {dtype} - {qual}"
            v = CombatLogParser.parse_line(line)
            self.assertIsInstance(v, DamageVolley, f"Failed to parse incoming line for pilot: {pilot}")
            self.assertEqual(v.attacker, pilot, f"Mangled attacker for pilot: {pilot}")
            self.assertEqual(v.attacker_ship, ship, f"Mangled ship for pilot: {pilot}")
            self.assertEqual(v.weapon, wpn, f"Mangled weapon for pilot: {pilot}")
            self.assertEqual(v.amount, dmg)
            self.assertEqual(v.target, "You")
            self.assertTrue(v.is_incoming)
            self.assertEqual(v.damage_type, dtype)
            self.assertEqual(v.quality, qual)

    def test_hyphenated_pilot_names_outgoing_damage(self):
        """Verify outgoing damage preserves hyphenated target names with and without 'You'."""
        # 1. Standard format: <dmg> to <Target> [<Ship>] - You - <Weapon> - <Type> - <Quality>
        line1 = "[ 2026.10.15 12:00:00 ] (combat) 542 to Jean-Luc [Drake] - You - Heavy Missile Launcher II - Kinetic - Penetrating"
        v1 = CombatLogParser.parse_line(line1)
        self.assertIsInstance(v1, DamageVolley)
        self.assertEqual(v1.target, "Jean-Luc")
        self.assertEqual(v1.attacker, "You")
        self.assertEqual(v1.attacker_ship, "Drake")
        self.assertFalse(v1.is_incoming)

        # 2. Triple hyphen target
        line2 = "[ 2026.10.15 12:00:00 ] (combat) 620 to Anne-Marie-Claire [Loki] - You - 425mm AutoCannon II - Explosive - Wrecking"
        v2 = CombatLogParser.parse_line(line2)
        self.assertIsInstance(v2, DamageVolley)
        self.assertEqual(v2.target, "Anne-Marie-Claire")
        self.assertEqual(v2.attacker, "You")
        self.assertEqual(v2.attacker_ship, "Loki")
        self.assertFalse(v2.is_incoming)

        # 3. Compact format without 'You' token: <dmg> to <Target> [<Ship>] - <Weapon> - <Quality>
        line3 = "[ 2026.10.15 12:00:00 ] (combat) 310 to Jean-Luc [Drake] - Heavy Missile Launcher II - Hits"
        v3 = CombatLogParser.parse_line(line3)
        self.assertIsInstance(v3, DamageVolley)
        self.assertEqual(v3.target, "Jean-Luc")
        self.assertEqual(v3.attacker, "You")
        self.assertFalse(v3.is_incoming)

    def test_hyphenated_pilot_names_destruction_and_ewar(self):
        """Verify destruction and EWAR parsing for hyphenated pilot names."""
        # Possessive destruction
        d1 = CombatLogParser.parse_line("[ 2026.10.15 12:00:00 ] (combat) Jean-Luc's Drake destroyed!")
        self.assertIsInstance(d1, ShipDestruction)
        self.assertEqual(d1.victim, "Jean-Luc")
        self.assertEqual(d1.ship, "Drake")

        # Belonging to destruction
        d2 = CombatLogParser.parse_line("[ 2026.10.15 12:00:00 ] (combat) Drake belonging to Jean-Luc-Picard was destroyed!")
        self.assertIsInstance(d2, ShipDestruction)
        self.assertEqual(d2.victim, "Jean-Luc-Picard")
        self.assertEqual(d2.ship, "Drake")

        # EWAR from hyphenated pilot to You
        e1 = CombatLogParser.parse_line("[ 2026.10.15 12:00:00 ] (combat) Warp scramble attempt from Jean-Luc [Arazu] to You!")
        self.assertIsInstance(e1, EWARAction)
        self.assertEqual(e1.attacker, "Jean-Luc")
        self.assertEqual(e1.target, "You")

        # EWAR from You to hyphenated pilot
        e2 = CombatLogParser.parse_line("[ 2026.10.15 12:00:00 ] (combat) Warp scramble attempt from You to Jean-Luc-Picard [Drake]!")
        self.assertIsInstance(e2, EWARAction)
        self.assertEqual(e2.attacker, "You")
        self.assertEqual(e2.target, "Jean-Luc-Picard")

    # =========================================================================
    # 2. NPC NAMES WITH HYPHENS, ROMAN NUMERALS & TITLES
    # =========================================================================
    def test_npc_names_with_hyphens_and_special_structures(self):
        """Stress-test complex NPC names in combat lines."""
        npc_cases = [
            ("Shadow-Serpentis Battleship", "", "Mega Pulse Laser II", 450, "EM", "Hits"),
            ("Guristas A-I Invader", "Battleship", "Cruise Missile Launcher II", 580, "Kinetic", "Wrecking"),
            ("Sansha's Demon-Commander", "", "Heavy Pulse Laser II", 320, "EM", "Penetrating"),
            ("Blood-Raiders Arch-Angel", "Cruiser", "Heavy Beam Laser II", 275, "EM", "Glancing"),
            ("Corpii Upholder-Type", "Frigate", "Small Focused Beam Laser II", 88, "EM", "Hits"),
            ("Dire Guristas Pith-Invader", "Battleship", "Torpedo Launcher II", 710, "Kinetic", "Wrecking"),
            ("Angel Cartel Wreck-Master", "Battlecruiser", "720mm Howitzer Artillery II", 640, "Explosive", "Hits"),
        ]

        for npc, ship, wpn, dmg, dtype, qual in npc_cases:
            ship_tag = f" [{ship}]" if ship else ""
            line = f"[ 2026.10.15 12:00:00 ] (combat) {dmg} to You - {npc}{ship_tag} - {wpn} - {dtype} - {qual}"
            v = CombatLogParser.parse_line(line)
            self.assertIsInstance(v, DamageVolley, f"Failed parsing NPC: {npc}")
            self.assertEqual(v.attacker, npc)
            if ship:
                self.assertEqual(v.attacker_ship, ship)
            self.assertEqual(v.weapon, wpn)
            self.assertEqual(v.amount, dmg)
            self.assertEqual(v.target, "You")
            self.assertTrue(v.is_incoming)

        # Alternative format: <dmg> from <Attacker> - <Weapon> - <Quality>
        alt_line = "[ 2026.10.15 12:00:00 ] (combat) 350 from Shadow-Serpentis Battleship - Heavy Pulse Laser II - Hits"
        v_alt = CombatLogParser.parse_line(alt_line)
        self.assertIsInstance(v_alt, DamageVolley)
        self.assertEqual(v_alt.attacker, "Shadow-Serpentis Battleship")
        self.assertEqual(v_alt.weapon, "Heavy Pulse Laser II")
        self.assertTrue(v_alt.is_incoming)

        # NPC destruction
        d_npc = CombatLogParser.parse_line("[ 2026.10.15 12:00:00 ] (combat) Shadow-Serpentis Battleship belonging to Serpentis Corporation was destroyed!")
        self.assertIsInstance(d_npc, ShipDestruction)
        self.assertEqual(d_npc.victim, "Serpentis Corporation")
        self.assertEqual(d_npc.ship, "Shadow-Serpentis Battleship")

    # =========================================================================
    # 3. WEAPONS WITH HYPHENS
    # =========================================================================
    def test_weapons_with_hyphens(self):
        """Verify weapons containing hyphens do not split or corrupt the weapon name."""
        hyphen_weapons = [
            ("X-Large Pulse Laser II", "EM"),
            ("Medium Micro-Jump Drive", "Kinetic"),
            ("High-Density Shell", "Explosive"),
            ("Dual-Beam Laser I", "EM"),
            ("High-Explosive Light Missile", "Explosive"),
            ("Sub-Warp Interdictor", "Kinetic"),
        ]

        for wpn, expected_type in hyphen_weapons:
            line = f"[ 2026.10.15 12:00:00 ] (combat) 250 to You - Hostile [Drake] - {wpn} - Hits"
            v = CombatLogParser.parse_line(line)
            self.assertIsInstance(v, DamageVolley, f"Failed on weapon: {wpn}")
            self.assertEqual(v.weapon, wpn, f"Weapon truncated or split on hyphen: {wpn}")
            self.assertEqual(v.attacker, "Hostile")
            self.assertEqual(v.attacker_ship, "Drake")
            self.assertEqual(v.quality, "Hits")

    # =========================================================================
    # 4. MULTI-WORD SOLAR SYSTEMS IN INTEL PARSER
    # =========================================================================
    def test_multi_word_solar_systems_exhaustive(self):
        """Test all 21 multi-word solar systems from the offline EVE SDE map."""
        multi_systems = [
            ("Old Man Star", 3),
            ("New Caldari", 2),
            ("Tash-Murkon Prime", 2),
            ("Ardishapur Prime", 2),
            ("Du Annes", 2),
            ("Lower Debyl", 2),
            ("Upper Debyl", 2),
            ("Sarum Prime", 2),
            ("Khanid Prime", 2),
            ("Kador Prime", 2),
            ("Serpentis Prime", 2),
            ("Kor-Azor Prime", 2),
            ("Central Point", 2),
            ("Promised Land", 2),
            ("Dead End", 2),
            ("New Eden", 2),
            ("Sentinel MZ", 2),
            ("Liberated Barbican", 2),
            ("Sanctified Vidette", 2),
            ("Conflux Eyrie", 2),
        ]

        for sys_name, token_count in multi_systems:
            # 1. Simple clear report: "<System> clr"
            res_clr = IntelParser.parse_single_line(f"{sys_name} clr")
            self.assertIsNotNone(res_clr, f"Failed to resolve {sys_name} in clr report")
            self.assertEqual(res_clr["system"], sys_name.upper())
            self.assertTrue(res_clr["is_clear"])

            # 2. Formatted intel line with speaker and hostiles: "[ 12:00:00 ] Scout > <System> +5 Loki"
            res_hostile = IntelParser.parse_single_line(f"[ 12:00:00 ] Scout > {sys_name} +5 Loki")
            self.assertIsNotNone(res_hostile, f"Failed to resolve {sys_name} in hostile report")
            self.assertEqual(res_hostile["system"], sys_name.upper())
            self.assertEqual(res_hostile["speaker"], "Scout")
            self.assertEqual(res_hostile["est_count"], 5)

            # 3. System embedded mid-sentence: "Scout > 3 hostiles reported in <System> gate"
            res_mid = IntelParser.parse_single_line(f"Scout > 3 hostiles reported in {sys_name} gate")
            self.assertIsNotNone(res_mid, f"Failed to resolve {sys_name} embedded mid-sentence")
            self.assertEqual(res_mid["system"], sys_name.upper())

    def test_eve_system_notification_exclusion(self):
        """Verify session and jump notifications from EVE System are cleanly ignored."""
        system_lines = [
            "[ 2026.10.15 12:00:00 ] EVE System > Channel changed to Local : Old Man Star",
            "[ 2026.10.15 12:00:00 ] EVE System > Channel changed to Local : New Caldari",
            "[ 2026.10.15 12:00:00 ] EVE System > Channel changed to Local : Tash-Murkon Prime",
            "EVE System > Channel changed to Local : Jita",
            "System > Entering Dead End",
        ]
        for line in system_lines:
            res = IntelParser.parse_single_line(line)
            self.assertIsNone(res, f"EVE System line improperly emitted intel report: {line}")

    # =========================================================================
    # 5. MULTI-WORD SHIPS
    # =========================================================================
    def test_multi_word_ship_names(self):
        """Verify multi-word ship names across damage, destruction, and EWAR."""
        multi_ships = [
            "Megathron Navy Issue",
            "Apocalypse Imperial Issue",
            "Raven State Issue",
            "Dominix Navy Issue",
            "Scorpion Navy Issue",
            "Vexor Navy Issue",
            "Caracal Navy Issue",
            "Osprey Navy Issue",
            "Caldari Navy Hookbill",
            "Republic Fleet Firetail",
            "Imperial Navy Slicer",
            "Federation Navy Comet",
        ]

        for ship in multi_ships:
            # 1. Incoming damage: <dmg> to You - Hostile [<Ship>] - Weapon - Hits
            line_in = f"[ 2026.10.15 12:00:00 ] (combat) 300 to You - Hostile [{ship}] - Heavy Missile - Hits"
            v_in = CombatLogParser.parse_line(line_in)
            self.assertIsInstance(v_in, DamageVolley)
            self.assertEqual(v_in.attacker_ship, ship, f"Mangled attacker ship: {ship}")

            # 2. Outgoing damage: <dmg> to Hostile [<Ship>] - You - Weapon - Hits
            line_out = f"[ 2026.10.15 12:00:00 ] (combat) 450 to Hostile [{ship}] - You - Heavy Missile - Hits"
            v_out = CombatLogParser.parse_line(line_out)
            self.assertIsInstance(v_out, DamageVolley)
            self.assertEqual(v_out.attacker_ship, ship, f"Mangled target ship: {ship}")

            # 3. Self destruction: "Your <Ship> was destroyed!"
            line_self = f"[ 2026.10.15 12:00:00 ] (combat) Your {ship} was destroyed!"
            d_self = CombatLogParser.parse_line(line_self)
            self.assertIsInstance(d_self, ShipDestruction)
            self.assertEqual(d_self.ship, ship, f"Mangled self destruction ship: {ship}")
            self.assertTrue(d_self.is_self)
            self.assertEqual(d_self.victim, "You")

            # 4. Hostile destruction: "<Ship> belonging to HostilePilot was destroyed!"
            line_hostile = f"[ 2026.10.15 12:00:00 ] (combat) {ship} belonging to HostilePilot was destroyed!"
            d_hostile = CombatLogParser.parse_line(line_hostile)
            self.assertIsInstance(d_hostile, ShipDestruction)
            self.assertEqual(d_hostile.ship, ship, f"Mangled hostile destruction ship: {ship}")
            self.assertEqual(d_hostile.victim, "HostilePilot")
            self.assertFalse(d_hostile.is_self)

            # 5. Possessive destruction: "HostilePilot's <Ship> destroyed!"
            line_pos = f"[ 2026.10.15 12:00:00 ] (combat) HostilePilot's {ship} destroyed!"
            d_pos = CombatLogParser.parse_line(line_pos)
            self.assertIsInstance(d_pos, ShipDestruction)
            self.assertEqual(d_pos.ship, ship, f"Mangled possessive destruction ship: {ship}")
            self.assertEqual(d_pos.victim, "HostilePilot")

    # =========================================================================
    # 6. APOSTROPHES IN PILOT NAMES
    # =========================================================================
    def test_apostrophes_in_pilot_names(self):
        """Stress-test pilot names containing apostrophes."""
        apostrophe_pilots = [
            "O'Connor",
            "D'Artagnan",
            "Sha're",
            "T'Pol",
            "M'Kenzie",
        ]

        for pilot in apostrophe_pilots:
            # 1. Possessive destruction: "<Pilot>'s <Ship> destroyed!"
            line_dest = f"[ 2026.10.15 12:00:00 ] (combat) {pilot}'s Megathron Navy Issue destroyed!"
            d = CombatLogParser.parse_line(line_dest)
            self.assertIsInstance(d, ShipDestruction, f"Failed to parse possessive destruction for pilot {pilot}")
            self.assertEqual(d.victim, pilot, f"Mangled apostrophe pilot name: {pilot}")
            self.assertEqual(d.ship, "Megathron Navy Issue")

            # 2. Destruction with belonging to: "<Ship> belonging to <Pilot> was destroyed!"
            line_bel = f"[ 2026.10.15 12:00:00 ] (combat) Megathron Navy Issue belonging to {pilot} was destroyed!"
            d_bel = CombatLogParser.parse_line(line_bel)
            self.assertIsInstance(d_bel, ShipDestruction)
            self.assertEqual(d_bel.victim, pilot)

            # 3. Incoming damage from pilot with apostrophe
            line_dmg = f"[ 2026.10.15 12:00:00 ] (combat) 350 to You - {pilot} [Drake] - Heavy Missile - Hits"
            v = CombatLogParser.parse_line(line_dmg)
            self.assertIsInstance(v, DamageVolley)
            self.assertEqual(v.attacker, pilot)

            # 4. Outgoing damage to pilot with apostrophe
            line_out = f"[ 2026.10.15 12:00:00 ] (combat) 450 to {pilot} [Drake] - You - Heavy Missile - Hits"
            v_out = CombatLogParser.parse_line(line_out)
            self.assertIsInstance(v_out, DamageVolley)
            self.assertEqual(v_out.target, pilot)

    # =========================================================================
    # 7. INCOMING VS OUTGOING EWAR
    # =========================================================================
    def test_ewar_directionality_and_subsystem_filtering(self):
        """Verify incoming vs outgoing EWAR actions across all 8 EWAR categories."""
        ewar_scenarios = [
            ("SCRAMBLE", "Warp scramble attempt from HostileScout [Arazu] to You!", "Warp scramble attempt from You to HostileScout [Drake]!"),
            ("DISRUPT", "Warp disruption attempt from HostileScout [Arazu] to You!", "Warp disruption attempt from You to HostileScout [Drake]!"),
            ("WEB", "Stasis webifying attempt from HostileScout [Huginn] to You!", "Stasis webifying attempt from You to HostileScout [Drake]!"),
            ("NEUT", "300 GJ energy neutralized from HostileScout [Bhaalgorn] to You!", "300 GJ energy neutralized from You to HostileScout [Drake]!"),
            ("NOS", "150 GJ energy drained by HostileScout [Bhaalgorn] to You!", "150 GJ energy drained by You to HostileScout [Drake]!"),
            ("PAINT", "Target painter attempt from HostileScout [Bellicose] to You!", "Target painter attempt from You to HostileScout [Drake]!"),
            ("DAMP", "Sensor dampening attempt from HostileScout [Celestis] to You!", "Sensor dampening attempt from You to HostileScout [Drake]!"),
            ("ECM", "Target lock lost due to ECM from HostileScout [Falcon] to You!", "Target lock lost due to ECM from You to HostileScout [Drake]!"),
        ]

        combat_sub = CombatSubsystem()

        for category, incoming_line, outgoing_line in ewar_scenarios:
            # 1. Incoming EWAR parsing
            ev_in = CombatLogParser.parse_line(f"[ 2026.10.15 12:00:00 ] (combat) {incoming_line}")
            self.assertIsInstance(ev_in, EWARAction, f"Failed parsing incoming EWAR: {category}")
            self.assertEqual(ev_in.target, "You", f"Incoming EWAR target should be You: {category}")
            self.assertEqual(ev_in.attacker, "HostileScout", f"Incoming EWAR attacker: {category}")

            # 2. Outgoing EWAR parsing
            ev_out = CombatLogParser.parse_line(f"[ 2026.10.15 12:00:00 ] (combat) {outgoing_line}")
            self.assertIsInstance(ev_out, EWARAction, f"Failed parsing outgoing EWAR: {category}")
            self.assertEqual(ev_out.attacker, "You", f"Outgoing EWAR attacker should be You: {category}")
            self.assertEqual(ev_out.target, "HostileScout", f"Outgoing EWAR target should be HostileScout: {category}")

            # 3. Subsystem tracking: outgoing EWAR should NEVER add debuff to _active_ewar
            combat_sub._active_ewar.clear()
            combat_sub.feed_line(f"[ 2026.10.15 12:00:00 ] (combat) {outgoing_line}")
            self.assertEqual(len(combat_sub._active_ewar), 0, f"Outgoing {category} improperly registered in _active_ewar!")

            # 4. Subsystem tracking: incoming EWAR MUST add debuff to _active_ewar
            combat_sub.feed_line(f"[ 2026.10.15 12:00:00 ] (combat) {incoming_line}")
            self.assertGreaterEqual(len(combat_sub._active_ewar), 1, f"Incoming {category} failed to register in _active_ewar!")

    # =========================================================================
    # 8. MULTI-WORD MINING ORE CALCULATIONS (STANDARD VARIANTS)
    # =========================================================================
    def test_multi_word_mining_ore_calculations(self):
        """Verify unit volumes and total m3 calculations for standard multi-word and enhanced ores."""
        ore_test_cases = [
            # (raw_ore_name, units, expected_unit_vol, expected_total_m3)
            ("Dark Ochre", 1000, 8.0, 8000.0),
            ("Dark Ochre", 550, 8.0, 4400.0),
            ("Compressed Dark Ochre", 1000, 8.0, 8000.0),
            ("Concentrated Veldspar", 10000, 0.1, 1000.0),
            ("Dense Veldspar", 5000, 0.1, 500.0),
            ("Condensed Scordite", 2000, 0.15, 300.0),
            ("Glossy Scordite", 4000, 0.15, 600.0),
            ("Solid Pyroxeres", 1000, 0.3, 300.0),
            ("Azure Plagioclase", 2000, 0.35, 700.0),
            ("Silvery Omber", 1000, 0.6, 600.0),
            ("Luminous Kernite", 1000, 1.2, 1200.0),
            ("Pure Jaspet", 500, 2.0, 1000.0),
            ("Vivid Hemorphite", 500, 3.0, 1500.0),
            ("Vitric Hedbergite", 500, 3.0, 1500.0),
            ("Iridescent Gneiss", 200, 5.0, 1000.0),
            ("Bright Spodumain", 100, 16.0, 1600.0),
            ("Sharp Crokite", 100, 16.0, 1600.0),
            ("Triclinic Bistot", 100, 16.0, 1600.0),
            ("Crimson Arkonor", 100, 16.0, 1600.0),
            ("Magma Mercoxit", 50, 40.0, 2000.0),
        ]

        for ore_name, units, unit_vol, expected_vol in ore_test_cases:
            # Format 1: "You mined <units> units of <Ore> from Asteroid (<Ore>)"
            line1 = f"[ 2026.10.15 12:00:00 ] (mining) You mined {units:,} units of {ore_name} from Asteroid ({ore_name})"
            m1 = CombatLogParser.parse_line(line1)
            self.assertIsInstance(m1, MiningCycle, f"Failed parsing mining line: {line1}")
            self.assertEqual(m1.ore_name, ore_name)
            self.assertEqual(m1.units, units)
            self.assertEqual(m1.volume_m3, expected_vol, f"Volume mismatch for {ore_name}: expected {expected_vol}, got {m1.volume_m3}")

            # Format 2: "<units> units of <Ore> mined from Asteroid (<Ore>)"
            line2 = f"[ 2026.10.15 12:00:00 ] (mining) {units:,} units of {ore_name} mined from Asteroid ({ore_name})"
            m2 = CombatLogParser.parse_line(line2)
            self.assertIsInstance(m2, MiningCycle, f"Failed parsing mining line 2: {line2}")
            self.assertEqual(m2.volume_m3, expected_vol)

    # =========================================================================
    # 9. ADVERSARIAL FAILURE DEMONSTRATIONS (CONFIRMED BUGS)
    # =========================================================================
    def test_adversarial_failure_npc_with_ewar_name_swallows_damage(self):
        """
        VERIFY DEFECT RESOLUTION:
        NPCs with EWAR designations in their name (e.g. Guristas Warp Scrambler,
        Dire Guristas Warp Disruptor, Centii Stasis Webifier) must NOT trigger _parse_ewar
        before _parse_damage. Damage volleys are parsed correctly, and outgoing damage
        does not falsely register hostile EWAR on the player.
        """
        # Case 1: Incoming damage from an NPC whose name contains 'Warp Scrambler'
        incoming_rat_line = "[ 2026.10.15 12:00:00 ] (combat) 120 to You - Guristas Warp Scrambler - Small Missile - Kinetic - Hits"
        ev_incoming = CombatLogParser.parse_line(incoming_rat_line)

        # EXPECTED BEHAVIOR: DamageVolley(amount=120, attacker='Guristas Warp Scrambler', is_incoming=True)
        self.assertIsInstance(
            ev_incoming,
            DamageVolley,
            "Incoming damage from EWAR-named NPC should parse as DamageVolley"
        )
        self.assertEqual(ev_incoming.amount, 120)
        self.assertEqual(ev_incoming.attacker, "Guristas Warp Scrambler")
        self.assertEqual(ev_incoming.target, "You")
        self.assertTrue(ev_incoming.is_incoming)

        # Case 2: Outgoing damage from player TO an NPC whose name contains 'Warp Scrambler'
        outgoing_rat_line = "[ 2026.10.15 12:00:00 ] (combat) 650 to Guristas Warp Scrambler - You - 425mm AutoCannon II - Explosive - Wrecking"
        ev_outgoing = CombatLogParser.parse_line(outgoing_rat_line)

        self.assertIsInstance(ev_outgoing, DamageVolley)
        self.assertEqual(ev_outgoing.target, "Guristas Warp Scrambler")
        self.assertEqual(ev_outgoing.amount, 650)
        self.assertFalse(ev_outgoing.is_incoming)

        # Case 3: CombatSubsystem consequence: Player shooting rat adds outgoing damage and NOT hostile scramble on PLAYER
        sub = CombatSubsystem()
        sub.feed_line(outgoing_rat_line)
        self.assertEqual(sub._total_outgoing_damage, 650, "Outgoing damage was credited!")
        self.assertNotIn(("Hostile", "SCRAMBLE"), sub._active_ewar, "Shooting rat should not add scramble on player!")

    def test_adversarial_failure_dark_ochre_enhanced_variants_volume_undercount(self):
        """
        VERIFY DEFECT RESOLUTION:
        Dark Ochre's +5% and +10% enhanced variants are named 'Onyx Ochre' and
        'Obsidian Ochre' in EVE Online. With 'ochre': 8.0 in _ORE_VOLUMES,
        _parse_mining calculates 8.0 m3/unit (8000.0 m3 for 1000 units).
        """
        line_onyx = "[ 2026.10.15 12:00:00 ] (mining) You mined 1,000 units of Onyx Ochre from Asteroid (Onyx Ochre)"
        m = CombatLogParser.parse_line(line_onyx)
        self.assertIsInstance(m, MiningCycle)
        self.assertEqual(m.ore_name, "Onyx Ochre")
        self.assertEqual(
            m.volume_m3,
            8000.0,
            f"Expected 8000.0 m3 for 1000 units of Onyx Ochre, got {m.volume_m3}"
        )

    # =========================================================================
    # 10. BOUNDARY AND MALFORMED INPUT RESILIENCE
    # =========================================================================
    def test_malformed_and_boundary_combat_lines_no_crashes(self):
        """Ensure no unhandled exceptions are raised on hostile or malformed inputs."""
        malformed_lines = [
            "",
            "   ",
            "\n\r\t",
            "\x00\x00\x00",
            "[ 2026.10.15 12:00:00 ]",
            "[ 2026.10.15 12:00:00 ] (combat)",
            "[ 2026.10.15 12:00:00 ] (combat) to You",
            "[ 2026.10.15 12:00:00 ] (combat) 100",
            "[ 2026.10.15 12:00:00 ] (combat) 100 to",
            "[ 2026.10.15 12:00:00 ] (combat) 100 to You",
            "[ 2026.10.15 12:00:00 ] (combat) 100 to You - ",
            "[ 2026.10.15 12:00:00 ] (combat) 100 to You - - - - - - - -",
            "[ 2026.10.15 12:00:00 ] (combat) Warp scramble attempt",
            "[ 2026.10.15 12:00:00 ] (combat) was destroyed!",
            "[ 2026.10.15 12:00:00 ] (mining) You mined units of",
            "[ 2026.10.15 12:00:00 ] (combat) <font size=12 color='#ff0000'><b>318 to You</b></font> - Hostile - Weapon - Hits",
        ]

        for line in malformed_lines:
            try:
                res = CombatLogParser.parse_line(line)
            except Exception as e:
                self.fail(f"CombatLogParser crashed with {type(e).__name__}: {e} on line: {repr(line)}")

    def test_malformed_and_boundary_intel_lines_no_crashes(self):
        """Ensure no unhandled exceptions are raised on hostile or malformed intel lines."""
        malformed_lines = [
            "",
            "   ",
            "--- Channel Log Started ---",
            "Listener: Me",
            "Channel Name: Intel",
            "[ 12:00:00 ]",
            "[ 12:00:00 ] >",
            "[ 12:00:00 ] Scout >",
            "[ 12:00:00 ] Scout >   ",
            "Scout >",
            ">>>>>>",
            "\\\\\\\\",
            "..." * 100,
            "A" * 2000,
        ]

        for line in malformed_lines:
            try:
                res = IntelParser.parse_single_line(line)
            except Exception as e:
                self.fail(f"IntelParser crashed with {type(e).__name__}: {e} on line: {repr(line)}")


if __name__ == "__main__":
    unittest.main()
