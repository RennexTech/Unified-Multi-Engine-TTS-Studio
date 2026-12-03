# Setup & Provisioning Utilities (`_setup_tools/`)

This directory stores the one-time bootstrap, migration, and repair scripts used to create and verify the isolated `uv` virtual environments in `D:\Text.To.Speech.UV`.

These scripts are **not** required during normal day-to-day usage of the TTS studios or the Master Launcher GUI. Keep them archived here in case you add a new TTS engine or need to rebuild an environment.

## Archived File Inventory

| File / Folder | Purpose | When to Use |
| :--- | :--- | :--- |
| **`organize_uv.py`** | Initial folder restructuring script that grouped standalone TTS scripts into dedicated per-engine directories and created initial `pyproject.toml` files. | Reference only (already executed). |
| **`setup_engines.py`** | Provisioning script that initialized each engine's `.venv` via `uv` and produced initial audit snapshots (`engine_status.json`, `workspace_manifest.json`). | Reference only (already executed). |
| **`fix_all_tts.py`** | Unified AST-based dependency repair and verification tool. Rebuilt clean PEP 508 `pyproject.toml` files across all 10 engines, filtered local workspace modules (`ctk_core`, `paradee`, `underdog_woof`), set `[tool.uv] package = false`, ran `uv sync`, and verified imports inside every `.venv`. | Run `python _setup_tools/fix_all_tts.py` if an engine's `.venv` breaks or you add new dependencies. |
| **`finalize_workspace.py`** | Archived setup tools into `_setup_tools/`, generated `engine_registry.json`, and wrote `README.md` and `.gitignore`. | Run after adding a new engine directory to refresh `engine_registry.json`. |
| **`engine_status.json` & `workspace_manifest.json`** | Historical audit snapshots generated during initial engine provisioning. | Reference only (`engine_registry.json` in the root folder is the active manifest). |
| **`_fix_backups/`** | Timestamped snapshots of `pyproject.toml` and studio files taken automatically prior to running `fix_all_tts.py`. | Rollback reference if you need to inspect pre-repair manifests. |

## Re-Syncing a Single Engine Manually

If a single engine environment ever needs repair, run `uv sync` inside that engine's folder:

```powershell
cd D:\Text.To.Speech.UV\PhononTTS
uv sync
```
