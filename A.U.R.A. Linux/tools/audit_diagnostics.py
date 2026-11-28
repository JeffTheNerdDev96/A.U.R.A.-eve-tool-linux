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
Automated Error Code & Diagnostic Auditor for A.U.R.A. v0.7.1-alpha.3.
Verifies all AURA-ERR-xxxx diagnostic codes are registered in core.error_handler,
validates that new subsystems (Combat 9xxx, Utilities 10xxx) have zero collisions,
and confirms 100% diagnostic coverage across the codebase.
"""
from __future__ import annotations

import os
import re
import sys
from typing import Dict, List, Set, Tuple

_TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
_SRC_DIR = os.path.dirname(_TOOLS_DIR)
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

from core.error_handler import AURAErrorCode

# Error code series definitions
SERIES_MAP = {
    1: "Neural Core / Model Loading / Context Allocation",
    2: "Hardware Acceleration (Intel NPU, AMD Vulkan, NVIDIA CUDA)",
    3: "Parsers & Tactical Ingestion (D-Scan, EFT Fitting, OCR)",
    4: "Chat Logs & File I/O Streams",
    5: "UI, Subsystem Lifecycle & Worker Threads",
    6: "Wormhole & Anokis Chain Mapping Topology",
    7: "XMPP Tactical Communications & Network TLS",
    8: "VOIP (Mumble) Voice Sessions, Codec Runtime & Audio Devices",
    9: "Combat Subsystem & Gamelog Stream Parser",
    10: "Utilities Subsystem (Valuation, Reprocessing, Mining, PI)",
}

RE_ERR_CODE = re.compile(r"AURA-ERR-(\d{4,5})")


def audit_registered_codes() -> Dict[str, str]:
    """Extract registered class attribute error codes and messages."""
    registered: Dict[str, str] = {}
    for key, val in vars(AURAErrorCode).items():
        if not key.startswith("_") and isinstance(val, str) and val.startswith("AURA-ERR-"):
            registered[key] = val
    return registered


def scan_codebase_usages(root_dir: str) -> Tuple[Set[str], List[Tuple[str, int, str]]]:
    """Scan all Python source files for AURA-ERR-xxxx usages."""
    found_codes: Set[str] = set()
    occurrences: List[Tuple[str, int, str]] = []

    for dirpath, _, filenames in os.walk(root_dir):
        if any(ignored in dirpath for ignored in ("venv", "__pycache__", "runtime", "build_temp", "artifacts")):
            continue
        for fname in filenames:
            if not fname.endswith(".py"):
                continue
            fpath = os.path.join(dirpath, fname)
            try:
                with open(fpath, "r", encoding="utf-8", errors="ignore") as f:
                    for line_no, line in enumerate(f, start=1):
                        for match in RE_ERR_CODE.finditer(line):
                            code = f"AURA-ERR-{match.group(1)}"
                            found_codes.add(code)
                            occurrences.append((os.path.relpath(fpath, root_dir), line_no, code))
            except OSError:
                continue

    return found_codes, occurrences


def run_audit() -> bool:
    print("=" * 78)
    print("  A.U.R.A. Diagnostic Error Code Auditor")
    print("=" * 78)

    registered = audit_registered_codes()
    print(f"[+] Total Registered AURAErrorCode definitions: {len(registered)}")

    # Check for duplicate enum values
    seen_values: Dict[str, str] = {}
    duplicates: List[Tuple[str, str, str]] = []
    for name, val in registered.items():
        if val in seen_values:
            duplicates.append((val, seen_values[val], name))
        else:
            seen_values[val] = name

    if duplicates:
        print("[!] ERROR: Duplicate error code values detected in AURAErrorCode:")
        for val, name1, name2 in duplicates:
            print(f"    - Value '{val}' shared by {name1} and {name2}")
        return False
    else:
        print("    -> Zero duplicate error code values. 100% unique.")

    # Scan codebase usages
    found_codes, occurrences = scan_codebase_usages(_SRC_DIR)
    print(f"[+] Scanned codebase: found {len(occurrences)} occurrences across {len(found_codes)} unique error codes.")

    # Validate that every found code is registered
    registered_values = set(registered.values())
    unregistered: Set[str] = set()
    for code in found_codes:
        if code not in registered_values:
            unregistered.add(code)

    if unregistered:
        print("[!] ERROR: Unregistered error codes detected in codebase:")
        for code in sorted(unregistered):
            print(f"    - {code} (not in AURAErrorCode)")
        return False
    else:
        print("    -> 100% of codebase error codes are registered in core.error_handler.")

    # Summarize coverage by series
    print("\n[+] Error Code Distribution by Subsystem Domain:")
    by_series: Dict[int, List[str]] = {k: [] for k in SERIES_MAP}
    for name, val in registered.items():
        m = re.match(r"AURA-ERR-(\d+)", val)
        if m:
            num = int(m.group(1))
            series = num // 1000
            if series in by_series:
                by_series[series].append(f"{val} ({name})")
            else:
                by_series.setdefault(series, []).append(f"{val} ({name})")

    for series_id, desc in SERIES_MAP.items():
        codes = by_series.get(series_id, [])
        print(f"    • Series {series_id:02d}xx ({len(codes):2d} codes) — {desc}")

    print("\n[OK] Diagnostic error code audit completed successfully.")
    print("=" * 78)
    return True


if __name__ == "__main__":
    success = run_audit()
    sys.exit(0 if success else 1)
