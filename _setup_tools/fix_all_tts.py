r"""
fix_all_tts.py (v3) — Unified repair & sync tool for D:\Text.To.Speech.UV.
- Sets `name = "<engine>-studio"` and `[tool.uv] package = false` so `uv` never
  collides a local folder name (like KittenTTS) with an upstream wheel URL.
- Uses clean exact dependency lists for engines whose original TOML had
  scraped prose (PhononTTS) or missing dual-variant deps (TinyVocaTTS).
- Excludes local/non-PyPI modules (`ctk_core`, `underdog_woof`, `paradee`,
  `dizione`) from PyPI resolution.
- Probes all declared third-party packages per engine after `uv sync`.
"""

from __future__ import annotations

import ast
import datetime as dt
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

try:
    import tomllib  # Python 3.11+
except ImportError:
    tomllib = None

BLOCKED_PACKAGES = {
    "ctk-core",
    "underdog-woof",
    "tiny-voca-studio",
    "dizione",
    "paradee",
    "pip",
}

PEP508_TO_IMPORT: dict[str, str] = {
    "pillow": "PIL",
    "opencv-python": "cv2",
    "pyyaml": "yaml",
    "scikit-learn": "sklearn",
    "scikit-image": "skimage",
    "beautifulsoup4": "bs4",
    "python-dotenv": "dotenv",
    "customtkinter": "customtkinter",
    "huggingface-hub": "huggingface_hub",
    "soprano-tts": "soprano",
    "pocket-tts": "pocket_tts",
    "kittentts": "kittentts",
    "supertonic": "supertonic",
    "kokoro-onnx": "kokoro_onnx",
    "edge-tts": "edge_tts",
    "piper-tts": "piper",
    "piper": "piper",
    "sounddevice": "sounddevice",
    "soundfile": "soundfile",
    "onnxruntime": "onnxruntime",
    "onnxruntime-directml": "onnxruntime",
    "pygame": "pygame",
    "safetensors": "safetensors",
    "torch": "torch",
    "torchaudio": "torchaudio",
    "numpy": "numpy",
    "scipy": "scipy",
    "transformers": "transformers",
}

IMPORT_TO_PEP508: dict[str, str] = {v: k for k, v in PEP508_TO_IMPORT.items()}
IMPORT_TO_PEP508["customtkinter"] = "customtkinter>=5.2.2"

# Authoritative dependency sets for engines needing explicit overrides/fixes
ENGINE_EXACT_DEPS: dict[str, list[str]] = {
    "PhononTTS": [
        "numpy",
        "soundfile",
        "pygame",
        "safetensors",
        "huggingface-hub",
        "torch",
        "customtkinter>=5.2.2",
        "transformers @ https://github.com/huggingface/transformers/archive/refs/heads/main.zip",
    ],
    "TinyVocaTTS": [
        "onnxruntime",
        "soundfile",
        "numpy",
        "pygame",
        "huggingface-hub",
        "torch",
        "safetensors",
        "customtkinter>=5.2.2",
    ],
}

ENGINE_REQUIRED_EXTRAS: dict[str, list[str]] = {
    "KittenTTS": [
        "kittentts @ https://github.com/KittenML/KittenTTS/releases/download/0.8.1/kittentts-0.8.1-py3-none-any.whl",
        "soundfile",
        "numpy",
        "pygame",
        "customtkinter>=5.2.2",
    ],
    "SopranoTTS": [
        "soprano-tts",
        "soundfile",
        "numpy",
        "pygame",
        "customtkinter>=5.2.2",
    ],
    "PocketTTS": [
        "pocket-tts",
        "soundfile",
        "numpy",
        "pygame",
        "customtkinter>=5.2.2",
    ],
}

EXTRA_STDLIB = {
    "tkinter",
    "_tkinter",
    "winsound",
    "winreg",
    "msvcrt",
    "ctypes",
    "win32api",
    "win32con",
    "win32gui",
    "__future__",
    "typing_extensions",
}

# Strict PEP 508: must start AND end with alphanumeric (rejects trailing dots like 'benchmark.')
PEP508_RE = re.compile(
    r"^[A-Za-z0-9]([A-Za-z0-9._-]*[A-Za-z0-9])?"
    r"(\[[A-Za-z0-9._,-]+\])?"
    r"(\s*@\s*https?://\S+|\s*(==|!=|>=|<=|>|<|~=)\s*[A-Za-z0-9.*+_!-]+)?$"
)


def normalize_key(spec: str) -> str:
    base = re.split(r"[@\[=<>!~]", spec, maxsplit=1)[0].strip().lower()
    return base.replace("_", "-")


def get_stdlib_names() -> set[str]:
    names = set(EXTRA_STDLIB)
    if hasattr(sys, "stdlib_module_names"):
        names |= set(sys.stdlib_module_names)
    return names


def collect_workspace_local_modules(workspace: Path) -> set[str]:
    local: set[str] = set()
    for path in workspace.rglob("*"):
        if any(p in {".venv", "venv", "__pycache__", "_fix_backups", ".git"} for p in path.parts):
            continue
        if path.is_file() and path.suffix == ".py":
            local.add(path.stem)
        elif path.is_dir() and (path / "__init__.py").exists():
            local.add(path.name)
    return local


def find_earliest_backup(workspace: Path) -> Path | None:
    backups_dir = workspace / "_fix_backups"
    if not backups_dir.is_dir():
        return None
    runs = sorted(d for d in backups_dir.iterdir() if d.is_dir())
    return runs[0] if runs else None


def backup_file(path: Path, backup_root: Path, workspace: Path) -> None:
    if not path.exists():
        return
    rel = path.relative_to(workspace)
    dest = backup_root / rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(path, dest)


def url_to_pep508(raw: str) -> str | None:
    token = raw.strip().strip("\"'")
    if not token.startswith(("http://", "https://")):
        return None
    filename = token.rstrip("/").split("/")[-1]
    whl_match = re.match(r"^([A-Za-z0-9._-]+?)-\d", filename)
    if whl_match:
        pkg = whl_match.group(1).replace("_", "-")
        return f"{pkg} @ {token}"
    gh_match = re.search(r"github\.com/[^/]+/([^/]+)/", token)
    if gh_match:
        pkg = gh_match.group(1).lower().replace("_", "-")
        return f"{pkg} @ {token}"
    return None


def parse_original_pyproject(
    pyproject_path: Path, default_name: str, local_keys: set[str]
) -> tuple[dict[str, str], list[str]]:
    # Always append '-studio' so project name never collides with an upstream wheel name
    safe_proj_name = f"{default_name.lower().replace('_', '-')}-studio"
    meta = {
        "name": safe_proj_name,
        "version": "0.1.0",
        "description": f"{default_name} Studio environment",
        "requires-python": ">=3.10",
    }
    if not pyproject_path.exists():
        return meta, []

    text = pyproject_path.read_text(encoding="utf-8", errors="replace")
    raw_deps: list[str] = []

    if tomllib is not None:
        try:
            data = tomllib.loads(text)
            proj = data.get("project", {})
            for k in ("version", "description", "requires-python"):
                if isinstance(proj.get(k), str) and proj[k].strip():
                    meta[k] = proj[k].strip()
            if isinstance(proj.get("dependencies"), list):
                raw_deps = [str(x).strip() for x in proj["dependencies"]]
        except Exception:
            pass

    if not raw_deps:
        for k in ("version", "description", "requires-python"):
            m = re.search(rf'^\s*{re.escape(k)}\s*=\s*"([^"]+)"', text, re.MULTILINE)
            if m:
                meta[k] = m.group(1).strip()
        dep_block = re.search(r"dependencies\s*=\s*\[(.*?)\]", text, re.DOTALL)
        if dep_block:
            raw_deps = re.findall(r'["\']([^"\']+)["\']', dep_block.group(1))

    clean_deps: list[str] = []
    for item in raw_deps:
        converted = url_to_pep508(item) or item.strip()
        if not PEP508_RE.match(converted):
            continue
        key = normalize_key(converted)
        if key in local_keys or key in BLOCKED_PACKAGES:
            continue
        clean_deps.append(converted)

    return meta, clean_deps


def extract_ast_imports(engine_dir: Path, local_modules: set[str]) -> set[str]:
    stdlib = get_stdlib_names()
    discovered: set[str] = set()

    for py_file in sorted(engine_dir.glob("*.py")):
        try:
            source = py_file.read_text(encoding="utf-8", errors="replace")
            tree = ast.parse(source, filename=str(py_file))
        except SyntaxError as exc:
            print(f"  [!] Syntax warning in {py_file.name}: {exc}")
            continue

        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    if top and top not in stdlib and top not in local_modules:
                        discovered.add(top)
            elif isinstance(node, ast.ImportFrom):
                if node.level == 0 and node.module:
                    top = node.module.split(".")[0]
                    if top and top not in stdlib and top not in local_modules:
                        discovered.add(top)

    return discovered


def rebuild_engine_pyproject(
    engine_name: str,
    engine_dir: Path,
    earliest_backup: Path | None,
    backup_root: Path,
    workspace: Path,
    local_modules: set[str],
) -> list[str]:
    current_toml = engine_dir / "pyproject.toml"
    backup_file(current_toml, backup_root, workspace)

    source_toml = current_toml
    if earliest_backup is not None:
        candidate = earliest_backup / engine_name / "pyproject.toml"
        if candidate.exists():
            source_toml = candidate

    local_keys = {m.lower().replace("_", "-") for m in local_modules}
    meta, salvaged_deps = parse_original_pyproject(source_toml, engine_name, local_keys)

    if engine_name in ENGINE_EXACT_DEPS:
        deps = list(ENGINE_EXACT_DEPS[engine_name])
    else:
        merged: dict[str, str] = {}
        for spec in salvaged_deps:
            merged[normalize_key(spec)] = spec

        for spec in ENGINE_REQUIRED_EXTRAS.get(engine_name, []):
            key = normalize_key(spec)
            if key not in local_keys and key not in BLOCKED_PACKAGES:
                merged[key] = spec

        for mod in sorted(extract_ast_imports(engine_dir, local_modules)):
            spec = IMPORT_TO_PEP508.get(mod, mod.replace("_", "-"))
            key = normalize_key(spec)
            if key in local_keys or key in BLOCKED_PACKAGES:
                continue
            if PEP508_RE.match(spec) and key not in merged:
                merged[key] = spec

        deps = list(merged.values())

    lines = [
        "[project]",
        f'name = "{meta["name"]}"',
        f'version = "{meta["version"]}"',
        f'description = "{meta["description"]}"',
        f'requires-python = "{meta["requires-python"]}"',
        "dependencies = [",
    ]
    for dep in deps:
        lines.append(f'    "{dep}",')
    lines.extend([
        "]",
        "",
        "[tool.uv]",
        "package = false",
        "",
    ])

    current_toml.write_text("\n".join(lines), encoding="utf-8")
    return deps


def sync_and_verify_engine(
    engine_name: str,
    engine_dir: Path,
    workspace: Path,
    deps: list[str],
) -> tuple[bool, str]:
    uv_exe = shutil.which("uv")
    if uv_exe:
        proc = subprocess.run(
            [uv_exe, "sync"],
            cwd=str(engine_dir),
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout).strip().splitlines()[-3:]
            return False, f"uv sync failed: {' | '.join(err)}"

    venv_py = engine_dir / ".venv" / "Scripts" / "python.exe"
    if not venv_py.exists():
        venv_py = engine_dir / ".venv" / "bin" / "python"
    if not venv_py.exists():
        return False, "Missing .venv python executable"

    # Probe every package declared in pyproject.toml
    probe_modules: list[str] = []
    for spec in deps:
        key = normalize_key(spec)
        mod = PEP508_TO_IMPORT.get(key, key.replace("-", "_"))
        if mod not in probe_modules:
            probe_modules.append(mod)

    if not probe_modules:
        return True, "OK (env synced)"

    env = os.environ.copy()
    env["PYTHONPATH"] = str(workspace) + os.pathsep + env.get("PYTHONPATH", "")

    check_stmt = "; ".join(f"import {m}" for m in probe_modules)
    verify = subprocess.run(
        [str(venv_py), "-c", check_stmt],
        cwd=str(engine_dir),
        env=env,
        capture_output=True,
        text=True,
    )
    if verify.returncode != 0:
        err_line = (verify.stderr or verify.stdout).strip().splitlines()
        last_err = err_line[-1] if err_line else "Unknown import error"
        return False, f"Import check failed ({last_err})"

    return True, f"OK ({', '.join(probe_modules)})"


def main() -> int:
    workspace = Path.cwd().resolve()
    earliest_backup = find_earliest_backup(workspace)
    timestamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_root = workspace / "_fix_backups" / timestamp

    local_modules = collect_workspace_local_modules(workspace)

    print("=== TTS Workspace Unified Repair (v3) ===")
    print(f"Workspace        : {workspace}")
    print(f"Restoring from   : {earliest_backup or 'current files'}")
    print(f"New backup       : {backup_root}\n")

    engine_dirs = [
        (sub.name, sub)
        for sub in sorted(workspace.iterdir())
        if sub.is_dir()
        and not sub.name.startswith((".", "_"))
        and ((sub / "pyproject.toml").exists() or list(sub.glob("*_studio*.py")))
    ]

    print("[1/2] Rebuilding clean PEP 508 pyproject.toml files...")
    engine_deps: dict[str, list[str]] = {}
    for name, ed in engine_dirs:
        deps = rebuild_engine_pyproject(
            name, ed, earliest_backup, backup_root, workspace, local_modules
        )
        engine_deps[name] = deps
        print(f"  [+] {name}/pyproject.toml -> {', '.join(deps)}")

    print("\n[2/2] Running uv sync & import verification...")
    results: list[tuple[str, bool, str]] = []
    for name, ed in engine_dirs:
        print(f"  ... checking {name} ...", flush=True)
        ok, msg = sync_and_verify_engine(
            name, ed, workspace, engine_deps[name]
        )
        results.append((name, ok, msg))

    print("\n==================== FINAL AUDIT SUMMARY ====================")
    all_ok = True
    for name, ok, msg in results:
        tag = "[PASS]" if ok else "[FAIL]"
        if not ok:
            all_ok = False
        print(f"  {tag} {name:<16} -> {msg}")
    print("=============================================================")

    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())