# A.U.R.A. Linux — Synchronization & Parity Ledger

This document records the feature-parity baseline between the Windows master
repository and this native Linux repository, plus the dual-distro packaging
strategy.

- **Windows master:** `https://github.com/JeffTheNerdDev96/A.U.R.A-eve-tool`
- **Windows parity baseline commit:** `90f5045` (`v1.0-beta`)
- **Linux repo:** `https://github.com/JeffTheNerdDev96/A.U.R.A.-eve-tool-linux`
- **License:** GNU Affero General Public License v3.0 (AGPL-3.0)

## Packaging model

Source + **system distribution dependencies**, installed to `/opt/aura`:

- `/opt/aura/`           — application source tree
- `/usr/bin/aura`        — launcher shim (Wayland/xcb aware)
- `/usr/share/applications/aura.desktop`
- `~/.local/share/aura/` — runtime state (logs, models) per XDG Base Directory

Two independent pipelines live under `packaging/`:

- `packaging/ubuntu/` — Debian source package (`debian/` + `build_deb.sh`)
- `packaging/fedora/` — RPM spec (`aura-eve-tool.spec` + `build_rpm.sh`)
- `packaging/common/` — shared `aura.desktop`, launcher, man page

An optional helper `packaging/common/aura-llm-setup.sh` provisions
`llama-cpp-python` (and Mumble VOIP deps) into `/opt/aura/.venv`, which the
launcher prefers when present.

## Cross-platform contract

`core/paths.py` is the single source of truth and branches on `sys.platform`:
XDG directories on Linux, `%LOCALAPPDATA%`/Program Files on Windows. Environment
overrides: `AURA_DATA_DIR`, `AURA_CONFIG_DIR`, `AURA_CACHE_DIR`, `AURA_LOG_DIR`,
`AURA_MODEL_DIR`.

## Completed in v1.0-beta Parity Sync (`90f5045`)

### New Core Datasets & Canonical Versioning
- Added canonical `core/version.py` (`VERSION = "v1.0-beta"`, `__version__ = "1.0-beta"`, `APP_VERSION = "1.0-beta"`) and converted top-level `version.py` into a re-export shim.
- Added 2026 offline market & ore reprocessing catalog (`core/eve_market_data.py`), Planetary Industry schematics (`core/eve_pi_data.py`), and J-space wormhole/weather database (`core/eve_wormhole_data.py`).
- Synced expanded Dogma module catalog (`core/eve_modules_data.py`, 604 canonical modules including Empire/Pirate Faction, Deadspace A/C/X-Type, EDENCOM Vorton, Revenant Breacher Pods, and Fractured Skies Synchronizer Rigs) and ship profiles (`core/eve_ships_data.py`, 339 ships).
- Updated `core/paths.py` with `get_app_icon_path()` (`.png` on POSIX, `.ico` on Windows) and `get_checksum_path()`, while preserving XDG directory semantics.
- Updated `core/config.py` with Microsoft Phi-4 Mini local copilot prompt, `max_multibox_clients` (1–32), and preserved `desktop_alerts_enabled`.

### New Subsystems & UI Tabs (Full 11-Tab Suite)
- **Combat HUD:** Ported `subsystems/combat/` (`parser.py`, `service.py`) and `ui/tabs/combat_tab.py` with real-time 10s/30s/60s rolling DPS, 4-layer damage profiles, active EWAR tracking, and Linux Steam/Proton/Wine Gamelog auto-discovery.
- **Utilities Hub:** Ported `subsystems/utilities/` (`killmail_parser.py`, `mining_parser.py`, `pi_calculator.py`, `reprocessing.py`, `valuation_parser.py`, `service.py`) and `ui/tabs/utilities_tab.py`.
- Synced all existing subsystems (`ai`, `dscan`, `fitting`, `fleet_comp`, `intel`, `map`, `voip_mumble`, `wormhole`, `xmpp_chat`) and UI (`ui/app_window.py`, `ui/theme.py`, and all 9 existing tabs) with all `v0.7.1-alpha.1` through `v1.0-beta` adversarial audit fixes and performance optimizations.

### Linux-Native Adaptations Preserved
- `subsystems/ai/engine.py`: Merges Windows `v1.0-beta` timed model loading (`_load_llama_with_timeout`) and telemetry context with Linux `libllama.so`/`libllama.dylib` and `LD_LIBRARY_PATH` probing.
- `subsystems/ai/ingestion.py`: Uses `pytesseract` / Tesseract OCR (sole Linux OCR backend, no `winocr`).
- `subsystems/voip_mumble/runtime.py`: Resolves system `libopus` via `ctypes.util.find_library("opus")` on POSIX; `audio.py` includes partial `QIODevice` frame-write fix.
- `subsystems/combat/service.py`: Auto-discovers EVE Gamelogs across Steam Proton, Flatpak Steam, Lutris, Wine, and native home paths via `find_default_gamelog_dir`.
- `app.py`: Uses `core.version`, sets `PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python` for `pymumble` under Protobuf 7.x+, and routes crash logs to XDG `get_logs_dir()`.
- `bootstrap/` and `hardware/detector.py`: Retained Linux-native Qt/Wayland/Vulkan/CUDA/ROCm/sysfs/lspci layer; cleaned up unused imports so production code passes `audit_imports.py` with 0 warnings.
- `packaging/` & `distro/run_aura.sh`: Updated `.deb` and `.rpm` build scripts to read `core/version.py`, handle `-beta`/`-rc`/`-alpha` prerelease sorting, and bumped package metadata to `1.0~beta` / `1.0-0.1.beta`.

## Verification Evidence
- `python -m compileall -q "A.U.R.A. Linux"` → clean (exit 0)
- `tools/audit_imports.py` → 0 unused imports across all production packages (`bootstrap/`, `core/`, `hardware/`, `subsystems/`, `ui/`)
- `tools/audit_diagnostics.py` → 33 unique `AURA-ERR-xxxx` codes, 0 duplicates, 100% registered
- `tools/validate_sde_integrity.py` → 8,490 systems, 13,978 stargates, 339 ships, 604 Dogma modules, 19 wormhole types, 6 weather types, 48 ores, 113 baseline prices, 24/21/8 PI recipes — 100% valid
- `tools/run_all_tests.py` → 15/15 test suites PASSED (with 5 expected Windows-only packaging skips in `test_codebase_integrity.py`)
