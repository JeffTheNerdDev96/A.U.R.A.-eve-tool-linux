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
Regression test suite verifying Milestone M2 & M3 defect fixes:
1. BUG-SEARCH-01: lookup_module whitespace and empty query handling.
2. BUG-SEARCH-02: Ore reprocessing exact-key and length-descending partial matching.
3. BUG-SEARCH-03: Killmail parser O(1) slot deduction using lookup_module.
4. BUG-UI-01: Lifecycle shutdown stopping active combat_tab._timer.
5. BUG-UI-02: ui.tabs exposing VOIPTabWidget in __all__.
"""
from __future__ import annotations

import os
import sys
import unittest
from types import SimpleNamespace

_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
_TOOLS_DIR = os.path.dirname(_TESTS_DIR)
_APP_ROOT = os.path.dirname(_TOOLS_DIR)
if _APP_ROOT not in sys.path:
    sys.path.insert(0, _APP_ROOT)

from bootstrap import configure_qt_paths
configure_qt_paths()

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication, QWidget

from core.eve_data import lookup_module
from core.eve_market_data import (
    calculate_reprocessing_yield,
    reprocess_ore,
)
from core.lifecycle import shutdown_application
from subsystems.utilities.killmail_parser import KillmailParser, ParsedKillmail
import ui.tabs
from ui.tabs import (
    CombatTabWidget,
    DScanTabWidget,
    MapTabWidget,
    CompositionTabWidget,
    FittingLabWidget,
    WormholeTabWidget,
    XMPPTabWidget,
    UtilitiesTabWidget,
    VOIPTabWidget,
)


class TestM2SearchAndMarketDefects(unittest.TestCase):
    """Test suite for BUG-SEARCH-01 and BUG-SEARCH-02."""

    def test_01_lookup_module_whitespace_and_empty(self):
        """Verify BUG-SEARCH-01: whitespace/empty queries return None and do not match Small Pulse Laser."""
        self.assertIsNone(lookup_module(""), "Empty string must return None")
        self.assertIsNone(lookup_module("   "), "Whitespace string must return None")
        self.assertIsNone(lookup_module(" \t\n\r "), "Whitespace and tabs must return None")
        self.assertIsNone(lookup_module(None), "None query must return None")

        # Verify valid module queries resolve correctly
        laser = lookup_module("Small Pulse Laser")
        self.assertIsNotNone(laser, "Valid module name must resolve")
        self.assertEqual(laser.get("slot"), "High")

        ab = lookup_module("1MN Afterburner II")
        self.assertIsNotNone(ab, "Valid module name must resolve")
        self.assertEqual(ab.get("slot"), "Mid")

        dc = lookup_module("Damage Control II")
        self.assertIsNotNone(dc, "Valid module name must resolve")
        self.assertEqual(dc.get("slot"), "Low")

        # Verify surrounding whitespace on valid names is stripped cleanly
        ab_ws = lookup_module("  1MN Afterburner II  ")
        self.assertIsNotNone(ab_ws)
        self.assertEqual(ab_ws.get("slot"), "Mid")

    def test_02_reprocessing_enhanced_ore_partial_matching(self):
        """Verify BUG-SEARCH-02: Enhanced variants match their specific entry rather than base ore."""
        # Compressed Concentrated Veldspar must yield 436 Tritanium (Concentrated Veldspar), NOT 415 (Veldspar)
        yield_conc = calculate_reprocessing_yield("Compressed Concentrated Veldspar", 100, 1.0, 0.0)
        self.assertEqual(yield_conc.get("Tritanium"), 436, "Must yield Concentrated Veldspar amount (436)")

        # Compressed Dense Veldspar must yield 457 Tritanium (Dense Veldspar), NOT 415 (Veldspar)
        yield_dense = calculate_reprocessing_yield("Compressed Dense Veldspar", 100, 1.0, 0.0)
        self.assertEqual(yield_dense.get("Tritanium"), 457, "Must yield Dense Veldspar amount (457)")

        # Compressed Veldspar must yield base Veldspar amount (415)
        yield_base = calculate_reprocessing_yield("Compressed Veldspar", 100, 1.0, 0.0)
        self.assertEqual(yield_base.get("Tritanium"), 415, "Must yield base Veldspar amount (415)")

        # Exact uncompressed names must also match exact amounts
        self.assertEqual(calculate_reprocessing_yield("Veldspar", 100, 1.0, 0.0).get("Tritanium"), 415)
        self.assertEqual(calculate_reprocessing_yield("Concentrated Veldspar", 100, 1.0, 0.0).get("Tritanium"), 436)
        self.assertEqual(calculate_reprocessing_yield("Dense Veldspar", 100, 1.0, 0.0).get("Tritanium"), 457)

    def test_03_reprocess_ore_convenience_function(self):
        """Verify reprocess_ore convenience function supports exact and partial matching."""
        # 1 batch (100 units) at 100% yield
        res_conc = reprocess_ore("Compressed Concentrated Veldspar", 1.0)
        self.assertEqual(res_conc, {"Tritanium": 436})

        res_dense = reprocess_ore("Compressed Dense Veldspar", 1.0)
        self.assertEqual(res_dense, {"Tritanium": 457})

        res_base = reprocess_ore("Compressed Veldspar", 1.0)
        self.assertEqual(res_base, {"Tritanium": 415})

        res_exact = reprocess_ore("Concentrated Veldspar", 1.0)
        self.assertEqual(res_exact, {"Tritanium": 436})

        # Test another multi-mineral enhanced ore (Condensed Scordite vs Scordite)
        res_scordite_base = reprocess_ore("Compressed Scordite", 1.0)
        self.assertEqual(res_scordite_base, {"Tritanium": 346, "Pyerite": 173})

        res_scordite_cond = reprocess_ore("Compressed Condensed Scordite", 1.0)
        self.assertEqual(res_scordite_cond, {"Tritanium": 363, "Pyerite": 182})

        res_scordite_glossy = reprocess_ore("Compressed Glossy Scordite", 1.0)
        self.assertEqual(res_scordite_glossy, {"Tritanium": 381, "Pyerite": 190})

        # Pyroxeres enhanced variants
        res_solid_pyro = reprocess_ore("Compressed Solid Pyroxeres", 1.0)
        self.assertEqual(res_solid_pyro, {"Tritanium": 369, "Pyerite": 27, "Mexallon": 53, "Nocxium": 5})

    def test_04_reprocessing_edge_cases(self):
        """Verify reprocessing handles non-existent, whitespace, and empty ore names safely."""
        self.assertEqual(reprocess_ore("", 1.0), {})
        self.assertEqual(reprocess_ore("   ", 1.0), {})
        self.assertEqual(reprocess_ore("NonExistentOreName", 1.0), {})
        self.assertEqual(calculate_reprocessing_yield("", 100, 1.0, 0.0), {})
        self.assertEqual(calculate_reprocessing_yield("   ", 100, 1.0, 0.0), {})
        self.assertEqual(calculate_reprocessing_yield("NonExistentOreName", 100, 1.0, 0.0), {})


class TestM2KillmailParserDefects(unittest.TestCase):
    """Test suite for BUG-SEARCH-03: KillmailParser._deduce_slot."""

    def test_01_deduce_slot_with_canonical_and_lowercase_names(self):
        """Verify _deduce_slot uses lookup_module for O(1) slot classification."""
        self.assertEqual(KillmailParser._deduce_slot("Damage Control II"), "low")
        self.assertEqual(KillmailParser._deduce_slot("damage control ii"), "low")
        self.assertEqual(KillmailParser._deduce_slot("Warp Scrambler II"), "med")
        self.assertEqual(KillmailParser._deduce_slot("warp scrambler ii"), "med")
        self.assertEqual(KillmailParser._deduce_slot("Small Pulse Laser"), "high")
        self.assertEqual(KillmailParser._deduce_slot("small pulse laser"), "high")

    def test_02_deduce_slot_non_module_and_whitespace_rejection(self):
        """Verify _deduce_slot classifies whitespace, empty, and non-modules as cargo."""
        self.assertEqual(KillmailParser._deduce_slot("   "), "cargo")
        self.assertEqual(KillmailParser._deduce_slot(""), "cargo")
        self.assertEqual(KillmailParser._deduce_slot("Tritanium"), "cargo")
        self.assertEqual(KillmailParser._deduce_slot("Nanite Repair Paste"), "cargo")
        self.assertEqual(KillmailParser._deduce_slot("Scourge Heavy Missile"), "cargo")

    def test_03_full_killmail_parsing(self):
        """Verify end-to-end killmail parsing correctly deduces slot lists for unsectioned item list."""
        sample_km = """
Victim: Target Pilot
Destroyed: Rifter
System: Jita
Total Value: 42,000,000.00

Small Pulse Laser
warp scrambler ii
Damage Control II
Tritanium
"""
        parsed = KillmailParser.parse_clipboard(sample_km)
        self.assertIsInstance(parsed, ParsedKillmail)
        self.assertEqual(parsed.victim_name, "Target Pilot")
        self.assertEqual(parsed.ship_type, "Rifter")
        self.assertEqual(parsed.solar_system, "Jita")
        self.assertEqual(parsed.total_value_isk, 42_000_000.0)
        self.assertIn("Small Pulse Laser", parsed.high_slots)
        self.assertIn("warp scrambler ii", parsed.med_slots)
        self.assertIn("Damage Control II", parsed.low_slots)
        self.assertIn("Tritanium", parsed.cargo)


class TestM3LifecycleAndUIExports(unittest.TestCase):
    """Test suite for BUG-UI-01 and BUG-UI-02."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance()
        if not cls.app:
            cls.app = QApplication(["A.U.R.A_M2_Test", "-platform", "offscreen"])

    def test_01_lifecycle_shutdown_stops_combat_tab_timer(self):
        """Verify BUG-UI-01: shutdown_application stops combat_tab._timer if active."""
        # Create a mock window with an active QTimer on combat_tab
        timer = QTimer()
        timer.setInterval(1000)
        timer.start()
        self.assertTrue(timer.isActive(), "Precondition: timer must be active")

        mock_combat_tab = SimpleNamespace(_timer=timer)
        mock_window = SimpleNamespace(combat_tab=mock_combat_tab)

        shutdown_application(mock_window)

        self.assertFalse(timer.isActive(), "shutdown_application must stop combat_tab._timer")

    def test_02_lifecycle_shutdown_handles_inactive_combat_tab_timer(self):
        """Verify shutdown_application does not fail when combat_tab._timer is already stopped."""
        timer = QTimer()
        self.assertFalse(timer.isActive(), "Timer is inactive")

        mock_combat_tab = SimpleNamespace(_timer=timer)
        mock_window = SimpleNamespace(combat_tab=mock_combat_tab)

        try:
            shutdown_application(mock_window)
        except Exception as exc:
            self.fail(f"shutdown_application crashed on inactive combat_tab._timer: {exc}")

    def test_03_ui_tabs_exports_voip_tab(self):
        """Verify BUG-UI-02: ui.tabs exports VOIPTabWidget in __all__ and imports cleanly."""
        self.assertIn("VOIPTabWidget", ui.tabs.__all__, "VOIPTabWidget must be in ui.tabs.__all__")
        self.assertTrue(hasattr(ui.tabs, "VOIPTabWidget"), "ui.tabs must expose VOIPTabWidget attribute")
        self.assertTrue(issubclass(VOIPTabWidget, QWidget), "VOIPTabWidget must be a QWidget subclass")

        # Verify all 9 tabs are exported in ui.tabs.__all__
        expected_tabs = {
            "CombatTabWidget",
            "DScanTabWidget",
            "MapTabWidget",
            "CompositionTabWidget",
            "FittingLabWidget",
            "WormholeTabWidget",
            "XMPPTabWidget",
            "UtilitiesTabWidget",
            "VOIPTabWidget",
        }
        self.assertEqual(set(ui.tabs.__all__), expected_tabs, "ui.tabs.__all__ must contain all 9 tabs")


if __name__ == "__main__":
    unittest.main()
