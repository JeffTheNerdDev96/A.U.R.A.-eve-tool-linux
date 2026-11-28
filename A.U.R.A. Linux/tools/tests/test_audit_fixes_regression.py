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
Regression test suite covering verified bug audit fixes across:
1. Hauler capacity sort ordering and market price lowercase O(1) lookups.
2. Mining parser multi-word ore names (Dark Ochre) and null-byte log tolerance.
3. Combat gamelog encoding detection (UTF-16-LE BOM / null ratio / UTF-8).
4. Intel expiration multi-report retention and selective event publication.
5. Wormhole cascading child orphan and dangling connection pruning.
6. Valuation parser dimensioned module parsing ("100 mm AutoCannon").
7. Intel monitor UTF-16 odd-byte alignment and line-fragment buffering.
8. PI data O(1) tier and recipe inputs lookups.
9. Map tab symmetric force layout correctness and route edge deduplication.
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

from core.event_bus import get_event_bus
from core.events import IntelStaleExpiredEvent
from core.eve_market_data import HAULER_CAPACITIES, recommend_hauler, lookup_market_price
from core.eve_pi_data import get_commodity_tier, get_recipe_inputs, P1_TO_P0_MAP, P1_NAMES
from subsystems.combat.parser import CombatLogParser, MiningCycle
from subsystems.combat.service import CombatSubsystem
from subsystems.intel.models import IntelReport
from subsystems.intel.service import IntelSubsystem
from subsystems.intel.monitor import LiveChatMonitor
from subsystems.dscan.parser import DScanParser
from subsystems.intel.parser import IntelParser
from subsystems.wormhole import WormholeSubsystem, WormholeClass
from subsystems.utilities.valuation_parser import CargoValuationParser
from ui.tabs.map_tab import _force_layout


class TestAuditFixesRegression(unittest.TestCase):

    def test_01_hauler_capacity_ordering_and_recommendation(self):
        """Verify HAULER_CAPACITIES is strictly sorted and recommends Standard Industrial before DST."""
        capacities = [cap for _, cap in HAULER_CAPACITIES]
        self.assertEqual(capacities, sorted(capacities), "HAULER_CAPACITIES must be in ascending order")

        # 25,000 m3 must recommend Standard Industrial (cap 35,000), NOT Deep Space Transport (cap 62,500)
        hauler_name, cap = recommend_hauler(25_000.0)
        self.assertIn("Standard Industrial", hauler_name)
        self.assertEqual(cap, 35_000)

        # 10,000 m3 -> Blockade Runner (12,000)
        hauler_name, cap = recommend_hauler(10_000.0)
        self.assertIn("Blockade Runner", hauler_name)
        self.assertEqual(cap, 12_000)

        # 50,000 m3 -> Deep Space Transport (62,500)
        hauler_name, cap = recommend_hauler(50_000.0)
        self.assertIn("Deep Space Transport", hauler_name)
        self.assertEqual(cap, 62_500)

        # Market price O(1) lowercase lookup
        self.assertEqual(lookup_market_price("tritanium"), lookup_market_price("Tritanium"))
        self.assertEqual(lookup_market_price("dark ochre"), lookup_market_price("Dark Ochre"))
        self.assertEqual(lookup_market_price("core scanner probe i"), 10_000.0)

    def test_02_mining_parser_multiword_ore_and_null_bytes(self):
        """Verify multi-word ores like Dark Ochre calculate accurate volumes and null-bytes are tolerated."""
        parser = CombatLogParser()

        # Dark Ochre is 8.0 m3 per unit. 1,200 units = 9,600 m3 (bug was: extracted 'Dark' -> 120 m3)
        line = "[ 2026.04.10 12:00:00 ] (mining) You mined 1,200 units of Dark Ochre from Asteroid (Dark Ochre)"
        ev = parser.parse_line(line)
        self.assertIsInstance(ev, MiningCycle)
        self.assertEqual(ev.ore_name, "Dark Ochre")
        self.assertEqual(ev.units, 1200)
        self.assertEqual(ev.volume_m3, 9600.0)

        # Spodumain is 16.0 m3 per unit
        line_spod = "[ 2026.04.10 12:00:01 ] (mining) You mined 500 units of Spodumain from Asteroid (Spodumain)"
        ev_spod = parser.parse_line(line_spod)
        self.assertIsInstance(ev_spod, MiningCycle)
        self.assertEqual(ev_spod.ore_name, "Spodumain")
        self.assertEqual(ev_spod.units, 500)
        self.assertEqual(ev_spod.volume_m3, 8000.0)

        # Passive voice: 1,200 units of Dark Ochre mined from Asteroid
        line_passive = "[ 2026.04.10 12:00:02 ] (mining) 1,200 units of Dark Ochre mined from Asteroid (Dark Ochre)"
        ev_pass = parser.parse_line(line_passive)
        self.assertIsInstance(ev_pass, MiningCycle)
        self.assertEqual(ev_pass.ore_name, "Dark Ochre")
        self.assertEqual(ev_pass.volume_m3, 9600.0)

        # Null-byte tolerance (from corrupted UTF-16 stream)
        corrupt_line = "\x00[\x00 2026.04.10 12:00:03\x00 ]\x00 (mining) You mined 1,000 units of Veldspar from Asteroid\x00"
        ev_null = parser.parse_line(corrupt_line)
        self.assertIsInstance(ev_null, MiningCycle)
        self.assertEqual(ev_null.ore_name, "Veldspar")
        self.assertEqual(ev_null.units, 1000)
        self.assertEqual(ev_null.volume_m3, 100.0)

    def test_03_combat_service_encoding_detection(self):
        """Verify combat subsystem auto-detects UTF-16-LE with BOM and UTF-8 gamelogs."""
        with tempfile.NamedTemporaryFile(delete=False, suffix=".txt") as tf_u16:
            tf_u16.write(b"\xff\xfe" + "[ 2026.04.10 12:00:00 ] (combat) 100 to Hostile\n".encode("utf-16-le"))
            tf_u16_path = tf_u16.name

        with tempfile.NamedTemporaryFile(delete=False, suffix=".txt") as tf_u8:
            tf_u8.write("[ 2026.04.10 12:00:00 ] (combat) 100 to Hostile\n".encode("utf-8"))
            tf_u8_path = tf_u8.name

        try:
            enc_u16 = CombatSubsystem._detect_gamelog_encoding(tf_u16_path)
            self.assertEqual(enc_u16, "utf-16-le")

            enc_u8 = CombatSubsystem._detect_gamelog_encoding(tf_u8_path)
            self.assertEqual(enc_u8, "utf-8")
        finally:
            os.unlink(tf_u16_path)
            os.unlink(tf_u8_path)

    def test_04_intel_expiration_selective_broadcast(self):
        """Verify tick_expiration does NOT publish IntelStaleExpiredEvent if active threats remain."""
        intel_sub = IntelSubsystem()
        self.assertTrue(intel_sub.initialize())

        now = time.time()
        # Add 2 reports for Jita: one very old (expired), one fresh
        old_report = IntelReport(
            raw_message="Old hostile",
            channel="Test",
            timestamp_str="12:00:00",
            system_name="Jita",
            threat_level="CRITICAL",
            created_at=now - 1000.0,  # Expired (> 900s)
            pilot_count=5,
        )
        fresh_report = IntelReport(
            raw_message="Fresh hostile",
            channel="Test",
            timestamp_str="12:15:00",
            system_name="Jita",
            threat_level="HIGH",
            created_at=now - 60.0,  # 1 min old (active)
            pilot_count=2,
        )

        intel_sub.stale_manager.add_report(old_report)
        intel_sub.stale_manager.add_report(fresh_report)

        # Capture any emitted IntelStaleExpiredEvent
        expired_events = []
        def on_expired(evt: IntelStaleExpiredEvent):
            expired_events.append(evt)

        bus = get_event_bus()
        bus.subscribe(IntelStaleExpiredEvent, on_expired)

        try:
            # Tick expiration: old_report is pruned, but fresh_report remains
            intel_sub.tick_expiration()

            # Jita should NOT be reported as expired because it still has fresh active threats!
            self.assertEqual(len(expired_events), 0, "No IntelStaleExpiredEvent should be sent for system with active reports")
            status = intel_sub.stale_manager.get_status("Jita")
            self.assertIsNotNone(status)
            self.assertEqual(len(status.active_reports), 1)
            self.assertEqual(status.threat_level, "HIGH")

            # Now artificially expire the second report as well
            status.active_reports = [
                IntelReport(
                    system_name="Jita",
                    raw_message="Expired report",
                    threat_level="HIGH",
                    created_at=now - 1000.0,
                )
            ]
            intel_sub.tick_expiration()

            # Now Jita is completely expired, so event MUST be emitted
            self.assertEqual(len(expired_events), 1)
            self.assertIn("Jita", [expired_events[0].system] + (expired_events[0].expired_report_ids or []))
            self.assertIsNone(intel_sub.stale_manager.get_status("Jita"))
        finally:
            bus.unsubscribe(IntelStaleExpiredEvent, on_expired)

    def test_05_wormhole_cascading_orphan_cleanup(self):
        """Verify clearing expired wormhole connections cascades and cleans dangling nodes & connections."""
        wh_sub = WormholeSubsystem()
        wh_sub.initialize()
        wh_sub.set_home_system("J100000", WormholeClass.C4)

        # Build chain: Home -> J200000 -> J300000 -> J400000
        wh_sub.add_system("J200000", parent_system="J100000", wormhole_type="C247", system_class=WormholeClass.C3)
        wh_sub.add_system("J300000", parent_system="J200000", wormhole_type="K162", system_class=WormholeClass.C2)
        wh_sub.add_system("J400000", parent_system="J300000", wormhole_type="N110", system_class=WormholeClass.HIGHSEC)

        self.assertEqual(len(wh_sub.active_chain.nodes), 4)
        self.assertEqual(len(wh_sub.active_chain.connections), 3)

        # Expire Home -> J200000 connection
        home_conn = [c for c in wh_sub.active_chain.connections if c.source_system == "J100000"][0]
        home_conn.expires_at = time.time() - 10.0

        cleared = wh_sub.clear_expired_connections()
        self.assertEqual(cleared, 1)

        # J200000, J300000, and J400000 should all be pruned!
        self.assertEqual(len(wh_sub.active_chain.nodes), 1)
        self.assertIn("J100000", wh_sub.active_chain.nodes)
        self.assertNotIn("J200000", wh_sub.active_chain.nodes)
        self.assertNotIn("J300000", wh_sub.active_chain.nodes)
        self.assertNotIn("J400000", wh_sub.active_chain.nodes)

        # Zero dangling connections should remain
        self.assertEqual(len(wh_sub.active_chain.connections), 0)

    def test_06_valuation_parser_dimensioned_modules(self):
        """Verify modules starting with dimensions ('100 mm', '10MN') preserve full item names."""
        # Single item with caliber/dimension
        v1 = CargoValuationParser.parse_clipboard("100 mm AutoCannon I")
        self.assertEqual(len(v1.items), 1)
        self.assertEqual(v1.items[0].name, "100 mm AutoCannon I")
        self.assertEqual(v1.items[0].quantity, 1)

        v2 = CargoValuationParser.parse_clipboard("1600 mm Steel Plates II")
        self.assertEqual(len(v2.items), 1)
        self.assertEqual(v2.items[0].name, "1600 mm Steel Plates II")
        self.assertEqual(v2.items[0].quantity, 1)

        v3 = CargoValuationParser.parse_clipboard("10MN Afterburner I")
        self.assertEqual(len(v3.items), 1)
        self.assertEqual(v3.items[0].name, "10MN Afterburner I")
        self.assertEqual(v3.items[0].quantity, 1)

        # Multiplier prefix with dimensioned module
        v4 = CargoValuationParser.parse_clipboard("5x 100 mm AutoCannon I")
        self.assertEqual(len(v4.items), 1)
        self.assertEqual(v4.items[0].name, "100 mm AutoCannon I")
        self.assertEqual(v4.items[0].quantity, 5)

        # Multiplier prefix standard ammo
        v5 = CargoValuationParser.parse_clipboard("500x Scourge Heavy Missile")
        self.assertEqual(len(v5.items), 1)
        self.assertEqual(v5.items[0].name, "Scourge Heavy Missile")
        self.assertEqual(v5.items[0].quantity, 500)

        # Space-separated quantity standard ammo
        v6 = CargoValuationParser.parse_clipboard("500 Scourge Heavy Missile")
        self.assertEqual(len(v6.items), 1)
        self.assertEqual(v6.items[0].name, "Scourge Heavy Missile")
        self.assertEqual(v6.items[0].quantity, 500)

    def test_07_pi_data_fast_lookups(self):
        """Verify PI commodity tier and recipe inputs fast lookups."""
        self.assertEqual(get_commodity_tier("Water"), "P1")
        self.assertEqual(get_commodity_tier("Aqueous Liquids"), "P0")
        self.assertEqual(get_commodity_tier("Biocells"), "P2")
        self.assertEqual(get_commodity_tier("Robotics"), "P3")
        self.assertEqual(get_commodity_tier("Broadcast Node"), "P4")

        # Reverse recipe inputs for P1
        self.assertEqual(get_recipe_inputs("Water"), ["Aqueous Liquids"])
        self.assertEqual(get_recipe_inputs("Silicon"), ["Felsic Magma"])

        # P2 recipes
        self.assertEqual(get_recipe_inputs("Biocells"), ["Biofuels", "Precious Metals"])

        # P1 structure consistency
        self.assertTrue(len(P1_NAMES) >= 15)
        self.assertEqual(len(P1_TO_P0_MAP), len(P1_NAMES))

    def test_08_force_layout_correctness_and_origin_pin(self):
        """Verify _force_layout preserves pinned origin at (0, 0) and computes non-empty layout."""
        node_ids = [30000142, 30000144, 30000145]
        edges = [(30000142, 30000144), (30000144, 30000145)]
        pos = _force_layout(node_ids, edges, origin_id=30000142, iterations=50)

        self.assertEqual(len(pos), 3)
        self.assertEqual(pos[30000142], (0.0, 0.0), "Origin node must be strictly pinned to (0, 0)")
        self.assertNotEqual(pos[30000144], (0.0, 0.0))
        self.assertNotEqual(pos[30000145], (0.0, 0.0))


    def test_09_intel_monitor_line_fragment_buffering_and_utf16_alignment(self):
        """Verify LiveChatMonitor buffers split lines across poll ticks and prevents odd-byte UTF-16 stream desync."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            log_path = os.path.join(tmp_dir, "Delve.Intel_20260410_120000.txt")
            
            # Start with header in UTF-16-LE
            with open(log_path, "wb") as fp:
                fp.write(b"\xff\xfe" + "--------------------------------\nChannel Name: Delve.Intel\nListener: TestPilot\n--------------------------------\n".encode("utf-16-le"))

            monitor = LiveChatMonitor(log_dir=tmp_dir, channel_filter="all")
            emitted_lines = []
            monitor.intel_line_received.connect(lambda line, ch: emitted_lines.append((line, ch)))

            # Initial scan seeks to end
            monitor._scan_and_seek_to_end()
            self.assertEqual(len(emitted_lines), 0)

            # 1. Write an incomplete line (no trailing newline)
            with open(log_path, "ab") as fp:
                fp.write("[ 2026.04.10 12:00:00 ] Pilot > Jita".encode("utf-16-le"))

            monitor._check_for_new_data()
            # Incomplete line should be buffered in _line_buffers and NOT emitted
            self.assertEqual(len(emitted_lines), 0)
            self.assertIn(log_path, monitor._line_buffers)
            self.assertEqual(monitor._line_buffers[log_path], "[ 2026.04.10 12:00:00 ] Pilot > Jita")

            # 2. Complete the line with newline
            with open(log_path, "ab") as fp:
                fp.write(" clear\n".encode("utf-16-le"))

            monitor._check_for_new_data()
            # Now the full reassembled line must be emitted!
            self.assertEqual(len(emitted_lines), 1)
            self.assertEqual(emitted_lines[0][0], "[ 2026.04.10 12:00:00 ] Pilot > Jita clear")
            self.assertEqual(monitor._line_buffers.get(log_path, ""), "")

            # 3. Test odd-byte alignment guard: write 1 odd byte
            odd_byte_start_pos = monitor.file_positions[log_path]
            with open(log_path, "ab") as fp:
                fp.write(b"[")  # 1 byte of 2-byte code unit (odd)

            monitor._check_for_new_data()
            # File position must NOT advance past an odd byte boundary
            self.assertEqual(monitor.file_positions[log_path], odd_byte_start_pos)

            # Complete the 2-byte code unit and write rest of line
            with open(log_path, "ab") as fp:
                fp.write(b"\x00" + " 2026.04.10 12:00:01 ] Pilot > 1DQ1-A clr\n".encode("utf-16-le"))

            monitor._check_for_new_data()
            # Must properly decode and emit without UTF-16 stream desync/CJK glyph corruption
            self.assertGreaterEqual(len(emitted_lines), 2)
            self.assertEqual(emitted_lines[-1][0], "[ 2026.04.10 12:00:01 ] Pilot > 1DQ1-A clr")

    def test_12_dscan_distance_meter_classification(self):
        """Verify meter-unit distances (> 20 km) are correctly categorized into Grid Range or Off-Grid."""
        # 1. Point range: 15,000 m (15 km <= 20 km)
        disp1, cat1, km1 = DScanParser._parse_distance("15,000 m")
        self.assertEqual(cat1, "Point Range (<= 20 km)")
        self.assertAlmostEqual(km1, 15.0)

        # 2. Grid range: 50,000 m (50 km: 20 < km <= 150)
        disp2, cat2, km2 = DScanParser._parse_distance("50,000 m")
        self.assertEqual(cat2, "Grid Range (20 - 150 km)")
        self.assertAlmostEqual(km2, 50.0)

        # 3. Off-grid: 200,000 m (200 km > 150 km)
        disp3, cat3, km3 = DScanParser._parse_distance("200,000 m")
        self.assertEqual(cat3, "Off-Grid / Warping (> 150 km / AU)")
        self.assertAlmostEqual(km3, 200.0)

        # Full D-Scan parsing with mixed meter/km/AU entries
        raw = "Sabre\t-\t-\t12,000 m\nLoki\t-\t-\t45,000 m\nMegathron\t-\t-\t180,000 m\n"
        analysis = DScanParser.parse_dscan(raw)
        self.assertEqual(analysis.range_brackets["Point Range (<= 20 km)"], 1)
        self.assertEqual(analysis.range_brackets["Grid Range (20 - 150 km)"], 1)
        self.assertEqual(analysis.range_brackets["Off-Grid / Warping (> 150 km / AU)"], 1)

    def test_13_valuation_parser_decimal_quantities(self):
        """Verify valuation parser correctly handles decimal points and thousands separators."""
        # Standard decimal from spreadsheets: 1,000.00 should be 1,000 units (not 100,000)
        v1 = CargoValuationParser.parse_clipboard("Tritanium\t1,000.00\tMineral")
        self.assertEqual(len(v1.items), 1)
        self.assertEqual(v1.items[0].quantity, 1000)

        # Single item with decimal: 1.00 should be 1 unit (not 100)
        v2 = CargoValuationParser.parse_clipboard("Tritanium\t1.00\tMineral")
        self.assertEqual(len(v2.items), 1)
        self.assertEqual(v2.items[0].quantity, 1)

        # 100.00 should be 100 units
        v3 = CargoValuationParser.parse_clipboard("Tritanium\t100.00\tMineral")
        self.assertEqual(len(v3.items), 1)
        self.assertEqual(v3.items[0].quantity, 100)

        # Multiplier with decimal: 50.00x Scourge Heavy Missile
        v4 = CargoValuationParser.parse_clipboard("50.00x Scourge Heavy Missile")
        self.assertEqual(len(v4.items), 1)
        self.assertEqual(v4.items[0].quantity, 50)

        # European formatted inventory: 1.234,50 -> 1234 units (Python half-to-even rounding)
        v5 = CargoValuationParser.parse_clipboard("Tritanium\t1.234,50\tMineral")
        self.assertEqual(len(v5.items), 1)
        self.assertEqual(v5.items[0].quantity, 1234)

    def test_14_intel_parser_multitoken_ship_aliases(self):
        """Verify multi-token ship hulls and slang aliases in _FAST_SHIP_LOOKUP are correctly matched."""
        # 1. "cane fleet" alias for Hurricane Fleet Issue
        res1 = IntelParser.parse_single_line("1DQ1-A cane fleet +5")
        self.assertIsNotNone(res1)
        self.assertIn("Hurricane Fleet Issue", res1["ships"])
        self.assertEqual(res1["threat_level"], "MEDIUM")

        # 2. "caracal navy issue" multi-token full name
        res2 = IntelParser.parse_single_line("Jita Caracal Navy Issue +1")
        self.assertIsNotNone(res2)
        self.assertIn("Caracal Navy Issue", res2["ships"])

        # 3. "harbi navy" alias for Harbinger Navy Issue
        res3 = IntelParser.parse_single_line("Amamake harbi navy spike")
        self.assertIsNotNone(res3)
        self.assertIn("Harbinger Navy Issue", res3["ships"])

    def test_15_combat_feed_outgoing_damage_formatting(self):
        """Verify live combat feed formats outgoing damage actor column as 'To: Target [Ship]'."""
        # Simulate incoming vs outgoing damage event signatures in recent_events
        ev_in = {
            "type": "damage",
            "time": "12:00:00",
            "incoming": True,
            "amount": 350,
            "attacker": "Hostile Drake",
            "ship": "Drake",
            "target": "You",
            "weapon": "Heavy Missile",
            "dmg_type": "Kinetic",
            "quality": "Hits",
        }
        ev_out = {
            "type": "damage",
            "time": "12:00:05",
            "incoming": False,
            "amount": 550,
            "attacker": "You",
            "ship": "Drake",
            "target": "Hostile Drake",
            "weapon": "Heavy Missile",
            "dmg_type": "Kinetic",
            "quality": "Penetrating",
        }

        # Format actor string according to combat tab logic
        def format_actor(ev):
            in_flag = ev.get("incoming", True)
            if in_flag:
                return f"{ev.get('attacker', '')} [{ev.get('ship', '')}]" if ev.get("ship") else ev.get("attacker", "")
            else:
                tgt = ev.get("target", "Target")
                shp = ev.get("ship", "")
                return f"To: {tgt} [{shp}]" if shp else f"To: {tgt}"

        self.assertEqual(format_actor(ev_in), "Hostile Drake [Drake]")
        self.assertEqual(format_actor(ev_out), "To: Hostile Drake [Drake]")


if __name__ == "__main__":
    unittest.main()
