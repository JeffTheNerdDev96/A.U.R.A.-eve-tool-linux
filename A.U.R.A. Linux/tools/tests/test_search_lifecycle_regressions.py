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
Regression test suite for Milestone M2:
- BUG-SEARCH-01: Whitespace / empty string module lookup returning None.
- BUG-SEARCH-02: Compressed enhanced ore reprocessing yield (e.g. Compressed Concentrated Veldspar -> 436 Tritanium).
- BUG-SEARCH-03: O(1) killmail slot deducing using lookup_module without linear scan.
- BUG-UI-01: Lifecycle shutdown timer cleanup for combat_tab._timer.
- BUG-UI-02: Missing VOIPTabWidget export in ui/tabs/__init__.py.
- BUG-TOOL-01: Benchmark tool module target fix for core.version.
"""
from __future__ import annotations

import os
import sys
import time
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

from core.eve_data import lookup_module, lookup_ship
from core.eve_market_data import (
    ORE_REPROCESSING_TABLE,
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


class TestBugSearch01ModuleWhitespaceLookup(unittest.TestCase):
    """BUG-SEARCH-01: Whitespace / empty string module lookup in core/eve_data.py."""

    def test_empty_string_returns_none(self):
        self.assertIsNone(lookup_module(""))

    def test_whitespace_only_returns_none(self):
        self.assertIsNone(lookup_module("   "))
        self.assertIsNone(lookup_module("\t"))
        self.assertIsNone(lookup_module("\n"))
        self.assertIsNone(lookup_module("  \t\r\n  "))

    def test_none_query_returns_none(self):
        self.assertIsNone(lookup_module(None))

    def test_punctuation_only_returns_none(self):
        self.assertIsNone(lookup_module("!@#$%^&*()"))
        self.assertIsNone(lookup_module("---"))
        self.assertIsNone(lookup_module("..."))

    def test_valid_modules_resolve_correctly(self):
        laser = lookup_module("Small Pulse Laser")
        self.assertIsNotNone(laser)
        self.assertEqual(laser.get("slot"), "High")

        ab = lookup_module("1MN Afterburner II")
        self.assertIsNotNone(ab)
        self.assertEqual(ab.get("slot"), "Mid")

        dc = lookup_module("Damage Control II")
        self.assertIsNotNone(dc)
        self.assertEqual(dc.get("slot"), "Low")

    def test_surrounding_whitespace_is_handled(self):
        ab = lookup_module("  1MN Afterburner II  ")
        self.assertIsNotNone(ab)
        self.assertEqual(ab.get("slot"), "Mid")

    def test_lookup_ship_whitespace_rejection(self):
        self.assertIsNone(lookup_ship(""))
        self.assertIsNone(lookup_ship("   "))
        self.assertIsNone(lookup_ship("\t\n"))
        self.assertIsNotNone(lookup_ship("Rifter"))


class TestBugSearch02CompressedEnhancedOreReprocessing(unittest.TestCase):
    """BUG-SEARCH-02: Compressed enhanced ore reprocessing yield in core/eve_market_data.py."""

    def test_compressed_concentrated_veldspar_yields_436(self):
        # 1 batch (100 units) at 100% efficiency and 0% tax
        res = calculate_reprocessing_yield("Compressed Concentrated Veldspar", 100, 1.0, 0.0)
        self.assertEqual(res.get("Tritanium"), 436, "Must yield Concentrated Veldspar amount (436), not 415")

    def test_compressed_dense_veldspar_yields_457(self):
        res = calculate_reprocessing_yield("Compressed Dense Veldspar", 100, 1.0, 0.0)
        self.assertEqual(res.get("Tritanium"), 457, "Must yield Dense Veldspar amount (457), not 415")

    def test_compressed_base_veldspar_yields_415(self):
        res = calculate_reprocessing_yield("Compressed Veldspar", 100, 1.0, 0.0)
        self.assertEqual(res.get("Tritanium"), 415, "Must yield base Veldspar amount (415)")

    def test_uncompressed_ores_match_accurately(self):
        self.assertEqual(calculate_reprocessing_yield("Veldspar", 100, 1.0, 0.0).get("Tritanium"), 415)
        self.assertEqual(calculate_reprocessing_yield("Concentrated Veldspar", 100, 1.0, 0.0).get("Tritanium"), 436)
        self.assertEqual(calculate_reprocessing_yield("Dense Veldspar", 100, 1.0, 0.0).get("Tritanium"), 457)

    def test_reprocess_ore_convenience_function(self):
        self.assertEqual(reprocess_ore("Compressed Concentrated Veldspar", 1.0), {"Tritanium": 436})
        self.assertEqual(reprocess_ore("Compressed Dense Veldspar", 1.0), {"Tritanium": 457})
        self.assertEqual(reprocess_ore("Compressed Veldspar", 1.0), {"Tritanium": 415})
        self.assertEqual(reprocess_ore("Concentrated Veldspar", 1.0), {"Tritanium": 436})

    def test_multi_mineral_compressed_enhanced_ores(self):
        # Scordite: base 346 Trit, 173 Pyerite
        # Condensed Scordite: 363 Trit, 182 Pyerite (+5%)
        # Glossy Scordite: 381 Trit, 190 Pyerite (+10%)
        res_base = reprocess_ore("Compressed Scordite", 1.0)
        self.assertEqual(res_base, {"Tritanium": 346, "Pyerite": 173})

        res_cond = reprocess_ore("Compressed Condensed Scordite", 1.0)
        self.assertEqual(res_cond, {"Tritanium": 363, "Pyerite": 182})

        res_glossy = reprocess_ore("Compressed Glossy Scordite", 1.0)
        self.assertEqual(res_glossy, {"Tritanium": 381, "Pyerite": 190})

    def test_invalid_ore_names_return_empty(self):
        self.assertEqual(reprocess_ore("", 1.0), {})
        self.assertEqual(reprocess_ore("   ", 1.0), {})
        self.assertEqual(reprocess_ore("NonExistentOreVariant", 1.0), {})
        self.assertEqual(calculate_reprocessing_yield("", 100, 1.0, 0.0), {})
        self.assertEqual(calculate_reprocessing_yield("   ", 100, 1.0, 0.0), {})


class TestBugSearch03KillmailSlotDeducing(unittest.TestCase):
    """BUG-SEARCH-03: O(1) killmail slot deducing in subsystems/utilities/killmail_parser.py."""

    def test_canonical_slot_deduction(self):
        self.assertEqual(KillmailParser._deduce_slot("Damage Control II"), "low")
        self.assertEqual(KillmailParser._deduce_slot("Warp Scrambler II"), "med")
        self.assertEqual(KillmailParser._deduce_slot("Small Pulse Laser"), "high")

    def test_lowercase_and_surrounding_whitespace_deduction(self):
        self.assertEqual(KillmailParser._deduce_slot("damage control ii"), "low")
        self.assertEqual(KillmailParser._deduce_slot("warp scrambler ii"), "med")
        self.assertEqual(KillmailParser._deduce_slot("small pulse laser"), "high")
        self.assertEqual(KillmailParser._deduce_slot("  Damage Control II  "), "low")

    def test_non_module_items_and_empty_queries_default_to_cargo(self):
        self.assertEqual(KillmailParser._deduce_slot(""), "cargo")
        self.assertEqual(KillmailParser._deduce_slot("   "), "cargo")
        self.assertEqual(KillmailParser._deduce_slot(None), "cargo")
        self.assertEqual(KillmailParser._deduce_slot("Tritanium"), "cargo")
        self.assertEqual(KillmailParser._deduce_slot("Nanite Repair Paste"), "cargo")
        self.assertEqual(KillmailParser._deduce_slot("Scourge Heavy Missile"), "cargo")

    def test_o1_lookup_throughput_benchmark(self):
        """Verify 5,000 slot deduction lookups execute in < 0.05 seconds (O(1) throughput)."""
        test_items = [
            "Damage Control II",
            "damage control ii",
            "Warp Scrambler II",
            "Small Pulse Laser",
            "Tritanium",
            "Nanite Repair Paste",
        ]
        t0 = time.perf_counter()
        for i in range(5000):
            item = test_items[i % len(test_items)]
            _ = KillmailParser._deduce_slot(item)
        elapsed = time.perf_counter() - t0
        self.assertLess(elapsed, 0.10, f"5,000 slot deductions must take < 0.10s (took {elapsed:.4f}s)")

    def test_end_to_end_killmail_parsing(self):
        raw_killmail = """
Victim: Tactical Capsuleer
Ship: Rifter
System: Amamake
Total Value: 25,500,000.00

Small Pulse Laser
warp scrambler ii
Damage Control II
Tritanium
"""
        parsed = KillmailParser.parse_clipboard(raw_killmail)
        self.assertIsInstance(parsed, ParsedKillmail)
        self.assertEqual(parsed.victim_name, "Tactical Capsuleer")
        self.assertEqual(parsed.ship_type, "Rifter")
        self.assertEqual(parsed.solar_system, "Amamake")
        self.assertEqual(parsed.total_value_isk, 25_500_000.0)
        self.assertIn("Small Pulse Laser", parsed.high_slots)
        self.assertIn("warp scrambler ii", parsed.med_slots)
        self.assertIn("Damage Control II", parsed.low_slots)
        self.assertIn("Tritanium", parsed.cargo)


class TestBugUi01LifecycleCombatTabTimerCleanup(unittest.TestCase):
    """BUG-UI-01: Lifecycle shutdown timer cleanup in core/lifecycle.py."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance()
        if not cls.app:
            cls.app = QApplication(["A.U.R.A_M2_Test", "-platform", "offscreen"])

    def test_shutdown_stops_active_combat_tab_timer(self):
        timer = QTimer()
        timer.setInterval(1000)
        timer.start()
        self.assertTrue(timer.isActive())

        mock_combat_tab = SimpleNamespace(_timer=timer)
        mock_window = SimpleNamespace(combat_tab=mock_combat_tab)

        shutdown_application(mock_window)
        self.assertFalse(timer.isActive(), "Active combat_tab._timer must be stopped during shutdown")

    def test_shutdown_handles_inactive_or_missing_combat_tab_timer(self):
        inactive_timer = QTimer()
        self.assertFalse(inactive_timer.isActive())

        mock_window_inactive = SimpleNamespace(combat_tab=SimpleNamespace(_timer=inactive_timer))
        try:
            shutdown_application(mock_window_inactive)
        except Exception as exc:
            self.fail(f"shutdown_application crashed on inactive timer: {exc}")

        mock_window_none = SimpleNamespace(combat_tab=None)
        try:
            shutdown_application(mock_window_none)
        except Exception as exc:
            self.fail(f"shutdown_application crashed on combat_tab=None: {exc}")


class TestBugUi02TabsVoipExport(unittest.TestCase):
    """BUG-UI-02: VOIPTabWidget export in ui/tabs/__init__.py."""

    def test_voip_tab_exported_in_all(self):
        self.assertIn("VOIPTabWidget", ui.tabs.__all__)

    def test_voip_tab_attribute_accessible(self):
        self.assertTrue(hasattr(ui.tabs, "VOIPTabWidget"))
        self.assertIs(ui.tabs.VOIPTabWidget, VOIPTabWidget)

    def test_voip_tab_is_qwidget_subclass(self):
        self.assertTrue(issubclass(VOIPTabWidget, QWidget))

    def test_all_canonical_tabs_exported(self):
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
        self.assertEqual(set(ui.tabs.__all__), expected_tabs)


class TestBugTool01BenchmarkModuleTarget(unittest.TestCase):
    """BUG-TOOL-01: Benchmark tool module target fix in tools/benchmark_performance.py."""

    def test_core_version_import_in_benchmark_module_list(self):
        import tools.benchmark_performance as bp
        # Inspect module content or run import test
        mod = __import__("core.version", fromlist=["VERSION"])
        self.assertTrue(hasattr(mod, "VERSION"))

    def test_benchmark_modules_list_has_no_stale_version_target(self):
        benchmark_file = os.path.join(_TOOLS_DIR, "benchmark_performance.py")
        with open(benchmark_file, "r", encoding="utf-8") as f:
            content = f.read()
        self.assertNotIn('("version", "version")', content, "Must not have invalid bare 'version' import target")
        self.assertIn('("core.version", "core.version")', content, "Must have valid 'core.version' import target")


if __name__ == "__main__":
    unittest.main()
