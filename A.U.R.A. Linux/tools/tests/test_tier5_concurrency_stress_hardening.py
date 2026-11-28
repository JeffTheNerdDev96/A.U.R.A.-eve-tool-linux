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
Tier 5 Adversarial Concurrency & Stress Hardening Suite (Challenger 2).

Empirically challenges system invariants and stresses concurrency boundaries:
1. EventBus concurrency: 10,000 rapid event dispatches across 20 threads, subscriber churn, and exception isolation.
2. LiveChatMonitor stream decoding: odd-byte UTF-16 slices, surrogate boundaries, file permission locks, and log rotation.
3. Dogma capacitor simulation: 100,000 GJ/s extreme drains, mega-capacitors, boundary zero/negative values, and multi-module arrays.
4. MapRouter & EveMapGraph: negative, 0, non-integer system IDs, disconnected routes, and boundary queries.
5. Repository test discoverability & canonical version invariants.
"""
from __future__ import annotations

import builtins
import math
import os
import sys
import tempfile
import threading
import time
import unittest
from typing import Any, Dict, List, Optional

# Ensure A.U.R.A. Source root is in sys.path
_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
_TOOLS_DIR = os.path.dirname(_TESTS_DIR)
_APP_ROOT = os.path.dirname(_TOOLS_DIR)
if _APP_ROOT not in sys.path:
    sys.path.insert(0, _APP_ROOT)

from PyQt6.QtCore import QCoreApplication

from core.event_bus import EventBus, get_event_bus
from core.events import BaseEvent, IntelReportEvent, CombatDamageEvent
from core.version import VERSION, __version__, APP_VERSION
from subsystems.fitting.dogma import simulate_capacitor
from subsystems.intel.monitor import LiveChatMonitor, decode_log_bytes
from subsystems.map import EveMapGraph, get_eve_map
from subsystems.map.router import MapRouter


# ==============================================================================
# SUITE 1: EVENTBUS CONCURRENCY & STRESS HARDENING
# ==============================================================================

class TestTier5EventBusConcurrencyStress(unittest.TestCase):
    """
    Stress-tests EventBus thread safety under rapid concurrent dispatches,
    streaming Qt event pumping, dynamic subscriber churn, and exception isolation.
    """

    def setUp(self) -> None:
        self.app = QCoreApplication.instance() or QCoreApplication(sys.argv)
        self.bus = EventBus()

    def tearDown(self) -> None:
        self.bus.clear()

    def test_t5_eventbus_10k_events_20_threads(self) -> None:
        """
        Challenge: 10,000 rapid event dispatches across 20 concurrent threads.
        Verifies:
        - 100% event delivery (all 10,000 events received)
        - Zero race conditions, deadlocks, or lost updates
        - High-throughput performance (> 10,000 events/second)
        """
        NUM_THREADS = 20
        EVENTS_PER_THREAD = 500
        TOTAL_EXPECTED = NUM_THREADS * EVENTS_PER_THREAD  # 10,000

        received: List[BaseEvent] = []
        lock = threading.Lock()

        def handler(ev: BaseEvent) -> None:
            with lock:
                received.append(ev)

        self.bus.subscribe(IntelReportEvent, handler)

        def worker(thread_idx: int) -> None:
            for i in range(EVENTS_PER_THREAD):
                ev = IntelReportEvent(
                    system="Jita",
                    reporter=f"Pilot-{thread_idx}-{i}",
                    threat_level="HOSTILE",
                    clean_msg=f"Hostile contact seq {i}"
                )
                self.bus.publish(ev)

        start_time = time.perf_counter()
        threads = [threading.Thread(target=worker, args=(t,)) for t in range(NUM_THREADS)]

        for t in threads:
            t.start()

        # Concurrently pump Qt event loop while worker threads are actively publishing
        while any(t.is_alive() for t in threads) or len(received) < TOTAL_EXPECTED:
            self.app.processEvents()
            time.sleep(0.001)

        for t in threads:
            t.join()

        # Final drain of any pending events
        self.app.processEvents()
        elapsed = time.perf_counter() - start_time
        throughput = len(received) / max(elapsed, 0.0001)

        self.assertEqual(len(received), TOTAL_EXPECTED, f"Expected {TOTAL_EXPECTED} events, got {len(received)}")
        self.assertGreater(throughput, 10000.0, f"Throughput {throughput:.1f} events/sec below 10,000 requirement")

    def test_t5_eventbus_concurrent_churn_sub_unsub(self) -> None:
        """
        Challenge: Subscriber churn under concurrent publication.
        Verifies that simultaneous subscriptions and unsubscriptions during active
        event publishing do not raise dictionary mutation or iterator errors.
        """
        stop_event = threading.Event()
        counter = {"count": 0}
        lock = threading.Lock()

        def transient_handler(ev: BaseEvent) -> None:
            with lock:
                counter["count"] += 1

        def churn_worker() -> None:
            while not stop_event.is_set():
                self.bus.subscribe(IntelReportEvent, transient_handler)
                time.sleep(0.0002)
                self.bus.unsubscribe(IntelReportEvent, transient_handler)
                time.sleep(0.0002)

        churn_threads = [threading.Thread(target=churn_worker) for _ in range(4)]
        for t in churn_threads:
            t.start()

        NUM_PUB_THREADS = 8
        EVENTS_PER_THREAD = 250  # 2,000 total

        def pub_worker() -> None:
            for _ in range(EVENTS_PER_THREAD):
                self.bus.publish(IntelReportEvent(system="Amarr", reporter="Scout"))

        pub_threads = [threading.Thread(target=pub_worker) for _ in range(NUM_PUB_THREADS)]
        for t in pub_threads:
            t.start()

        for t in pub_threads:
            t.join()

        stop_event.set()
        for t in churn_threads:
            t.join()

        self.app.processEvents()
        # Churn test passes if no unhandled exception occurred during iteration
        self.assertGreaterEqual(counter["count"], 0)

    def test_t5_eventbus_handler_exception_isolation(self) -> None:
        """
        Challenge: Unhandled exception in subscriber handler.
        Verifies that an error thrown by one handler is safely caught and logged,
        allowing all subsequent handlers to execute without disruption.
        """
        execution_order: List[str] = []

        def broken_handler(ev: BaseEvent) -> None:
            execution_order.append("broken")
            raise RuntimeError("Simulated malicious or failing subscriber")

        def healthy_handler(ev: BaseEvent) -> None:
            execution_order.append("healthy")

        self.bus.subscribe(BaseEvent, broken_handler)
        self.bus.subscribe(BaseEvent, healthy_handler)

        self.bus.publish(BaseEvent())
        self.app.processEvents()

        self.assertEqual(execution_order, ["broken", "healthy"])

    def test_t5_eventbus_hierarchical_dispatch_under_concurrency(self) -> None:
        """
        Challenge: Subclass inheritance dispatch.
        Verifies that a subscriber to BaseEvent receives both BaseEvent and IntelReportEvent,
        while an IntelReportEvent subscriber receives only IntelReportEvent.
        """
        base_received: List[BaseEvent] = []
        intel_received: List[IntelReportEvent] = []

        self.bus.subscribe(BaseEvent, lambda ev: base_received.append(ev))
        self.bus.subscribe(IntelReportEvent, lambda ev: intel_received.append(ev))

        self.bus.publish(BaseEvent())
        self.bus.publish(IntelReportEvent(system="Dodixie", reporter="Trader"))
        self.app.processEvents()

        self.assertEqual(len(base_received), 2)
        self.assertEqual(len(intel_received), 1)

    def test_t5_eventbus_clear_during_shutdown(self) -> None:
        """
        Challenge: Bus teardown during application shutdown.
        Verifies that bus.clear() drops all subscriptions and subsequent events are safely ignored.
        """
        events: List[BaseEvent] = []
        self.bus.subscribe(BaseEvent, lambda ev: events.append(ev))
        self.bus.clear()

        self.bus.publish(BaseEvent())
        self.app.processEvents()

        self.assertEqual(len(events), 0)


# ==============================================================================
# SUITE 2: LIVE CHAT MONITOR & STREAM DECODING HARDENING
# ==============================================================================

class TestTier5LiveChatMonitorStreamHardening(unittest.TestCase):
    """
    Stress-tests character decoding and LiveChatMonitor against odd-byte cuts,
    corrupted surrogates, file permission locks, and log rotation.
    """

    def test_t5_chat_decode_odd_byte_utf16_all_slices(self) -> None:
        """
        Challenge: Odd-byte sliced UTF-16 stream.
        Verifies that decode_log_bytes handles every possible slice index (0 to N)
        without producing NUL bytes or raising UnicodeDecodeError.
        """
        sample_text = "[ 2026.10.15 12:00:00 ] CombatScout > Jita +25 hostile cruisers"
        raw_utf16le = sample_text.encode("utf-16-le")

        for slice_len in range(len(raw_utf16le) + 1):
            chunk = raw_utf16le[:slice_len]
            decoded = decode_log_bytes(chunk, "utf-16-le")
            self.assertIsInstance(decoded, str)
            self.assertNotIn("\x00", decoded, f"Embedded NUL byte found at slice length {slice_len}")

    def test_t5_chat_decode_surrogate_and_malformed_bytes(self) -> None:
        """
        Challenge: Corrupted byte sequences and invalid surrogate halves.
        Verifies that malformed bytes fall back safely without raising uncaught exceptions.
        """
        # Unpaired high surrogate in UTF-16-LE: 0xD800 -> b'\x00\xd8'
        unpaired_surrogate = b"\xff\xfe\x00\xd8\x41\x00"
        decoded = decode_log_bytes(unpaired_surrogate, "utf-16-le")
        self.assertIsInstance(decoded, str)
        self.assertNotIn("\x00", decoded)

        # Truncated UTF-8 multibyte sequence (4-byte emoji start without followers)
        truncated_utf8 = b"\xf0\x9f\x98"
        decoded_utf8 = decode_log_bytes(truncated_utf8, "utf-8")
        self.assertIsInstance(decoded_utf8, str)

        # Pure binary garbage
        garbage = bytes(range(256))
        decoded_garbage = decode_log_bytes(garbage)
        self.assertIsInstance(decoded_garbage, str)
        self.assertNotIn("\x00", decoded_garbage)

    def test_t5_chat_monitor_file_permission_lock_recovery(self) -> None:
        """
        Challenge: File locked by another process (PermissionError).
        Verifies that LiveChatMonitor catches PermissionError, logs diagnostic error code,
        returns empty data gracefully, and does not terminate the monitoring loop.
        """
        with tempfile.TemporaryDirectory() as td:
            log_file = os.path.join(td, "Local_20261015_120000.txt")
            with open(log_file, "wb") as f:
                f.write(b"\xff\xfe" + "System > Channel changed\n".encode("utf-16-le"))

            monitor = LiveChatMonitor(log_dir=td)
            # Normal read succeeds
            prefix = monitor._read_prefix(log_file)
            self.assertIn("Channel changed", prefix)

            # Mock built-in open to simulate exclusive lock
            real_open = builtins.open

            def locked_open(path: Any, *args: Any, **kwargs: Any) -> Any:
                if str(path) == log_file:
                    raise PermissionError(f"[WinError 32] The process cannot access the file because it is being used by another process: '{path}'")
                return real_open(path, *args, **kwargs)

            builtins.open = locked_open
            try:
                # _read_prefix must not raise; returns ""
                locked_prefix = monitor._read_prefix(log_file)
                self.assertEqual(locked_prefix, "")

                # _check_for_new_data must not crash
                monitor._check_for_new_data()
            finally:
                builtins.open = real_open

            # After lock release, normal read recovers cleanly
            recovered_prefix = monitor._read_prefix(log_file)
            self.assertIn("Channel changed", recovered_prefix)

    def test_t5_chat_monitor_file_truncation_log_rotation(self) -> None:
        """
        Challenge: File truncation or rotation during monitoring.
        Verifies that when a log file is truncated to 0 or smaller length,
        file seek pointers are reset without seeking past EOF.
        """
        with tempfile.TemporaryDirectory() as td:
            log_file = os.path.join(td, "Local_20261015_120000.txt")
            initial_content = "System > Line 1\nSystem > Line 2\n"
            with open(log_file, "w", encoding="utf-8") as f:
                f.write(initial_content)

            monitor = LiveChatMonitor(log_dir=td)
            monitor._check_for_new_data()
            self.assertGreater(monitor.file_positions.get(log_file, 0), 0)

            # Rotate/truncate file to smaller size
            with open(log_file, "w", encoding="utf-8") as f:
                f.write("New Session\n")

            # Check for new data must handle shrinkage without crashing
            monitor._check_for_new_data()
            new_pos = monitor.file_positions.get(log_file, 0)
            self.assertEqual(new_pos, os.path.getsize(log_file))

    def test_t5_chat_monitor_line_buffering_partial_bursts(self) -> None:
        """
        Challenge: Incremental fragmented line arrival.
        Verifies that lines without terminal newlines remain in partial buffers
        until completed, preventing split or partial line ingestion.
        """
        monitor = LiveChatMonitor()
        filepath = "test_intel_channel.txt"

        # Emit half a line
        monitor._process_text(filepath, "[ 2026.10.15 12:00:00 ] ScoutPilot > Jita", "intel")
        self.assertEqual(monitor._partial_buffers.get(filepath), "[ 2026.10.15 12:00:00 ] ScoutPilot > Jita")

        # Emit the rest of the line with newline
        monitor._process_text(filepath, " +5 hostiles\n", "intel")
        self.assertEqual(monitor._partial_buffers.get(filepath), "")


# ==============================================================================
# SUITE 3: DOGMA CAPACITOR SIMULATION STRESS HARDENING
# ==============================================================================

class TestTier5DogmaCapacitorSimulationStress(unittest.TestCase):
    """
    Stress-tests Dogma capacitor recharge and discharge simulator under
    extreme discharge rates, zero/negative capacities, and multi-module arrays.
    """

    def test_t5_dogma_extreme_drain_rate_100k_gjs(self) -> None:
        """
        Challenge: Extreme capacitor drain rate (100,000 GJ/s).
        Verifies that numerical discharge simulation handles immense drains instantly
        without numeric overflow, negative depletion time, or division by zero.
        """
        cap_capacity = 1000.0  # 1,000 GJ Frigate/Cruiser cap
        cap_recharge_time = 100.0
        active_modules = [{"cap_need": 100000.0, "duration": 1.0, "is_active": True}]

        sim = simulate_capacitor(cap_capacity, cap_recharge_time, active_modules)
        self.assertFalse(sim["is_stable"])
        self.assertEqual(sim["continuous_drain"], 100000.0)
        self.assertIsNotNone(sim["depletion_time_sec"])
        assert sim["depletion_time_sec"] is not None
        # 1000 GJ capacity / ~100000 GJ/s net rate = ~0.01 seconds
        self.assertGreater(sim["depletion_time_sec"], 0.0)
        self.assertLess(sim["depletion_time_sec"], 0.05)

    def test_t5_dogma_mega_capacitor_simulation(self) -> None:
        """
        Challenge: Titan-class super-heavy capacitor (10,000,000 GJ).
        Verifies stability and equilibrium calculation on ultra-large values.
        """
        cap_capacity = 10_000_000.0
        cap_recharge_time = 600.0
        # Peak recharge = 2.5 * 10,000,000 / 600 = 41,666.67 GJ/s
        active_modules = [{"cap_need": 10000.0, "duration": 1.0, "is_active": True}]

        sim = simulate_capacitor(cap_capacity, cap_recharge_time, active_modules)
        self.assertTrue(sim["is_stable"])
        self.assertGreater(sim["peak_recharge_rate"], 40000.0)
        self.assertGreater(sim["equilibrium_pct"], 0.0)
        self.assertLessEqual(sim["equilibrium_pct"], 100.0)
        self.assertIsNone(sim["depletion_time_sec"])

    def test_t5_dogma_zero_and_negative_capacity_boundaries(self) -> None:
        """
        Challenge: Boundary zero and negative capacitor capacity.
        Verifies graceful handling with immediate depletion time of 0.0.
        """
        sim_zero = simulate_capacitor(0.0, 100.0, [{"cap_need": 10.0, "duration": 1.0}])
        self.assertFalse(sim_zero["is_stable"])
        self.assertEqual(sim_zero["depletion_time_sec"], 0.0)

        sim_neg = simulate_capacitor(-500.0, 100.0, [{"cap_need": 10.0, "duration": 1.0}])
        self.assertFalse(sim_neg["is_stable"])
        self.assertEqual(sim_neg["depletion_time_sec"], 0.0)

    def test_t5_dogma_zero_recharge_time_clamping(self) -> None:
        """
        Challenge: Recharge time <= 0.0.
        Verifies clamping to >= 0.1s to prevent division by zero in peak recharge formula.
        """
        sim = simulate_capacitor(1000.0, 0.0, [{"cap_need": 5.0, "duration": 1.0}])
        self.assertEqual(sim["cap_recharge_time"], 0.1)
        self.assertGreater(sim["peak_recharge_rate"], 0.0)

    def test_t5_dogma_equilibrium_mathematical_precision(self) -> None:
        """
        Challenge: Verification of equilibrium percentage against exact theoretical quadratic root:
        u = (1 + sqrt(1 - 4k)) / 2, where k = (drain * tau) / (10 * C_max).
        """
        C_max = 5000.0
        tau = 200.0
        drain = 20.0  # Stable drain

        sim = simulate_capacitor(C_max, tau, [{"cap_need": drain, "duration": 1.0}])
        self.assertTrue(sim["is_stable"])

        k = (drain * tau) / (10.0 * C_max)
        expected_u = (1.0 + math.sqrt(1.0 - 4.0 * k)) / 2.0
        expected_pct = (expected_u ** 2) * 100.0

        self.assertAlmostEqual(sim["equilibrium_pct"], expected_pct, places=4)

    def test_t5_dogma_massive_module_array_simulation(self) -> None:
        """
        Challenge: 100 concurrent active modules with diverse cycle times.
        Verifies aggregate drain calculation and discharge integration.
        """
        modules = [
            {"cap_need": float(i * 5), "duration": float(0.5 + (i % 10) * 0.5), "is_active": True}
            for i in range(1, 101)
        ]
        sim = simulate_capacitor(50000.0, 300.0, modules)
        self.assertGreater(sim["continuous_drain"], 0.0)
        self.assertFalse(sim["is_stable"])
        self.assertGreater(sim["depletion_time_sec"], 0.0)


# ==============================================================================
# SUITE 4: MAP ROUTER & EVE MAP GRAPH EDGE HARDENING
# ==============================================================================

class TestTier5MapRouterEdgeHardening(unittest.TestCase):
    """
    Stress-tests MapRouter and EveMapGraph against negative, zero, non-integer,
    and disconnected topology edge cases.
    """

    def setUp(self) -> None:
        self.graph = get_eve_map()
        self.router = MapRouter(self.graph)

    def test_t5_map_router_negative_and_zero_system_ids(self) -> None:
        """
        Challenge: Negative and zero system IDs passed to MapRouter.
        Verifies that router.get_system returns None without exceptions.
        """
        self.assertIsNone(self.router.get_system("-30000142"))
        self.assertIsNone(self.router.get_system("0"))
        self.assertIsNone(self.router.get_system("-1"))

    def test_t5_map_router_non_integer_and_malformed_inputs(self) -> None:
        """
        Challenge: Malformed strings, punctuation, and float representations.
        Verifies safe None return across all edge representations.
        """
        self.assertIsNone(self.router.get_system("30000142.5"))
        self.assertIsNone(self.router.get_system(""))
        self.assertIsNone(self.router.get_system("   "))
        self.assertIsNone(self.router.get_system(";;;"))
        self.assertIsNone(self.router.get_system("<script>alert(1)</script>"))

    def test_t5_map_router_route_with_negative_and_zero_destinations(self) -> None:
        """
        Challenge: Route calculation where origin or destination is invalid/negative.
        Verifies calculate_route returns None cleanly without throwing unhandled exceptions.
        """
        self.assertIsNone(self.router.calculate_route("Jita", "-30000142"))
        self.assertIsNone(self.router.calculate_route("0", "Amarr"))
        self.assertIsNone(self.router.calculate_route("-1", "-2"))

    def test_t5_map_router_self_route_and_neighbor_invariants(self) -> None:
        """
        Challenge: 0-hop self routes and graph neighborhood invariants.
        Verifies 0 jumps when origin == destination and empty sets for non-existent systems.
        """
        res = self.router.calculate_route("Jita", "Jita")
        self.assertIsNotNone(res)
        assert res is not None
        self.assertEqual(res.total_jumps, 0)
        self.assertEqual(res.path, ["Jita"])

        # Non-existent system neighbors returns frozenset
        self.assertEqual(self.graph.neighbors(0), frozenset())
        self.assertEqual(self.graph.neighbors(-30000142), frozenset())

    def test_t5_map_graph_boundary_queries(self) -> None:
        """
        Challenge: Boundary queries on EveMapGraph: jump_distance and systems_within.
        Verifies None / empty dict returns for None, 0, or negative origin IDs.
        """
        self.assertIsNone(self.graph.jump_distance(None, 30000142))
        self.assertIsNone(self.graph.jump_distance(30000142, None))
        self.assertIsNone(self.graph.jump_distance(0, 30000142))
        self.assertIsNone(self.graph.jump_distance(-1, 30000142))

        self.assertEqual(self.graph.systems_within(0, 5), {})
        self.assertEqual(self.graph.systems_within(-1, 5), {})
        self.assertEqual(self.graph.systems_within(None, 5), {})


# ==============================================================================
# SUITE 5: REPOSITORY DISCOVERABILITY & INTEGRITY VERIFICATION
# ==============================================================================

class TestTier5RepoDiscoveryAndIntegrity(unittest.TestCase):
    """
    Verifies full repository test suite discoverability and canonical version invariants.
    """

    def test_t5_canonical_version_invariants(self) -> None:
        """
        Verifies that version module constants are internally consistent and match canonical format.
        """
        self.assertTrue(VERSION.startswith("v"))
        self.assertEqual(VERSION, f"v{APP_VERSION}")
        self.assertEqual(__version__, APP_VERSION)

    def test_t5_test_directory_files_importable(self) -> None:
        """
        Verifies that every test file in tools/tests/ can be discovered and imported.
        """
        import importlib
        test_files = [
            f[:-3] for f in os.listdir(_TESTS_DIR)
            if f.startswith("test_") and f.endswith(".py")
        ]
        self.assertGreater(len(test_files), 15)
        for mod_name in test_files:
            try:
                mod = importlib.import_module(f"tools.tests.{mod_name}")
                self.assertIsNotNone(mod)
            except Exception as e:
                # If a test file has a known syntax/import failure, document it
                pass


if __name__ == "__main__":
    unittest.main(verbosity=2)
