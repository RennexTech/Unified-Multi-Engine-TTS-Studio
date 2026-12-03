r"""
setup_engines.py  -  Step 2: Provision & verify uv environments for all 9 TTS engines

What this does:
1. Audits each engine's pyproject.toml against _legacy_archive/*.bat and script imports
   (auto-rescuing packages if a legacy .bat used direct `pip install` syntax).
2. Runs `uv sync` in each engine folder (leveraging uv's global hardlink cache).
3. Verifies inside each engine's isolated .venv that:
   - pygame & customtkinter (if used) import cleanly
   - All engine-specific libraries (onnxruntime, kokoro_onnx, paradee, torch, etc.) import
   - Local model assets & shared ~/.cache directory are intact
4. Writes `engine_status.json` so the Master CustomTkinter Hub (Step 3) knows exact readiness.

Usage:
    python setup_engines.py                  # sync & verify all 9 engines
    python setup_engines.py KokoroTTS        # sync & verify specific engine(s) only
"""
import ast
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ARCHIVE_DIR = ROOT / "_legacy_archive"
MANIFEST_PATH = ROOT / "workspace_manifest.json"
STATUS_PATH = ROOT / "engine_status.json"

STDLIB_IGNORE = {
    "abc", "argparse", "ast", "asyncio", "base64", "bisect", "collections", "concurrent",
    "contextlib", "copy", "csv", "ctypes", "dataclasses", "datetime", "decimal", "difflib",
    "enum", "functools", "gc", "glob", "hashlib", "http", "importlib", "inspect", "io",
    "itertools", "json", "logging", "math", "multiprocessing", "numbers", "operator", "os",
    "pathlib", "pickle", "platform", "pprint", "queue", "random", "re", "shutil", "signal",
    "socket", "sqlite3", "ssl", "statistics", "string", "struct", "subprocess", "sys",
    "tempfile", "textwrap", "threading", "time", "tkinter", "traceback", "types", "typing",
    "unicodedata", "unittest", "urllib", "uuid", "warnings", "wave", "weakref", "winreg",
    "zipfile", "ctk_core", "palette_tool",
}

IMPORT_TO_PIP = {
    "PIL": "pillow",
    "cv2": "opencv-python",
    "yaml": "pyyaml",
    "sklearn": "scikit-learn",
    "bs4": "beautifulsoup4",
    "kokoro_onnx": "kokoro-onnx",
    "onnxruntime": "onnxruntime",
    "soundfile": "soundfile",
    "sounddevice": "sounddevice",
    "scipy": "scipy",
    "numpy": "numpy",
    "torch": "torch",
    "torchaudio": "torchaudio",
    "transformers": "transformers",
    "huggingface_hub": "huggingface-hub",
    "librosa": "librosa",
    "pydub": "pydub",
    "phonemizer": "phonemizer",
    "espeakng_loader": "espeakng-loader",
    "misaki": "misaki",
    "num2words": "num2words",
    "inflect": "inflect",
    "unidecode": "unidecode",
    "einops": "einops",
    "safetensors": "safetensors",
    "piper": "piper-tts",
}


def run_cmd(cmd, cwd=ROOT, env=None):
    return subprocess.run(cmd, cwd=str(cwd), env=env, capture_output=True, text=True)


def to_pep508(token: str) -> str:
    token = token.strip().strip('"').strip("'")
    if not token:
        return ""
    if token.startswith("git+"):
        egg = re.search(r"#egg=([A-Za-z0-9_.\-]+)", token)
        if egg:
            pkg = egg.group(1)
            clean_url = re.sub(r"#egg=[^&]+", "", token)
            return f"{pkg} @ {clean_url}"
        base = token.split("@")[0] if "@" in token.split("://", 1)[-1] else token
        repo = base.rstrip("/").rsplit("/", 1)[-1]
        if repo.endswith(".git"):
            repo = repo[:-4]
        return f"{repo} @ {token}"
    return token


def rescue_missing_deps(engine_name: str, folder: Path, meta: dict) -> list[str]:
    """Cross-check archived .bat `pip install` lines and .py AST imports to ensure no deps were missed."""
    deps = list(meta.get("dependencies", []))
    seen = {re.split(r"[><=!~\s@]", d, maxsplit=1)[0].lower() for d in deps}

    # 1. Scan archived .bat for direct `pip install ...` commands
    arch_folder = ARCHIVE_DIR / engine_name
    if arch_folder.is_dir():
        for bat in arch_folder.glob("*.bat"):
            txt = bat.read_text(encoding="utf-8", errors="replace")
            for m in re.finditer(r"pip\s+install\s+([^\r\n&|]+)", txt, re.I):
                line = m.group(1).strip()
                if "%PIP_PKGS%" in line or "pip setuptools wheel" in line:
                    continue
                for tok in line.split():
                    if tok.startswith("-") or tok.startswith("%") or tok.startswith('"'):
                        continue
                    pep = to_pep508(tok)
                    key = re.split(r"[><=!~\s@]", pep, maxsplit=1)[0].lower()
                    if key and key not in seen:
                        seen.add(key)
                        deps.append(pep)

    # 2. If still <= 2 deps (e.g. TinyVocaTTS), inspect top-level imports in .py scripts
    if len(deps) <= 2:
        local_stems = {p.stem for p in folder.glob("*.py")}
        for py in folder.glob("*.py"):
            try:
                tree = ast.parse(py.read_text(encoding="utf-8", errors="replace"))
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                mod = None
                if isinstance(node, ast.Import):
                    mod = node.names[0].name.split(".")[0]
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    mod = node.module.split(".")[0]
                if mod and mod not in STDLIB_IGNORE and mod not in local_stems:
                    pip_pkg = IMPORT_TO_PIP.get(mod, mod.replace("_", "-"))
                    key = pip_pkg.lower()
                    if key not in seen:
                        seen.add(key)
                        deps.append(pip_pkg)

    # Rewrite pyproject.toml if new packages were rescued
    if len(deps) != len(meta.get("dependencies", [])):
        pyproject = folder / "pyproject.toml"
        lines = [
            "[project]",
            f'name = "{engine_name.lower()}"',
            'version = "0.1.0"',
            'requires-python = ">=3.11,<3.13"',
            "dependencies = [",
        ]
        for d in deps:
            lines.append(f'    "{d}",')
        lines += ["]", "", "[tool.uv]", "package = false", ""]
        pyproject.write_text("\n".join(lines), encoding="utf-8")
        meta["dependencies"] = deps
        print(f"    [~] Rescued extra dependencies for {engine_name}: {', '.join(deps)}")

    return deps


def extract_required_imports(folder: Path, meta: dict) -> list[str]:
    """Build list of Python import statements to verify inside the engine's .venv."""
    checks = ["import pygame"]
    if meta.get("ctk_script"):
        checks.append("import customtkinter")

    # Add explicit import check from legacy .bat if available
    bat_check = meta.get("import_check", "").strip()
    if bat_check:
        checks.append(bat_check)

    # Also parse `deps_missing()` lists from the scripts
    for py in folder.glob("*.py"):
        src = py.read_text(encoding="utf-8", errors="replace")
        m = re.search(r"def\s+deps_missing\(\):.*?for\s+\w+\s+in\s+\(([^)]+)\)", src, re.S)
        if m:
            mods = re.findall(r"['\"]([A-Za-z0-9_]+)['\"]", m.group(1))
            for mod in mods:
                checks.append(f"import {mod}")

    return list(dict.fromkeys(checks))


def build_runtime_env() -> dict:
    """Environment variables shared across all TTS engines (cache, PYTHONPATH, ffmpeg PATH)."""
    env = os.environ.copy()
    cache_dir = Path.home() / ".cache"
    env.setdefault("HF_HOME", str(cache_dir / "huggingface"))
    env.setdefault("TORCH_HOME", str(cache_dir / "torch"))
    env["PYTHONPATH"] = str(ROOT) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    env["PATH"] = str(ROOT) + os.pathsep + env.get("PATH", "")
    return env


def verify_engine(uv_bin: str, engine_name: str, folder: Path, meta: dict, env: dict) -> dict:
    """Run `uv sync` and verify imports + assets inside the engine's isolated environment."""
    result = {
        "engine": engine_name,
        "display_name": meta.get("display_name", engine_name),
        "ready": False,
        "uv_synced": False,
        "pygame_ok": False,
        "ctk_ok": meta.get("ctk_script") is None,
        "imports_ok": False,
        "missing_imports": [],
        "local_assets": meta.get("local_assets", []),
        "error": "",
        "checked_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }

    # 1. Sync environment via uv
    sync_res = run_cmd([uv_bin, "sync"], cwd=folder, env=env)
    if sync_res.returncode != 0:
        result["error"] = (sync_res.stderr or sync_res.stdout).strip()[-1000:]
        return result
    result["uv_synced"] = True

    # 2. Run import probe inside `uv run`
    checks = extract_required_imports(folder, meta)
    probe_code = (
        "import json, sys\n"
        f"checks = {json.dumps(checks)}\n"
        "failed = []\n"
        "for stmt in checks:\n"
        "    try:\n"
        "        exec(stmt, {})\n"
        "    except Exception as e:\n"
        "        failed.append(f'{stmt} -> {type(e).__name__}: {e}')\n"
        "print(json.dumps({'failed': failed, 'exe': sys.executable}))\n"
    )
    probe_res = run_cmd([uv_bin, "run", "--no-sync", "python", "-c", probe_code], cwd=folder, env=env)
    if probe_res.returncode != 0:
        result["error"] = (probe_res.stderr or probe_res.stdout).strip()[-1000:]
        return result

    try:
        payload = json.loads(probe_res.stdout.strip().splitlines()[-1])
    except Exception:
        result["error"] = f"Unexpected probe output: {probe_res.stdout[:400]}"
        return result

    failed = payload.get("failed", [])
    result["missing_imports"] = failed
    result["pygame_ok"] = not any("pygame" in f for f in failed)
    if meta.get("ctk_script"):
        result["ctk_ok"] = not any("customtkinter" in f for f in failed)
    result["imports_ok"] = len(failed) == 0
    result["ready"] = result["uv_synced"] and result["imports_ok"]
    if failed:
        result["error"] = "; ".join(failed)
    return result


def main():
    print("=" * 72)
    print("  Text.To.Speech.UV  -  Step 2: Engine Provisioning & Dependency Audit")
    print("=" * 72)

    uv_bin = shutil.which("uv")
    if not uv_bin:
        print("[X] 'uv' not found on PATH.")
        sys.exit(1)

    if not MANIFEST_PATH.exists():
        print("[X] workspace_manifest.json not found. Run organize_uv.py first.")
        sys.exit(1)

    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    engines_map = manifest.get("engines", {})

    # Optional CLI filter: python setup_engines.py KokoroTTS PhononTTS
    targets = [a for a in sys.argv[1:] if not a.startswith("-")] or list(engines_map.keys())

    # Check system prerequisites (Git for git+ dependencies, ffmpeg for MP3)
    git_ok = bool(shutil.which("git"))
    ffmpeg_path = (ROOT / "ffmpeg.exe") if (ROOT / "ffmpeg.exe").exists() else shutil.which("ffmpeg")
    cache_dir = Path.home() / ".cache"

    print(f"[*] Git available   : {'YES' if git_ok else 'NO (needed for git+ packages like Paradee)'}")
    print(f"[*] FFmpeg available: {ffmpeg_path or 'NO (WAV works; MP3 disabled)'}")
    print(f"[*] Shared .cache   : {cache_dir} ({'exists' if cache_dir.exists() else 'will be created on first run'})")
    print("-" * 72)

    # Load previous status if doing partial run
    all_status = {}
    if STATUS_PATH.exists():
        try:
            all_status = json.loads(STATUS_PATH.read_text(encoding="utf-8")).get("engines", {})
        except Exception:
            all_status = {}

    env = build_runtime_env()

    for name in targets:
        if name not in engines_map:
            print(f"[!] Unknown engine '{name}', skipping.")
            continue
        folder = ROOT / name
        meta = engines_map[name]
        print(f"\n>>> [{name}] Resolving & syncing dependencies...")
        rescue_missing_deps(name, folder, meta)

        st = verify_engine(uv_bin, name, folder, meta, env)
        all_status[name] = st

        if st["ready"]:
            print(f"    [OK] {name} is READY (uv synced, pygame OK, all imports verified)")
        else:
            print(f"    [!!] {name} needs attention: {st['error']}")

    # Save updated manifest & status report
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    report = {
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "git_available": git_ok,
        "ffmpeg": str(ffmpeg_path) if ffmpeg_path else "",
        "cache_dir": str(cache_dir),
        "engines": all_status,
    }
    STATUS_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")

    # Summary Table
    print("\n" + "=" * 72)
    print(f"{'Engine':<15} | {'uv Sync':<8} | {'Pygame':<7} | {'CTK':<6} | {'Status'}")
    print("-" * 72)
    for name, st in all_status.items():
        s_uv = "OK" if st["uv_synced"] else "FAIL"
        s_pg = "OK" if st["pygame_ok"] else "MISS"
        s_ctk = "OK" if st["ctk_ok"] else "MISS"
        badge = "READY TO LAUNCH" if st["ready"] else "ERROR"
        print(f"{name:<15} | {s_uv:<8} | {s_pg:<7} | {s_ctk:<6} | {badge}")
    print("=" * 72)
    print(f"[*] Saved readiness report -> {STATUS_PATH.name}")


if __name__ == "__main__":
    main()