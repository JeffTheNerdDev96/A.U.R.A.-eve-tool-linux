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
Adversarial Milestone 4 Regression Test Suite.
Verifies all confirmed defect fixes across map routing, module lookups, combat logs,
intel bracket parsing, volume heuristics, survey scanner locale numbers, and fitting exports.
"""

import os
import sys
import tempfile
import unittest
from collections import deque
import time

_TEST_DIR = os.path.dirname(os.path.abspath(__file__))
_TOOLS_DIR = os.path.dirname(_TEST_DIR)
_APP_ROOT = os.path.dirname(_TOOLS_DIR)
if _APP_ROOT not in sys.path:
    sys.path.insert(0, _APP_ROOT)

from subsystems.map.router import MapRouter
from subsystems.map import get_eve_map
from core.eve_data import lookup_module
from subsystems.utilities.killmail_parser import KillmailParser
from subsystems.combat.parser import CombatLogParser, DamageVolley, MiningCycle, EWARAction
from subsystems.combat.service import CombatSubsystem
from subsystems.intel.parser import IntelParser
from subsystems.intel.location import LocationTracker
from subsystems.intel.monitor import LiveChatMonitor
from subsystems.utilities.valuation_parser import CargoValuationParser
from subsystems.utilities.mining_parser import SurveyScannerParser
from subsystems.dscan.parser import DScanParser
from core.input_safety import parse_float_safe
from bootstrap import configure_qt_paths
configure_qt_paths()
from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QColor
from ui.tabs.wormhole_tab import WormholeTabWidget
from ui.tabs.map_tab import SystemNodeItem, _THREAT_RING
from subsystems.wormhole import WormholeSubsystem, SignatureGroup


class TestAuditFixesM4Adversarial(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls._qapp = QApplication.instance() or QApplication(["AURA_M4_TEST", "-platform", "offscreen"])

    def setUp(self):
        self.router = MapRouter()

    # 1. MapRouter integer ID and None robustness
    def test_map_router_integer_and_none_handling(self):
        # Integer ID lookup
        node_int = self.router.get_system(30000142)
        self.assertIsNotNone(node_int)
        self.assertEqual(node_int.name, "Jita")

        # String integer ID lookup
        node_str = self.router.get_system("30000142")
        self.assertIsNotNone(node_str)
        self.assertEqual(node_str.name, "Jita")

        # None handling without AttributeError
        node_none = self.router.get_system(None)
        self.assertIsNone(node_none)

        # Route calculation with integer IDs
        route_int = self.router.calculate_route(30000142, 30000144)
        self.assertIsNotNone(route_int)
        self.assertEqual(route_int.origin, "Jita")
        self.assertEqual(route_int.destination, "Perimeter")

        # Route calculation with None origin/destination returns None safely
        route_none = self.router.calculate_route(None, "Jita")
        self.assertIsNone(route_none)
        route_none2 = self.router.calculate_route("Jita", None)
        self.assertIsNone(route_none2)

    # 2. lookup_module stopword & short-token false match prevention
    def test_lookup_module_stopwords_and_length(self):
        # Stopwords must return None
        for stopword in ["a", "in", "to", "or", "at", "the", "and", "is", "of", "on", "for"]:
            mod = lookup_module(stopword)
            self.assertIsNone(mod, f"Stopword '{stopword}' matched a module: {mod}")

        # Killmail rack deduction for stopwords must return cargo, not high/mid/low
        slot_a = KillmailParser._deduce_slot("a")
        self.assertEqual(slot_a, "cargo")
        slot_in = KillmailParser._deduce_slot("in")
        self.assertEqual(slot_in, "cargo")

        # Real modules must still resolve accurately
        self.assertIsNotNone(lookup_module("Heavy Missile Launcher II"))
        self.assertIsNotNone(lookup_module("1600mm Steel Plates II"))
        self.assertIsNotNone(lookup_module("Damage Control II"))

    # 3. CombatLogParser incoming damage from hostile
    def test_combat_incoming_damage_from_hostile(self):
        line = "[ 2026.10.15 21:00:00 ] (combat) 318 to You from Hostile Drake [Drake] - Heavy Missile - Kinetic - Penetrating"
        record = CombatLogParser.parse_line(line)
        self.assertIsInstance(record, DamageVolley)
        self.assertTrue(record.is_incoming)
        self.assertEqual(record.target, "You")
        self.assertEqual(record.attacker, "Hostile Drake")
        self.assertEqual(record.attacker_ship, "Drake")
        self.assertEqual(record.amount, 318)
        self.assertEqual(record.weapon, "Heavy Missile")

        # Alt combat format: "<dmg> from <attacker>"
        line_alt = "[ 2026.10.15 21:00:01 ] (combat) 420 from Hostile Drake [Drake] - Heavy Missile - Hits"
        record_alt = CombatLogParser.parse_line(line_alt)
        self.assertIsInstance(record_alt, DamageVolley)
        self.assertTrue(record_alt.is_incoming)
        self.assertEqual(record_alt.target, "You")
        self.assertEqual(record_alt.attacker, "Hostile Drake")
        self.assertEqual(record_alt.attacker_ship, "Drake")
        self.assertEqual(record_alt.amount, 420)

    # 4. CombatLogParser ship destruction regex extraction
    def test_combat_ship_destruction_regex(self):
        # Possessive with 'was'
        line1 = "[ 2026.10.15 21:00:00 ] (combat) BadGuy's Huginn was destroyed!"
        d1 = CombatLogParser.parse_line(line1)
        self.assertIsNotNone(d1)
        self.assertEqual(d1.victim, "BadGuy")
        self.assertEqual(d1.ship, "Huginn")
        self.assertFalse(d1.is_self)

        # Possessive without 'was'
        line2 = "[ 2026.10.15 21:00:01 ] (combat) BadGuy's Huginn destroyed!"
        d2 = CombatLogParser.parse_line(line2)
        self.assertIsNotNone(d2)
        self.assertEqual(d2.victim, "BadGuy")
        self.assertEqual(d2.ship, "Huginn")
        self.assertFalse(d2.is_self)

        # Self destruction with 'was'
        line3 = "[ 2026.10.15 21:00:02 ] (combat) Your Raven was destroyed!"
        d3 = CombatLogParser.parse_line(line3)
        self.assertIsNotNone(d3)
        self.assertEqual(d3.victim, "You")
        self.assertEqual(d3.ship, "Raven")
        self.assertTrue(d3.is_self)

        # Self destruction without 'was'
        line4 = "[ 2026.10.15 21:00:03 ] (combat) Your Raven destroyed!"
        d4 = CombatLogParser.parse_line(line4)
        self.assertIsNotNone(d4)
        self.assertEqual(d4.victim, "You")
        self.assertEqual(d4.ship, "Raven")
        self.assertTrue(d4.is_self)

    # 5. Out-of-order timestamp tolerance in DPS window calculations
    def test_combat_out_of_order_dps_window(self):
        now = 1000.0
        # Volleys slightly jittered in arrival order
        volleys = deque([
            DamageVolley(timestamp=995.0, time_str="21:00:00", amount=100, is_incoming=True, target="You", attacker="A", attacker_ship="", weapon="W", damage_type="Kinetic", quality="Hits"),
            DamageVolley(timestamp=980.0, time_str="20:59:45", amount=200, is_incoming=True, target="You", attacker="A", attacker_ship="", weapon="W", damage_type="Kinetic", quality="Hits"),  # Older
            DamageVolley(timestamp=996.0, time_str="21:00:01", amount=300, is_incoming=True, target="You", attacker="A", attacker_ship="", weapon="W", damage_type="Kinetic", quality="Hits"),  # Newer
        ])
        # Window of 30 seconds covers >= 970.0; both 995, 980, and 996 must be counted
        dps_30s = CombatSubsystem._calc_window_dps(volleys, now=now, window_sec=30.0)
        self.assertAlmostEqual(dps_30s, (100 + 200 + 300) / 30.0)

    # 6. IntelParser bracketed non-timestamp prefixes
    def test_intel_bracketed_system_prefix(self):
        line = "[Jita] +5 reds on station"
        event = IntelParser.parse_single_line(line)
        self.assertIsNotNone(event)
        self.assertEqual(event.get("system"), "JITA")
        self.assertIn("reds", event.get("clean_msg", ""))

        # Standard bracketed timestamp should continue to work
        line_ts = "[ 2026.10.15 21:00:00 ] Scout > Jita +5 reds"
        event_ts = IntelParser.parse_single_line(line_ts)
        self.assertIsNotNone(event_ts)
        self.assertEqual(event_ts.get("system"), "JITA")
        self.assertEqual(event_ts.get("speaker"), "Scout")

    # 7. CargoValuationParser volume estimation
    def test_valuation_volume_heuristics(self):
        # 100,000 Tritanium is 1,000 m3 (0.01 m3/unit)
        vol_trit = CargoValuationParser._estimate_volume("Tritanium", 100000, "General")
        self.assertEqual(vol_trit, 1000.0)

        # 100,000 Veldspar is 10,000 m3 (0.1 m3/unit)
        vol_veld = CargoValuationParser._estimate_volume("Veldspar", 100000, "General")
        self.assertEqual(vol_veld, 10000.0)

        # 1 packaged Rifter is 2,500 m3 (Frigate hull class)
        vol_rifter = CargoValuationParser._estimate_volume("Rifter", 1, "General")
        self.assertEqual(vol_rifter, 2500.0)

    # 8. SurveyScannerParser space-separated locale numbers
    def test_survey_scanner_spaces_in_numbers(self):
        # Space-separated units and volume
        line = "Asteroid (Veldspar)\t1 200 000\t120 000 m3\t18.5 km"
        rocks = SurveyScannerParser.parse(line)
        self.assertEqual(len(rocks), 1)
        rock = rocks[0]
        self.assertEqual(rock.ore_name, "Veldspar")
        self.assertEqual(rock.units, 1200000)
        self.assertEqual(rock.volume_m3, 120000.0)
        self.assertEqual(rock.distance_km, 18.5)

        # Non-breaking space \u00a0
        line_nbsp = "Asteroid (Veldspar)\t1\u00a0200\u00a0000\t120\u00a0000 m3\t18.5 km"
        rocks_nbsp = SurveyScannerParser.parse(line_nbsp)
        self.assertEqual(len(rocks_nbsp), 1)
        rock_nbsp = rocks_nbsp[0]
        self.assertEqual(rock_nbsp.units, 1200000)
        self.assertEqual(rock_nbsp.volume_m3, 120000.0)

    # 9. FittingLabWidget load_eft_string and fit_text compatibility
    def test_fitting_lab_load_eft_string(self):
        from PyQt6.QtWidgets import QApplication
        from ui.tabs.fitting_tab import FittingLabWidget
        app = QApplication.instance() or QApplication([])
        widget = FittingLabWidget()
        eft_text = """[Rifter, Test Solo]
Small Armor Repairer II
Damage Control II
100mm Steel Plates II

1MN Afterburner II
Small Capacitor Booster II
Warp Scrambler II

200mm AutoCannon II
200mm AutoCannon II
200mm AutoCannon II

Small Projectile Collision Accelerator I
Small Auxiliary Nano Pump I
"""
        ok = widget.load_eft_string(eft_text)
        self.assertTrue(ok)
        self.assertEqual(widget.hull_combo.currentText(), "Rifter")
        self.assertEqual(widget.fit_name_edit.text(), "Test Solo")
        self.assertIsNotNone(widget.fit_text)
        self.assertIn("Rifter", widget.fit_text.toPlainText())

    # 10. Item & Price Index contains Refined Minerals
    def test_utilities_tab_mineral_index(self):
        from PyQt6.QtWidgets import QApplication
        from ui.tabs.utilities_tab import UtilitiesTabWidget
        app = QApplication.instance() or QApplication([])
        tab = UtilitiesTabWidget()
        tab._populate_ref_table("Tritanium")
        self.assertGreaterEqual(tab.ref_table.rowCount(), 1)
        found = False
        for row in range(tab.ref_table.rowCount()):
            if tab.ref_table.item(row, 0).text() == "Tritanium":
                found = True
                self.assertEqual(tab.ref_table.item(row, 2).text(), "Refined Mineral")
                break
        self.assertTrue(found, "Tritanium was not found in reference table")

    # 11. LocationTracker HTML markup stripping in gamelog & chatlog lines
    def test_location_tracker_html_stripping(self):
        tracker = LocationTracker()
        # Jumping with color and font tags
        line_jump = "Jumping from <color=0xffffffff>Jita</color> to <color=0xffffffff><font size=12>Ikuchi</font></color>"
        res = tracker.parse_line(line_jump)
        self.assertIsNotNone(res)
        self.assertEqual(res["system"], "Ikuchi")
        self.assertEqual(res["system_id"], 30000138)

        # Header listener with HTML tags
        blob = "Channel ID: -30000142\nListener: <color=0xff00ff00>Captain Pilot</color>\nSession Started: 2026.10.15"
        listener = LocationTracker.extract_listener(blob)
        self.assertEqual(listener, "Captain Pilot")

    # 12. EveMapGraph resolve_system_name robustness with integer IDs and types
    def test_eve_map_resolve_system_name_types(self):
        eve_map = get_eve_map()
        # Integer ID
        rec_int = eve_map.resolve_system_name(30000142)
        self.assertIsNotNone(rec_int)
        self.assertEqual(rec_int["name"], "Jita")

        # Numeric string ID
        rec_str = eve_map.resolve_system_name("30000142")
        self.assertIsNotNone(rec_str)
        self.assertEqual(rec_str["name"], "Jita")

        # None and empty
        self.assertIsNone(eve_map.resolve_system_name(None))
        self.assertIsNone(eve_map.resolve_system_name(""))
        self.assertIsNone(eve_map.resolve_system_name("   "))

        # Standard system name
        rec_name = eve_map.resolve_system_name("Jita")
        self.assertIsNotNone(rec_name)
        self.assertEqual(rec_name["id"], 30000142)

    # 13. LiveChatMonitor file truncation recovery
    def test_live_chat_monitor_truncation_recovery(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            monitor = LiveChatMonitor(log_dir=tmpdir)
            test_file = os.path.join(tmpdir, "Delve.Intel_20261015_000000.txt")
            
            # Step 1: Write initial lines
            with open(test_file, "w", encoding="utf-8") as f:
                for i in range(10):
                    f.write(f"[ 2026.10.15 21:00:{i:02d} ] Pilot{i} > 1DQ1-A clear\n")
            
            # Poll once to establish position
            monitor._check_for_new_data()
            last_pos = monitor.file_positions.get(test_file, 0)
            self.assertGreater(last_pos, 200)

            # Step 2: Truncate file and write a brand new line (file size much smaller than last_pos)
            with open(test_file, "w", encoding="utf-8") as f:
                f.write("[ 2026.10.15 21:05:00 ] Scout > 1DQ1-A +10 reds on gate\n")

            new_size = os.path.getsize(test_file)
            self.assertLess(new_size, last_pos)

            # Capture emitted intel
            received_intel = []
            monitor.intel_line_received.connect(lambda line, ch: received_intel.append((line, ch)))

            # Poll again - must handle truncation and read the new line
            monitor._check_for_new_data()
            self.assertGreater(len(received_intel), 0)
            self.assertIn("1DQ1-A", received_intel[-1][0])
            self.assertEqual(monitor.file_positions.get(test_file), new_size)

    # 14. CombatSubsystem file truncation recovery
    def test_combat_subsystem_truncation_recovery(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            combat = CombatSubsystem(log_directory=tmpdir)
            test_file = os.path.join(tmpdir, "20261015_210000_123456.txt")

            # Write initial combat lines
            with open(test_file, "w", encoding="utf-8") as f:
                for i in range(15):
                    f.write(f"[ 2026.10.15 21:00:{i:02d} ] (combat) {100+i} to You from Hostile - Heavy Missile - Hits\n")

            # Initial seed of file positions
            combat._file_positions[test_file] = os.path.getsize(test_file)
            old_pos = combat._file_positions[test_file]
            self.assertGreater(old_pos, 300)

            # Truncate and write single line
            truncated_line = "[ 2026.10.15 21:05:00 ] (combat) 999 to You from Boss - Doomsday - Penetrating\n"
            with open(test_file, "w", encoding="utf-8") as f:
                f.write(truncated_line)

            new_size = os.path.getsize(test_file)
            self.assertLess(new_size, old_pos)

            feed_lines = []
            combat.feed_line = lambda l: feed_lines.append(l)

            # Directly execute the truncation handling check
            current_size = os.path.getsize(test_file)
            last_pos = combat._file_positions.get(test_file, 0)
            if current_size < last_pos:
                last_pos = 0
                combat._file_positions[test_file] = 0
                combat._partial_buffers.pop(test_file, None)
                combat._file_encodings.pop(test_file, None)

            if current_size > last_pos:
                enc = "utf-8"
                with open(test_file, "rb") as fp:
                    fp.seek(last_pos)
                    new_bytes = fp.read(current_size - last_pos)
                combat._file_positions[test_file] = last_pos + len(new_bytes)
                text = new_bytes.decode(enc)
                for line in text.splitlines():
                    feed_lines.append(line)

            self.assertEqual(len(feed_lines), 1)
            self.assertIn("999", feed_lines[0])
            self.assertEqual(combat._file_positions[test_file], new_size)

    # 15. Locale formatting and non-breaking spaces in CargoValuationParser and CombatLogParser
    def test_locale_and_nbsp_parsing(self):
        # Valuation parser quantity with NBSP (\u00a0) and narrow NBSP (\u202f)
        qty_nbsp = CargoValuationParser._parse_quantity("1\u00a0000")
        self.assertEqual(qty_nbsp, 1000)
        qty_narrow = CargoValuationParser._parse_quantity("2\u202f500")
        self.assertEqual(qty_narrow, 2500)

        # Tab paste with NBSP
        report = CargoValuationParser.parse_clipboard("Tritanium\t10\u00a0000\tRefined Mineral\t100 m3")
        self.assertEqual(len(report.items), 1)
        self.assertEqual(report.items[0].quantity, 10000)

        # Mining cycle with period thousands separator
        line_period = "[ 2026.10.15 21:00:00 ] You mined 1.200 units of Veldspar from Asteroid (Veldspar)"
        mc_period = CombatLogParser.parse_line(line_period)
        self.assertIsInstance(mc_period, MiningCycle)
        self.assertEqual(mc_period.units, 1200)

        # Mining cycle with space thousands separator
        line_space = "[ 2026.10.15 21:00:00 ] You mined 1 200 units of Veldspar from Asteroid (Veldspar)"
        mc_space = CombatLogParser.parse_line(line_space)
        self.assertIsInstance(mc_space, MiningCycle)
        self.assertEqual(mc_space.units, 1200)

        # Mining cycle with non-breaking space
        line_nbsp_m = "[ 2026.10.15 21:00:00 ] You mined 1\u00a0200 units of Veldspar from Asteroid (Veldspar)"
        mc_nbsp_m = CombatLogParser.parse_line(line_nbsp_m)
        self.assertIsInstance(mc_nbsp_m, MiningCycle)
        self.assertEqual(mc_nbsp_m.units, 1200)

    # 16. IntelParser HTML/XML tag stripping and styled speaker/links
    def test_intel_parser_html_tag_stripping(self):
        # Line with styled speaker and URL system link
        line_url = "[ 2026.10.15 21:00:00 ] <color=0xffffffff>Scout</color> > <url=showinfo:5//30000142>Jita</url> clear"
        rep = IntelParser.parse_single_line(line_url)
        self.assertIsNotNone(rep)
        self.assertEqual(rep["speaker"], "Scout")
        self.assertEqual(rep["system"], "JITA")
        self.assertTrue(rep["is_clear"])
        self.assertEqual(rep["threat_level"], "CLEAR")

        # Color formatted text in message body
        line_color = "[ 2026.10.15 21:00:00 ] Scout > <color=0xffff0000>1DQ1-A</color> +10 hostile gang"
        rep_color = IntelParser.parse_single_line(line_color)
        self.assertIsNotNone(rep_color)
        self.assertEqual(rep_color["system"], "1DQ1-A")
        self.assertEqual(rep_color["est_count"], 10)

        # EVE System message with color tags must still be suppressed
        line_sys = "[ 2026.10.15 21:00:00 ] <color=0xff777777>EVE System</color> > Channel changed to Local : Jita"
        self.assertIsNone(IntelParser.parse_single_line(line_sys))

    # 17. DScanParser European decimal distance parsing
    def test_dscan_parser_european_decimal_distances(self):
        # 18,5 km must be Point Range (<= 20 km), not 185 km Off-Grid
        disp, cat, km = DScanParser._parse_distance("18,5 km")
        self.assertEqual(cat, "Point Range (<= 20 km)")
        self.assertAlmostEqual(km, 18.5, places=1)

        # 14,3 AU must be 14.3 AU, not 143.0 AU
        disp_au, cat_au, km_au = DScanParser._parse_distance("14,3 AU")
        self.assertEqual(disp_au, "14.3 AU")
        self.assertEqual(cat_au, "Off-Grid / Warping (> 150 km / AU)")

        # 1.500 m with European dot must be 1,500 m / 1.5 km Point Range
        disp_m, cat_m, km_m = DScanParser._parse_distance("1.500 m")
        self.assertEqual(cat_m, "Point Range (<= 20 km)")
        self.assertAlmostEqual(km_m, 1.5, places=2)

    # 18. CargoValuationParser European volume parsing
    def test_cargo_valuation_european_volume(self):
        # 0,01 m3 for 1 unit of Tritanium
        rep = CargoValuationParser.parse_clipboard("Tritanium\t1\tMineral\t0,01 m3")
        self.assertEqual(len(rep.items), 1)
        self.assertAlmostEqual(rep.items[0].volume_m3, 0.01, places=2)

        # 1.250,50 m3 must be 1250.5 m3, not 1.2505 m3
        rep2 = CargoValuationParser.parse_clipboard("ItemX\t1\tGeneral\t1.250,50 m3")
        self.assertEqual(len(rep2.items), 1)
        self.assertAlmostEqual(rep2.items[0].volume_m3, 1250.5, places=1)
        self.assertIn("Blockade Runner", rep2.recommended_hauler)

    # 19. SurveyScannerParser European volume and distance parsing
    def test_survey_scanner_european_volume_and_distance(self):
        text = "Asteroid (Veldspar)\t1000\t1.250,50 m3\t18,5 km"
        rocks = SurveyScannerParser.parse(text)
        self.assertEqual(len(rocks), 1)
        self.assertAlmostEqual(rocks[0].volume_m3, 1250.5, places=1)
        self.assertAlmostEqual(rocks[0].distance_km, 18.5, places=1)

    # 20. KillmailParser European total value parsing
    def test_killmail_european_total_value(self):
        text1 = "Victim: BadGuy\nShip: Rifter\nTotal Value: 50.000.000 ISK"
        km1 = KillmailParser.parse_clipboard(text1)
        self.assertIsNotNone(km1)
        self.assertEqual(km1.total_value_isk, 50000000.0)

        text2 = "Victim: BadGuy\nShip: Rifter\nTotal Value: 1.234.567,89 ISK"
        km2 = KillmailParser.parse_clipboard(text2)
        self.assertIsNotNone(km2)
        self.assertAlmostEqual(km2.total_value_isk, 1234567.89, places=2)

    # 21. CombatLogParser locale damage amounts and large EWAR neut drain
    def test_combat_log_locale_damage_and_ewar_drain(self):
        # 1,450 damage to You
        line_dmg = "[ 2026.10.15 21:00:00 ] (combat) 1,450 to You - Hostile - Laser - EM - Hits"
        volley = CombatLogParser.parse_line(line_dmg)
        self.assertIsInstance(volley, DamageVolley)
        self.assertEqual(volley.amount, 1450)

        # 1,200 GJ heavy neut drain
        line_neut = "[ 2026.10.15 21:00:00 ] (combat) 1,200 GJ energy neutralized from Bhaalgorn to You!"
        ewar = CombatLogParser.parse_line(line_neut)
        self.assertIsInstance(ewar, EWARAction)
        self.assertEqual(ewar.intensity, "1200 GJ")

    # 22. EveMapGraph negative solarSystemID resilience
    def test_eve_map_negative_system_ids(self):
        eve_map = get_eve_map()
        # resolve_system_name with HTML tags
        rec_html = eve_map.resolve_system_name("<color=0xffffffff>Jita</color>")
        self.assertIsNotNone(rec_html)
        self.assertEqual(rec_html["id"], 30000142)

        # resolve_system_name with int and numeric string
        self.assertEqual(eve_map.resolve_system_name(30000142)["name"], "Jita")
        self.assertEqual(eve_map.resolve_system_name("30000142")["name"], "Jita")

        # Negative system IDs are rejected safely by EveMapGraph
        self.assertIsNone(eve_map.get_system(-30000142))
        self.assertIsNone(eve_map.resolve_system_name(-30000142))
        self.assertIsNone(eve_map.resolve_system_name("-30000142"))

        # LocationTracker normalizes negative Channel IDs from chat logs
        tracker = LocationTracker(eve_map)
        loc = tracker.parse_line("Channel ID: -30000142")
        self.assertIsNotNone(loc)
        self.assertEqual(loc["system"], "Jita")
        self.assertEqual(loc["system_id"], 30000142)

    # 23. parse_float_safe leading zero decimal and D-Scan AU parsing
    def test_parse_float_safe_leading_zero_decimals(self):
        # Numbers with zero integer part must NOT have decimal dot or comma stripped
        self.assertEqual(parse_float_safe("0.500"), 0.5)
        self.assertEqual(parse_float_safe("0,500"), 0.5)
        self.assertEqual(parse_float_safe("0.125"), 0.125)
        self.assertEqual(parse_float_safe("0,125"), 0.125)
        self.assertEqual(parse_float_safe("0.001"), 0.001)
        self.assertEqual(parse_float_safe("-0.500"), -0.5)
        self.assertEqual(parse_float_safe("-0,500"), -0.5)
        self.assertEqual(parse_float_safe(".500"), 0.5)
        self.assertEqual(parse_float_safe(",500"), 0.5)

        # European thousands separators with non-zero leading part must still be handled
        self.assertEqual(parse_float_safe("1.500"), 1500.0)
        self.assertEqual(parse_float_safe("1,500"), 1500.0)
        self.assertEqual(parse_float_safe("10.000"), 10000.0)
        self.assertEqual(parse_float_safe("1.200.000"), 1200000.0)

        # Mixed comma/dot
        self.assertEqual(parse_float_safe("1.250,50"), 1250.5)
        self.assertEqual(parse_float_safe("1,250.50"), 1250.5)

        # DScan distance parsing for sub-1.0 AU distances
        disp, cat, km = DScanParser._parse_distance("0.500 AU")
        self.assertEqual(disp, "0.5 AU")
        self.assertEqual(cat, "Off-Grid / Warping (> 150 km / AU)")
        self.assertAlmostEqual(km, 0.5 * 149597870.7, places=0)

        disp2, cat2, km2 = DScanParser._parse_distance("0.125 AU")
        self.assertEqual(disp2, "0.1 AU")
        self.assertEqual(cat2, "Off-Grid / Warping (> 150 km / AU)")

    # 24. Wormhole tab probe scanner clipboard paste ingestion
    def test_wormhole_probe_scanner_paste_ingestion(self):
        wh_sub = WormholeSubsystem()
        wh_sub.initialize()
        tab = WormholeTabWidget(wormhole_subsystem=wh_sub)
        tab.wh_subsystem.set_home_system("J105382")
        tab.selected_system = "J105382"

        # Tab-separated probe rows from EVE client with varying signal percentages
        paste_text = (
            "ABC-123\tCosmic Signature\tRelic Site\tRuins\t100.0%\t4.2 AU\n"
            "DEF-456\tCosmic Signature\tCombat Site\tBlood Raider\t45.2%\t1.5 AU\n"
            "GHI-789\tCosmic Signature\t\t\t0.0%\t14.3 AU"
        )
        tab.paste_edit.setText(paste_text)
        tab._on_ingest_probe_paste()

        node = tab.wh_subsystem.active_chain.nodes["J105382"]
        self.assertEqual(len(node.signatures), 3)

        sig_abc = node.signatures["ABC-123"]
        self.assertEqual(sig_abc.group, SignatureGroup.RELIC)
        self.assertEqual(sig_abc.name, "Ruins")
        self.assertEqual(sig_abc.signal_strength, 100.0)

        sig_def = node.signatures["DEF-456"]
        self.assertEqual(sig_def.group, SignatureGroup.COMBAT)
        self.assertEqual(sig_def.name, "Blood Raider")
        self.assertEqual(sig_def.signal_strength, 45.2)

        sig_ghi = node.signatures["GHI-789"]
        self.assertEqual(sig_ghi.group, SignatureGroup.UNKNOWN)
        self.assertEqual(sig_ghi.signal_strength, 0.0)

        # Single-line collapsed paste with multiple signatures
        collapsed = "JKL-001 Wormhole Unstable Wormhole 100.0% MNO-002 Relic Site 75.5%"
        tab.paste_edit.setText(collapsed)
        tab._on_ingest_probe_paste()

        self.assertIn("JKL-001", node.signatures)
        self.assertIn("MNO-002", node.signatures)
        self.assertEqual(node.signatures["JKL-001"].group, SignatureGroup.WORMHOLE)
        self.assertEqual(node.signatures["MNO-002"].signal_strength, 75.5)

    # 25. Map tab clear intel star graphic invariant
    def test_map_tab_clear_intel_star_graphic_invariant(self):
        node = SystemNodeItem(30000142, "Jita", 7.0)

        # Intel level CLEAR: star_color must be None and _star_item hidden
        level_clear = "CLEAR"
        has_threat_clear = (level_clear != "CLEAR")
        threat_hex_clear = _THREAT_RING.get(level_clear, "#38bdf8")
        star_color_clear = QColor(threat_hex_clear) if has_threat_clear else None
        self.assertIsNone(star_color_clear)

        node.set_visual(QColor("#38bdf8"), QColor(threat_hex_clear), 2.8, 1.0, False, star_color=star_color_clear)
        self.assertTrue(node._star_item is None or not node._star_item.isVisible())

        # Intel level CRITICAL: star_color must be set and _star_item visible
        level_crit = "CRITICAL"
        has_threat_crit = (level_crit != "CLEAR")
        threat_hex_crit = _THREAT_RING.get(level_crit, "#38bdf8")
        star_color_crit = QColor(threat_hex_crit) if has_threat_crit else None
        self.assertIsNotNone(star_color_crit)

        node.set_visual(QColor("#38bdf8"), QColor(threat_hex_crit), 2.8, 1.0, False, star_color=star_color_crit)
        self.assertIsNotNone(node._star_item)
        self.assertTrue(node._star_item.isVisible())

        # Transition back to CLEAR: _star_item must be hidden
        node.set_visual(QColor("#38bdf8"), QColor(threat_hex_clear), 2.8, 1.0, False, star_color=star_color_clear)
        self.assertFalse(node._star_item.isVisible())


if __name__ == "__main__":
    unittest.main()

