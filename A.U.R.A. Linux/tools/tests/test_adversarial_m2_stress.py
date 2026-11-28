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
Adversarial Stress & Empirical Verification Suite for Milestone 2 (M2):
- High-contention concurrent multi-threaded module lookups.
- LRU cache boundary thrashing (>4,096 entries) and eviction stability.
- Fuzzy base name collision resistance and adversarial inputs (emojis, SQLi, regex metachars, 10k strings).
- Extreme batch ore refining calculations up to 10^12 units (1 trillion units).
- Zero, negative, and over-efficiency bounds; fractional tax scaling.
- Comprehensive composite mineral calculations across all base and enhanced ores.
- Killmail slot deduction timing benchmarks (20,000 queries) and unknown item categorization (drones, fighters, implants).
- Lifecycle shutdown timer resilience under corrupted tab/timer states.
- Complete UI tabs package export introspection.
"""
from __future__ import annotations

import concurrent.futures
import math
import os
import random
import sys
import threading
import time
import unittest
from types import SimpleNamespace
from typing import Any, Dict, List

_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
_TOOLS_DIR = os.path.dirname(_TESTS_DIR)
_APP_ROOT = os.path.dirname(_TOOLS_DIR)
if _APP_ROOT not in sys.path:
    sys.path.insert(0, _APP_ROOT)

from bootstrap import configure_qt_paths
configure_qt_paths()

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication, QWidget

from core.eve_data import (
    MODULE_DATABASE,
    _FAST_MODULE_LOOKUP,
    _MODULE_BASE_NAMES,
    lookup_module,
    lookup_ship,
)
from core.eve_market_data import (
    ORE_REPROCESSING_TABLE,
    _SORTED_ORE_KEYS,
    calculate_reprocessing_yield,
    reprocess_ore,
    _get_base_ore_yield,
)
from core.lifecycle import shutdown_application
from subsystems.utilities.killmail_parser import KillmailParser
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


class TestAdversarialModuleLookups(unittest.TestCase):
    """Adversarial stress testing for core.eve_data module and ship lookups."""

    def test_concurrent_multithreaded_lookups(self):
        """20 concurrent threads running 40,000 mixed lookups under high contention."""
        thread_count = 20
        iterations_per_thread = 2000
        test_queries = [
            ("Damage Control II", "Low"),
            ("Small Pulse Laser", "High"),
            ("1MN Afterburner II", "Mid"),
            ("Warp Scrambler II", "Mid"),
            ("500MN Microwarpdrive II", "Mid"),
            ("1600mm Steel Plates II", "Low"),
            ("   ", None),
            ("", None),
            ("\t\r\n", None),
            ("!@#$%^&*()", None),
            ("NonExistentItem9999", None),
        ]
        errors: List[str] = []

        def worker(tid: int):
            try:
                for i in range(iterations_per_thread):
                    query, expected_slot = test_queries[i % len(test_queries)]
                    res = lookup_module(query)
                    if expected_slot is None:
                        if res is not None:
                            errors.append(f"Thread {tid} query '{query}' expected None, got {res}")
                    else:
                        if res is None or res.get("slot") != expected_slot:
                            errors.append(f"Thread {tid} query '{query}' expected {expected_slot}, got {res}")
            except Exception as exc:
                errors.append(f"Thread {tid} crashed with exception: {exc}")

        threads = [threading.Thread(target=worker, args=(t,)) for t in range(thread_count)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.assertEqual(len(errors), 0, f"Concurrent lookups encountered errors: {errors[:5]}")

    def test_lru_cache_boundary_thrashing(self):
        """Thrashes the 4,096-entry LRU cache with 10,000 unique cold queries."""
        lookup_module.cache_clear()
        info_initial = lookup_module.cache_info()
        self.assertEqual(info_initial.currsize, 0)

        # Generate 10,000 unique queries that will miss and thrash the cache
        unique_keys = [f"adversarial_thrash_key_{i}" for i in range(10000)]
        for key in unique_keys:
            res = lookup_module(key)
            self.assertIsNone(res)

        info_post_thrash = lookup_module.cache_info()
        self.assertEqual(info_post_thrash.currsize, 4096, "Cache size must be strictly capped at maxsize=4096")
        self.assertGreaterEqual(info_post_thrash.misses, 10000)

        # Verify that after severe thrashing, canonical lookups still work 100% correctly
        dc = lookup_module("Damage Control II")
        self.assertIsNotNone(dc)
        self.assertEqual(dc.get("slot"), "Low")

        # Repeat the lookup to ensure hits increment
        hits_before = lookup_module.cache_info().hits
        dc2 = lookup_module("Damage Control II")
        hits_after = lookup_module.cache_info().hits
        self.assertEqual(hits_after, hits_before + 1, "Cached query must register cache hit")
        self.assertIs(dc, dc2)

        # Verify clean cache reset
        lookup_module.cache_clear()
        self.assertEqual(lookup_module.cache_info().currsize, 0)

    def test_fuzzy_base_name_collision_and_isolation(self):
        """Validates that distinct overlapping module names do not collide or shadow each other."""
        # Pulse laser sizing hierarchy
        small_pulse = lookup_module("Small Pulse Laser")
        medium_pulse = lookup_module("Medium Pulse Laser")
        heavy_pulse = lookup_module("Heavy Pulse Laser")
        self.assertIsNotNone(small_pulse)
        self.assertIsNotNone(medium_pulse)
        self.assertIsNotNone(heavy_pulse)
        self.assertNotEqual(id(small_pulse), id(medium_pulse))

        # Afterburner sizing hierarchy
        ab_1mn = lookup_module("1MN Afterburner II")
        ab_10mn = lookup_module("10MN Afterburner II")
        ab_100mn = lookup_module("100MN Afterburner II")
        self.assertIsNotNone(ab_1mn)
        self.assertIsNotNone(ab_10mn)
        self.assertIsNotNone(ab_100mn)

        # Shield extender sizing hierarchy
        se_small = lookup_module("Small Shield Extender II")
        se_med = lookup_module("Medium Shield Extender II")
        se_large = lookup_module("Large Shield Extender II")
        self.assertIsNotNone(se_small)
        self.assertIsNotNone(se_med)
        self.assertIsNotNone(se_large)

    def test_adversarial_hostile_strings(self):
        """Tests lookup behavior against injection payloads, metacharacters, emojis, and massive inputs."""
        hostile_inputs = [
            "'; DROP TABLE modules; --",
            "<script>alert('XSS')</script>",
            "(((((((((([a-z]+))))))))))",
            ".*?^$[]{}|()\\",
            "SELECT * FROM items WHERE 1=1",
            "🚀💥🛸🛰️🛡️",
            "A" * 20000,
            "\x00\x01\x02\x03\x04\x05",
            "\n" * 500,
            "   \t   \r\n   ",
        ]
        for inp in hostile_inputs:
            try:
                res = lookup_module(inp)
                # It should either return None or a dict without crashing
                self.assertTrue(res is None or isinstance(res, dict))
            except Exception as exc:
                self.fail(f"lookup_module crashed on hostile input '{inp[:30]}...': {exc}")

    def test_ship_lookup_boundary_and_concurrency(self):
        """Verifies lookup_ship under multithreaded lookups and whitespace edges."""
        self.assertIsNone(lookup_ship(""))
        self.assertIsNone(lookup_ship("   "))
        self.assertIsNone(lookup_ship(None))
        self.assertIsNone(lookup_ship("NonExistentHull_XYZ"))

        rifter = lookup_ship("Rifter")
        self.assertIsNotNone(rifter)
        self.assertEqual(rifter.get("class"), "Frigate")

        # Concurrency check
        def ship_worker():
            for _ in range(500):
                self.assertIsNotNone(lookup_ship("Rifter"))
                self.assertIsNone(lookup_ship("   "))

        threads = [threading.Thread(target=ship_worker) for _ in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()


class TestAdversarialOreRefining(unittest.TestCase):
    """Adversarial stress testing for ore refining calculations in core.eve_market_data."""

    def test_extreme_batch_numbers_trillion_units(self):
        """Stress tests extreme quantity scaling up to 10^12 units (1 trillion units = 10^10 batches)."""
        units = 10**12
        batches = units / 100.0  # 10,000,000,000

        # Concentrated Veldspar: base 436 Tritanium
        res_conc = calculate_reprocessing_yield("Compressed Concentrated Veldspar", units, 1.0, 0.0)
        expected_trit = 436 * int(batches)
        self.assertEqual(res_conc.get("Tritanium"), expected_trit)
        self.assertEqual(res_conc.get("Tritanium"), 4_360_000_000_000)

        # Dense Veldspar: base 457 Tritanium
        res_dense = calculate_reprocessing_yield("Compressed Dense Veldspar", units, 1.0, 0.0)
        self.assertEqual(res_dense.get("Tritanium"), 4_570_000_000_000)

        # Base Veldspar: base 415 Tritanium
        res_base = calculate_reprocessing_yield("Compressed Veldspar", units, 1.0, 0.0)
        self.assertEqual(res_base.get("Tritanium"), 4_150_000_000_000)

        # Multi-mineral ore: Glossy Scordite (381 Trit, 190 Pyerite)
        res_scordite = calculate_reprocessing_yield("Compressed Glossy Scordite", units, 1.0, 0.0)
        self.assertEqual(res_scordite.get("Tritanium"), 3_810_000_000_000)
        self.assertEqual(res_scordite.get("Pyerite"), 1_900_000_000_000)

        # Multi-mineral ore: Spodumain (4800 Trit, 960 Pyer, 160 Mex, 80 Iso)
        res_spod = calculate_reprocessing_yield("Compressed Spodumain", units, 1.0, 0.0)
        self.assertEqual(res_spod.get("Tritanium"), 48_000_000_000_000)
        self.assertEqual(res_spod.get("Pyerite"), 9_600_000_000_000)
        self.assertEqual(res_spod.get("Mexallon"), 1_600_000_000_000)
        self.assertEqual(res_spod.get("Isogen"), 800_000_000_000)

    def test_zero_negative_and_over_efficiency(self):
        """Verifies clamping and boundary handling for efficiency rates."""
        # 0.0 efficiency -> empty dict
        self.assertEqual(calculate_reprocessing_yield("Veldspar", 1000, 0.0, 0.0), {})
        self.assertEqual(reprocess_ore("Veldspar", 0.0), {})

        # Negative efficiency -> clamped to 0.0 -> empty dict
        self.assertEqual(calculate_reprocessing_yield("Veldspar", 1000, -0.5, 0.0), {})
        self.assertEqual(reprocess_ore("Veldspar", -1.0), {})

        # Over-efficiency (e.g. 1.5) -> clamped to 1.0 (no free duplication)
        res_clamped = calculate_reprocessing_yield("Veldspar", 100, 1.5, 0.0)
        res_max = calculate_reprocessing_yield("Veldspar", 100, 1.0, 0.0)
        self.assertEqual(res_clamped, res_max)
        self.assertEqual(res_clamped.get("Tritanium"), 415)

    def test_fractional_tax_scaling_and_confiscatory_tax(self):
        """Validates exact fractional tax percentages and 100%+ confiscatory tax rates."""
        # Standard 5% station tax on 100 units (1 batch) of Veldspar (415)
        # 415 * 1.0 * (1 - 0.05) = 415 * 0.95 = 394.25 -> floor = 394
        res_5pct = calculate_reprocessing_yield("Veldspar", 100, 1.0, 0.05)
        self.assertEqual(res_5pct.get("Tritanium"), 394)

        # Fractional custom tax: 3.75% tax (0.0375)
        # 415 * 1.0 * (1 - 0.0375) = 415 * 0.9625 = 399.4375 -> floor = 399
        res_frac = calculate_reprocessing_yield("Veldspar", 100, 1.0, 0.0375)
        self.assertEqual(res_frac.get("Tritanium"), 399)

        # 0.1% tax (0.001)
        # 415 * 1.0 * (1 - 0.001) = 415 * 0.999 = 414.585 -> floor = 414
        res_small_tax = calculate_reprocessing_yield("Veldspar", 100, 1.0, 0.001)
        self.assertEqual(res_small_tax.get("Tritanium"), 414)

        # 100% tax (1.0) -> empty dict
        self.assertEqual(calculate_reprocessing_yield("Veldspar", 1000, 1.0, 1.0), {})

        # Confiscatory tax > 100% (1.5) -> clamped to 0.0 -> empty dict
        self.assertEqual(calculate_reprocessing_yield("Veldspar", 1000, 1.0, 1.5), {})

        # Negative tax -> cannot exceed 100% yield
        res_neg_tax = calculate_reprocessing_yield("Veldspar", 100, 1.0, -0.2)
        self.assertEqual(res_neg_tax.get("Tritanium"), 415)

    def test_composite_mineral_calculations_all_ores(self):
        """Validates all 15 base ores, enhanced tiers, and compression variations."""
        for base_ore, expected_minerals in ORE_REPROCESSING_TABLE.items():
            # 1. Base ore uncompressed
            res_base = reprocess_ore(base_ore, 1.0)
            self.assertEqual(res_base, expected_minerals, f"Base ore {base_ore} yield mismatch")

            # 2. Compressed prefix
            res_comp = reprocess_ore(f"Compressed {base_ore}", 1.0)
            self.assertEqual(res_comp, expected_minerals, f"Compressed {base_ore} yield mismatch")

            # 3. Batch Compressed prefix
            res_batch = reprocess_ore(f"Batch Compressed {base_ore}", 1.0)
            self.assertEqual(res_batch, expected_minerals, f"Batch Compressed {base_ore} yield mismatch")

            # 4. Lowercase variation
            res_lower = reprocess_ore(f"compressed {base_ore.lower()}", 1.0)
            self.assertEqual(res_lower, expected_minerals, f"Lowercase compressed {base_ore} yield mismatch")

            # 5. Surrounding whitespace variation
            res_ws = reprocess_ore(f"   Compressed {base_ore}   ", 1.0)
            self.assertEqual(res_ws, expected_minerals, f"Whitespace compressed {base_ore} yield mismatch")

    def test_enhanced_ore_shadowing_resistance(self):
        """Verifies that every enhanced variant is NOT shadowed by its shorter base name."""
        pairs = [
            ("Concentrated Veldspar", "Veldspar"),
            ("Dense Veldspar", "Veldspar"),
            ("Condensed Scordite", "Scordite"),
            ("Glossy Scordite", "Scordite"),
            ("Solid Pyroxeres", "Pyroxeres"),
            ("Viscous Pyroxeres", "Pyroxeres"),
            ("Azure Plagioclase", "Plagioclase"),
            ("Rich Plagioclase", "Plagioclase"),
            ("Silvery Omber", "Omber"),
            ("Golden Omber", "Omber"),
            ("Luminous Kernite", "Kernite"),
            ("Fiery Kernite", "Kernite"),
            ("Pure Jaspet", "Jaspet"),
            ("Pristine Jaspet", "Jaspet"),
        ]
        for enhanced, base in pairs:
            if enhanced in ORE_REPROCESSING_TABLE and base in ORE_REPROCESSING_TABLE:
                enh_yield = ORE_REPROCESSING_TABLE[enhanced]
                base_yield = ORE_REPROCESSING_TABLE[base]

                # Direct enhanced
                self.assertEqual(reprocess_ore(enhanced, 1.0), enh_yield)
                # Compressed enhanced
                self.assertEqual(reprocess_ore(f"Compressed {enhanced}", 1.0), enh_yield)
                # Must be strictly greater than base in its primary mineral
                primary_min = list(base_yield.keys())[0]
                self.assertGreater(
                    enh_yield[primary_min],
                    base_yield[primary_min],
                    f"{enhanced} primary mineral must exceed {base}",
                )


class TestAdversarialKillmailSlotDeduction(unittest.TestCase):
    """Adversarial stress testing and throughput benchmarking for KillmailParser._deduce_slot."""

    def test_killmail_slot_20000_benchmark(self):
        """Measures 20,000 slot deduction lookups under mixed hits/misses (< 0.20s total)."""
        pool = [
            "Damage Control II",
            "1MN Afterburner II",
            "Small Pulse Laser",
            "Warp Scrambler II",
            "500MN Microwarpdrive II",
            "Hobgoblin II",
            "High-grade Snake Alpha",
            "Tritanium",
            "Nanite Repair Paste",
            "   ",
            "",
            "UnknownCorruptedItem_XYZ",
        ]
        queries = [pool[i % len(pool)] for i in range(20000)]

        t0 = time.perf_counter()
        for q in queries:
            _ = KillmailParser._deduce_slot(q)
        elapsed = time.perf_counter() - t0

        self.assertLess(
            elapsed,
            0.20,
            f"20,000 slot lookups took {elapsed:.4f}s (exceeded 0.20s budget, {elapsed/20000*1e6:.2f} us/op)",
        )

    def test_unknown_drones_fighters_implants_commodities(self):
        """Verifies that non-module items are safely categorized as 'cargo'."""
        non_module_items = [
            # Drones
            "Hobgoblin I",
            "Hobgoblin II",
            "Hammerhead II",
            "Ogre II",
            "Warrior II",
            "Vespa EC-600",
            "Gila",
            # Fighters
            "Dragonfly I",
            "Einherji II",
            "Firbolg I",
            "Gram I",
            "Mantis I",
            # Implants & Boosters
            "High-grade Snake Alpha",
            "Zainou 'Gnome' Shield Management SM-705",
            "Cybernetic Subprocessor - Basic",
            "Standard Blue Pill Booster",
            # Commodities & Industrial materials
            "Tritanium",
            "Pyerite",
            "Mexallon",
            "Isogen",
            "Nanite Repair Paste",
            "Liquid Ozone",
            "Heavy Water",
            "Spiced Wine",
            "Exotic Dancers, Female",
            # Blueprints & Corpses
            "Rifter Blueprint",
            "Raven Blueprint",
            "Male Corpse",
            "Female Corpse",
        ]
        for item in non_module_items:
            slot = KillmailParser._deduce_slot(item)
            self.assertEqual(slot, "cargo", f"Item '{item}' should be deduced as 'cargo', got '{slot}'")

    def test_killmail_slot_hostile_inputs(self):
        """Verifies _deduce_slot resilience against hostile inputs."""
        hostiles = [
            None,
            "",
            "   ",
            "\t\r\n",
            "A" * 10000,
            "!@#$%^&*()_+",
            "<svg onload=alert(1)>",
            "🚀🛸💥",
            "\x00\x01\x02",
        ]
        for h in hostiles:
            try:
                slot = KillmailParser._deduce_slot(h)
                self.assertEqual(slot, "cargo")
            except Exception as exc:
                self.fail(f"_deduce_slot crashed on input {repr(h)[:30]}: {exc}")

    def test_concurrent_killmail_slot_deduction(self):
        """16 concurrent threads executing 1,000 slot deductions each."""
        thread_count = 16
        queries_per_thread = 1000
        errors: List[str] = []

        def worker(tid: int):
            try:
                for i in range(queries_per_thread):
                    item = "Damage Control II" if i % 2 == 0 else "Hobgoblin II"
                    expected = "low" if i % 2 == 0 else "cargo"
                    slot = KillmailParser._deduce_slot(item)
                    if slot != expected:
                        errors.append(f"Thread {tid} expected {expected}, got {slot}")
            except Exception as exc:
                errors.append(f"Thread {tid} crashed: {exc}")

        threads = [threading.Thread(target=worker, args=(t,)) for t in range(thread_count)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.assertEqual(len(errors), 0, f"Concurrent killmail slot deduction errors: {errors}")


class TestAdversarialLifecycleAndTabs(unittest.TestCase):
    """Adversarial stress testing for lifecycle shutdown and tab exports."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance()
        if not cls.app:
            cls.app = QApplication(["A.U.R.A_Adv_Test", "-platform", "offscreen"])

    def test_lifecycle_shutdown_multi_timer_stress(self):
        """Verifies shutdown_application stops all active timers across all tabs."""
        timers = [QTimer() for _ in range(3)]
        for t in timers:
            t.setInterval(1000)
            t.start()
            self.assertTrue(t.isActive())

        mock_window = SimpleNamespace(
            anokis_tab=SimpleNamespace(poll_timer=timers[0]),
            map_tab=SimpleNamespace(_prune_timer=timers[1]),
            combat_tab=SimpleNamespace(_timer=timers[2]),
        )

        shutdown_application(mock_window)

        for i, t in enumerate(timers):
            self.assertFalse(t.isActive(), f"Timer {i} was not stopped during shutdown")

    def test_lifecycle_shutdown_corrupted_attributes(self):
        """Verifies shutdown_application handles corrupted timer objects and broken stop methods."""
        class BrokenTimer:
            def isActive(self):
                return True
            def stop(self):
                raise RuntimeError("Hardware timer failure simulation")

        mock_window = SimpleNamespace(
            combat_tab=SimpleNamespace(_timer=BrokenTimer()),
            map_tab=None,
            anokis_tab=SimpleNamespace(poll_timer="not_a_timer"),
            tray_icon=None,
        )

        # Must not raise an exception; errors must be caught and logged
        try:
            shutdown_application(mock_window)
        except Exception as exc:
            self.fail(f"shutdown_application failed on corrupted tab/timer states: {exc}")

    def test_ui_tabs_module_introspection(self):
        """Verifies all 9 top-level tabs are properly exported in __all__ and inherit from QWidget."""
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
        for tab_name in expected_tabs:
            self.assertTrue(hasattr(ui.tabs, tab_name), f"ui.tabs missing attribute {tab_name}")
            tab_cls = getattr(ui.tabs, tab_name)
            self.assertTrue(issubclass(tab_cls, QWidget), f"{tab_name} is not a QWidget subclass")


if __name__ == "__main__":
    unittest.main()
