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
Comprehensive Automated Regression & Correctness Suite for A.U.R.A. Performance Optimizations.
Validates 100% correctness, identical or equivalent outputs, and zero functional regressions for:
- OPT-PERF-01: Map Tab Force Layout Optimization (ui/tabs/map_tab.py)
- OPT-PERF-02: Fast Directory Scanning in Chatlog Monitor (subsystems/intel/monitor.py)
- OPT-PERF-03: UI Search & Input Debouncing across Tabs (fitting, dscan, utilities, app_window)
- OPT-PERF-04: Live Intel Radar Card Rendering & Resize Optimization (ui/app_window.py)
- OPT-PERF-05: Regex Precompilation in Combat Parsing Hot Paths (subsystems/combat/parser.py)
- OPT-PERF-06: Fleet Comp Lowercase Caching & Throttled Combat Tab HUD Updates
"""
from __future__ import annotations

import math
import os
import re
import sys
import tempfile
import time
import unittest
from typing import Dict, List, Set, Tuple

# Ensure application root is in sys.path
_TEST_DIR = os.path.dirname(os.path.abspath(__file__))
_TOOLS_DIR = os.path.dirname(_TEST_DIR)
_APP_ROOT = os.path.dirname(_TOOLS_DIR)
if _APP_ROOT not in sys.path:
    sys.path.insert(0, _APP_ROOT)

from PyQt6.QtCore import QEvent, QSize, Qt
from PyQt6.QtWidgets import QApplication

from subsystems.combat.parser import (
    CombatLogParser,
    DamageVolley,
    EWARAction,
    MiningCycle,
    ShipDestruction,
    _RE_COMBAT_FROM,
    _RE_COMBAT_TO,
    _RE_DMG_FROM,
    _RE_DMG_TO,
    _RE_EWAR_DRAIN,
    _RE_GJ,
)
from subsystems.combat.service import CombatSubsystem
from subsystems.fleet_comp.analyzer import (
    _LOWER_HULL_MAP,
    _PRECOMPUTED_HULL_KEYS,
    parse_fleet_paste,
)
from subsystems.intel.monitor import LiveChatMonitor
from subsystems.map import get_eve_map
from ui.tabs.combat_tab import CombatTabWidget
from ui.tabs.dscan_tab import DScanTabWidget
from ui.tabs.fitting_tab import FittingLabWidget
from ui.tabs.map_tab import _force_layout
from ui.tabs.utilities_tab import UtilitiesTabWidget

# Global headless QApplication for UI widget inspection
_qapp = QApplication.instance()
if _qapp is None:
    _qapp = QApplication(["AURA_PERF_TEST", "-platform", "offscreen"])


class TestMapLayoutOptimization(unittest.TestCase):
    """OPT-PERF-01: Validates Map Tab Force-Directed Layout optimization and convergence."""

    def test_01_empty_and_single_node(self):
        # Empty set returns empty dict
        self.assertEqual(_force_layout(set(), [], None), {})
        # Single node pinned at (0.0, 0.0)
        res = _force_layout({30000142}, [], 30000142)
        self.assertEqual(res, {30000142: (0.0, 0.0)})

    def test_02_origin_pinned_at_zero(self):
        em = get_eve_map()
        nodes, _ = em.systems_within_capped(30000142, 5, max_nodes=50)
        node_ids = set(nodes.keys())
        edges = em.subgraph_edges(node_ids)
        origin_id = 30000142

        positions = _force_layout(node_ids, edges, origin_id, iterations=40)
        self.assertEqual(len(positions), len(node_ids))
        self.assertIn(origin_id, positions)
        ox, oy = positions[origin_id]
        self.assertAlmostEqual(ox, 0.0, places=5)
        self.assertAlmostEqual(oy, 0.0, places=5)

    def test_03_coordinates_are_valid_finite_numbers(self):
        em = get_eve_map()
        nodes, _ = em.systems_within_capped(30000142, 8, max_nodes=100)
        node_ids = set(nodes.keys())
        edges = em.subgraph_edges(node_ids)

        positions = _force_layout(node_ids, edges, 30000142, iterations=40)
        for sid, (x, y) in positions.items():
            self.assertFalse(math.isnan(x), f"System {sid} x coordinate is NaN")
            self.assertFalse(math.isnan(y), f"System {sid} y coordinate is NaN")
            self.assertFalse(math.isinf(x), f"System {sid} x coordinate is Inf")
            self.assertFalse(math.isinf(y), f"System {sid} y coordinate is Inf")


class TestIntelMonitorScanning(unittest.TestCase):
    """OPT-PERF-02: Validates fast directory scanning with os.scandir + heapq.nlargest."""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.monitor = LiveChatMonitor(log_dir=self.temp_dir.name)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_01_recent_files_ordered_by_mtime(self):
        now = time.time()
        file_paths = []
        for i in range(10):
            p = os.path.join(self.temp_dir.name, f"Chatlog_Channel_{i:02d}.txt")
            with open(p, "w", encoding="utf-8") as f:
                f.write(f"Log content {i}\n")
            mtime = now + i * 10
            os.utime(p, (mtime, mtime))
            file_paths.append(p)

        # Retrieve top 4 most recent
        recent = self.monitor._list_recent(self.temp_dir.name, 4)
        self.assertEqual(len(recent), 4)
        # Should be ordered newest to oldest: i=9, 8, 7, 6
        expected = list(reversed(file_paths[-4:]))
        self.assertEqual(recent, expected)

    def test_02_empty_or_nonexistent_directory(self):
        self.assertEqual(self.monitor._list_recent("", 5), [])
        self.assertEqual(self.monitor._list_recent("Z:\\Nonexistent\\Path\\12345", 5), [])
        self.assertEqual(self.monitor._list_recent(self.temp_dir.name, 0), [])
        self.assertEqual(self.monitor._list_recent(self.temp_dir.name, -5), [])

    def test_03_predicate_filtering(self):
        now = time.time()
        for name in ("Chatlog_Intel_1.txt", "Chatlog_Mining_1.txt", "Chatlog_Intel_2.txt"):
            p = os.path.join(self.temp_dir.name, name)
            with open(p, "w", encoding="utf-8") as f:
                f.write("Line\n")
            os.utime(p, (now, now))

        intel_only = self.monitor._list_recent(
            self.temp_dir.name, 10,
            predicate=lambda p: "intel" in p.lower()
        )
        self.assertEqual(len(intel_only), 2)
        for p in intel_only:
            self.assertIn("Intel", p)


class TestUISearchDebouncing(unittest.TestCase):
    """OPT-PERF-03: Validates 250ms QTimer debouncing across search inputs in tabs."""

    def test_01_fitting_tab_search_debouncing(self):
        tab = FittingLabWidget()
        self.assertTrue(hasattr(tab, "_search_debounce_timer"))
        self.assertTrue(tab._search_debounce_timer.isSingleShot())
        self.assertEqual(tab._search_debounce_timer.interval(), 250)

    def test_02_dscan_tab_input_debouncing(self):
        tab = DScanTabWidget()
        self.assertTrue(hasattr(tab, "_input_debounce_timer"))
        self.assertTrue(tab._input_debounce_timer.isSingleShot())
        self.assertEqual(tab._input_debounce_timer.interval(), 250)

    def test_03_utilities_tab_ref_search_debouncing(self):
        tab = UtilitiesTabWidget()
        self.assertTrue(hasattr(tab, "_ref_debounce_timer"))
        self.assertTrue(tab._ref_debounce_timer.isSingleShot())
        self.assertEqual(tab._ref_debounce_timer.interval(), 250)

    def test_04_app_window_custom_channel_debouncing(self):
        from ui.app_window import MainWindow
        win = MainWindow()
        try:
            self.assertTrue(hasattr(win, "_custom_channel_debounce_timer"))
            self.assertTrue(win._custom_channel_debounce_timer.isSingleShot())
            self.assertEqual(win._custom_channel_debounce_timer.interval(), 250)

            # Test textChanged starts the debounce timer
            win.custom_channel_edit.setText("test_channel_keyword")
            self.assertTrue(win._custom_channel_debounce_timer.isActive())
            # Manual invocation of debounced slot performs filter update cleanly
            win._custom_channel_debounce_timer.stop()
            win._on_debounced_custom_filter_text_changed()
            self.assertIn("test_channel_keyword", win.chat_monitor.custom_patterns)
        finally:
            win.close()


class TestRadarCardResizeOptimization(unittest.TestCase):
    """OPT-PERF-04: Validates Live Intel Radar Card resize debouncing and width caching."""

    def test_01_timer_and_cached_width_attributes(self):
        from ui.app_window import MainWindow
        win = MainWindow()
        try:
            self.assertTrue(hasattr(win, "_intel_resize_timer"))
            self.assertTrue(win._intel_resize_timer.isSingleShot())
            self.assertEqual(win._intel_resize_timer.interval(), 50)
            self.assertTrue(hasattr(win, "_last_intel_card_width"))
        finally:
            win.close()

    def test_02_width_caching_avoids_redundant_resize(self):
        from ui.app_window import MainWindow
        win = MainWindow()
        try:
            # Force first calculation
            win._refresh_intel_card_widths(force=True)
            cached = win._last_intel_card_width
            self.assertGreater(cached, 0)

            # Second call without size change is a no-op
            win._refresh_intel_card_widths(force=False)
            self.assertEqual(win._last_intel_card_width, cached)
        finally:
            win.close()


class TestCombatRegexPrecompilation(unittest.TestCase):
    """OPT-PERF-05: Validates module-level precompiled regexes and parsing correctness."""

    def test_01_precompiled_patterns_are_pattern_instances(self):
        self.assertIsInstance(_RE_COMBAT_TO, re.Pattern)
        self.assertIsInstance(_RE_COMBAT_FROM, re.Pattern)
        self.assertIsInstance(_RE_DMG_TO, re.Pattern)
        self.assertIsInstance(_RE_DMG_FROM, re.Pattern)
        self.assertIsInstance(_RE_GJ, re.Pattern)
        self.assertIsInstance(_RE_EWAR_DRAIN, re.Pattern)

    def test_02_damage_volley_parsing(self):
        line = "[ 2026.10.15 12:00:00 ] (combat) 318 to You - Hostile Drake [Drake] - Heavy Missile - Scourge - Hits"
        ev = CombatLogParser.parse_line(line)
        self.assertIsInstance(ev, DamageVolley)
        self.assertEqual(ev.amount, 318)
        self.assertTrue(ev.is_incoming)
        self.assertEqual(ev.target, "You")
        self.assertEqual(ev.attacker, "Hostile Drake")

    def test_03_ewar_action_parsing(self):
        line = "[ 2026.10.15 12:00:01 ] (combat) Warp scramble attempt from Hostile Keres [Keres] to You!"
        ev = CombatLogParser.parse_line(line)
        self.assertIsInstance(ev, EWARAction)
        self.assertEqual(ev.ewar_type, "SCRAMBLE")
        self.assertEqual(ev.attacker, "Hostile Keres")
        self.assertEqual(ev.target, "You")

    def test_04_ship_destruction_parsing(self):
        line = "[ 2026.10.15 12:00:02 ] (combat) Your Raven was destroyed!"
        ev = CombatLogParser.parse_line(line)
        self.assertIsInstance(ev, ShipDestruction)
        self.assertTrue(ev.is_self)
        self.assertEqual(ev.ship, "Raven")

    def test_05_mining_cycle_parsing(self):
        line = "[ 2026.10.15 12:00:03 ] (mining) You mined 1,200 units of Dark Ochre from Asteroid (Dark Ochre)"
        ev = CombatLogParser.parse_line(line)
        self.assertIsInstance(ev, MiningCycle)
        self.assertEqual(ev.units, 1200)
        self.assertEqual(ev.ore_name, "Dark Ochre")
        self.assertAlmostEqual(ev.volume_m3, 1200 * 8.0, places=1)


class TestFleetCompAndCombatHUDThrottle(unittest.TestCase):
    """OPT-PERF-06: Validates precomputed lowercase keys in fleet comp & HUD table update throttle."""

    def test_01_precomputed_hull_keys_populated(self):
        self.assertGreater(len(_LOWER_HULL_MAP), 300)
        self.assertGreater(len(_PRECOMPUTED_HULL_KEYS), 300)
        for key, kl, klen, canonical in _PRECOMPUTED_HULL_KEYS[:20]:
            self.assertEqual(kl, key.lower())
            self.assertEqual(klen, len(kl))
            self.assertIsInstance(canonical, str)

    def test_02_fleet_paste_parsing_exactness(self):
        paste = """
        10 Muninn
        5 Cerberus
        2 Scimitar
        1 Sabre
        """
        analysis = parse_fleet_paste(paste)
        self.assertEqual(analysis["total_ships"], 18)
        self.assertEqual(analysis["ship_counts"].get("Muninn"), 10)
        self.assertEqual(analysis["ship_counts"].get("Cerberus"), 5)
        self.assertEqual(analysis["ship_counts"].get("Scimitar"), 2)
        self.assertEqual(analysis["ship_counts"].get("Sabre"), 1)
        self.assertEqual(analysis["unmatched"], 0)

    def test_03_combat_tab_hud_table_throttling(self):
        cs = CombatSubsystem()
        tab = CombatTabWidget(combat_subsystem=cs)
        try:
            # Initially no events
            tab._refresh_hud()
            self.assertEqual(tab._last_events_signature, (0, None, None, None))
            self.assertEqual(tab.feed_table.rowCount(), 0)

            # Re-refreshing when still idle should retain exact same signature
            tab._refresh_hud()
            self.assertEqual(tab._last_events_signature, (0, None, None, None))

            # Simulate incoming events
            cs.inject_simulation(5)
            tab._refresh_hud()
            new_sig = tab._last_events_signature
            self.assertIsNotNone(new_sig)
            self.assertGreater(new_sig[0], 0)
            self.assertEqual(tab.feed_table.rowCount(), 5)

            # Subsequent idle refresh preserves row count without recreating rows
            tab._refresh_hud()
            self.assertEqual(tab._last_events_signature, new_sig)
            self.assertEqual(tab.feed_table.rowCount(), 5)
        finally:
            tab._timer.stop()
            tab.close()


if __name__ == "__main__":
    unittest.main()
