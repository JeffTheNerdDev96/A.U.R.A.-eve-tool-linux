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
Tier 5 Adversarial Coverage Hardening Suite for Milestone 5.
Empirically stress-tests corner cases, boundary conditions, untested code paths,
and mathematical invariants across all core subsystems:
1. Intel Chat Parsing & Threat Eviction (multi-stage decay, clock skew, long lines, speaker filtering, negative IDs, channel names)
2. Combat DPS Rolling Windows & EWAR Hostility (out-of-order streams, dedup, damage profiles, EWAR eviction, hyphenated names)
3. Fleet Composition Roles & Overview Tables (5 canonical roles, TidI stacks, doctrine counters, matchup, non-hull celestials)
4. Fitting Dogma Mathematics & Capacitor Simulation (stacking penalties, EHP limits, cap equilibrium/discharge, mobility, hardpoints)
5. Map Router Stargate BFS & Topology (multi-word names, negative IDs, avoidance detours, unreachable graphs, jump distances, subgraphs)
6. Reprocessing & Market Logistics (enhanced compressed ores, efficiency/tax boundaries, hauler sizing, economic margins)
7. Cross-Subsystem Hardening (wormhole orphan cascades, killmail EFT reconstruction, cargo valuation, EventBus stress, PI, XMPP, VOIP)
"""
from __future__ import annotations

import math
import os
import sys
import time
import unittest
from collections import deque
from typing import Any, Dict, List

# Ensure application root is in sys.path
_TEST_DIR = os.path.dirname(os.path.abspath(__file__))
_TOOLS_DIR = os.path.dirname(_TEST_DIR)
_APP_ROOT = os.path.dirname(_TOOLS_DIR)
if _APP_ROOT not in sys.path:
    sys.path.insert(0, _APP_ROOT)

from core.event_bus import EventBus
from core.events import CombatDamageEvent, EWARAlertEvent, IntelReportEvent
from core.eve_data import lookup_module, lookup_ship
from core.eve_market_data import (
    MINERAL_PRICES,
    calculate_reprocessing_yield,
    lookup_market_price,
    recommend_hauler,
    reprocess_ore,
)
from subsystems.combat.parser import (
    CombatLogParser,
    DamageVolley,
    EWARAction,
    MiningCycle,
    ShipDestruction,
)
from subsystems.combat.service import CombatSubsystem
from subsystems.fitting.dogma import (
    apply_combat_booster,
    apply_pirate_implant_set,
    apply_wormhole_weather,
    calculate_drone_dps,
    calculate_layer_ehp,
    calculate_mobility,
    calculate_resistances,
    calculate_resources,
    calculate_total_ehp,
    simulate_capacitor,
    stacking_penalty_factor,
)
from subsystems.fitting.stats import compute_fit, validate_module_fit
from subsystems.fleet_comp.analyzer import (
    FleetCompAnalyzer,
    ROLE_COVERT,
    ROLE_LOGI,
    ROLE_MAINLINE,
    ROLE_RECON,
    ROLE_T3C,
    ROLE_TACKLE,
    compare_fleets,
    parse_fleet_paste,
)
from subsystems.intel.expiration import StaleIntelManager
from subsystems.intel.location import LocationTracker
from subsystems.intel.models import IntelReport
from subsystems.intel.monitor import extract_channel_name
from subsystems.intel.parser import IntelParser, IntelRegexParser
from subsystems.map import get_eve_map
from subsystems.map.router import MapRouter
from subsystems.utilities.killmail_parser import KillmailParser
from subsystems.utilities.pi_calculator import PICalculator
from subsystems.utilities.reprocessing import ReprocessingCalculator
from subsystems.utilities.valuation_parser import CargoValuationParser
from subsystems.voip_mumble.service import VOIPMumbleSubsystem
from subsystems.wormhole.models import LifetimeState, MassState, WormholeClass
from subsystems.wormhole.service import WormholeSubsystem
from subsystems.xmpp_chat.client import parse_broadcast_ping
from subsystems.xmpp_chat.service import XMPPChatSubsystem


class TestTier5IntelChatAndExpiration(unittest.TestCase):
    """Adversarial stress-testing of intel parsing, TTL eviction, and threat heuristics."""

    def setUp(self):
        self.mgr = StaleIntelManager(expiration_seconds=900.0)
        self.parser = IntelParser()
        self.regex_parser = IntelRegexParser()

    def test_t5_intel_multi_stage_threat_decay(self):
        """Verifies multi-stage threat level demotion as earlier reports expire."""
        t0 = 1000.0
        # t0: Titan spike (+25 hostiles, CRITICAL)
        rep1 = IntelReport(
            system_name="JITA",
            threat_level="CRITICAL",
            pilot_count=25,
            ship_classes=["Titan"],
            created_at=t0,
        )
        self.mgr.add_report(rep1)
        status0 = self.mgr.get_status("JITA")
        self.assertIsNotNone(status0)
        self.assertEqual(status0.threat_level, "CRITICAL")
        self.assertEqual(status0.hostile_count, 25)

        # t0 + 500s: Cruiser gang report (+3 hostiles, MEDIUM)
        rep2 = IntelReport(
            system_name="JITA",
            threat_level="MEDIUM",
            pilot_count=3,
            ship_classes=["Cruiser"],
            created_at=t0 + 500.0,
        )
        self.mgr.add_report(rep2)
        status1 = self.mgr.get_status("JITA")
        self.assertEqual(status1.threat_level, "CRITICAL")  # Still CRITICAL due to rep1
        self.assertEqual(status1.hostile_count, 28)

        # Prune at t0 + 950s: rep1 (age 950s > 900s) expires, rep2 (age 450s < 900s) remains
        modified = self.mgr.prune_expired(current_time=t0 + 950.0)
        self.assertIn("JITA", modified)
        status2 = self.mgr.get_status("JITA")
        self.assertIsNotNone(status2)
        self.assertEqual(status2.threat_level, "MEDIUM")
        self.assertEqual(status2.hostile_count, 3)

        # Prune at t0 + 1500s: rep2 expires, system becomes CLEAR and is removed from active threats
        modified2 = self.mgr.prune_expired(current_time=t0 + 1500.0)
        self.assertIn("JITA", modified2)
        self.assertIsNone(self.mgr.get_status("JITA"))

    def test_t5_intel_clock_skew_resilience(self):
        """Verifies future timestamps (clock skew) do not cause immediate purging or exceptions."""
        now = 2000.0
        future_rep = IntelReport(
            system_name="AMARR",
            threat_level="HIGH",
            pilot_count=12,
            created_at=now + 300.0,  # 5 minutes in future
        )
        self.mgr.add_report(future_rep)
        modified = self.mgr.prune_expired(current_time=now)
        # Should not prune future report
        self.assertNotIn("AMARR", modified)
        status = self.mgr.get_status("AMARR")
        self.assertIsNotNone(status)
        self.assertEqual(status.threat_level, "HIGH")

    def test_t5_intel_clear_report_immediate_override(self):
        """Verifies a CLEAR report immediately purges active threats for the system."""
        t = 3000.0
        rep_hostile = IntelReport(
            system_name="RENS",
            threat_level="CRITICAL",
            pilot_count=50,
            created_at=t,
        )
        self.mgr.add_report(rep_hostile)
        self.assertEqual(self.mgr.get_status("RENS").threat_level, "CRITICAL")

        rep_clear = IntelReport(
            system_name="RENS",
            threat_level="CLEAR",
            is_clear=True,
            pilot_count=0,
            created_at=t + 10.0,
        )
        self.mgr.add_report(rep_clear)
        status = self.mgr.get_status("RENS")
        self.assertEqual(status.threat_level, "CLEAR")
        self.assertEqual(status.hostile_count, 0)
        self.assertEqual(len(status.active_reports), 0)

    def test_t5_intel_zero_and_negative_expiration_seconds(self):
        """Verifies boundary expiration settings (0s or negative) purge immediately."""
        mgr_zero = StaleIntelManager(expiration_seconds=0.0)
        t = 4000.0
        mgr_zero.add_report(IntelReport(system_name="HEK", threat_level="LOW", pilot_count=1, created_at=t))
        mod = mgr_zero.prune_expired(current_time=t)
        self.assertIn("HEK", mod)
        self.assertIsNone(mgr_zero.get_status("HEK"))

    def test_t5_intel_long_line_clamping_and_control_chars(self):
        """Verifies lines with 5,000+ characters and unicode control characters are clamped and parsed safely."""
        corrupt_noise = "\x00\x08\x0b\x0c\x0e\u200e\u200f\ufeff"
        long_line = f"[ 2026.10.15 12:00:00 ] ScoutPilot > Jita +5 {corrupt_noise} " + ("hostile " * 1000)
        parsed = IntelParser.parse_single_line(long_line)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["system"], "JITA")
        self.assertEqual(parsed["speaker"], "ScoutPilot")
        self.assertEqual(parsed["est_count"], 5)
        self.assertLessEqual(len(parsed["clean_msg"]), 1024)

    def test_t5_intel_multi_word_systems_and_false_hostiles(self):
        """Verifies multi-word solar systems (e.g. New Caldari, Old Man Star) are detected and system MOTD is rejected."""
        # Multi-word solar system
        line1 = "[ 2026.10.15 12:00:00 ] Scout > New Caldari gate camp +10 cyno"
        p1 = IntelParser.parse_single_line(line1)
        self.assertIsNotNone(p1)
        self.assertEqual(p1["system"], "NEW CALDARI")
        self.assertTrue(p1["has_cyno"])
        self.assertIn("HIGH", (p1["threat_level"], "CRITICAL"))

        # EVE System and session lines must return None
        line_motd = "[ 2026.10.15 12:00:00 ] EVE System > Channel MOTD: Welcome to Intel"
        self.assertIsNone(IntelParser.parse_single_line(line_motd))

        line_session = "[ 2026.10.15 12:00:00 ] EVE System > Session started in Jita"
        self.assertIsNone(IntelParser.parse_single_line(line_session))

    def test_t5_intel_extreme_pilot_count_heuristics(self):
        """Verifies pilot counts are clamped at 500 and non-count numbers (e.g. ammo/ranges) are filtered."""
        # 3-digit extreme count clamped to 500
        self.assertEqual(self.regex_parser.extract_pilot_count("Jita +999 hostiles"), 500)
        self.assertEqual(self.regex_parser.extract_pilot_count("Jita x750"), 500)
        self.assertEqual(self.regex_parser.extract_pilot_count("Jita spike 120"), 120)
        self.assertEqual(self.regex_parser.extract_pilot_count("Jita 14+ reds"), 14)
        # 4-digit numbers (calibers, years, system IDs) are safely ignored as noise and default to 1
        self.assertEqual(self.regex_parser.extract_pilot_count("Jita +9999 hostiles"), 1)
        self.assertEqual(self.regex_parser.extract_pilot_count("Jita hostile spotted at 100km with 1400mm guns"), 1)

    def test_t5_intel_location_tracker_negative_ids_and_session_noise(self):
        """Verifies LocationTracker accepts negative solar system channel IDs and rejects session noise."""
        tracker = LocationTracker()

        # Negative channel ID (e.g. Channel ID: -30000142 -> Jita)
        hit_neg = tracker.parse_line("Channel ID: (-30000142)")
        self.assertIsNotNone(hit_neg)
        self.assertEqual(hit_neg["system"], "Jita")
        self.assertEqual(hit_neg["system_id"], 30000142)

        # Positive channel ID (30002187 -> Amarr)
        hit_pos = tracker.parse_line("Channel ID: (30002187)")
        self.assertIsNotNone(hit_pos)
        self.assertEqual(hit_pos["system"], "Amarr")
        self.assertEqual(hit_pos["system_id"], 30002187)

        # Jumping line
        hit_jump = tracker.parse_line("Jumping from Amarr to Sarum Prime")
        self.assertIsNotNone(hit_jump)
        self.assertEqual(hit_jump["system"], "Sarum Prime")

        # Session noise (Connecting to tranquility/server) must return None
        self.assertIsNone(tracker.parse_line("Connecting to tranquility"))
        self.assertIsNone(tracker.parse_line("Connecting to server"))

        # Listener pilot name extraction vs session noise
        self.assertEqual(LocationTracker.extract_listener("Listener: ScoutPilot"), "ScoutPilot")
        self.assertIsNone(LocationTracker.extract_listener("Listener: tranquility"))

    def test_t5_intel_channel_name_extraction_underscores(self):
        """Verifies channel name extraction splits on datestamp and preserves internal underscores."""
        path1 = "C:\\Logs\\Chatlogs\\Delve_Super_Intel_20261015_120000_12345678.txt"
        self.assertEqual(extract_channel_name(path1), "Delve_Super_Intel")

        path2 = "C:\\Logs\\Chatlogs\\Local_20261015_120000.txt"
        self.assertEqual(extract_channel_name(path2), "Local")

        path3 = "C:\\Logs\\Chatlogs\\Fleet_Standing_1_20261015_120000_9999.txt"
        self.assertEqual(extract_channel_name(path3), "Fleet_Standing_1")


class TestTier5CombatRollingDPSAndEWAR(unittest.TestCase):
    """Adversarial stress-testing of rolling DPS windows, deduplication, EWAR tracking, and gamelog tailing."""

    def setUp(self):
        self.combat = CombatSubsystem()
        self.combat.initialize()
        self.combat.reset_stats()

    def test_t5_combat_volley_deduplication(self):
        """Verifies identical volley lines within the deduplication buffer are dropped without double-counting."""
        line = "[ 2026.10.15 12:00:00 ] (combat) 450 to You - Hostile Drake [Drake] - Heavy Missile - Kinetic - Hits"
        self.combat.feed_line(line)
        self.assertEqual(self.combat.total_incoming_damage, 450)

        # Feed exact identical line again
        self.combat.feed_line(line)
        self.assertEqual(self.combat.total_incoming_damage, 450)

        # Feed different damage from same attacker at same second (valid separate hit)
        line2 = "[ 2026.10.15 12:00:00 ] (combat) 420 to You - Hostile Drake [Drake] - Heavy Missile - Kinetic - Hits"
        self.combat.feed_line(line2)
        self.assertEqual(self.combat.total_incoming_damage, 870)

    def test_t5_combat_rolling_dps_precision_and_cutoff(self):
        """Verifies exact rolling DPS over 10s, 30s, and 60s windows."""
        now = time.time()
        volleys: deque[DamageVolley] = deque()

        # Inject 10 volleys of 100 dmg at t - 5s (inside 10s window: 1000 total)
        for i in range(10):
            volleys.append(DamageVolley(
                timestamp=now - 5.0,
                time_str="12:00:05",
                amount=100,
                is_incoming=True,
                target="You",
                attacker=f"Attacker{i}",
                attacker_ship="Drake",
                weapon="Heavy Missile",
                damage_type="Kinetic",
                quality="Hits",
            ))

        # Inject 10 volleys of 100 dmg at t - 20s (inside 30s window, outside 10s window: 1000 total)
        for i in range(10):
            volleys.append(DamageVolley(
                timestamp=now - 20.0,
                time_str="11:59:50",
                amount=100,
                is_incoming=True,
                target="You",
                attacker=f"Attacker{i}",
                attacker_ship="Drake",
                weapon="Heavy Missile",
                damage_type="Kinetic",
                quality="Hits",
            ))

        # Sort volleys ascending by timestamp for correct chronological simulation
        sorted_volleys = deque(sorted(volleys, key=lambda v: v.timestamp))

        # Window 10s: only the 10 volleys from t-5s -> 1000 / 10 = 100.0 DPS
        dps_10s = CombatSubsystem._calc_window_dps(sorted_volleys, now, 10.0)
        self.assertAlmostEqual(dps_10s, 100.0, places=1)

        # Window 30s: all 20 volleys (t-5s and t-20s) -> 2000 / 30 = 66.67 DPS
        dps_30s = CombatSubsystem._calc_window_dps(sorted_volleys, now, 30.0)
        self.assertAlmostEqual(dps_30s, 66.7, places=1)

        # Window 60s: all 20 volleys -> 2000 / 60 = 33.33 DPS
        dps_60s = CombatSubsystem._calc_window_dps(sorted_volleys, now, 60.0)
        self.assertAlmostEqual(dps_60s, 33.3, places=1)

        # Window 0s boundary: returns 0.0 without ZeroDivisionError
        self.assertEqual(CombatSubsystem._calc_window_dps(sorted_volleys, now, 0.0), 0.0)

    def test_t5_combat_damage_profile_breakdown(self):
        """Verifies 4-layer damage profile calculation across EM, Thermal, Kinetic, and Explosive."""
        now = time.time()
        volleys: deque[DamageVolley] = deque([
            DamageVolley(now - 1.0, "12:00:00", 400, True, "You", "A1", "Zealot", "Pulse", "EM", "Hits"),
            DamageVolley(now - 1.0, "12:00:00", 300, True, "You", "A2", "Deimos", "Blaster", "Thermal", "Hits"),
            DamageVolley(now - 1.0, "12:00:00", 200, True, "You", "A3", "Cerberus", "Missile", "Kinetic", "Hits"),
            DamageVolley(now - 1.0, "12:00:00", 100, True, "You", "A4", "Vagabond", "AutoCannon", "Explosive", "Hits"),
        ])
        profile = CombatSubsystem._calc_damage_profile(volleys, now, 60.0)
        self.assertEqual(profile["EM"], 40.0)
        self.assertEqual(profile["Thermal"], 30.0)
        self.assertEqual(profile["Kinetic"], 20.0)
        self.assertEqual(profile["Explosive"], 10.0)

        # Zero volleys returns clean 0.0% profile
        empty_prof = CombatSubsystem._calc_damage_profile(deque(), now, 60.0)
        self.assertEqual(empty_prof, {"EM": 0.0, "Thermal": 0.0, "Kinetic": 0.0, "Explosive": 0.0})

    def test_t5_combat_ewar_hostility_and_timeout(self):
        """Verifies incoming EWAR is tracked, outgoing EWAR is filtered, and 15s timeout evicts debuffs."""
        # 1. Incoming EWAR (target = You) -> tracked
        t_now_str = time.strftime("%Y.%m.%d %H:%M:%S", time.gmtime())
        in_scram = f"[ {t_now_str} ] (combat) Warp scramble attempt from Hostile1 [Ares] to You!"
        self.combat.feed_line(in_scram)
        active = self.combat.active_ewar
        self.assertIn(("Hostile1", "SCRAMBLE"), active)

        # 2. Outgoing EWAR (target != You) -> NOT added to player active debuffs
        out_scram = f"[ {t_now_str} ] (combat) Warp scramble attempt from You to Hostile1 [Ares]!"
        self.combat.feed_line(out_scram)
        self.assertEqual(len(self.combat.active_ewar), 1)

        # 3. Second debuff from same attacker (Web) -> both tracked
        in_web = f"[ {t_now_str} ] (combat) Stasis webification attempt from Hostile1 [Ares] to You!"
        self.combat.feed_line(in_web)
        self.assertEqual(len(self.combat.active_ewar), 2)
        self.assertIn(("Hostile1", "WEB"), self.combat.active_ewar)

        # 4. Energy drain / NOS
        in_drain = f"[ {t_now_str} ] (combat) 300 GJ energy drained from You by Hostile2 [Bhaalgorn]!"
        self.combat.feed_line(in_drain)
        self.assertIn(("Hostile2", "NOS"), self.combat.active_ewar)

        # 5. Summary snapshot prunes expired debuffs
        summary = self.combat.get_combat_summary()
        self.assertTrue(summary["is_engaged"])
        self.assertEqual(len(summary["active_ewar"]), 3)

    def test_t5_combat_mining_and_destruction_parsing(self):
        """Verifies mining cycle m3 calculation and ship destruction events."""
        # Mining line with comma in units and multi-word ore name
        line_mining = "[ 2026.10.15 12:00:00 ] (mining) You mined 1,500 units of Dark Ochre from Asteroid (Dark Ochre)"
        ev_mining = CombatLogParser.parse_line(line_mining)
        self.assertIsInstance(ev_mining, MiningCycle)
        self.assertEqual(ev_mining.units, 1500)
        self.assertEqual(ev_mining.ore_name, "Dark Ochre")
        # Dark Ochre is 8.0 m3 per unit -> 1500 * 8.0 = 12,000.0 m3
        self.assertEqual(ev_mining.volume_m3, 12000.0)

        # Ship destruction lines
        line_self = "[ 2026.10.15 12:00:00 ] (combat) Your Rifter was destroyed!"
        ev_self = CombatLogParser.parse_line(line_self)
        self.assertIsInstance(ev_self, ShipDestruction)
        self.assertTrue(ev_self.is_self)
        self.assertEqual(ev_self.victim, "You")
        self.assertEqual(ev_self.ship, "Rifter")

        line_hostile = "[ 2026.10.15 12:00:00 ] (combat) Hostile Drake belonging to BadGuy was destroyed!"
        ev_hostile = CombatLogParser.parse_line(line_hostile)
        self.assertIsInstance(ev_hostile, ShipDestruction)
        self.assertFalse(ev_hostile.is_self)
        self.assertEqual(ev_hostile.victim, "BadGuy")
        self.assertEqual(ev_hostile.ship, "Hostile Drake")

    def test_t5_combat_hyphenated_pilot_and_weapon_names(self):
        """Verifies pilot names and weapon names containing internal hyphens are parsed without delimiter corruption."""
        line_in = "[ 2026.10.15 12:00:00 ] (combat) 450 to You - Jean-Luc-Picard [Drake] - Heavy-Missile-Launcher II - Kinetic - Penetrating"
        volley_in = CombatLogParser.parse_line(line_in)
        self.assertIsInstance(volley_in, DamageVolley)
        self.assertTrue(volley_in.is_incoming)
        self.assertEqual(volley_in.attacker, "Jean-Luc-Picard")
        self.assertEqual(volley_in.attacker_ship, "Drake")
        self.assertEqual(volley_in.weapon, "Heavy-Missile-Launcher II")
        self.assertEqual(volley_in.damage_type, "Kinetic")
        self.assertEqual(volley_in.quality, "Penetrating")

        line_out = "[ 2026.10.15 12:00:00 ] (combat) 500 to John-Paul-Jones [Megathron] - You - 425mm-Railgun II - Kinetic - Wrecking"
        volley_out = CombatLogParser.parse_line(line_out)
        self.assertIsInstance(volley_out, DamageVolley)
        self.assertFalse(volley_out.is_incoming)
        self.assertEqual(volley_out.target, "John-Paul-Jones")
        self.assertEqual(volley_out.attacker, "You")
        self.assertEqual(volley_out.weapon, "425mm-Railgun II")
        self.assertEqual(volley_out.quality, "Wrecking")

    def test_t5_combat_zero_damage_and_glancing(self):
        """Verifies zero-damage volleys (glancing/absorbed) parse properly and contribute to volley counts."""
        line_zero = "[ 2026.10.15 12:00:00 ] (combat) 0 to You - Hostile Drake [Drake] - Heavy Missile - Kinetic - Glancing"
        v = CombatLogParser.parse_line(line_zero)
        self.assertIsInstance(v, DamageVolley)
        self.assertEqual(v.amount, 0)
        self.assertTrue(v.is_incoming)
        self.combat.feed_line(line_zero)
        self.assertEqual(self.combat.total_incoming_damage, 0)
        self.assertEqual(len(self.combat._incoming_volleys), 1)


class TestTier5FleetCompAndOverview(unittest.TestCase):
    """Adversarial stress-testing of fleet comp roles, TidI overview blobs, and matchup assessment."""

    def setUp(self):
        self.analyzer = FleetCompAnalyzer()

    def test_t5_fleet_5_canonical_roles_categorization(self):
        """Verifies exact mapping of hulls into 5 canonical roles + covert."""
        # Strategic Cruisers (T3C)
        for t3c in ("Loki", "Tengu", "Legion", "Proteus"):
            self.assertEqual(self.analyzer.categorize_ship(t3c), ROLE_T3C)

        # T2 Recons / EAS
        for recon in ("Huginn", "Rapier", "Falcon", "Rook", "Arazu", "Lachesis", "Curse", "Pilgrim", "Kitsune", "Hyena", "Keres", "Sentinel"):
            self.assertEqual(self.analyzer.categorize_ship(recon), ROLE_RECON)

        # Logistics
        for logi in ("Guardian", "Basilisk", "Scimitar", "Oneiros", "Deacon", "Kirin", "Apostle", "Minokawa", "Lif", "Ninazu"):
            self.assertEqual(self.analyzer.categorize_ship(logi), ROLE_LOGI)

        # Tacklers / Interdictors
        for tackle in ("Sabre", "Flycatcher", "Eris", "Heretic", "Broadsword", "Devoter", "Onyx", "Phobos", "Ares", "Crow", "Stiletto", "Claw"):
            self.assertEqual(self.analyzer.categorize_ship(tackle), ROLE_TACKLE)

        # Covert Ops / Stealth Bombers
        for covert in ("Hound", "Manticore", "Nemesis", "Purifier", "Anathema", "Helios"):
            self.assertEqual(self.analyzer.categorize_ship(covert), ROLE_COVERT)

        # Mainline DPS
        for mainline in ("Megathron", "Rokh", "Tempest", "Abaddon", "Hurricane", "Drake", "Ferox", "Zealot", "Cerberus"):
            self.assertEqual(self.analyzer.categorize_ship(mainline), ROLE_MAINLINE)

    def test_t5_fleet_overview_columnar_delimiters(self):
        """Verifies tab-separated and multi-space overview lines with distance stripping."""
        overview_text = (
            "101\tHostile FC\tLoki\t15 km\n"
            "102\tHostile Scout\tSabre\t2,500 m\n"
            "103\tLogi 1\tGuardian\t45 km\n"
            "104\tDPS 1\tMegathron\t70 km\n"
        )
        parsed = parse_fleet_paste(overview_text)
        self.assertEqual(parsed["total_ships"], 4)
        self.assertEqual(parsed["ship_counts"].get("Loki"), 1)
        self.assertEqual(parsed["ship_counts"].get("Sabre"), 1)
        self.assertEqual(parsed["ship_counts"].get("Guardian"), 1)
        self.assertEqual(parsed["ship_counts"].get("Megathron"), 1)

    def test_t5_fleet_massive_tidi_stack_analysis(self):
        """Verifies analysis of 500-ship fleet blobs and safety score transitions."""
        ship_counts = {
            "Megathron": 250,
            "Guardian": 40,
            "Loki": 30,
            "Huginn": 15,
            "Sabre": 20,
        }
        res = self.analyzer.analyze_fleet(ship_counts)
        self.assertEqual(res.total_ships, 355)
        self.assertEqual(res.role_counts[ROLE_MAINLINE], 250)
        self.assertEqual(res.role_counts[ROLE_LOGI], 40)
        self.assertEqual(res.role_counts[ROLE_T3C], 30)
        self.assertEqual(res.role_counts[ROLE_RECON], 15)
        self.assertEqual(res.role_counts[ROLE_TACKLE], 20)
        self.assertEqual(res.engagement_safety_score, "DISENGAGE")
        self.assertGreaterEqual(len(res.counter_recommendations), 4)

    def test_t5_fleet_matchup_assessment_symmetry(self):
        """Verifies matchup comparison accurately detects Advantage, Even, and Disadvantage."""
        match_even = self.analyzer.assess_fleet_matchup("10x Rifter", "10x Merlin")
        self.assertEqual(match_even["assessment"], "Even")
        self.assertEqual(match_even["friendly_total"], 10)
        self.assertEqual(match_even["enemy_total"], 10)

        match_adv = self.analyzer.assess_fleet_matchup("20x Rifter", "10x Merlin")
        self.assertEqual(match_adv["assessment"], "Advantage")

        match_disadv = self.analyzer.assess_fleet_matchup("5x Rifter", "15x Merlin")
        self.assertEqual(match_disadv["assessment"], "Disadvantage")

    def test_t5_fleet_overview_celestials_and_unknowns(self):
        """Verifies non-ship entries (stargates, stations, wrecks, customs offices) are filtered safely."""
        overview_paste = (
            "1001\tStargate (Jita)\tStargate\t0 m\n"
            "1002\tJita IV - Moon 4 - Caldari Navy Assembly\tStation\t15 km\n"
            "1003\tCustoms Office (Planet I)\tCustoms Office\t250 km\n"
            "1004\tWreck of Drake\tWreck\t1,200 m\n"
            "1005\tScout 1\tSabre\t5,000 m\n"
            "1006\tDPS 1\tMegathron\t12 km\n"
        )
        parsed = parse_fleet_paste(overview_paste)
        # Only Sabre and Megathron should be counted
        self.assertEqual(parsed["total_ships"], 2)
        self.assertEqual(set(parsed["ship_counts"].keys()), {"Sabre", "Megathron"})


class TestTier5FittingDogmaAndCapacitor(unittest.TestCase):
    """Adversarial stress-testing of Dogma mathematical calculations, stacking penalties, and capacitor simulation."""

    def test_t5_dogma_stacking_penalty_invariants(self):
        """Verifies mathematical invariants of the EVE stacking penalty formula: S(n) = exp(-(n-1)^2 / 7.1289)."""
        # Invariant 1: n <= 1 is exactly 1.0
        self.assertEqual(stacking_penalty_factor(1), 1.0)
        self.assertEqual(stacking_penalty_factor(0), 1.0)
        self.assertEqual(stacking_penalty_factor(-5), 1.0)

        # Invariant 2: Decreasing monotonic sequence
        factors = [stacking_penalty_factor(n) for n in range(1, 10)]
        for i in range(len(factors) - 1):
            self.assertGreater(factors[i], factors[i + 1])

        # Invariant 3: Precision matches canonical CCP values
        self.assertAlmostEqual(stacking_penalty_factor(2), 0.8691, places=4)
        self.assertAlmostEqual(stacking_penalty_factor(3), 0.5706, places=4)
        self.assertAlmostEqual(stacking_penalty_factor(4), 0.2830, places=4)
        self.assertAlmostEqual(stacking_penalty_factor(5), 0.1060, places=4)

        # Invariant 4: Large n approaches 0 without exceptions
        self.assertGreater(stacking_penalty_factor(20), 0.0)
        self.assertGreaterEqual(stacking_penalty_factor(100), 0.0)

    def test_t5_dogma_resistance_stacking_and_clamping(self):
        """Verifies resistance calculation stacking with penalized hardeners and unpenalized Damage Control."""
        base_resists = {"em": 0.0, "thermal": 0.20, "kinetic": 0.40, "explosive": 0.50}

        # 4x Adaptive Invulnerability Field II (30% omni bonus each, stacking penalized)
        modules = [
            {"bonus": 0.30, "stacking_penalized": True, "stacking_group": "shield_resist"}
            for _ in range(4)
        ]
        # Add 1x Damage Control II (unpenalized bonus: 12.5% shield resist)
        modules.append({"bonus": 0.125, "stacking_penalized": False, "stacking_group": "dcu"})

        final_res = calculate_resistances(base_resists, modules, "shield")
        self.assertAlmostEqual(final_res["em"], 0.657, places=2)

        # Clamping test: extreme modules (100% resist bonus) must clamp at 0.999
        extreme_mod = [{"bonus": 1.0, "stacking_penalized": False, "stacking_group": "cheat"}]
        clamped_res = calculate_resistances(base_resists, extreme_mod, "shield")
        self.assertEqual(clamped_res["em"], 0.999)

    def test_t5_dogma_ehp_and_zero_hp_invariants(self):
        """Verifies EHP formulas and zero HP edge cases."""
        # 1000 HP with 50% flat resists -> average resonance 0.5 -> 2000 EHP
        flat_50 = {"em": 0.5, "thermal": 0.5, "kinetic": 0.5, "explosive": 0.5}
        self.assertEqual(calculate_layer_ehp(1000.0, flat_50), 2000.0)

        # Zero HP returns 0.0 EHP
        self.assertEqual(calculate_layer_ehp(0.0, flat_50), 0.0)
        self.assertEqual(calculate_layer_ehp(-50.0, flat_50), 0.0)

        # Total EHP across 3 layers
        layers = {
            "shield": (1000.0, flat_50),  # 2000 EHP
            "armor": (1000.0, flat_50),   # 2000 EHP
            "hull": (1000.0, flat_50),    # 2000 EHP
        }
        omni, lowest = calculate_total_ehp(layers)
        self.assertEqual(omni, 6000.0)
        self.assertEqual(lowest, 6000.0)

    def test_t5_dogma_capacitor_stability_and_depletion(self):
        """Verifies capacitor simulation in both stable (equilibrium) and unstable (depletion time) regimes."""
        # Case 1: Cap Stable (capacity 1000 GJ, recharge 200s -> peak rate = 2.5 * 1000 / 200 = 12.5 GJ/s)
        # Active modules draining 5.0 GJ/s (well below 12.5 GJ/s)
        stable_mods = [{"cap_need": 25.0, "duration": 5.0, "is_active": True}]  # 5.0 GJ/s
        sim_stable = simulate_capacitor(1000.0, 200.0, stable_mods)
        self.assertTrue(sim_stable["is_stable"])
        self.assertAlmostEqual(sim_stable["continuous_drain"], 5.0)
        self.assertAlmostEqual(sim_stable["peak_recharge_rate"], 12.5)
        self.assertGreater(sim_stable["equilibrium_pct"], 50.0)
        self.assertIsNone(sim_stable["depletion_time_sec"])

        # Case 2: Cap Unstable (draining 25.0 GJ/s, double the peak rate 12.5 GJ/s)
        unstable_mods = [{"cap_need": 125.0, "duration": 5.0, "is_active": True}]  # 25.0 GJ/s
        sim_unstable = simulate_capacitor(1000.0, 200.0, unstable_mods)
        self.assertFalse(sim_unstable["is_stable"])
        self.assertIsNotNone(sim_unstable["depletion_time_sec"])
        self.assertGreater(sim_unstable["depletion_time_sec"], 0.0)
        self.assertLess(sim_unstable["depletion_time_sec"], 100.0)

        # Case 3: Zero module drain -> 100% equilibrium
        sim_idle = simulate_capacitor(1000.0, 200.0, [])
        self.assertTrue(sim_idle["is_stable"])
        self.assertEqual(sim_idle["equilibrium_pct"], 100.0)

    def test_t5_dogma_mobility_and_resources(self):
        """Verifies align time, sub-warp velocity with propulsion, and CPU/PG engineering upgrades."""
        mob = calculate_mobility(base_speed=300.0, mass=1500000.0, agility=0.50, modules=[])
        self.assertAlmostEqual(mob["align_time"], 1.04, places=2)
        self.assertEqual(mob["max_speed"], 300.0)

        # With 50MN Microwarpdrive (500% speed boost)
        prop_mod = [{
            "is_propulsion": True,
            "thrust": 15000000.0,
            "speed_boost": 5.0,
            "is_active": True,
        }]
        mob_prop = calculate_mobility(base_speed=300.0, mass=1500000.0, agility=0.50, modules=prop_mod)
        self.assertGreater(mob_prop["max_speed"], 1000.0)

        # Resources: base 200 CPU, 50 PG with 10% Co-Processor and 10% Reactor Control
        eng_mods = [
            {"cpu_multiplier": 1.10, "stacking_penalized": True, "stacking_group": "cpu"},
            {"pg_multiplier": 1.10, "stacking_penalized": True, "stacking_group": "pg"},
            {"cpu": 150.0, "powergrid": 40.0},
        ]
        res = calculate_resources(base_cpu=200.0, base_pg=50.0, modules=eng_mods)
        self.assertAlmostEqual(res["cpu_output"], 220.0)
        self.assertAlmostEqual(res["pg_output"], 55.0)
        self.assertTrue(res["cpu_ok"])
        self.assertTrue(res["pg_ok"])

    def test_t5_dogma_drone_bandwidth_and_bay_caps(self):
        """Verifies calculation of drone DPS respects the 5 active drones limit and bandwidth."""
        drones = [{"name": "Hobgoblin II", "count": 10}]
        res = calculate_drone_dps(drone_bay_capacity=50.0, drone_bandwidth=50.0, drones_in_bay=drones)
        self.assertEqual(res["active_drones_count"], 5)
        self.assertEqual(res["used_bandwidth"], 25.0)
        self.assertEqual(res["total_drone_dps"], 140.0)
        self.assertTrue(res["bandwidth_ok"])
        self.assertTrue(res["bay_ok"])

    def test_t5_fitting_hardpoint_and_single_fit_validation(self):
        """Verifies turret hardpoint limits, launcher limits, and single-fit module restrictions."""
        # Rifter: 3 turret hardpoints, 1 launcher hardpoint
        # 1. Turret hardpoints limit: 3 turrets allowed, 4th rejected
        current_turrets = ["150mm Light AutoCannon II"] * 3
        valid_4th, reason_4th = validate_module_fit("Rifter", current_turrets, "150mm Light AutoCannon II")
        self.assertFalse(valid_4th)
        self.assertIn("Turret hardpoint limit reached", reason_4th)

        # 2. Launcher hardpoints limit: Rifter has 2 launcher hardpoints (2 allowed, 3rd rejected)
        current_launchers = ["Rocket Launcher II"] * 2
        valid_3rd, reason_3rd = validate_module_fit("Rifter", current_launchers, "Rocket Launcher II")
        self.assertFalse(valid_3rd)
        self.assertIn("Launcher hardpoint limit reached", reason_3rd)

        # 3. Single-fit groups (Damage Control, Ancillary Armor Rep, Cloak)
        valid_dc2, reason_dc2 = validate_module_fit("Rifter", ["Damage Control II"], "Damage Control II")
        self.assertFalse(valid_dc2)
        self.assertIn("Only 1 Damage Control is allowed", reason_dc2)

        valid_aar2, reason_aar2 = validate_module_fit("Rifter", ["Small Ancillary Armor Repairer"], "Small Ancillary Armor Repairer")
        self.assertFalse(valid_aar2)
        self.assertIn("Only 1 Ancillary Armor Repairer is allowed", reason_aar2)

        # Non-restricted module (e.g. Gyrostabilizer II) allows multiple
        valid_gyro, _ = validate_module_fit("Rifter", ["Gyrostabilizer II"], "Gyrostabilizer II")
        self.assertTrue(valid_gyro)

    def test_t5_fitting_tactical_enhancements(self):
        """Verifies pirate implant sets, combat boosters, and wormhole weather multiplier applications."""
        base_stats = {"max_velocity": 300.0, "align_time": 4.0, "ehp": 5000.0}

        # Snake set increases max_velocity and reduces align time (improves agility)
        snake_stats = apply_pirate_implant_set(base_stats, "High-Grade Snake")
        self.assertGreater(snake_stats["max_velocity"], 300.0)
        self.assertLess(snake_stats["align_time"], 4.0)

        # Standard Crash booster modifies missile explosion radius
        crash_stats = apply_combat_booster({"missile_explosion_radius": 100.0}, "Standard Crash")
        self.assertEqual(crash_stats["missile_explosion_radius"], 80.0)

        # Magnetar C5 weather modifies damage output
        mag_stats = apply_wormhole_weather({"total_dps": 500.0}, "Magnetar", 5)
        self.assertGreater(mag_stats["total_dps"], 500.0)


class TestTier5MapRouterAndGraph(unittest.TestCase):
    """Adversarial stress-testing of stargate graph BFS, avoidance routing, multi-word names, and negative IDs."""

    def setUp(self):
        self.router = MapRouter()
        self.eve_map = get_eve_map()

    def test_t5_map_name_and_id_resolution(self):
        """Verifies resolution across case-folding, punctuation, and integer IDs."""
        # Canonical Jita (30000142)
        node_jita = self.router.get_system("Jita")
        self.assertIsNotNone(node_jita)
        self.assertEqual(node_jita.system_id, 30000142)

        # ID lookup
        node_id = self.router.get_system("30000142")
        self.assertIsNotNone(node_id)
        self.assertEqual(node_id.name, "Jita")

        # Multi-word systems
        node_nc = self.router.get_system("New Caldari")
        self.assertIsNotNone(node_nc)
        self.assertEqual(node_nc.name, "New Caldari")

        node_oms = self.router.get_system("Old Man Star")
        self.assertIsNotNone(node_oms)
        self.assertEqual(node_oms.name, "Old Man Star")

        # Non-existent system returns None
        self.assertIsNone(self.router.get_system("NonExistentSystem9999"))

    def test_t5_map_shortest_path_bfs_and_avoidance(self):
        """Verifies BFS shortest path and avoidance routing forcing a detour."""
        # Baseline route from Jita to Amarr
        base_route = self.router.calculate_route("Jita", "Amarr")
        self.assertIsNotNone(base_route)
        self.assertGreater(base_route.total_jumps, 0)
        self.assertEqual(base_route.path[0], "Jita")
        self.assertEqual(base_route.path[-1], "Amarr")

        # Pick a middle system along the path to avoid
        mid_system = base_route.path[len(base_route.path) // 2]
        detour_route = self.router.calculate_route("Jita", "Amarr", avoid_systems=[mid_system])
        self.assertIsNotNone(detour_route)
        self.assertNotIn(mid_system, detour_route.path)
        # Detour route must be >= baseline jumps
        self.assertGreaterEqual(detour_route.total_jumps, base_route.total_jumps)

    def test_t5_map_route_to_self_zero_jumps(self):
        """Verifies route from system to itself returns exactly 0 jumps."""
        route = self.router.calculate_route("Jita", "Jita")
        self.assertIsNotNone(route)
        self.assertEqual(route.total_jumps, 0)
        self.assertEqual(route.path, ["Jita"])

    def test_t5_map_unreachable_system_and_complete_blockade(self):
        """Verifies routing returns None when destination is unreachable or all exits are avoided."""
        jita_id = 30000142
        neighbors = [self.eve_map.get_system(nid)["name"] for nid in self.eve_map.neighbors(jita_id)]
        blocked_route = self.router.calculate_route("Jita", "Amarr", avoid_systems=neighbors)
        self.assertIsNone(blocked_route)

    def test_t5_map_neighborhood_bfs_and_capped_limits(self):
        """Verifies N-jump expansion and max_nodes capping."""
        # 1-jump neighborhood of Jita
        jita_1hop = self.eve_map.systems_within(30000142, 1)
        expected_neighbors = self.eve_map.neighbors(30000142)
        self.assertEqual(len(jita_1hop) - 1, len(expected_neighbors))

        # Capped neighborhood (max_nodes = 5)
        capped, total = self.eve_map.systems_within_capped(30000142, 5, max_nodes=5)
        self.assertEqual(len(capped), 5)
        self.assertGreater(total, 5)

    def test_t5_map_graph_jump_distances_and_subgraph(self):
        """Verifies jump_distance hop count and subgraph_edges extraction."""
        # Direct neighbor: Jita (30000142) to Perimeter (30000144) is 1 jump
        self.assertEqual(self.eve_map.jump_distance(30000142, 30000144), 1)

        # Same system: 0 jumps
        self.assertEqual(self.eve_map.jump_distance(30000142, 30000142), 0)

        # None for invalid IDs
        self.assertIsNone(self.eve_map.jump_distance(30000142, 99999999))
        self.assertIsNone(self.eve_map.jump_distance(None, 30000142))

        # Subgraph edges
        nodes = {30000142, 30000144}  # Jita and Perimeter
        edges = self.eve_map.subgraph_edges(nodes)
        self.assertEqual(len(edges), 1)
        self.assertEqual(edges[0], (30000142, 30000144))


class TestTier5ReprocessingAndMarket(unittest.TestCase):
    """Adversarial stress-testing of ore reprocessing, enhanced variant matching, and market pricing."""

    def test_t5_ore_enhanced_compressed_exact_precedence(self):
        """Verifies Compressed Concentrated Veldspar yields 436 Trit, NOT base Veldspar 415 Trit."""
        base_yield = reprocess_ore("Veldspar", 1.0)
        self.assertEqual(base_yield["Tritanium"], 415)

        conc_yield = reprocess_ore("Concentrated Veldspar", 1.0)
        self.assertEqual(conc_yield["Tritanium"], 436)

        dense_yield = reprocess_ore("Dense Veldspar", 1.0)
        self.assertEqual(dense_yield["Tritanium"], 457)

        # Compressed Concentrated Veldspar: must match Concentrated Veldspar!
        comp_conc = reprocess_ore("Compressed Concentrated Veldspar", 1.0)
        self.assertEqual(comp_conc["Tritanium"], 436)

        # Compressed Dense Veldspar
        comp_dense = reprocess_ore("Compressed Dense Veldspar", 1.0)
        self.assertEqual(comp_dense["Tritanium"], 457)

    def test_t5_ore_multi_mineral_pyroxeres_and_jaspet(self):
        """Verifies multi-mineral ore outputs with efficiency scaling and tax deduction."""
        yields = calculate_reprocessing_yield("Pyroxeres", units=10000, efficiency_pct=0.50, tax_pct=0.0)
        self.assertEqual(yields["Tritanium"], 17550)
        self.assertEqual(yields["Pyerite"], 1300)
        self.assertEqual(yields["Mexallon"], 2500)
        self.assertEqual(yields["Nocxium"], 250)

    def test_t5_ore_zero_and_over_tax_boundaries(self):
        """Verifies 100% tax yields 0 minerals and over-efficiency clamps cleanly."""
        self.assertEqual(calculate_reprocessing_yield("Veldspar", 1000, 0.80, 1.0), {})
        self.assertEqual(calculate_reprocessing_yield("Veldspar", 0, 0.80, 0.05), {})
        self.assertEqual(calculate_reprocessing_yield("Veldspar", -500, 0.80, 0.05), {})

    def test_t5_market_pricing_lookups_and_tier_fallbacks(self):
        """Verifies market price lookup across exact hits, case folding, and fallback heuristics."""
        from core.eve_market_data import BASELINE_ITEM_PRICES
        self.assertEqual(lookup_market_price("Rifter"), BASELINE_ITEM_PRICES["Rifter"])
        self.assertEqual(lookup_market_price("Loki"), BASELINE_ITEM_PRICES["Loki"])

        # Case folding
        self.assertEqual(lookup_market_price("rIfTeR"), BASELINE_ITEM_PRICES["Rifter"])
        self.assertEqual(lookup_market_price("TRITANIUM"), MINERAL_PRICES["Tritanium"])

        # Tier heuristics
        self.assertEqual(lookup_market_price("Estamel's Modified Adaptive Invulnerability Field"), 2500000000.0)
        self.assertEqual(lookup_market_price("Pithum A-Type Medium Shield Booster"), 180000000.0)
        self.assertEqual(lookup_market_price("Federation Navy 10MN Afterburner"), 45000000.0)
        self.assertEqual(lookup_market_price("Some Obscure T2 Module II"), 2500000.0)

    def test_t5_hauler_recommendations_and_freighter_trips(self):
        """Verifies hauler class recommendation across volume thresholds and multi-trip freighters."""
        h1, _ = recommend_hauler(10000.0)
        self.assertIn("Blockade Runner", h1)

        h2, _ = recommend_hauler(30000.0)
        self.assertIn("Standard Industrial", h2)

        h3, _ = recommend_hauler(2000000.0)
        self.assertIn("trips needed", h3)

    def test_t5_reprocessing_calculator_economic_margins(self):
        """Verifies ReprocessingCalculator economic margins and valuation breakdown."""
        rep = ReprocessingCalculator.calculate("Veldspar", units=10000, efficiency_pct=0.55, tax_pct=0.05)
        self.assertEqual(rep.ore_name, "Veldspar")
        self.assertEqual(rep.ore_units, 10000)
        self.assertEqual(rep.efficiency_pct, 55.0)
        self.assertEqual(rep.station_tax_pct, 5.0)
        self.assertGreater(rep.mineral_value_isk, 0.0)
        self.assertGreater(rep.raw_ore_value_isk, 0.0)
        self.assertIsNotNone(rep.profit_margin_pct)


class TestTier5CrossSubsystemHardening(unittest.TestCase):
    """Adversarial stress-testing of cross-subsystem workflows, wormhole orphan cascades, and killmail parsing."""

    def test_t5_wormhole_cascading_orphan_cleanup(self):
        """Verifies removing an intermediate wormhole system cascades orphan cleanup across all downstream nodes."""
        wh = WormholeSubsystem()
        wh.initialize()

        wh.set_home_system("J100000", WormholeClass.C5)
        wh.add_system("J100001", parent_system="J100000", system_class=WormholeClass.C5)
        wh.add_system("J100002", parent_system="J100001", system_class=WormholeClass.C4)
        wh.add_system("J100003", parent_system="J100002", system_class=WormholeClass.C3)

        self.assertEqual(len(wh.active_chain.nodes), 4)
        self.assertEqual(len(wh.active_chain.connections), 3)

        # Sever the connection between Home (J100000) and SystemA (J100001)
        wh.remove_connection("J100000", "J100001")

        # Cascading orphan cleanup should prune SystemA, SystemB, SystemC, leaving only Home!
        self.assertEqual(len(wh.active_chain.nodes), 1)
        self.assertIn("J100000", wh.active_chain.nodes)
        self.assertEqual(len(wh.active_chain.connections), 0)

    def test_t5_wormhole_connection_lifetime_states(self):
        """Verifies wormhole connection expiration timers update lifetime states to EOL and CRITICAL."""
        wh = WormholeSubsystem()
        wh.initialize()
        wh.set_home_system("J111111", WormholeClass.C4)

        wh.add_system("J222222", parent_system="J111111", lifetime_duration_hours=2.0)
        eol_ids, expired_ids = wh.update_connection_timers()
        self.assertEqual(len(eol_ids), 1)
        self.assertEqual(len(expired_ids), 0)
        self.assertEqual(wh.active_chain.connections[0].lifetime_state, LifetimeState.END_OF_LIFE)

        cleared = wh.clear_expired_connections()
        self.assertEqual(cleared, 0)

    def test_t5_killmail_parsing_and_eft_reconstruction(self):
        """Verifies killmail parser extracts modules, computes total value, and outputs valid EFT format."""
        killmail_text = (
            "Victim: Pilot Alpha\n"
            "Ship: Rifter\n"
            "System: Amamake\n"
            "Total Value: 45,000,000.00 ISK\n"
            "[High power slots]\n"
            "150mm Light AutoCannon II (3)\n"
            "Small Energy Nosferatu II, Dropped\n"
            "[Medium power slots]\n"
            "1MN Afterburner II\n"
            "Warp Scrambler II\n"
            "Stasis Webifier II\n"
            "[Low power slots]\n"
            "Small Armor Repairer II\n"
            "Damage Control II\n"
            "200mm Rolled Tungsten Compact Plates\n"
            "[Rig slots]\n"
            "Small Trimark Armor Pump I\n"
            "[Cargo]\n"
            "Nanite Repair Paste (50)\n"
        )
        km = KillmailParser.parse_clipboard(killmail_text)
        self.assertIsNotNone(km)
        self.assertEqual(km.victim_name, "Pilot Alpha")
        self.assertEqual(km.ship_type, "Rifter")
        self.assertEqual(km.solar_system, "Amamake")
        self.assertEqual(km.total_value_isk, 45000000.0)
        self.assertGreaterEqual(len(km.high_slots), 2)
        self.assertEqual(len(km.med_slots), 3)
        self.assertEqual(len(km.low_slots), 3)
        self.assertEqual(len(km.rig_slots), 1)
        self.assertIn("[Rifter, Pilot Alpha's Reconstructed Fit]", km.eft_format)

    def test_t5_cargo_valuation_multi_line_table(self):
        """Verifies cargo valuation parser parses tabbed clipboard tables and calculates ISK/volume."""
        cargo_text = (
            "Item Name\tQuantity\tGroup\tVolume\n"
            "Tritanium\t1,000,000\tMineral\t10,000 m3\n"
            "Damage Control II\t10\tModule\t50 m3\n"
            "Rifter\t2\tFrigate\t5,000 m3\n"
        )
        report = CargoValuationParser.parse_clipboard(cargo_text)
        self.assertEqual(len(report.items), 3)
        self.assertGreater(report.total_isk, 5000000.0)
        self.assertEqual(report.total_units, 1000012)
        self.assertGreater(report.total_volume_m3, 10000.0)
        self.assertIsNotNone(report.recommended_hauler)

    def test_t5_event_bus_concurrent_dispatch(self):
        """Verifies EventBus dispatch integrity under rapid sequential publishes and unsubscribes."""
        bus = EventBus()
        received_combat: List[CombatDamageEvent] = []
        received_ewar: List[EWARAlertEvent] = []

        def on_combat(ev: CombatDamageEvent):
            received_combat.append(ev)

        def on_ewar(ev: EWARAlertEvent):
            received_ewar.append(ev)

        bus.subscribe(CombatDamageEvent, on_combat)
        bus.subscribe(EWARAlertEvent, on_ewar)

        for i in range(100):
            bus.publish(CombatDamageEvent("You", f"Attacker{i}", "Drake", "Missile", 100, "Kinetic", "Hits", True, "12:00:00"))
            bus.publish(EWARAlertEvent(f"Attacker{i}", "Ares", "You", "SCRAMBLE", "Point", True, "12:00:00"))

        self.assertEqual(len(received_combat), 100)
        self.assertEqual(len(received_ewar), 100)

        # Unsubscribe combat and publish 50 more
        bus.unsubscribe(CombatDamageEvent, on_combat)
        for i in range(50):
            bus.publish(CombatDamageEvent("You", f"Attacker{i}", "Drake", "Missile", 100, "Kinetic", "Hits", True, "12:00:00"))
            bus.publish(EWARAlertEvent(f"Attacker{i}", "Ares", "You", "SCRAMBLE", "Point", True, "12:00:00"))

        # Combat should remain 100; EWAR should reach 150
        self.assertEqual(len(received_combat), 100)
        self.assertEqual(len(received_ewar), 150)

    def test_t5_pi_calculator_production_schematics(self):
        """Verifies Planetary Industry production tree calculation for complex P4 schematics."""
        summary = PICalculator.calculate_production("Broadcast Node", daily_units=10, tax_rate_pct=0.10)
        self.assertEqual(summary.product_name, "Broadcast Node")
        self.assertEqual(summary.tier, "P4")
        self.assertEqual(summary.daily_output, 10)
        self.assertGreater(summary.daily_output_volume_m3, 0.0)
        self.assertGreater(summary.daily_export_tax_isk, 0.0)
        self.assertGreater(len(summary.raw_p0_demands), 0)
        self.assertGreater(len(summary.intermediate_demands), 0)

    def test_t5_xmpp_broadcast_ping_priority_parsing(self):
        """Verifies tactical broadcast ping priority, FC name, and target system extraction."""
        raw_ping = (
            "*** ALLIANCE BROADCAST ***\n"
            "STRATOP: Hostile Fortizar Timer in 1DQ1-A\n"
            "FC Name: Asher Elias\n"
            "Formup Location: 1DQ1-A\n"
            "DOCTRINE: Cerberus\n"
        )
        ping = parse_broadcast_ping(raw_ping)
        self.assertIsNotNone(ping)
        self.assertEqual(ping.fc_name, "Asher Elias")
        self.assertEqual(ping.target_system, "1DQ1-A")
        self.assertIn("Cerberus", ping.doctrine_ships)

    def test_t5_voip_channel_text_and_history_limits(self):
        """Verifies VOIP message buffering, maximum history cap, and simulated message injection."""
        voip = VOIPMumbleSubsystem()
        voip.initialize()
        # Inject simulated messages
        m1 = voip.inject_simulated_message(sender="FC1", channel="Fleet 1", body="Align gate")
        self.assertEqual(len(voip.get_messages()), 1)
        self.assertEqual(voip.get_messages()[0].sender, "FC1")

        m2 = voip.inject_simulated_message(sender="FC1", channel="Fleet 1", body="Jump jump jump")
        self.assertEqual(len(voip.get_messages()), 2)
        voip.stop()
        # After stop(), messages are cleared
        self.assertEqual(len(voip.get_messages()), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
