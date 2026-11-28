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
A.U.R.A. Automated Unused Import Auditor.
Performs AST and token cross-checks to detect unreferenced or stale imports
across all Python source files in the project.
"""

from __future__ import annotations

import ast
import os
import re
import sys
from typing import Dict, List, Tuple

_TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
_SRC_DIR = os.path.dirname(_TOOLS_DIR)
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)


def scan_file_imports(filepath: str) -> List[Tuple[str, int, str]]:
    """
    Find unused imports in one file as (name, lineno, preview) rows.
    Skips __init__.py re-exports.
    """
    if os.path.basename(filepath) == "__init__.py":
        return []

    with open(filepath, "r", encoding="utf-8", errors="replace") as f:
        content = f.read()

    try:
        tree = ast.parse(content, filename=filepath)
    except SyntaxError:
        return []

    # Map name -> (lineno, import_line)
    declared_imports: Dict[str, Tuple[int, str]] = {}

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                name = alias.asname or alias.name
                declared_imports[name] = (node.lineno, f"import {alias.name}")
        elif isinstance(node, ast.ImportFrom):
            if node.module == "__future__":
                continue
            for alias in node.names:
                if alias.name == "*":
                    continue
                name = alias.asname or alias.name
                declared_imports[name] = (node.lineno, f"from {node.module} import {alias.name}")

    unused: List[Tuple[str, int, str]] = []
    for name, (lineno, preview) in declared_imports.items():
        if name.startswith("_"):
            continue
        # Use whole-word boundary regex search across the file
        pattern = r"\b" + re.escape(name) + r"\b"
        occurrences = list(re.finditer(pattern, content))
        # If the only occurrence in the file is the import line itself, it's unused
        if len(occurrences) <= 1:
            unused.append((name, lineno, preview))

    return unused


def run_audit(target_dir: str = _SRC_DIR) -> Dict[str, List[Tuple[str, int, str]]]:
    """Scans all Python files in the given directory."""
    results: Dict[str, List[Tuple[str, int, str]]] = {}
    ignored_folders = {"venv", "__pycache__", ".git", "build_temp", "runtime", "voip_runtime"}

    for root, dirs, files in os.walk(target_dir):
        dirs[:] = [d for d in dirs if d not in ignored_folders]
        for f in files:
            if f.endswith(".py"):
                fp = os.path.join(root, f)
                un = scan_file_imports(fp)
                if un:
                    rel_path = os.path.relpath(fp, target_dir)
                    results[rel_path] = un

    return results


if __name__ == "__main__":
    print("=" * 70)
    print("A.U.R.A. Automated Unused Import Audit")
    print("=" * 70)
    audit_results = run_audit()

    total_unused = sum(len(v) for v in audit_results.values())
    if not audit_results:
        print("[OK] Clean codebase: 0 unneeded or unused imports detected!\n")
        sys.exit(0)
    else:
        print(f"[!] Found {total_unused} potential unused import(s) in {len(audit_results)} file(s):\n")
        for file_path, items in sorted(audit_results.items()):
            print(f" • {file_path}:")
            for name, lineno, preview in items:
                print(f"     Line {lineno:4d}: {name:<20} ({preview})")
        print("\n" + "=" * 70)
        sys.exit(1 if total_unused > 0 else 0)
