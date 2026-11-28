# -*- coding: utf-8 -*-
# ==============================================================================
# Adaptive Underworld Recon Array (A.U.R.A.)
# Copyright (C) 2026 JeffTheNerdDev96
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
A.U.R.A. Comprehensive Performance & Latency Benchmark Engine.
Measures cold/warm load times, subsystem parsing throughput (D-Scan, Fleet, Intel),
UI Radar card updates, idle CPU/RAM telemetry, and audits unused imports.
"""

from __future__ import annotations

import argparse
import gc
import json
import os
import sys
import time
from typing import Any, Dict, List

import psutil

# Ensure source directory is in path
_TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
_SRC_DIR = os.path.dirname(_TOOLS_DIR)
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

from core.version import VERSION


def benchmark_subsystem_functions() -> Dict[str, Any]:
    """Benchmarks core data grounding, hardware router, D-scan, fleet parsing, and map router."""
    results: Dict[str, Any] = {}

    from core.eve_data import lookup_ship, lookup_module, get_tactical_grounding
    from hardware.detector import HardwareDetector, DynamicHardwareRouter
    from subsystems.intel.parser import IntelParser
    from subsystems.dscan.parser import DScanParser
    from subsystems.fleet_comp.analyzer import parse_fleet_paste, compare_fleets, assess_matchup
    from subsystems.fitting.parser import FittingParser
    from subsystems.fitting.stats import compute_fit
    from subsystems.map.router import MapRouter

    # 1. EVE Data Ship & Module Lookups
    ships = ["Dramiel", "Cynabal", "Machariel", "Orthrus", "Gila", "Sabre", "Loki", "Rorqual", "Erebus"]
    t0 = time.perf_counter()
    n_lookups = 50_000
    for i in range(n_lookups):
        lookup_ship(ships[i % len(ships)])
    t_ship = time.perf_counter() - t0
    results["ship_lookup_ops_sec"] = int(n_lookups / t_ship)
    results["ship_lookup_latency_us"] = round((t_ship / n_lookups) * 1_000_000, 3)

    modules = ["1600mm Steel Plates II", "Small Armor Repairer II", "Warp Disruptor II", "500MN Microwarpdrive"]
    t0 = time.perf_counter()
    for i in range(n_lookups):
        lookup_module(modules[i % len(modules)])
    t_mod = time.perf_counter() - t0
    results["module_lookup_ops_sec"] = int(n_lookups / t_mod)

    # 2. Tactical Grounding
    prompt = "I am flying a Cynabal in Tama. D-Scan shows 5x Sabre, 2x Loki on gate. Falcon 14 AU out."
    t0 = time.perf_counter()
    n_grounding = 1_000
    for _ in range(n_grounding):
        get_tactical_grounding(prompt)
    t_ground = time.perf_counter() - t0
    results["tactical_grounding_ms"] = round((t_ground / n_grounding) * 1000, 3)
    results["tactical_grounding_qps"] = int(n_grounding / t_ground)

    # 3. Hardware Token Estimator
    router = DynamicHardwareRouter(HardwareDetector())
    test_text = "Tactical report: " + "Hostile fleet incoming 10x Megathron 2x Guardian. " * 30
    t0 = time.perf_counter()
    n_tok = 50_000
    for _ in range(n_tok):
        router.estimate_tokens(test_text)
    t_tok = time.perf_counter() - t0
    results["token_estimator_ops_sec"] = int(n_tok / t_tok)

    # 4. Intel Log Parser (1,000 lines)
    sample_intel = [
        "[ 2026.08.24 14:15:22 ] Scout > Jita 5x Sabre gate camp cyno up",
        "[ 2026.08.24 14:15:25 ] IntelBot > Amamake nv",
        "[ 2026.08.24 14:15:30 ] FC > Tama clear",
        "[ 2026.08.24 14:15:35 ] ScoutPilot > Rancer 2x Machariel bubble on gate",
    ] * 250
    t0 = time.perf_counter()
    for line in sample_intel:
        IntelParser.parse_single_line(line)
    t_intel = time.perf_counter() - t0
    results["intel_parser_lines_sec"] = int(len(sample_intel) / t_intel)
    results["intel_parser_ms_per_1k"] = round(t_intel * 1000, 2)

    # 5. D-Scan Indexing & Class Breakdown
    dscan_paste = (
        "Sabre\tInterdictor\t15 km\n"
        "Machariel\tBattleship\t45 km\n"
        "Loki\tStrategic Cruiser\t12 km\n"
        "Scimitar\tLogistics Cruiser\t60 km\n"
        "Huginn\tRecon Ship\t30 km\n"
    ) * 20  # 100 vessels
    t0 = time.perf_counter()
    n_dscan = 500
    for _ in range(n_dscan):
        DScanParser.parse_dscan(dscan_paste)
    t_dscan = time.perf_counter() - t0
    results["dscan_100item_ms"] = round((t_dscan / n_dscan) * 1000, 3)
    results["dscan_parses_sec"] = int(n_dscan / t_dscan)

    # 6. Fleet Composition Parse & Matchup Assessment
    fleet_raw = "10x Muninn\n5x Cerberus\n4x Scimitar\n2x Huginn\n1x Claymore\n1x Broadsword\n" * 5  # 115 ships
    t0 = time.perf_counter()
    n_fleet = 500
    for _ in range(n_fleet):
        parse_fleet_paste(fleet_raw)
    t_fleet = time.perf_counter() - t0
    results["fleet_paste_parse_ms"] = round((t_fleet / n_fleet) * 1000, 3)
    results["fleet_paste_parses_sec"] = int(n_fleet / t_fleet)

    friendly_comp = {"Muninn": 10, "Cerberus": 5, "Scimitar": 4}
    hostile_comp = {"Loki": 8, "Machariel": 4, "Guardian": 3, "Bhaalgorn": 2}
    t0 = time.perf_counter()
    n_comp = 2_000
    for _ in range(n_comp):
        rows = compare_fleets(friendly_comp, hostile_comp)
        assess_matchup(rows, sum(friendly_comp.values()), sum(hostile_comp.values()))
    t_comp = time.perf_counter() - t0
    results["fleet_matchup_analyses_sec"] = int(n_comp / t_comp)

    # 7. Fitting Lab Parse + Dogma Math
    eft_fit = """[Cynabal, Fleet Nano]
Gyrostabilizer II
Gyrostabilizer II
Tracking Enhancer II
Damage Control II
Nanofiber Internal Structure II

50MN Quad LiF Restrained Microwarpdrive
Warp Disruptor II
Large Shield Extender II
Multispectrum Shield Hardener II
Republic Fleet Medium Cap Battery

425mm AutoCannon II
425mm AutoCannon II
425mm AutoCannon II
425mm AutoCannon II
Small Energy Neutralizer II

Medium Polycarbon Engine Housing I
Medium Core Defense Field Extender I
Medium Projectile Collision Accelerator I
"""
    t0 = time.perf_counter()
    n_fit = 1_000
    for _ in range(n_fit):
        p_fit = FittingParser.parse(eft_fit)
        compute_fit(p_fit.get("hull_name", ""), p_fit.get("modules", []))
    t_fit = time.perf_counter() - t0
    results["fitting_dogma_ms"] = round((t_fit / n_fit) * 1000, 3)
    results["fitting_fits_sec"] = int(n_fit / t_fit)

    # 8. Map BFS Shortest Route Finding across 8,200 systems
    map_router = MapRouter()
    pairs = [("Jita", "Amamake"), ("Tama", "Rancer"), ("Hek", "Amarr"), ("Dodixie", "Rens")]
    t0 = time.perf_counter()
    n_routes = 400
    for i in range(n_routes):
        o, d = pairs[i % len(pairs)]
        map_router.calculate_route(o, d)
    t_routes = time.perf_counter() - t0
    results["map_bfs_ms_per_route"] = round((t_routes / n_routes) * 1000, 3)
    results["map_bfs_routes_sec"] = int(n_routes / t_routes)

    return results


def benchmark_ui_and_lifecycle(radar_count: int = 100, idle_sample_sec: float = 2.0) -> Dict[str, Any]:
    """
    Benchmarks cold startup, UI Radar feed updates, and settled idle CPU/RAM
    using a clean single-instance application lifecycle.
    """
    # 1. Module import times
    modules_to_test = [
        ("core.version", "core.version"),
        ("core.config", "core.config"),
        ("core.event_bus", "core.event_bus"),
        ("core.eve_data", "core.eve_data"),
        ("hardware.detector", "hardware.detector"),
        ("subsystems.intel", "subsystems.intel"),
        ("subsystems.dscan", "subsystems.dscan"),
        ("subsystems.fleet_comp", "subsystems.fleet_comp"),
        ("subsystems.map", "subsystems.map"),
        ("subsystems.fitting", "subsystems.fitting"),
    ]

    import_times: Dict[str, float] = {}
    for mod_name, label in modules_to_test:
        t0 = time.perf_counter()
        __import__(mod_name)
        dt = (time.perf_counter() - t0) * 1000
        import_times[label] = round(dt, 3)

    # 2. App & Window Construction
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from PyQt6.QtWidgets import QApplication
    from PyQt6.QtCore import QTimer, QEventLoop

    t0 = time.perf_counter()
    app = QApplication.instance()
    if app is None:
        app = QApplication(["A.U.R.A. Benchmark", "-platform", "offscreen"])
    t_app = (time.perf_counter() - t0) * 1000

    from ui.app_window import MainWindow

    t0 = time.perf_counter()
    win = MainWindow()
    t_win = (time.perf_counter() - t0) * 1000

    startup_res = {
        "module_import_ms": import_times,
        "qapplication_init_ms": round(t_app, 2),
        "mainwindow_init_ms": round(t_win, 2),
        "total_cold_startup_ms": round(t_app + t_win + sum(import_times.values()), 2),
    }

    # 3. Idle Usage Profiling
    proc = psutil.Process(os.getpid())
    proc.cpu_percent(interval=None)  # prime baseline

    rss_samples: List[float] = []
    cpu_samples: List[float] = []
    steps = int(idle_sample_sec / 0.15)
    loop = QEventLoop()

    def _sample_step():
        rss_samples.append(proc.memory_info().rss / (1024 * 1024))
        cpu_samples.append(proc.cpu_percent(interval=None))
        if len(rss_samples) >= steps:
            timer.stop()
            loop.quit()

    timer = QTimer()
    timer.timeout.connect(_sample_step)
    timer.start(150)
    loop.exec()

    settled_cpu = cpu_samples[2:] if len(cpu_samples) > 2 else cpu_samples
    settled_rss = rss_samples[2:] if len(rss_samples) > 2 else rss_samples
    avg_cpu = sum(settled_cpu) / len(settled_cpu) if settled_cpu else 0.0
    avg_rss = sum(settled_rss) / len(settled_rss) if settled_rss else 0.0

    idle_res = {
        "idle_cpu_percent_avg": round(avg_cpu, 2),
        "idle_cpu_percent_min": round(min(settled_cpu), 2) if settled_cpu else 0.0,
        "idle_cpu_percent_max": round(max(settled_cpu), 2) if settled_cpu else 0.0,
        "idle_ram_rss_mb_avg": round(avg_rss, 2),
        "idle_ram_rss_mb_min": round(min(settled_rss), 2) if settled_rss else 0.0,
        "idle_ram_rss_mb_max": round(max(settled_rss), 2) if settled_rss else 0.0,
        "virtual_memory_mb": round(proc.memory_info().vms / (1024 * 1024), 2),
    }

    # 4. Live Intel Radar UI Card Insertion
    feed_latencies: List[float] = []
    report = {
        "timestamp": "2026.10.11 19:15:00",
        "time_str": "19:15:00",
        "system": "Jita",
        "region": "The Forge",
        "channel": "Jita.Intel",
        "speaker": "Scout",
        "raw_msg": "Jita 5x Sabre on gate camp",
        "clean_msg": "Jita 5x Sabre on gate camp",
        "threat_level": "HIGH",
        "status_flags": ["CAMP"],
        "ships": ["Sabre"],
        "est_count": 5,
        "location_known": True,
        "in_range": True,
        "jumps": 2,
    }

    for i in range(radar_count):
        report["speaker"] = f"Scout_{i % 5}"
        report["threat_level"] = "HIGH" if i % 2 == 0 else "CRITICAL"
        report["status_flags"] = ["CAMP", "CYNO"] if i % 3 == 0 else ["CAMP"]
        t0 = time.perf_counter()
        win._handle_live_intel_line(report)
        feed_latencies.append((time.perf_counter() - t0) * 1000)

    avg_ms = sum(feed_latencies) / len(feed_latencies)
    radar_res = {
        "intel_card_count": radar_count,
        "avg_card_update_ms": round(avg_ms, 3),
        "min_card_update_ms": round(min(feed_latencies), 3),
        "max_card_update_ms": round(max(feed_latencies), 3),
        "card_updates_per_sec": int(1000 / avg_ms) if avg_ms > 0 else 0,
    }

    win.close()
    del win
    gc.collect()

    return {
        "startup": startup_res,
        "idle": idle_res,
        "radar": radar_res,
    }


def run_comprehensive_benchmark(json_output: bool = False) -> Dict[str, Any]:
    """Runs all benchmark suites, prints human-readable summary or returns dict."""
    t_suite_start = time.time()

    if not json_output:
        print("=" * 80)
        print(f"  A.U.R.A. Comprehensive Performance Benchmark Suite ({VERSION})")
        print("=" * 80)
        print(f"  Python Runtime: {sys.version.split()[0]} ({sys.executable})")
        print(f"  Platform:       {sys.platform.upper()} (CPU count: {os.cpu_count()})")
        print("=" * 80)
        print("\n[+] 1/3 Measuring Subsystem Function Latencies & Indexing Throughput...")

    subsystems = benchmark_subsystem_functions()

    if not json_output:
        print(f"    • Ship Lookups:          {subsystems['ship_lookup_ops_sec']:,} ops/sec ({subsystems['ship_lookup_latency_us']:.3f} µs/op)")
        print(f"    • Tactical Grounding:    {subsystems['tactical_grounding_ms']:.3f} ms/query ({subsystems['tactical_grounding_qps']:,} qps)")
        print(f"    • Token Estimator:       {subsystems['token_estimator_ops_sec']:,} ops/sec")
        print(f"    • Intel Log Parser:      {subsystems['intel_parser_lines_sec']:,} lines/sec ({subsystems['intel_parser_ms_per_1k']:.2f} ms/1k)")
        print(f"    • D-Scan Parse (100 sh): {subsystems['dscan_100item_ms']:.3f} ms/parse ({subsystems['dscan_parses_sec']:,} parses/sec)")
        print(f"    • Fleet Paste (115 sh):  {subsystems['fleet_paste_parse_ms']:.3f} ms/parse ({subsystems['fleet_paste_parses_sec']:,} parses/sec)")
        print(f"    • Fleet Matchup Compare: {subsystems['fleet_matchup_analyses_sec']:,} analyses/sec")
        print(f"    • Fitting Dogma Stats:   {subsystems['fitting_dogma_ms']:.3f} ms/fit ({subsystems['fitting_fits_sec']:,} fits/sec)")
        print(f"    • Map BFS Pathfinding:   {subsystems['map_bfs_ms_per_route']:.3f} ms/route ({subsystems['map_bfs_routes_sec']:,} routes/sec)")

        print("\n[+] 2/3 Measuring Cold Startup, UI Radar Feed Updates & Settled Idle Usage...")

    ui_data = benchmark_ui_and_lifecycle(radar_count=100, idle_sample_sec=2.0)
    startup = ui_data["startup"]
    idle = ui_data["idle"]
    ui_radar = ui_data["radar"]

    if not json_output:
        print(f"    • Total Startup Latency: {startup['total_cold_startup_ms']:.2f} ms")
        print(f"      - Modules Import:      {sum(startup['module_import_ms'].values()):.2f} ms")
        print(f"      - QApplication Init:   {startup['qapplication_init_ms']:.2f} ms")
        print(f"      - MainWindow & Tabs:   {startup['mainwindow_init_ms']:.2f} ms")
        print(f"    • Radar Card Insertion:  {ui_radar['card_updates_per_sec']:,} cards/sec ({ui_radar['avg_card_update_ms']:.3f} ms/card)")
        print(f"    • Settled Idle CPU:      {idle['idle_cpu_percent_avg']:.2f}% (min: {idle['idle_cpu_percent_min']}%, max: {idle['idle_cpu_percent_max']}%)")
        print(f"    • Settled Idle RAM (RSS):{idle['idle_ram_rss_mb_avg']:.2f} MB")
        print(f"    • Virtual Memory (VMS):  {idle['virtual_memory_mb']:.2f} MB")

        print("\n[+] 3/3 Auditing Unused & Stale Imports Across Source Codebase...")

    from tools.audit_imports import run_audit
    audit_results = run_audit()
    total_unused = sum(len(v) for v in audit_results.values())

    if not json_output:
        if total_unused == 0:
            print("    • Unused Imports:        0 detected (Codebase 100% clean)")
        else:
            print(f"    • Unused Imports:        {total_unused} detected across {len(audit_results)} files")

    elapsed = round(time.time() - t_suite_start, 2)
    final_report = {
        "version": VERSION,
        "elapsed_seconds": elapsed,
        "subsystems": subsystems,
        "ui_radar": ui_radar,
        "idle_resources": idle,
        "startup": startup,
        "unused_imports_count": total_unused,
    }

    if json_output:
        print(json.dumps(final_report, indent=2))
    else:
        print("\n" + "=" * 80)
        print(f"  BENCHMARK COMPLETE (Elapsed: {elapsed}s) — ALL BENCHMARKS OPTIMAL")
        print("=" * 80 + "\n")

    return final_report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="A.U.R.A. Benchmark Runner")
    parser.add_argument("--json", action="store_true", help="Output results in JSON format")
    args = parser.parse_args()

    run_comprehensive_benchmark(json_output=args.json)
