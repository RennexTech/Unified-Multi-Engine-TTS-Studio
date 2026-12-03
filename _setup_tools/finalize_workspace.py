r"""
finalize_workspace.py — Pre-GUI Workspace Organizer, Registry Builder & Doc Generator.

Run this script once from D:\Text.To.Speech.UV before building the unified Master Launcher GUI.
It performs four main tasks:
  1. Archives one-time setup, migration, and repair scripts (along with backups and
     initial audit manifests) into `_setup_tools/`, leaving only runtime shared libraries
     (`ctk_core.py`, `palette_tool.py`) and engine directories in the root folder.
  2. Scans all 10 TTS engine directories, verifies each isolated `.venv\Scripts\python.exe`,
     classifies every studio script as Classic (`ttk`) or Modern (`ctk`) via AST inspection,
     and writes `engine_registry.json` for the Master Launcher GUI.
  3. Generates `_setup_tools/README.md`, root `README.md` (including all quirks and edge
     cases encountered during setup), and a clean `.gitignore` for GitHub.
  4. Moves `finalize_workspace.py` itself into `_setup_tools/` as the final cleanup step.
"""

from __future__ import annotations

import ast
import datetime as dt
import json
import shutil
import sys
from pathlib import Path

try:
    import tomllib  # Built-in on Python 3.11+
except ImportError:
    tomllib = None


# ===========================================================================
# Configuration Constants
# ===========================================================================

# One-time provisioning and audit artifacts to archive into _setup_tools/
SETUP_FILES_TO_ARCHIVE: list[str] = [
    "organize_uv.py",
    "setup_engines.py",
    "fix_all_tts.py",
    "engine_status.json",
    "workspace_manifest.json",
]

# Shared runtime modules that MUST stay in the workspace root for studio scripts
RUNTIME_SHARED_FILES: set[str] = {
    "ctk_core.py",
    "palette_tool.py",
}


# ===========================================================================
# AST & Metadata Inspection Helpers
# ===========================================================================

def detect_script_variant(py_file: Path) -> str:
    """
    Determine whether a studio Python file uses CustomTkinter ('ctk') or classic
    Tkinter ('ttk') by checking both its filename and its AST import tree.
    """
    if "ctk" in py_file.stem.lower():
        return "ctk"

    try:
        source = py_file.read_text(encoding="utf-8", errors="replace")
        tree = ast.parse(source, filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.split(".")[0] == "customtkinter":
                        return "ctk"
            elif isinstance(node, ast.ImportFrom):
                if node.module and node.module.split(".")[0] == "customtkinter":
                    return "ctk"
    except (OSError, SyntaxError) as exc:
        print(f"  [!] Warning: Could not inspect AST for {py_file.name}: {exc}")

    return "ttk"


def read_pyproject_dependencies(pyproject_path: Path) -> list[str]:
    """
    Safely extract the [project].dependencies list from an engine's pyproject.toml.
    Returns an empty list if tomllib is unavailable or parsing fails.
    """
    if not pyproject_path.exists() or tomllib is None:
        return []

    try:
        raw_text = pyproject_path.read_text(encoding="utf-8", errors="replace")
        parsed = tomllib.loads(raw_text)
        deps = parsed.get("project", {}).get("dependencies", [])
        return [str(dep) for dep in deps] if isinstance(deps, list) else []
    except Exception as exc:
        print(f"  [!] Warning: Failed to parse {pyproject_path}: {exc}")
        return []


# ===========================================================================
# Step 1: Archive One-Time Setup Scripts & Backups
# ===========================================================================

def archive_setup_artifacts(workspace: Path, tools_dir: Path) -> list[str]:
    """
    Move setup/repair scripts, root batch files, and `_fix_backups/` into `_setup_tools/`.
    Returns a list of moved item names for logging.
    """
    tools_dir.mkdir(parents=True, exist_ok=True)
    moved_items: list[str] = []

    # 1. Move listed setup Python and JSON files
    for filename in SETUP_FILES_TO_ARCHIVE:
        src = workspace / filename
        if not src.exists():
            continue
        dest = tools_dir / filename
        try:
            if dest.exists():
                dest.unlink()
            shutil.move(str(src), str(dest))
            moved_items.append(filename)
        except OSError as exc:
            print(f"  [!] Could not move {filename}: {exc}")

    # 2. Move any root batch provisioning scripts
    for bat_file in sorted(workspace.glob("*.bat")):
        dest = tools_dir / bat_file.name
        try:
            if dest.exists():
                dest.unlink()
            shutil.move(str(bat_file), str(dest))
            moved_items.append(bat_file.name)
        except OSError as exc:
            print(f"  [!] Could not move {bat_file.name}: {exc}")

    # 3. Move _fix_backups directory into _setup_tools/_fix_backups
    fix_backups_dir = workspace / "_fix_backups"
    if fix_backups_dir.is_dir():
        dest_backups = tools_dir / "_fix_backups"
        try:
            if dest_backups.exists():
                for child in fix_backups_dir.iterdir():
                    target = dest_backups / child.name
                    if target.exists():
                        if target.is_dir():
                            shutil.rmtree(target)
                        else:
                            target.unlink()
                    shutil.move(str(child), str(target))
                fix_backups_dir.rmdir()
            else:
                shutil.move(str(fix_backups_dir), str(dest_backups))
            moved_items.append("_fix_backups/")
        except OSError as exc:
            print(f"  [!] Could not move _fix_backups/: {exc}")

    return moved_items


# ===========================================================================
# Step 2: Build Machine-Readable Engine Registry for Master Launcher GUI
# ===========================================================================

def build_engine_registry(workspace: Path) -> list[dict]:
    """
    Discover all TTS engine subdirectories, locate their isolated `.venv` Python
    executables, classify their `ttk` and `ctk` studio scripts, and write
    `engine_registry.json` to the workspace root.
    """
    engines: list[dict] = []

    for sub in sorted(workspace.iterdir()):
        # Skip files, hidden folders (.venv), and utility folders (_setup_tools, _legacy_archive)
        if not sub.is_dir() or sub.name.startswith((".", "_")):
            continue
        if not (sub / "pyproject.toml").exists():
            continue

        # Locate isolated virtual environment interpreter (Windows primary, POSIX fallback)
        venv_py = sub / ".venv" / "Scripts" / "python.exe"
        if not venv_py.exists():
            venv_py = sub / ".venv" / "bin" / "python"

        # Discover and classify all runnable studio Python scripts in this engine folder
        variants: list[dict] = []
        for py_file in sorted(sub.glob("*.py")):
            if py_file.name.startswith("_") or py_file.name == "__init__.py":
                continue
            variant_type = detect_script_variant(py_file)
            variants.append({
                "label": "Modern (CTK)" if variant_type == "ctk" else "Classic (TTK)",
                "variant": variant_type,
                "script": str(py_file.relative_to(workspace)).replace("\\", "/"),
                "filename": py_file.name,
            })

        # Order variants deterministically: Classic (TTK) first, Modern (CTK) second
        variants.sort(key=lambda item: (0 if item["variant"] == "ttk" else 1, item["filename"]))

        rel_python = (
            str(venv_py.relative_to(workspace)).replace("\\", "/")
            if venv_py.exists()
            else ""
        )

        engines.append({
            "name": sub.name,
            "folder": sub.name,
            "python": rel_python,
            "ready": bool(rel_python) and len(variants) > 0,
            "variants": variants,
            "dependencies": read_pyproject_dependencies(sub / "pyproject.toml"),
        })

    registry_payload = {
        "schema_version": 1,
        "generated_at": dt.datetime.now().isoformat(timespec="seconds"),
        "workspace_root": str(workspace),
        "shared_pythonpath": ["."],
        "engine_count": len(engines),
        "engines": engines,
    }

    registry_path = workspace / "engine_registry.json"
    registry_path.write_text(json.dumps(registry_payload, indent=2), encoding="utf-8")
    return engines


# ===========================================================================
# Step 3: Documentation & .gitignore Generators
# ===========================================================================

def write_setup_tools_readme(tools_dir: Path) -> None:
    """Create _setup_tools/README.md documenting all archived setup utilities."""
    content = """# Setup & Provisioning Utilities (`_setup_tools/`)

This directory stores the one-time bootstrap, migration, and repair scripts used to create and verify the isolated `uv` virtual environments in `D:\\Text.To.Speech.UV`.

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
cd D:\\Text.To.Speech.UV\\PhononTTS
uv sync
```
"""
    (tools_dir / "README.md").write_text(content.strip() + "\n", encoding="utf-8")


def write_root_readme(workspace: Path, engines: list[dict]) -> None:
    """Create root README.md with workspace structure, engine matrix, and quirks."""
    table_rows: list[str] = []
    for eng in engines:
        variants_desc = ", ".join(
            f"`{v['filename']}` ({v['variant'].upper()})" for v in eng["variants"]
        ) or "_No studio script detected_"
        status_desc = "Ready" if eng["ready"] else "Missing `.venv`"
        table_rows.append(
            f"| **{eng['name']}** | `{eng['folder']}/` | {variants_desc} | {status_desc} |"
        )

    engine_table = "\n".join(table_rows)

    content = f"""# Multi-Engine Local TTS Studio Workspace

A unified, isolated `uv` workspace housing **{len(engines)} local Text-to-Speech engines**, each running in its own dedicated `.venv` with dual UI support (**Classic `ttk`** and **Modern `CustomTkinter`**).

## Workspace Structure

```text
Text.To.Speech.UV/
├── KittenTTS/               # Isolated .venv + studio script(s)
├── KokoroTTS/               # Isolated .venv + studio script(s)
├── ParadeeTTS/              # Isolated .venv + studio script(s)
├── PhononTTS/               # Isolated .venv + studio script(s)
├── PiperTTS/                # Isolated .venv + studio script(s)
├── PocketTTS/               # Isolated .venv + studio script(s)
├── SopranoTTS/              # Isolated .venv + studio script(s)
├── SupertonicTTS/           # Isolated .venv + studio script(s)
├── TinyVocaTTS/             # Isolated .venv + studio script(s)
├── UnderdogTTS/             # Isolated .venv + studio script(s)
├── ctk_core.py              # Shared CustomTkinter UI framework (used by CTK studios)
├── palette_tool.py          # Shared theme and color palette helper
├── engine_registry.json     # Machine-readable manifest of engines, .venv paths & UI variants
├── README.md                # Main documentation & engineering notes
├── README_CTK.md            # CustomTkinter studio design notes
└── _setup_tools/            # Archived setup/repair scripts & backups (see _setup_tools/README.md)
```

## Installed TTS Engines

| Engine | Directory | Available Studio Variants | Environment Status |
| :--- | :--- | :--- | :--- |
{engine_table}

## Launching an Engine Manually

Because each engine runs in its own isolated `.venv` while importing `ctk_core.py` from the workspace root, always launch a studio using **that engine's** `.venv\\Scripts\\python.exe` with `PYTHONPATH` pointing to the workspace root:

```powershell
$env:PYTHONPATH = "D:\\Text.To.Speech.UV"
.\\SopranoTTS\\.venv\\Scripts\\python.exe .\\SopranoTTS\\soprano_studio.py
```

## Quirks, Gotchas & Edge Cases Encountered

Documented below are the packaging, runtime, and Windows environment issues encountered while uniting these {len(engines)} engines into one workspace—helpful if you add new engines or troubleshoot an existing one:

1. **Local Folder Name vs. Upstream Wheel Collision in `uv` (`KittenTTS`):**
   * *Issue:* Naming `[project] name = "kittentts"` inside `KittenTTS/pyproject.toml` caused `uv` to treat the local folder `D:/Text.To.Speech.UV/KittenTTS` itself as package `kittentts`, colliding with the GitHub `.whl` URL (`kittentts-0.8.1-py3-none-any.whl`).
   * *Fix:* Every engine's `pyproject.toml` uses `name = "<engine>-studio"` and sets `[tool.uv] package = false` so `uv` manages dependencies without building the folder itself as a package.

2. **Direct URL Dependencies Must Use PEP 508 `<name> @ <url>` Syntax (`PhononTTS`, `KittenTTS`):**
   * *Issue:* Bare `https://` URLs inside `dependencies = [...]` fail PEP 508 TOML validation (`project.dependencies[N] must be pep508`).
   * *Fix:* All GitHub archives and wheels are declared as explicit PEP 508 direct references (for example, `transformers @ https://github.com/huggingface/transformers/archive/refs/heads/main.zip`).

3. **Shared Workspace Modules vs. PyPI Packages (`ctk_core`, `paradee`, `underdog_woof`):**
   * *Issue:* Automated import scanners mistook local workspace files (`ctk_core.py`, `paradee.py`, `underdog_woof.py`) for PyPI packages, causing `uv sync` resolution failures.
   * *Fix:* Local workspace modules are excluded from `pyproject.toml` and resolved at runtime via `PYTHONPATH=D:\\Text.To.Speech.UV`.

4. **Python 3.12 Registry Gaps (`dizione` in `TinyVocaTTS`):**
   * *Issue:* `dizione` has no compatible Python 3.12 wheel on PyPI, blocking `uv sync` for `TinyVocaTTS`.
   * *Fix:* Removed the hard requirement on `dizione` from `TinyVocaTTS/pyproject.toml` while keeping both `onnxruntime` and `torch`/`safetensors` installed so both its ONNX and PyTorch studio variants run cleanly.

5. **Dual-Variant (`ttk` + `CustomTkinter`) Dependency Union:**
   * *Issue:* Several folders contain both a classic `ttk` studio and a `CustomTkinter` studio (or both ONNX and PyTorch backends). Scanning only one file left the other variant missing packages (`customtkinter`, `onnxruntime`, or `pygame`).
   * *Fix:* Each engine's `pyproject.toml` merges the union of dependencies across **all** `.py` variants in its directory.

6. **Windows Batch `%VAR%` Expansion Inside Parenthesized Blocks:**
   * *Issue:* Evaluating `%CHECK%` inside `if (...)` or `for (...)` blocks in `.bat` audit scripts passed the literal text `%CHECK%` to `python -c`, triggering `SyntaxError`.
   * *Fix:* Batch scripts must declare `setlocal EnableDelayedExpansion` and reference `!CHECK!`.

7. **First-Run Model Downloads & Audio Device Switching:**
   * *Behavior:* On first synthesis, engines such as `KokoroTTS`, `PhononTTS`, `PocketTTS`, `SopranoTTS`, and `SupertonicTTS` download model weights from Hugging Face or GitHub into local cache folders. Ensure an active internet connection on your first test synthesis for each engine.
   * *Audio Device:* Most studios use `pygame.mixer` for audio playback. If you switch Windows audio output devices (such as plugging in headphones) while a studio window is open, restart that studio window so `pygame.mixer` re-initializes on the active output device.
"""
    (workspace / "README.md").write_text(content.strip() + "\n", encoding="utf-8")


def write_gitignore(workspace: Path) -> None:
    """Create a comprehensive .gitignore so heavy environments and weights stay out of Git."""
    content = """# Virtual environments (each engine manages its own .venv via uv)
.venv/
venv/
*/.venv/
*/venv/

# Python bytecode and build artifacts
__pycache__/
*.py[cod]
*$py.class
*.egg-info/

# Setup backups & legacy archives
_setup_tools/_fix_backups/
_fix_backups/
_legacy_archive/

# Large model weights, caches & generated audio files
*.onnx
*.safetensors
*.pt
*.pth
*.bin
*.ckpt
*.wav
*.mp3
*.ogg
*.flac
models/
*/models/
outputs/
*/outputs/

# Local runtime state & IDE files
.vscode/
.idea/
*.log
*_settings.json
*_session.json
"""
    (workspace / ".gitignore").write_text(content.strip() + "\n", encoding="utf-8")


# ===========================================================================
# Main Entrypoint
# ===========================================================================

def main() -> int:
    workspace = Path.cwd().resolve()
    tools_dir = workspace / "_setup_tools"

    print("=== Finalizing TTS Workspace (Pre-GUI) ===")
    print(f"Workspace : {workspace}\n")

    # Step 1: Archive setup utilities
    print("[1/4] Archiving one-time setup scripts into _setup_tools/ ...")
    moved = archive_setup_artifacts(workspace, tools_dir)
    if moved:
        for item in moved:
            print(f"  -> Moved {item} to _setup_tools/{item}")
    else:
        print("  [-] Setup artifacts already archived.")

    # Step 2: Generate engine_registry.json
    print("\n[2/4] Building engine_registry.json for the Master Launcher GUI ...")
    engines = build_engine_registry(workspace)
    for eng in engines:
        v_list = ", ".join(v["filename"] for v in eng["variants"])
        print(f"  [+] {eng['name']:<15} | ready={eng['ready']} | scripts=[{v_list}]")

    # Step 3: Write READMEs and .gitignore
    print("\n[3/4] Writing README.md, _setup_tools/README.md, and .gitignore ...")
    write_setup_tools_readme(tools_dir)
    write_root_readme(workspace, engines)
    write_gitignore(workspace)
    print("  [+] Generated _setup_tools/README.md")
    print("  [+] Generated README.md (with quirks & edge cases)")
    print("  [+] Generated .gitignore")

    # Step 4: Self-archive finalize_workspace.py into _setup_tools/
    print("\n[4/4] Archiving finalize_workspace.py itself into _setup_tools/ ...")
    self_path = workspace / "finalize_workspace.py"
    if self_path.exists():
        dest_self = tools_dir / "finalize_workspace.py"
        try:
            if dest_self.exists():
                dest_self.unlink()
            shutil.move(str(self_path), str(dest_self))
            print("  -> Moved finalize_workspace.py to _setup_tools/finalize_workspace.py")
        except OSError as exc:
            print(f"  [!] Could not self-archive finalize_workspace.py: {exc}")

    print("\nWorkspace is clean, documented, and ready for the Master Launcher GUI!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())