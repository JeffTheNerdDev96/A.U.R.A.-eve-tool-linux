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
Comprehensive Opaque-Box End-to-End (E2E) Test Suite for A.U.R.A. v0.7.1-alpha.3.

Structured across four formal test tiers:
- Tier 1: Feature Coverage (>=5 test cases per feature area across 8 core domains)
- Tier 2: Boundary & Corner Cases (>=5 test cases per feature area)
- Tier 3: Cross-Feature Combinations (Pairwise subsystem interactions)
- Tier 4: Real-World Application Scenarios (Multi-stage end-to-end operational flows)

Adheres strictly to opaque-box methodology: tests interact exclusively via public
APIs, contracts, and DTOs with deterministic derivation from requirements and SDE data.
"""
from __future__ import annotations

import math
import os
import sys
import unittest
from typing import Any, Dict, List, Optional

# Ensure A.U.R.A. Source root is in sys.path
_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
_TOOLS_DIR = os.path.dirname(_TESTS_DIR)
_APP_ROOT = os.path.dirname(_TOOLS_DIR)
if _APP_ROOT not in sys.path:
    sys.path.insert(0, _APP_ROOT)

from core.version import VERSION, __version__, APP_VERSION
from core.event_bus import EventBus
from core.events import BaseEvent, IntelReportEvent
from core.lifecycle import shutdown_application, cleanup_temp_files
from core.eve_data import (
    lookup_ship, lookup_module, SHIP_DATABASE, MODULE_DATABASE,
    validate_fit_module_compatibility,
)
from core.eve_market_data import (
    reprocess_ore, calculate_reprocessing_yield, recommend_hauler,
    lookup_market_price, MINERAL_PRICES, ORE_REPROCESSING_TABLE,
)
from subsystems.intel.monitor import (
    decode_log_bytes, extract_channel_name, detect_log_encoding,
)
from subsystems.intel.parser import IntelParser, IntelRegexParser
from subsystems.intel.location import LocationTracker
from subsystems.intel.models import IntelReport
from subsystems.combat.parser import (
    CombatLogParser, DamageVolley, EWARAction, ShipDestruction, MiningCycle,
)
from subsystems.dscan.parser import DScanParser
from subsystems.dscan.models import DScanAnalysis, DScanSnapshotDiff
from subsystems.map import EveMapGraph, get_eve_map
from subsystems.map.router import MapRouter
from subsystems.map.models import RouteResult, SystemNode
from subsystems.fleet_comp.analyzer import (
    FleetCompAnalyzer, parse_fleet_paste, compare_fleets,
    ROLE_LOGI, ROLE_TACKLE, ROLE_T3C, ROLE_MAINLINE, ROLE_RECON, ROLE_COVERT,
)
from subsystems.fleet_comp.models import FleetCompAnalysis
from subsystems.fitting.parser import FittingParser
from subsystems.fitting.dogma import (
    calculate_total_ehp, calculate_resistances, calculate_mobility,
)
from subsystems.utilities.valuation_parser import (
    CargoValuationParser, ValuationReport, ItemValuation,
)


# ==============================================================================
# TIER 1: FEATURE COVERAGE (8 Feature Areas x >=5 Tests)
# ==============================================================================

class TestTier1FeatureCoverage(unittest.TestCase):
    """
    Tier 1 validates primary functional behaviors across all 8 core feature areas.
    """

    # --------------------------------------------------------------------------
    # Area 1: Chatlog Monitoring & Parsing
    # --------------------------------------------------------------------------

    def test_t1_chatlog_decode_utf8_and_utf16(self) -> None:
        """Verifies incremental byte decoding across UTF-8, UTF-16-LE, and UTF-16-BE."""
        raw_utf8 = b"[ 2026.10.15 12:00:00 ] Scout > Jita clr"
        decoded_utf8 = decode_log_bytes(raw_utf8, "utf-8")
        self.assertEqual(decoded_utf8, "[ 2026.10.15 12:00:00 ] Scout > Jita clr")

        raw_utf16le = "[ 2026.10.15 12:00:00 ] Scout > Jita clr".encode("utf-16-le")
        decoded_utf16le = decode_log_bytes(b"\xff\xfe" + raw_utf16le)
        self.assertEqual(decoded_utf16le, "[ 2026.10.15 12:00:00 ] Scout > Jita clr")
        self.assertNotIn("\x00", decoded_utf16le)

        raw_utf16be = "[ 2026.10.15 12:00:00 ] Scout > Jita clr".encode("utf-16-be")
        decoded_utf16be = decode_log_bytes(b"\xfe\xff" + raw_utf16be)
        self.assertEqual(decoded_utf16be, "[ 2026.10.15 12:00:00 ] Scout > Jita clr")

    def test_t1_chatlog_extract_channel_name(self) -> None:
        """Verifies channel name extraction preserving underscored channel identifiers."""
        self.assertEqual(
            extract_channel_name("Alliance_Intel_20261015_120000.txt"),
            "Alliance_Intel"
        )
        self.assertEqual(
            extract_channel_name("The_Imperium_Fleet_Recon_20261015_143000_123456.txt"),
            "The_Imperium_Fleet_Recon"
        )
        self.assertEqual(
            extract_channel_name("Local_20261015_090000.txt"),
            "Local"
        )

    def test_t1_chatlog_parse_single_line_hostile(self) -> None:
        """Verifies parsing of standard hostile chat intel reports."""
        line = "[ 2026.10.15 12:00:00 ] ScoutPilot > Jita Cynabal +5"
        res = IntelParser.parse_single_line(line, channel_name="TestIntel")
        self.assertIsNotNone(res)
        self.assertEqual(res["system"], "JITA")
        self.assertEqual(res["speaker"], "ScoutPilot")
        self.assertIn("Cynabal", res["ships"])
        self.assertEqual(res["est_count"], 5)
        self.assertFalse(res["is_clear"])

    def test_t1_chatlog_speaker_filtering(self) -> None:
        """Verifies exclusion of EVE System notifications from false hostile alerts."""
        sys_line_1 = "[ 2026.10.15 12:00:00 ] EVE System > Channel changed to Local : Jita"
        self.assertIsNone(IntelParser.parse_single_line(sys_line_1))

        sys_line_2 = "[ 2026.10.15 12:00:00 ] System > Session Started: 2026.10.15"
        self.assertIsNone(IntelParser.parse_single_line(sys_line_2))

        sys_line_3 = "EVE System > MOTD: Welcome to Alliance Intel"
        self.assertIsNone(IntelParser.parse_single_line(sys_line_3))

    def test_t1_chatlog_pilot_count_heuristics(self) -> None:
        """Verifies numerical count heuristics for plus-suffixes, multipliers, and keywords."""
        engine = IntelRegexParser()
        self.assertEqual(engine.extract_pilot_count("Jita +15"), 15)
        self.assertEqual(engine.extract_pilot_count("Jita 8+"), 8)
        self.assertEqual(engine.extract_pilot_count("Jita x6"), 6)
        self.assertEqual(engine.extract_pilot_count("Jita 10 hostiles"), 10)
        self.assertEqual(engine.extract_pilot_count("Jita gang"), 1)

    # --------------------------------------------------------------------------
    # Area 2: Combat Damage & EWAR Parsing
    # --------------------------------------------------------------------------

    def test_t1_combat_incoming_damage_volley(self) -> None:
        """Verifies incoming damage volley parsing from gamelog format."""
        raw = "[ 2026.10.15 12:00:00 ] (combat) 450 to You - Hostile Drake [Drake] - Scourge Heavy Missile - Kinetic - Penetrating"
        event = CombatLogParser.parse_line(raw)
        self.assertIsInstance(event, DamageVolley)
        assert isinstance(event, DamageVolley)
        self.assertEqual(event.amount, 450)
        self.assertTrue(event.is_incoming)
        self.assertEqual(event.target, "You")
        self.assertEqual(event.attacker, "Hostile Drake")
        self.assertEqual(event.attacker_ship, "Drake")
        self.assertEqual(event.damage_type, "Kinetic")
        self.assertEqual(event.quality, "Penetrating")

    def test_t1_combat_outgoing_damage_volley(self) -> None:
        """Verifies outgoing damage volley parsing from gamelog format."""
        raw = "[ 2026.10.15 12:00:01 ] (combat) 620 to Hostile Drake [Drake] - You - 425mm AutoCannon II - Explosive - Wrecking"
        event = CombatLogParser.parse_line(raw)
        self.assertIsInstance(event, DamageVolley)
        assert isinstance(event, DamageVolley)
        self.assertEqual(event.amount, 620)
        self.assertFalse(event.is_incoming)
        self.assertEqual(event.target, "Hostile Drake")
        self.assertEqual(event.attacker, "You")
        self.assertEqual(event.damage_type, "Explosive")
        self.assertEqual(event.quality, "Wrecking")

    def test_t1_combat_ewar_scramble_and_web(self) -> None:
        """Verifies electronic warfare actions for warp scramble and disruption."""
        raw_scramble = "[ 2026.10.15 12:00:02 ] (combat) Warp scramble attempt from Hostile Stiletto [Stiletto] to You!"
        ev_scramble = CombatLogParser.parse_line(raw_scramble)
        self.assertIsInstance(ev_scramble, EWARAction)
        assert isinstance(ev_scramble, EWARAction)
        self.assertEqual(ev_scramble.ewar_type, "SCRAMBLE")
        self.assertEqual(ev_scramble.attacker, "Hostile Stiletto")
        self.assertEqual(ev_scramble.attacker_ship, "Stiletto")
        self.assertEqual(ev_scramble.target, "You")

        raw_web = "[ 2026.10.15 12:00:03 ] (combat) Stasis webifying attempt by Hostile Rapier [Rapier] to You!"
        ev_web = CombatLogParser.parse_line(raw_web)
        self.assertIsInstance(ev_web, EWARAction)
        assert isinstance(ev_web, EWARAction)
        self.assertEqual(ev_web.ewar_type, "WEB")

    def test_t1_combat_ship_destruction(self) -> None:
        """Verifies ship loss detection for player and hostiles."""
        raw_self = "[ 2026.10.15 12:00:04 ] (combat) Your Rifter was destroyed by Hostile Drake!"
        ev_self = CombatLogParser.parse_line(raw_self)
        self.assertIsInstance(ev_self, ShipDestruction)
        assert isinstance(ev_self, ShipDestruction)
        self.assertTrue(ev_self.is_self)
        self.assertEqual(ev_self.victim, "You")
        self.assertEqual(ev_self.ship, "Rifter")

        raw_hostile = "[ 2026.10.15 12:00:05 ] (combat) Hostile Drake's Drake destroyed!"
        ev_hostile = CombatLogParser.parse_line(raw_hostile)
        self.assertIsInstance(ev_hostile, ShipDestruction)
        assert isinstance(ev_hostile, ShipDestruction)
        self.assertFalse(ev_hostile.is_self)
        self.assertEqual(ev_hostile.ship, "Drake")

    def test_t1_combat_mining_cycle(self) -> None:
        """Verifies parsing of mining cycles and volume calculation."""
        raw = "[ 2026.10.15 12:00:06 ] (mining) You mined 1,200 units of Veldspar."
        ev = CombatLogParser.parse_line(raw)
        self.assertIsInstance(ev, MiningCycle)
        assert isinstance(ev, MiningCycle)
        self.assertEqual(ev.ore_name, "Veldspar")
        self.assertEqual(ev.units, 1200)
        self.assertAlmostEqual(ev.volume_m3, 120.0, places=2)  # 1200 * 0.1 m3

    # --------------------------------------------------------------------------
    # Area 3: D-Scan Aggregation
    # --------------------------------------------------------------------------

    def test_t1_dscan_hull_aggregation(self) -> None:
        """Verifies vessel counting and grouping from clipboard paste."""
        paste = "Sabre\t-\t-\t12 km\nSabre\t-\t-\t15 km\nLoki\t-\t-\t35 km"
        analysis = DScanParser.parse_dscan(paste)
        self.assertEqual(analysis.total_ships, 3)
        self.assertEqual(analysis.ship_counts.get("Sabre"), 2)
        self.assertEqual(analysis.ship_counts.get("Loki"), 1)

    def test_t1_dscan_class_summaries(self) -> None:
        """Verifies grouping of vessels into tactical hull classes."""
        paste = "Sabre\t-\t-\t12 km\nFlycatcher\t-\t-\t15 km\nCerberus\t-\t-\t45 km"
        analysis = DScanParser.parse_dscan(paste)
        self.assertEqual(analysis.class_counts.get("Interdictor"), 2)
        self.assertEqual(analysis.class_counts.get("Heavy Assault Cruiser"), 1)
        summaries = {s.ship_class: s for s in analysis.class_summaries}
        self.assertIn("Interdictor", summaries)
        self.assertIn("Sabre", summaries["Interdictor"].breakdown_str)

    def test_t1_dscan_range_brackets(self) -> None:
        """Verifies distance categorization across point, grid, and off-grid brackets."""
        paste = (
            "Sabre\t-\t-\t15 km\n"      # Point range (<= 20 km)
            "Cerberus\t-\t-\t65 km\n"   # Grid range (20 - 150 km)
            "Rorqual\t-\t-\t4.5 AU\n"   # Off-grid (> 150 km / AU)
        )
        analysis = DScanParser.parse_dscan(paste)
        self.assertGreaterEqual(analysis.range_brackets["Point Range (<= 20 km)"], 1)
        self.assertGreaterEqual(analysis.range_brackets["Grid Range (20 - 150 km)"], 1)
        self.assertGreaterEqual(analysis.range_brackets["Off-Grid / Warping (> 150 km / AU)"], 1)

    def test_t1_dscan_quantity_multipliers(self) -> None:
        """Verifies explicit prefix and suffix multiplier parsing."""
        paste = "5x Megathron\nCerberus x3\n10 Tempest"
        analysis = DScanParser.parse_dscan(paste)
        self.assertEqual(analysis.ship_counts.get("Megathron"), 5)
        self.assertEqual(analysis.ship_counts.get("Cerberus"), 3)
        self.assertEqual(analysis.ship_counts.get("Tempest"), 10)
        self.assertEqual(analysis.total_ships, 18)

    def test_t1_dscan_snapshot_diff(self) -> None:
        """Verifies delta detection between two sequential D-Scan snapshots."""
        a1 = DScanParser.parse_dscan("Sabre\t-\t-\t12 km\nLoki\t-\t-\t35 km")
        a2 = DScanParser.parse_dscan("Sabre\t-\t-\t12 km\nLoki\t-\t-\t35 km\nBroadsword\t-\t-\t18 km")
        diff = DScanParser.diff_snapshots(a2, a1)
        self.assertIsInstance(diff, DScanSnapshotDiff)
        self.assertEqual(diff.delta_total, 1)
        self.assertIn("Broadsword", diff.added_ships)

    # --------------------------------------------------------------------------
    # Area 4: SDE & Module Lookup
    # --------------------------------------------------------------------------

    def test_t1_sde_ship_lookup_canonical(self) -> None:
        """Verifies exact and case-insensitive ship profile lookup."""
        ship_exact = lookup_ship("Rifter")
        self.assertIsNotNone(ship_exact)
        self.assertEqual(ship_exact["canonical_name"], "Rifter")
        self.assertEqual(ship_exact["class"], "Frigate")

        ship_case = lookup_ship("rifter")
        self.assertIsNotNone(ship_case)
        self.assertEqual(ship_case["canonical_name"], "Rifter")

    def test_t1_sde_module_lookup_canonical(self) -> None:
        """Verifies canonical module attribute retrieval."""
        mod = lookup_module("1600mm Steel Plates II")
        self.assertIsNotNone(mod)
        self.assertEqual(mod["slot"], "Low")
        self.assertIn("Armor", mod.get("category", ""))

    def test_t1_sde_module_fuzzy_fallback(self) -> None:
        """Verifies base-name fallback matching for module variations."""
        mod = lookup_module("Warp Disruptor II")
        self.assertIsNotNone(mod)
        self.assertEqual(mod["slot"], "Mid")

    def test_t1_sde_ship_slot_layout(self) -> None:
        """Verifies slot and hardpoint attribute presence across ship profiles."""
        drake = lookup_ship("Drake")
        self.assertIsNotNone(drake)
        self.assertGreaterEqual(drake["high_slots"], 6)
        self.assertGreaterEqual(drake["mid_slots"], 6)
        self.assertGreaterEqual(drake["low_slots"], 4)
        self.assertGreaterEqual(drake["rig_slots"], 3)

    def test_t1_sde_ship_tactical_dossier(self) -> None:
        """Verifies pre-rendered tactical dossiers are populated with counter-play data."""
        dramiel = lookup_ship("Dramiel")
        self.assertIsNotNone(dramiel)
        dossier = dramiel.get("pre_rendered_dossier", "")
        self.assertIn("Dramiel", dossier)
        self.assertIn("Pirate Interceptor", dossier)
        self.assertIn("Tactical Counter-Play", dossier)

    # --------------------------------------------------------------------------
    # Area 5: Ore Reprocessing
    # --------------------------------------------------------------------------

    def test_t1_ore_reprocess_base_veldspar(self) -> None:
        """Verifies 100% efficiency refining yield for standard Veldspar."""
        minerals = reprocess_ore("Veldspar", 1.0)
        self.assertIn("Tritanium", minerals)
        self.assertEqual(minerals["Tritanium"], 415)

    def test_t1_ore_reprocess_efficiency_scaling(self) -> None:
        """Verifies fractional refining yield calculation under facility efficiency."""
        minerals = reprocess_ore("Veldspar", 0.50)
        expected = math.floor(415 * 0.50)
        self.assertEqual(minerals["Tritanium"], expected)

    def test_t1_ore_reprocess_tax_deduction(self) -> None:
        """Verifies net mineral output after accounting for station reprocessing tax."""
        batch = calculate_reprocessing_yield("Veldspar", 1000, efficiency_pct=0.50, tax_pct=0.10)
        # effective_mult = 0.50 * (1 - 0.10) = 0.45; batches = 1000 / 100 = 10
        expected = math.floor(415 * 10 * 0.45)
        self.assertEqual(batch["Tritanium"], expected)

    def test_t1_ore_multi_mineral_ore(self) -> None:
        """Verifies multi-mineral refining for composite ores (Scordite)."""
        yields = reprocess_ore("Scordite", 1.0)
        self.assertEqual(yields["Tritanium"], 346)
        self.assertEqual(yields["Pyerite"], 173)

    def test_t1_ore_hauler_recommendation(self) -> None:
        """Verifies hauler recommendations based on aggregate m3 volume."""
        hauler_ind, cap_ind = recommend_hauler(25_000.0)
        self.assertIn("Industrial", hauler_ind)
        self.assertGreaterEqual(cap_ind, 25_000)

        hauler_freight, cap_freight = recommend_hauler(500_000.0)
        self.assertIn("Freighter", hauler_freight)
        self.assertGreaterEqual(cap_freight, 500_000)

    # --------------------------------------------------------------------------
    # Area 6: Map Routing & BFS
    # --------------------------------------------------------------------------

    def test_t1_map_system_resolution(self) -> None:
        """Verifies resolution of solar systems by name and integer ID."""
        eve_map = get_eve_map()
        jita = eve_map.resolve_system_name("Jita")
        self.assertIsNotNone(jita)
        self.assertEqual(int(jita["id"]), 30000142)

        jita_by_id = eve_map.resolve_system_id(30000142)
        self.assertIsNotNone(jita_by_id)
        self.assertEqual(jita_by_id["name"], "Jita")

    def test_t1_map_shortest_path_bfs(self) -> None:
        """Verifies BFS shortest route computation between adjacent systems."""
        router = MapRouter()
        route = router.calculate_route("Jita", "Perimeter")
        self.assertIsNotNone(route)
        self.assertEqual(route.total_jumps, 1)
        self.assertEqual(route.path, ["Jita", "Perimeter"])

    def test_t1_map_system_avoidance(self) -> None:
        """Verifies avoidance routing when specified systems are blacklisted."""
        router = MapRouter()
        direct_route = router.calculate_route("Jita", "Urlen")
        self.assertIsNotNone(direct_route)

        avoid_route = router.calculate_route("Jita", "Urlen", avoid_systems=["Perimeter"])
        self.assertIsNotNone(avoid_route)
        self.assertNotIn("Perimeter", avoid_route.path)
        self.assertGreater(avoid_route.total_jumps, direct_route.total_jumps)

    def test_t1_map_jump_distance(self) -> None:
        """Verifies hop distance calculation between known systems."""
        eve_map = get_eve_map()
        dist = eve_map.jump_distance(30000142, 30000144)  # Jita to Perimeter
        self.assertEqual(dist, 1)
        dist_self = eve_map.jump_distance(30000142, 30000142)
        self.assertEqual(dist_self, 0)

    def test_t1_map_neighborhood_systems_within(self) -> None:
        """Verifies N-hop stargate neighborhood expansion."""
        eve_map = get_eve_map()
        neighbors = eve_map.systems_within(30000142, 1)
        self.assertIn(30000142, neighbors)  # Origin included at dist 0
        self.assertEqual(neighbors[30000142], 0)
        self.assertGreater(len(neighbors), 1)

    # --------------------------------------------------------------------------
    # Area 7: Fleet Composition
    # --------------------------------------------------------------------------

    def test_t1_fleet_role_classification(self) -> None:
        """Verifies automatic classification of hulls into canonical fleet roles."""
        analyzer = FleetCompAnalyzer()
        analysis = analyzer.analyze_fleet({
            "Guardian": 3,
            "Sabre": 2,
            "Loki": 4,
            "Megathron": 10,
            "Falcon": 2,
            "Manticore": 2,
        })
        self.assertEqual(analysis.role_counts[ROLE_LOGI], 3)
        self.assertEqual(analysis.role_counts[ROLE_TACKLE], 2)
        self.assertEqual(analysis.role_counts[ROLE_T3C], 4)
        self.assertEqual(analysis.role_counts[ROLE_MAINLINE], 10)
        self.assertEqual(analysis.role_counts[ROLE_RECON], 2)
        self.assertEqual(analysis.role_counts[ROLE_COVERT], 2)

    def test_t1_fleet_threat_detection(self) -> None:
        """Verifies identification of high-priority interdiction and EWAR threats."""
        analyzer = FleetCompAnalyzer()
        analysis = analyzer.analyze_fleet({"Sabre": 2, "Curse": 1})
        threat_text = " ".join(analysis.primary_threats)
        self.assertIn("Interdiction", threat_text)
        self.assertIn("T2 Recon EWAR", threat_text)

    def test_t1_fleet_counter_recommendations(self) -> None:
        """Verifies tactical doctrine counters for fleets with active logistics."""
        analyzer = FleetCompAnalyzer()
        analysis = analyzer.analyze_fleet({"Guardian": 2, "Megathron": 5})
        counter_text = " ".join(analysis.counter_recommendations)
        self.assertIn("Logistics", counter_text)

    def test_t1_fleet_engagement_safety_score(self) -> None:
        """Verifies engagement safety score determination (FAVORABLE, CAUTION, DISENGAGE)."""
        analyzer = FleetCompAnalyzer()
        fav = analyzer.analyze_fleet({"Rifter": 2})
        self.assertEqual(fav.engagement_safety_score, "FAVORABLE")

        disengage = analyzer.analyze_fleet({"Guardian": 3, "Curse": 3, "Megathron": 12})
        self.assertEqual(disengage.engagement_safety_score, "DISENGAGE")

    def test_t1_fleet_matchup_assessment(self) -> None:
        """Verifies friendly vs hostile fleet comparative assessment."""
        analyzer = FleetCompAnalyzer()
        friendly = "10x Megathron\n3x Guardian"
        enemy = "3x Rifter"
        res = analyzer.assess_fleet_matchup(friendly, enemy)
        self.assertEqual(res["assessment"], "Advantage")
        self.assertGreater(res["friendly_total"], res["enemy_total"])

    # --------------------------------------------------------------------------
    # Area 8: Lifecycle & Shutdown
    # --------------------------------------------------------------------------

    def test_t1_lifecycle_event_bus_pub_sub(self) -> None:
        """Verifies decoupled typed event publish, subscribe, and dispatch."""
        bus = EventBus()
        received: List[BaseEvent] = []

        def handler(ev: BaseEvent) -> None:
            received.append(ev)

        bus.subscribe(IntelReportEvent, handler)
        test_event = IntelReportEvent(
            system="Jita",
            reporter="Scout",
            threat_level="HOSTILE",
            clean_msg="Hostiles in system"
        )
        bus._dispatch_to_subscribers(test_event)
        self.assertEqual(len(received), 1)
        self.assertEqual(received[0], test_event)

    def test_t1_lifecycle_event_bus_unsubscribe(self) -> None:
        """Verifies subscriber deregistration drops callbacks cleanly."""
        bus = EventBus()
        received: List[BaseEvent] = []

        def handler(ev: BaseEvent) -> None:
            received.append(ev)

        bus.subscribe(IntelReportEvent, handler)
        bus.unsubscribe(IntelReportEvent, handler)
        test_event = IntelReportEvent(system="Jita", reporter="Scout")
        bus._dispatch_to_subscribers(test_event)
        self.assertEqual(len(received), 0)

    def test_t1_lifecycle_event_bus_clear(self) -> None:
        """Verifies clearing subscribers wipes all internal callback registries."""
        bus = EventBus()
        bus.subscribe(IntelReportEvent, lambda ev: None)
        self.assertGreater(len(bus._subscribers), 0)
        bus.clear()
        self.assertEqual(len(bus._subscribers), 0)

    def test_t1_lifecycle_timer_cleanup(self) -> None:
        """Verifies stopping timers on application window shutdown."""
        class MockTimer:
            def __init__(self):
                self.stopped = False
            def stop(self):
                self.stopped = True
            def isActive(self):
                return not self.stopped

        class MockTab:
            def __init__(self):
                self._timer = MockTimer()
                self._prune_timer = MockTimer()
                self.poll_timer = MockTimer()

        class MockWindow:
            def __init__(self):
                self.idle_timer = MockTimer()
                self._intel_expire_timer = MockTimer()
                self.combat_tab = MockTab()
                self.map_tab = MockTab()
                self.anokis_tab = MockTab()
                self._shutdown_done = False

        win = MockWindow()
        shutdown_application(win)
        self.assertTrue(win.idle_timer.stopped)
        self.assertTrue(win._intel_expire_timer.stopped)
        self.assertTrue(win.combat_tab._timer.stopped)
        self.assertTrue(win.map_tab._prune_timer.stopped)
        self.assertTrue(win.anokis_tab.poll_timer.stopped)

    def test_t1_lifecycle_subsystem_shutdown_ordering(self) -> None:
        """Verifies ordered shutdown method execution on all registered subsystems."""
        stopped: List[str] = []

        class MockSubsystem:
            def __init__(self, name: str):
                self.name = name
            def stop(self):
                stopped.append(self.name)

        class MockWindow:
            def __init__(self):
                self.intel_subsystem = MockSubsystem("intel")
                self.combat_subsystem = MockSubsystem("combat")
                self.map_subsystem = MockSubsystem("map")
                self.dscan_subsystem = MockSubsystem("dscan")
                self.ai_subsystem = MockSubsystem("ai")
                self._shutdown_done = False

        win = MockWindow()
        shutdown_application(win)
        self.assertIn("intel", stopped)
        self.assertIn("combat", stopped)
        self.assertIn("map", stopped)
        self.assertIn("dscan", stopped)


# ==============================================================================
# TIER 2: BOUNDARY & CORNER CASES (8 Feature Areas x >=5 Tests)
# ==============================================================================

class TestTier2BoundaryCases(unittest.TestCase):
    """
    Tier 2 stresses edge conditions, Unicode anomalies, byte fragmentations,
    negative values, and extreme inputs.
    """

    # --------------------------------------------------------------------------
    # Area 1: Chatlog Boundaries
    # --------------------------------------------------------------------------

    def test_t2_chatlog_empty_and_whitespace(self) -> None:
        """Verifies empty strings and whitespace-only lines return None without crashing."""
        self.assertEqual(decode_log_bytes(b""), "")
        self.assertIsNone(IntelParser.parse_single_line(""))
        self.assertIsNone(IntelParser.parse_single_line("   \t   \r\n"))
        self.assertIsNone(IntelParser.parse_single_line("\ufeff\u200b"))

    def test_t2_chatlog_odd_byte_utf16(self) -> None:
        """Verifies odd-length UTF-16 byte streams decode cleanly without crashing."""
        raw_odd = "Hello EVE".encode("utf-16-le") + b"\x58"  # 19 bytes
        decoded = decode_log_bytes(raw_odd, "utf-16-le")
        self.assertEqual(decoded, "Hello EVE")

    def test_t2_chatlog_bom_variants(self) -> None:
        """Verifies correct stripping of UTF-16-LE, UTF-16-BE, and UTF-8-SIG BOM markers."""
        bom_utf16le = b"\xff\xfe" + "Jita clear".encode("utf-16-le")
        self.assertEqual(decode_log_bytes(bom_utf16le), "Jita clear")

        bom_utf16be = b"\xfe\xff" + "Jita clear".encode("utf-16-be")
        self.assertEqual(decode_log_bytes(bom_utf16be), "Jita clear")

        bom_utf8sig = b"\xef\xbb\xbf" + "Jita clear".encode("utf-8")
        self.assertEqual(decode_log_bytes(bom_utf8sig), "Jita clear")

    def test_t2_chatlog_nul_pollution(self) -> None:
        """Verifies embedded NUL byte pollution is completely purged in UTF-16 and UTF-8."""
        s = "[ 2026.10.15 ] Scout > Jita clear"
        decoded = decode_log_bytes(s.encode("utf-16-le"))
        self.assertNotIn("\x00", decoded)
        self.assertIn("Jita clear", decoded)

        decoded_utf8 = decode_log_bytes(b"[ 2026.10.15 ] Scout\x00 > Jita clear\x00", encoding="utf-8")
        self.assertNotIn("\x00", decoded_utf8)
        self.assertIn("Jita clear", decoded_utf8)

    def test_t2_chatlog_extreme_length(self) -> None:
        """Verifies oversized lines (up to 5000 chars) are clamped to 1024 without memory exhaustion."""
        long_line = "[ 2026.10.15 12:00:00 ] Scout > Jita " + ("Cynabal " * 600)
        res = IntelParser.parse_single_line(long_line)
        self.assertIsNotNone(res)
        self.assertEqual(res["system"], "JITA")
        self.assertLessEqual(len(res["clean_msg"]), 1024)

    # --------------------------------------------------------------------------
    # Area 2: Combat Boundaries
    # --------------------------------------------------------------------------

    def test_t2_combat_hyphenated_pilot_names(self) -> None:
        """Verifies pilot names containing hyphens are not corrupted by hyphen splitting."""
        raw = "[ 2026.10.15 12:00:00 ] (combat) 350 to You - Captain-Jack-Sparrow - Heavy Missile - Kinetic - Penetrating"
        event = CombatLogParser.parse_line(raw)
        self.assertIsInstance(event, DamageVolley)
        assert isinstance(event, DamageVolley)
        self.assertEqual(event.attacker, "Captain-Jack-Sparrow")

    def test_t2_combat_hyphenated_weapon_names(self) -> None:
        """Verifies weapon names containing hyphens are preserved intact."""
        raw = "[ 2026.10.15 12:00:00 ] (combat) 200 to You - Hostile - 250mm-Railgun-II - Kinetic - Hits"
        event = CombatLogParser.parse_line(raw)
        self.assertIsInstance(event, DamageVolley)
        assert isinstance(event, DamageVolley)
        self.assertEqual(event.weapon, "250mm-Railgun-II")

    def test_t2_combat_zero_damage_volley(self) -> None:
        """Verifies zero-damage volleys (e.g. 100% glancing or invulnerable) are recorded."""
        raw = "[ 2026.10.15 12:00:00 ] (combat) 0 to You - Hostile Drake - Heavy Missile - Kinetic - Glancing"
        event = CombatLogParser.parse_line(raw)
        self.assertIsInstance(event, DamageVolley)
        assert isinstance(event, DamageVolley)
        self.assertEqual(event.amount, 0)

    def test_t2_combat_malformed_timestamps(self) -> None:
        """Verifies fallback timestamp parsing for corrupted or non-standard date strings."""
        raw = "[ CORRUPTED_TIMESTAMP ] (combat) 150 to You - Hostile - Laser - EM - Hits"
        # Should return None if timestamp pattern doesn't match
        event = CombatLogParser.parse_line(raw)
        self.assertIsNone(event)

    def test_t2_combat_html_pollution(self) -> None:
        """Verifies stripping of nested and malformed HTML/XML tags from combat lines."""
        raw = "[ 2026.10.15 12:00:00 ] (combat) <color=0xff00ff00>500</color> to <a href=showinfo:123>You</a> - <font size=10>Hostile</font> - Railgun - Kinetic - Hits"
        event = CombatLogParser.parse_line(raw)
        self.assertIsInstance(event, DamageVolley)
        assert isinstance(event, DamageVolley)
        self.assertEqual(event.amount, 500)
        self.assertEqual(event.target, "You")
        self.assertEqual(event.attacker, "Hostile")

    # --------------------------------------------------------------------------
    # Area 3: D-Scan Boundaries
    # --------------------------------------------------------------------------

    def test_t2_dscan_empty_and_spaces(self) -> None:
        """Verifies empty or whitespace-only D-Scan pastes return clean empty analysis."""
        a1 = DScanParser.parse_dscan("")
        self.assertEqual(a1.total_ships, 0)
        self.assertEqual(len(a1.class_summaries), 0)

        a2 = DScanParser.parse_dscan("   \n\t\n  \r\n")
        self.assertEqual(a2.total_ships, 0)

    def test_t2_dscan_extreme_quantities(self) -> None:
        """Verifies large fleet multipliers (e.g. 999x) are parsed safely."""
        paste = "999x Rifter\t-\t-\t10 km"
        analysis = DScanParser.parse_dscan(paste)
        self.assertEqual(analysis.total_ships, 999)
        self.assertEqual(analysis.ship_counts["Rifter"], 999)

    def test_t2_dscan_unknown_ship_hulls(self) -> None:
        """Verifies unlisted hulls or celestial structures do not trigger crashes."""
        paste = "NonExistentVessel999\t-\t-\t10 km\nCustomCitadel\t-\t-\t5 AU"
        analysis = DScanParser.parse_dscan(paste)
        self.assertEqual(analysis.total_ships, 0)

    def test_t2_dscan_irregular_delimiters(self) -> None:
        """Verifies parsing across mixed rows, tabs, and comma-separated tokens."""
        paste = "Rifter, Merlin, Tristan\nMegathron\t-\t-\t15 km\nDramiel"
        analysis = DScanParser.parse_dscan(paste)
        self.assertGreaterEqual(analysis.total_ships, 5)
        self.assertIn("Rifter", analysis.ship_counts)
        self.assertIn("Merlin", analysis.ship_counts)

    def test_t2_dscan_distance_units(self) -> None:
        """Verifies distance parsing across AU, km, m, and dash formats."""
        paste = (
            "Sabre\t-\t-\t14.2 AU\n"
            "Loki\t-\t-\t125,000 km\n"
            "Dramiel\t-\t-\t500 m\n"
            "Rifter\t-\t-\t-\n"
        )
        analysis = DScanParser.parse_dscan(paste)
        self.assertEqual(analysis.total_ships, 4)

    # --------------------------------------------------------------------------
    # Area 4: SDE Boundaries
    # --------------------------------------------------------------------------

    def test_t2_sde_whitespace_only_module_lookup(self) -> None:
        """Verifies whitespace-only queries to lookup_module return None immediately."""
        self.assertIsNone(lookup_module("   "))
        self.assertIsNone(lookup_module("\t\n  "))
        self.assertIsNone(lookup_module(""))

    def test_t2_sde_empty_ship_lookup(self) -> None:
        """Verifies empty and whitespace queries to lookup_ship return None."""
        self.assertIsNone(lookup_ship(""))
        self.assertIsNone(lookup_ship("   "))

    def test_t2_sde_punctuation_heavy_queries(self) -> None:
        """Verifies punctuation-only queries return None without regex errors."""
        self.assertIsNone(lookup_ship("!@#$%^&*()_+{}[]:;\"'<>?,./"))
        self.assertIsNone(lookup_module("!@#$%^&*()_+{}[]:;\"'<>?,./"))

    def test_t2_sde_case_folding_integrity(self) -> None:
        """Verifies lookup integrity across mixed-case, lowercase, and uppercase inputs."""
        self.assertIsNotNone(lookup_ship("rIfTeR"))
        self.assertIsNotNone(lookup_ship("RIFTER"))
        self.assertIsNotNone(lookup_module("1600MM STEEL PLATES II"))

    def test_t2_sde_nonexistent_item_lookup(self) -> None:
        """Verifies nonexistent items return None gracefully."""
        self.assertIsNone(lookup_ship("FakeDeathStar9000"))
        self.assertIsNone(lookup_module("HyperMatterDisruptorOmega"))

    # --------------------------------------------------------------------------
    # Area 5: Ore Reprocessing Boundaries
    # --------------------------------------------------------------------------

    def test_t2_ore_enhanced_compressed_variants(self) -> None:
        """Verifies enhanced compressed ores match specific enhanced entries rather than base."""
        # Concentrated Veldspar base yield is 436, base Veldspar is 415
        yield_conc = reprocess_ore("Compressed Concentrated Veldspar", 1.0)
        self.assertEqual(yield_conc["Tritanium"], 436)

        # Dense Veldspar base yield is 457
        yield_dense = reprocess_ore("Compressed Dense Veldspar", 1.0)
        self.assertEqual(yield_dense["Tritanium"], 457)

    def test_t2_ore_zero_and_negative_quantities(self) -> None:
        """Verifies zero and negative batch quantities produce empty yields."""
        self.assertEqual(calculate_reprocessing_yield("Veldspar", 0), {})
        self.assertEqual(calculate_reprocessing_yield("Veldspar", -100), {})

    def test_t2_ore_zero_and_over_efficiency(self) -> None:
        """Verifies 0% efficiency yields 0 and over-efficiency is clamped to 1.0."""
        self.assertEqual(reprocess_ore("Veldspar", 0.0), {})
        over_yield = reprocess_ore("Veldspar", 1.5)
        self.assertEqual(over_yield["Tritanium"], 415)

    def test_t2_ore_100_percent_tax(self) -> None:
        """Verifies 100% tax rate completely eliminates net yield."""
        net = calculate_reprocessing_yield("Veldspar", 1000, efficiency_pct=0.55, tax_pct=1.0)
        self.assertEqual(net, {})

    def test_t2_ore_unknown_ore_name(self) -> None:
        """Verifies unrecognized ore names return empty dictionaries."""
        self.assertEqual(reprocess_ore("KryptoniteOre", 1.0), {})
        self.assertEqual(reprocess_ore("", 1.0), {})

    # --------------------------------------------------------------------------
    # Area 6: Map Routing Boundaries
    # --------------------------------------------------------------------------

    def test_t2_map_negative_channel_id(self) -> None:
        """Verifies LocationTracker correctly handles negative solar system channel IDs."""
        tracker = LocationTracker()
        res = tracker.parse_line("Channel ID: -30000142")
        self.assertIsNotNone(res)
        self.assertEqual(res["system"], "Jita")
        self.assertEqual(res["system_id"], 30000142)

    def test_t2_map_multi_word_systems(self) -> None:
        """Verifies resolution of multi-word solar systems (e.g. New Caldari, Old Man Star)."""
        line1 = "[ 12:00:00 ] Scout > New Caldari Cynabal +2"
        res1 = IntelParser.parse_single_line(line1)
        self.assertIsNotNone(res1)
        self.assertEqual(res1["system"], "NEW CALDARI")

        line2 = "[ 12:00:00 ] Scout > Old Man Star Loki clr"
        res2 = IntelParser.parse_single_line(line2)
        self.assertIsNotNone(res2)
        self.assertEqual(res2["system"], "OLD MAN STAR")

    def test_t2_map_max_node_bfs_limit(self) -> None:
        """Verifies capped neighborhood BFS stops traversal at max_nodes threshold."""
        eve_map = get_eve_map()
        capped, total = eve_map.systems_within_capped(30000142, 10, max_nodes=25)
        self.assertLessEqual(len(capped), 25)
        self.assertGreaterEqual(total, len(capped))

    def test_t2_map_route_to_self(self) -> None:
        """Verifies route calculation when origin equals destination."""
        router = MapRouter()
        route = router.calculate_route("Jita", "Jita")
        self.assertIsNotNone(route)
        self.assertEqual(route.total_jumps, 0)
        self.assertEqual(route.path, ["Jita"])

    def test_t2_map_unreachable_system(self) -> None:
        """Verifies route calculation returns None for disconnected systems."""
        router = MapRouter()
        # Wormhole system IDs or invalid names are unreachable via stargates
        route = router.calculate_route("Jita", "NonExistentSystem999")
        self.assertIsNone(route)

    # --------------------------------------------------------------------------
    # Area 7: Fleet Composition Boundaries
    # --------------------------------------------------------------------------

    def test_t2_fleet_empty_paste(self) -> None:
        """Verifies empty paste handling in FleetCompAnalyzer."""
        analyzer = FleetCompAnalyzer()
        analysis = analyzer.analyze_dscan_text("")
        self.assertEqual(analysis.total_ships, 0)
        self.assertEqual(analysis.engagement_safety_score, "FAVORABLE")

    def test_t2_fleet_all_unknown_hulls(self) -> None:
        """Verifies fleet analyzer ignores unknown objects without miscounting."""
        analyzer = FleetCompAnalyzer()
        analysis = analyzer.analyze_dscan_text("UnknownHullA\nUnknownHullB")
        self.assertEqual(analysis.total_ships, 0)

    def test_t2_fleet_massive_single_hull_stack(self) -> None:
        """Verifies massive hull stack triggers DISENGAGE safety score."""
        analyzer = FleetCompAnalyzer()
        analysis = analyzer.analyze_dscan_text("100x Megathron")
        self.assertEqual(analysis.total_ships, 100)
        self.assertEqual(analysis.role_counts[ROLE_MAINLINE], 100)
        self.assertEqual(analysis.engagement_safety_score, "DISENGAGE")

    def test_t2_fleet_tie_matchup(self) -> None:
        """Verifies symmetric fleet matchups return Even assessment."""
        analyzer = FleetCompAnalyzer()
        res = analyzer.assess_fleet_matchup("5x Drake", "5x Drake")
        self.assertEqual(res["assessment"], "Even")
        self.assertEqual(res["friendly_total"], res["enemy_total"])

    def test_t2_fleet_overview_column_parsing(self) -> None:
        """Verifies overview tab-separated table rows extract ship types cleanly."""
        line = "Hostile_Drake\tDrake\t12 km\t100 m/s"
        parsed = parse_fleet_paste(line)
        self.assertEqual(parsed["total_ships"], 1)
        self.assertIn("Drake", parsed["ship_counts"])

    # --------------------------------------------------------------------------
    # Area 8: Lifecycle Boundaries
    # --------------------------------------------------------------------------

    def test_t2_lifecycle_shutdown_none_window(self) -> None:
        """Verifies shutdown_application executes safely when passed None."""
        shutdown_application(None)

    def test_t2_lifecycle_shutdown_idempotent(self) -> None:
        """Verifies repeated shutdown calls are idempotent when _shutdown_done is True."""
        class MockWindow:
            def __init__(self):
                self._shutdown_done = True
                self.closed_count = 0
            def close(self):
                self.closed_count += 1

        win = MockWindow()
        shutdown_application(win)
        self.assertEqual(win.closed_count, 0)

    def test_t2_lifecycle_inactive_timers(self) -> None:
        """Verifies timers that are already inactive do not cause errors on shutdown."""
        class MockTimer:
            def isActive(self):
                return False
            def stop(self):
                raise RuntimeError("Should not be called if inactive")

        class MockTab:
            def __init__(self):
                self._timer = MockTimer()

        class MockWindow:
            def __init__(self):
                self.combat_tab = MockTab()
                self._shutdown_done = False

        win = MockWindow()
        shutdown_application(win)

    def test_t2_lifecycle_unsubscribe_unregistered(self) -> None:
        """Verifies unsubscribing an unregistered handler is a safe no-op."""
        bus = EventBus()
        bus.unsubscribe(IntelReportEvent, lambda ev: None)

    def test_t2_lifecycle_cleanup_temp_nonexistent(self) -> None:
        """Verifies temp-file cleanup handles nonexistent directories without crashing."""
        cleanup_temp_files(purge_bytecode=False)


# ==============================================================================
# TIER 3: CROSS-FEATURE COMBINATIONS (Pairwise Subsystem Integrations)
# ==============================================================================

class TestTier3CrossFeatureCombinations(unittest.TestCase):
    """
    Tier 3 validates data flow across module boundaries:
    - Intel -> Map BFS -> Alert dispatch
    - Combat log -> EWAR -> EventBus
    - EFT fit -> Dogma EHP -> Cargo valuation
    - D-Scan -> Fleet comp -> Doctrine counters
    - Mining gamelog -> Reprocessing -> Market appraisal
    - Map router -> SDE ship profile -> Travel mobility
    - LocationTracker -> Map neighborhood -> Threat radius
    """

    def test_t3_intel_to_map_bfs_jump_filter(self) -> None:
        """Cross-Feature: Intel report parsed -> Stargate jump distance computed."""
        intel_line = "[ 2026.10.15 12:00:00 ] Scout > Perimeter Drake +3"
        report_dict = IntelParser.parse_single_line(intel_line)
        self.assertIsNotNone(report_dict)

        eve_map = get_eve_map()
        target_sys = eve_map.resolve_system_name(report_dict["system"])
        self.assertIsNotNone(target_sys)

        jita_id = 30000142
        jump_dist = eve_map.jump_distance(jita_id, target_sys["id"])
        self.assertEqual(jump_dist, 1)

        # Qualify threat as immediate neighbor (<= 1 jump)
        is_immediate_threat = (jump_dist is not None and jump_dist <= 1)
        self.assertTrue(is_immediate_threat)

    def test_t3_combat_ewar_to_threat_event(self) -> None:
        """Cross-Feature: Combat log parser extracts EWAR -> EventBus dispatches alert."""
        raw_combat = "[ 2026.10.15 12:00:00 ] (combat) Warp scramble attempt from Hostile Keres [Keres] to You!"
        event = CombatLogParser.parse_line(raw_combat)
        self.assertIsInstance(event, EWARAction)
        assert isinstance(event, EWARAction)

        bus = EventBus()
        dispatched_alerts: List[IntelReportEvent] = []

        bus.subscribe(IntelReportEvent, lambda ev: dispatched_alerts.append(ev))

        # Bridge EWARAction to high-priority alert
        alert = IntelReportEvent(
            system="CurrentSystem",
            reporter=event.attacker,
            threat_level="HOSTILE_EWAR",
            clean_msg=f"{event.ewar_type} by {event.attacker} [{event.attacker_ship}]"
        )
        bus._dispatch_to_subscribers(alert)

        self.assertEqual(len(dispatched_alerts), 1)
        self.assertEqual(dispatched_alerts[0].threat_level, "HOSTILE_EWAR")
        self.assertIn("SCRAMBLE", dispatched_alerts[0].clean_msg)

    def test_t3_eft_fit_to_dogma_to_cargo_valuation(self) -> None:
        """Cross-Feature: EFT fitting parsed -> Dogma EHP calculated -> Cargo valued."""
        eft_text = (
            "[Drake, Standard Heavy Missile]\n"
            "Ballistic Control System II\n"
            "Ballistic Control System II\n"
            "Shield Power Relay II\n"
            "Damage Control II\n\n"
            "Large Shield Extender II\n"
            "Large Shield Extender II\n"
            "10MN Afterburner II\n"
            "Multispectrum Shield Hardener II\n"
            "EM Shield Amplifier II\n"
            "Warp Scrambler II\n\n"
            "Heavy Missile Launcher II\n"
            "Heavy Missile Launcher II\n"
            "Heavy Missile Launcher II\n"
            "Heavy Missile Launcher II\n"
            "Heavy Missile Launcher II\n"
            "Heavy Missile Launcher II\n\n"
            "Medium Core Defense Field Purger I\n"
            "Medium Core Defense Field Purger I\n"
            "Medium Core Defense Field Purger I\n\n"
            "Scourge Heavy Missile x1000\n"
        )
        fit = FittingParser.parse(eft_text)
        self.assertEqual(fit["hull_name"], "Drake")
        self.assertEqual(len(fit["high_slots"]), 6)
        self.assertEqual(len(fit["mid_slots"]), 6)
        self.assertEqual(len(fit["low_slots"]), 4)

        # Dogma EHP calculation
        base_shield = {"em": 0.0, "thermal": 0.20, "kinetic": 0.40, "explosive": 0.50}
        mods = [{"bonus": 0.25, "stacking_penalized": True, "layer": "shield"}]
        res = calculate_resistances(base_shield, mods, layer="shield")

        layers = {
            "shield": (5250.0, res),
            "armor": (2600.0, {"em": 0.50, "thermal": 0.45, "kinetic": 0.25, "explosive": 0.10}),
            "hull": (3250.0, {"em": 0.33, "thermal": 0.33, "kinetic": 0.33, "explosive": 0.33}),
        }
        omni_ehp, lowest_ehp = calculate_total_ehp(layers)
        self.assertGreater(omni_ehp, 15_000.0)

        # Inventory appraisal of ammunition in cargo
        cargo_text = "Scourge Heavy Missile\t1,000\tMissile\t100 m3"
        val = CargoValuationParser.parse_clipboard(cargo_text)
        self.assertEqual(val.total_units, 1000)
        self.assertGreater(val.total_isk, 0.0)

    def test_t3_dscan_to_fleet_comp_counters(self) -> None:
        """Cross-Feature: D-Scan raw paste -> Fleet comp breakdown -> Counter tactics."""
        dscan_paste = (
            "Scimitar\t-\t-\t25 km\n"
            "Scimitar\t-\t-\t28 km\n"
            "Huginn\t-\t-\t45 km\n"
            "Muninn\t-\t-\t40 km\n"
            "Muninn\t-\t-\t42 km\n"
            "Muninn\t-\t-\t43 km\n"
        )
        dscan_analysis = DScanParser.parse_dscan(dscan_paste)
        self.assertEqual(dscan_analysis.total_ships, 6)

        fleet_analyzer = FleetCompAnalyzer()
        fleet_analysis = fleet_analyzer.analyze_fleet(dscan_analysis.ship_counts)
        self.assertEqual(fleet_analysis.role_counts[ROLE_LOGI], 2)
        self.assertEqual(fleet_analysis.role_counts[ROLE_RECON], 1)
        self.assertEqual(fleet_analysis.role_counts[ROLE_MAINLINE], 3)

        # Verify doctrine counters target logistics and recons
        recs = " ".join(fleet_analysis.counter_recommendations)
        self.assertIn("Logistics", recs)
        self.assertIn("Recons", recs)

    def test_t3_mining_combat_to_reprocessing(self) -> None:
        """Cross-Feature: Mining cycle parsed -> Refining calculated -> Mineral valuation."""
        log_line = "[ 2026.10.15 12:00:00 ] (mining) You mined 10,000 units of Concentrated Veldspar."
        mining_ev = CombatLogParser.parse_line(log_line)
        self.assertIsInstance(mining_ev, MiningCycle)
        assert isinstance(mining_ev, MiningCycle)

        # Reprocess batch: 10,000 units = 100 batches of 436 Tritanium
        minerals = calculate_reprocessing_yield(
            mining_ev.ore_name,
            mining_ev.units,
            efficiency_pct=0.55,
            tax_pct=0.05
        )
        self.assertIn("Tritanium", minerals)
        trit_count = minerals["Tritanium"]

        # Market valuation of refined minerals
        isk_value = trit_count * MINERAL_PRICES["Tritanium"]
        self.assertGreater(isk_value, 50_000.0)

    def test_t3_map_router_to_ship_warp_mobility(self) -> None:
        """Cross-Feature: Stargate path generated -> Ship mobility evaluated -> Travel time."""
        router = MapRouter()
        route = router.calculate_route("Jita", "New Caldari")
        self.assertIsNotNone(route)

        dramiel_profile = lookup_ship("Dramiel")
        self.assertIsNotNone(dramiel_profile)

        # Dramiel base mobility: mass 950,000 kg, agility 3.1
        mobility = calculate_mobility(
            base_speed=480.0,
            mass=950_000.0,
            agility=3.1,
            modules=[],
        )
        align_sec = mobility["align_time"]
        self.assertLess(align_sec, 6.0)

        # Projected transit time = jumps * (align + gate cloak + warp estimate)
        estimated_transit_sec = route.total_jumps * (align_sec + 12.0)
        self.assertGreater(estimated_transit_sec, 0.0)

    def test_t3_location_tracking_to_neighborhood_intel(self) -> None:
        """Cross-Feature: Capsuleer location change -> Neighborhood query -> Proximity alert."""
        tracker = LocationTracker()
        loc_event = tracker.parse_line("Connecting to \"Jita\"")
        self.assertIsNotNone(loc_event)
        self.assertEqual(loc_event["system"], "Jita")

        eve_map = get_eve_map()
        neighborhood = eve_map.systems_within(loc_event["system_id"], 2)

        # Incoming intel report for neighboring Perimeter (1 jump)
        intel_report = IntelParser.parse_single_line("[ 12:00:00 ] Scout > Perimeter Drake +2")
        self.assertIsNotNone(intel_report)
        rep_sys = eve_map.resolve_system_name(intel_report["system"])
        self.assertIsNotNone(rep_sys)

        # Verify reported system is inside capsuleer's 2-hop tactical bubble
        is_in_bubble = int(rep_sys["id"]) in neighborhood
        self.assertTrue(is_in_bubble)


# ==============================================================================
# TIER 4: REAL-WORLD APPLICATION SCENARIOS (End-to-End Operational Flows)
# ==============================================================================

class TestTier4RealWorldScenarios(unittest.TestCase):
    """
    Tier 4 validates multi-stage operational flows simulating live EVE Online combat,
    scouting, industry, and fleet management scenarios.
    """

    def test_t4_fleet_combat_skirmish_replay(self) -> None:
        """
        Scenario 1: Full Fleet Combat Skirmish Replay
        - Step A: D-Scan initial hostile contact (3x Cerberus, Sabre, Scimitar)
        - Step B: Fleet composition assessment flags interdiction threat
        - Step C: Combat log streaming receives incoming missile damage
        - Step D: Hostile interdictor applies warp scramble
        - Step E: Friendly outgoing damage focuses down the interdictor
        - Step F: Interdictor destruction logged
        - Step G: Wreck loot inventory clipboard parsed and valued
        """
        # Step A: Initial D-Scan detection
        scan_paste = (
            "3x Cerberus\t-\t-\t45 km\n"
            "Sabre\t-\t-\t12 km\n"
            "Scimitar\t-\t-\t30 km\n"
        )
        dscan = DScanParser.parse_dscan(scan_paste)
        self.assertEqual(dscan.total_ships, 5)

        # Step B: Fleet composition analysis
        analyzer = FleetCompAnalyzer()
        fleet_eval = analyzer.analyze_fleet(dscan.ship_counts)
        self.assertEqual(fleet_eval.role_counts[ROLE_TACKLE], 1)
        self.assertIn("Interdiction Threat", " ".join(fleet_eval.primary_threats))

        # Step C: Incoming damage volley
        incoming_raw = "[ 2026.10.15 12:01:05 ] (combat) 480 to You - Hostile Cerberus [Cerberus] - Scourge Heavy Missile - Kinetic - Penetrating"
        dmg_in = CombatLogParser.parse_line(incoming_raw)
        self.assertIsInstance(dmg_in, DamageVolley)
        assert isinstance(dmg_in, DamageVolley)
        self.assertTrue(dmg_in.is_incoming)

        # Step D: Hostile tackle debuff
        tackle_raw = "[ 2026.10.15 12:01:08 ] (combat) Warp scramble attempt from Hostile Sabre [Sabre] to You!"
        ewar_event = CombatLogParser.parse_line(tackle_raw)
        self.assertIsInstance(ewar_event, EWARAction)
        assert isinstance(ewar_event, EWARAction)
        self.assertEqual(ewar_event.ewar_type, "SCRAMBLE")

        # Step E: Friendly outgoing counter-volley
        outgoing_raw = "[ 2026.10.15 12:01:12 ] (combat) 1150 to Hostile Sabre [Sabre] - You - 425mm AutoCannon II - Explosive - Wrecking"
        dmg_out = CombatLogParser.parse_line(outgoing_raw)
        self.assertIsInstance(dmg_out, DamageVolley)
        assert isinstance(dmg_out, DamageVolley)
        self.assertFalse(dmg_out.is_incoming)

        # Step F: Hostile destruction
        kill_raw = "[ 2026.10.15 12:01:15 ] (combat) Hostile Sabre's Sabre destroyed!"
        kill_event = CombatLogParser.parse_line(kill_raw)
        self.assertIsInstance(kill_event, ShipDestruction)
        assert isinstance(kill_event, ShipDestruction)
        self.assertFalse(kill_event.is_self)
        self.assertEqual(kill_event.ship, "Sabre")

        # Step G: Wreck loot appraisal
        wreck_loot = (
            "Warp Disruptor II\t1\tModule\t5.0 m3\n"
            "Interdiction Sphere Launcher I\t1\tModule\t10.0 m3\n"
            "Warp Disrupt Probe\t40\tAmmo\t2.0 m3\n"
        )
        appraisal = CargoValuationParser.parse_clipboard(wreck_loot)
        self.assertEqual(appraisal.total_units, 42)
        self.assertGreater(appraisal.total_isk, 1_000_000.0)

    def test_t4_roaming_scout_recon_flow(self) -> None:
        """
        Scenario 2: Roaming Scout Reconnaissance Flow
        - Step A: Scout spots gate camp in Tama with bubbles and cyno
        - Step B: IntelParser parses report, extracts system, bubble, and cyno flags
        - Step C: Scout jumps through stargates; LocationTracker updates current system
        - Step D: Navigation router computes safe transit path avoiding the Tama camp
        - Step E: EventBus publishes tactical alert to active UI listeners
        """
        # Step A & B: Intel ingestion
        raw_intel = "[ 2026.10.15 13:00:00 ] RoamingScout > Tama camp bubble lit cyno +10"
        intel_dto = IntelRegexParser().parse_line(raw_intel)
        self.assertIsNotNone(intel_dto)
        self.assertEqual(intel_dto.system_name, "TAMA")
        self.assertTrue(intel_dto.has_bubble)
        self.assertTrue(intel_dto.has_cyno)
        self.assertIn(intel_dto.threat_level, ("HIGH", "CRITICAL", "RED"))

        # Step C: Location tracking
        loc_tracker = LocationTracker()
        new_loc = loc_tracker.parse_line("Jumping from Jita to Perimeter")
        self.assertIsNotNone(new_loc)
        self.assertEqual(new_loc["system"], "Perimeter")

        # Step D: Safe route calculation avoiding Tama camp
        router = MapRouter()
        safe_route = router.calculate_route("Perimeter", "Nourvukaiken", avoid_systems=["Tama"])
        self.assertIsNotNone(safe_route)
        self.assertNotIn("Tama", safe_route.path)

        # Step E: EventBus alert dispatch
        event_bus = EventBus()
        received_alerts: List[IntelReportEvent] = []
        event_bus.subscribe(IntelReportEvent, lambda ev: received_alerts.append(ev))

        event_bus._dispatch_to_subscribers(IntelReportEvent(
            system=intel_dto.system_name,
            reporter=intel_dto.reporter,
            threat_level=intel_dto.threat_level,
            clean_msg="Avoid Tama! Gate camp with active bubble and cyno."
        ))
        self.assertEqual(len(received_alerts), 1)
        self.assertIn(received_alerts[0].threat_level, ("HIGH", "CRITICAL", "RED"))

    def test_t4_mining_expedition_operations(self) -> None:
        """
        Scenario 3: Mining Expedition Operations
        - Step A: Stream of 4 mining cycles ingested across Pyroxeres and Veldspar
        - Step B: Aggregation of harvested ore volumes
        - Step C: High-efficiency refining calculation with taxes
        - Step D: Market valuation of refined minerals
        - Step E: Hauler logistics sizing for transport
        """
        gamelog_lines = [
            "[ 2026.10.15 14:00:00 ] (mining) You mined 2,500 units of Pyroxeres.",
            "[ 2026.10.15 14:03:00 ] (mining) You mined 2,500 units of Pyroxeres.",
            "[ 2026.10.15 14:06:00 ] (mining) You mined 10,000 units of Veldspar.",
            "[ 2026.10.15 14:09:00 ] (mining) You mined 10,000 units of Veldspar.",
        ]
        total_vol = 0.0
        total_ores: Dict[str, int] = {}

        for line in gamelog_lines:
            ev = CombatLogParser.parse_line(line)
            self.assertIsInstance(ev, MiningCycle)
            assert isinstance(ev, MiningCycle)
            total_vol += ev.volume_m3
            total_ores[ev.ore_name] = total_ores.get(ev.ore_name, 0) + ev.units

        self.assertEqual(total_ores["Pyroxeres"], 5000)
        self.assertEqual(total_ores["Veldspar"], 20000)
        self.assertGreater(total_vol, 3000.0)

        # Step C: Refining yields (55% yield, 5% tax)
        refined_minerals: Dict[str, int] = {}
        for ore_name, qty in total_ores.items():
            min_yield = calculate_reprocessing_yield(ore_name, qty, efficiency_pct=0.55, tax_pct=0.05)
            for m, count in min_yield.items():
                refined_minerals[m] = refined_minerals.get(m, 0) + count

        self.assertIn("Tritanium", refined_minerals)
        self.assertIn("Mexallon", refined_minerals)

        # Step D: Market valuation
        total_isk = sum(count * MINERAL_PRICES.get(m, 0.0) for m, count in refined_minerals.items())
        self.assertGreater(total_isk, 100_000.0)

        # Step E: Hauler recommendation
        hauler, cap = recommend_hauler(total_vol)
        self.assertGreaterEqual(cap, total_vol)

    def test_t4_tactical_fit_audit_and_matchup(self) -> None:
        """
        Scenario 4: Tactical Fitting Audit & Fleet Matchup
        - Step A: Parse EFT fit containing dual-tank modules
        - Step B: Compatibility engine detects critical dual-tank warning
        - Step C: Corrected pure shield fit parsed and Dogma EHP calculated
        - Step D: Fleet composition matchup evaluated against hostile wolfpack
        """
        # Step A: Flawed dual-tank fit
        dual_tank_eft = (
            "[Drake, Dual Tank Flaw]\n"
            "1600mm Steel Plates II\n"
            "Damage Control II\n\n"
            "Large Shield Extender II\n"
            "10MN Afterburner II\n\n"
            "Heavy Missile Launcher II\n"
        )
        parsed_flawed = FittingParser.parse(dual_tank_eft)
        warnings = validate_fit_module_compatibility("Drake", parsed_flawed)
        self.assertTrue(any("Dual-tank detected" in w for w in warnings))

        # Step C: Corrected pure shield Drake fit
        corrected_eft = (
            "[Drake, Pure Shield Tank]\n"
            "Ballistic Control System II\n"
            "Ballistic Control System II\n"
            "Damage Control II\n\n"
            "Large Shield Extender II\n"
            "Large Shield Extender II\n"
            "Multispectrum Shield Hardener II\n"
            "10MN Afterburner II\n\n"
            "Heavy Missile Launcher II\n"
        )
        parsed_pure = FittingParser.parse(corrected_eft)
        pure_warnings = validate_fit_module_compatibility("Drake", parsed_pure)
        self.assertFalse(any("Dual-tank detected" in w for w in pure_warnings))

        # Dogma EHP check
        res = calculate_resistances({"em": 0.0, "thermal": 0.20, "kinetic": 0.40, "explosive": 0.50}, [{"bonus": 0.30, "layer": "shield"}], layer="shield")
        layers = {"shield": (5250.0, res), "armor": (2600.0, {"em": 0.50, "thermal": 0.45, "kinetic": 0.25, "explosive": 0.10}), "hull": (3250.0, {"em": 0.33, "thermal": 0.33, "kinetic": 0.33, "explosive": 0.33})}
        omni_ehp, lowest_ehp = calculate_total_ehp(layers)
        self.assertGreater(omni_ehp, 15_000)

        # Step D: Matchup evaluation: 5x Drake squad vs 8x Rifter wolfpack
        friendly_comp = "5x Drake"
        hostile_comp = "8x Rifter"
        matchup = FleetCompAnalyzer().assess_fleet_matchup(friendly_comp, hostile_comp)
        self.assertIsNotNone(matchup)
        self.assertEqual(matchup["friendly_total"], 5)
        self.assertEqual(matchup["enemy_total"], 8)


# ==============================================================================
# ENTRY POINT
# ==============================================================================

if __name__ == "__main__":
    unittest.main(verbosity=2)
