"""
organize_uv.py  -  Step 1: Clean up D:\Text.To.Speech.UV & initialize uv architecture

What this does (safely & idempotently):
1. Scans your 9 active TTS folders (ignores UnderdogTTS) and extracts PIP_PKGS,
   deps_missing(), import checks, and theme accent colors from your existing files.
2. Archives legacy .bat, .vbs, and *_old.py files into _legacy_archive/ (nothing deleted).
3. Patches *_ctk.py launchers so they always find ctk_core.py in the parent root folder.
4. Generates clean, PEP 508-compliant pyproject.toml files (with [tool.uv] package = false)
   for the root Hub and every TTS engine folder.
5. Initializes the root uv environment and writes workspace_manifest.json for Step 2.
"""
import ast
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ARCHIVE_DIR = ROOT / "_legacy_archive"
MANIFEST_PATH = ROOT / "workspace_manifest.json"

# Active 9 engines in display order (UnderdogTTS intentionally excluded)
ENGINES = [
    "KokoroTTS",
    "PhononTTS",
    "PiperTTS",
    "ParadeeTTS",
    "SupertonicTTS",
    "TinyVocaTTS",
    "SopranoTTS",
    "PocketTTS",
    "KittenTTS",
]

DEFAULT_ACCENTS = {
    "KokoroTTS": "#a78bfa",
    "PhononTTS": "#2dd4bf",
    "PiperTTS": "#38bdf8",
    "ParadeeTTS": "#38c5dd",
    "SupertonicTTS": "#22d3ee",
    "TinyVocaTTS": "#f43f5e",
    "SopranoTTS": "#f59e0b",
    "PocketTTS": "#34d399",
    "KittenTTS": "#fb7185",
}


def run_cmd(cmd, cwd=ROOT):
    return subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True)


def check_uv():
    uv_bin = shutil.which("uv")
    if not uv_bin:
        print("[X] 'uv' is not installed or not on PATH.")
        print("    Install it with:  winget install --id=astral-sh.uv -e")
        print("    Then open a new terminal and run this script again.")
        sys.exit(1)
    ver = run_cmd([uv_bin, "--version"]).stdout.strip()
    print(f"[*] Found {ver} ({uv_bin})")
    return uv_bin


def to_pep508(token: str) -> str:
    """Convert pip-style tokens (including raw git+https://...) into valid PEP 508 specs."""
    token = token.strip().strip('"').strip("'")
    if not token:
        return ""
    if token.startswith("git+"):
        url = token
        # Check for #egg=package_name
        egg_match = re.search(r"#egg=([A-Za-z0-9_.\-]+)", url)
        if egg_match:
            pkg_name = egg_match.group(1)
            clean_url = re.sub(r"#egg=[^&]+", "", url)
            return f"{pkg_name} @ {clean_url}"
        # Derive repo name from URL path (ignoring @branch or .git)
        base = url.split("@")[0] if "@" in url.split("://", 1)[-1] else url
        repo_name = base.rstrip("/").rsplit("/", 1)[-1]
        if repo_name.endswith(".git"):
            repo_name = repo_name[:-4]
        return f"{repo_name} @ {url}"
    return token


def parse_bat_file(bat_path: Path) -> dict:
    """Extract PIP_PKGS, REPO_URL, APP name, and import check from a legacy .bat file."""
    info = {"app_name": "", "repo_url": "", "pip_pkgs": [], "extra_indexes": [], "import_check": ""}
    if not bat_path or not bat_path.exists():
        return info

    text = bat_path.read_text(encoding="utf-8", errors="replace")

    m_app = re.search(r'set\s+"APP=([^"]+)"', text, re.I)
    if m_app:
        info["app_name"] = m_app.group(1).strip()

    m_repo = re.search(r'set\s+"REPO_URL=([^"]+)"', text, re.I)
    if m_repo:
        info["repo_url"] = m_repo.group(1).strip()

    m_pkgs = re.search(r'set\s+"PIP_PKGS=([^"]+)"', text, re.I)
    if m_pkgs:
        raw_tokens = m_pkgs.group(1).split()
        skip_next = False
        for i, tok in enumerate(raw_tokens):
            if skip_next:
                skip_next = False
                continue
            if tok in ("--upgrade", "-U", "--no-cache-dir"):
                continue
            if tok in ("--index-url", "--extra-index-url", "-f", "--find-links"):
                if i + 1 < len(raw_tokens):
                    info["extra_indexes"].append(raw_tokens[i + 1])
                    skip_next = True
                continue
            pep = to_pep508(tok)
            if pep:
                info["pip_pkgs"].append(pep)

    # Grab python -c "..." import check if present
    m_imp = re.search(r'"%PY%"\s+-c\s+"([^"]+)"', text)
    if m_imp:
        info["import_check"] = m_imp.group(1).strip()

    return info


def parse_py_metadata(py_files: list[Path]) -> dict:
    """Inspect .py files for APP_NAME, SUBTITLE, accent color, and deps_missing() fallback."""
    meta = {"app_name": "", "subtitle": "", "accent": "", "fallback_pkgs": [], "cli_flags": []}
    for py in py_files:
        src = py.read_text(encoding="utf-8", errors="replace")

        if not meta["app_name"]:
            m = re.search(r"^APP_NAME\s*=\s*['\"]([^'\"]+)['\"]", src, re.M)
            if m:
                meta["app_name"] = m.group(1)

        if not meta["subtitle"]:
            m = re.search(r"^SUBTITLE\s*=\s*['\"]([^'\"]+)['\"]", src, re.M)
            if m:
                meta["subtitle"] = m.group(1)

        if not meta["accent"]:
            m = re.search(r"accent\s*=\s*['\"](#[0-9a-fA-F]{6})['\"]", src)
            if not m:
                m = re.search(r"['\"]accent['\"]\s*:\s*['\"](#[0-9a-fA-F]{6})['\"]", src)
            if m:
                meta["accent"] = m.group(1)

        if "--download" in src and "--download" not in meta["cli_flags"]:
            meta["cli_flags"].append("--download")

        # Fallback: extract pip string returned by deps_missing()
        if not meta["fallback_pkgs"]:
            m_deps = re.search(
                r"def\s+deps_missing\(\):.*?return\s+[^,]+,\s*['\"]([^'\"]+)['\"]",
                src,
                re.S,
            )
            if m_deps:
                meta["fallback_pkgs"] = [
                    to_pep508(t) for t in m_deps.group(1).split() if not t.startswith("-")
                ]
    return meta


def patch_ctk_sys_path(ctk_file: Path) -> bool:
    """Ensure *_ctk.py adds ROOT.parent to sys.path so ctk_core.py imports cleanly."""
    src = ctk_file.read_text(encoding="utf-8")
    if "ROOT.parent" in src:
        return False
    target = "sys.path.insert(0, str(ROOT))"
    if target in src:
        patched = src.replace(
            target,
            "sys.path.insert(0, str(ROOT))\nsys.path.insert(0, str(ROOT.parent))",
            1,
        )
        ctk_file.write_text(patched, encoding="utf-8")
        return True
    return False


def write_pyproject(folder: Path, proj_name: str, deps: list[str], extra_indexes: list[str] = None):
    """Write a clean uv-ready pyproject.toml with flat-layout support (package = false)."""
    # Deduplicate while preserving order
    seen = set()
    clean_deps = []
    for d in deps:
        key = re.split(r"[><=!~\s@]", d, maxsplit=1)[0].lower()
        if key and key not in seen:
            seen.add(key)
            clean_deps.append(d)

    lines = [
        "[project]",
        f'name = "{proj_name}"',
        'version = "0.1.0"',
        'requires-python = ">=3.11,<3.13"',
        "dependencies = [",
    ]
    for d in clean_deps:
        lines.append(f'    "{d}",')
    lines.append("]")
    lines.append("")
    lines.append("[tool.uv]")
    lines.append("package = false")

    if extra_indexes:
        for idx, url in enumerate(dict.fromkeys(extra_indexes), start=1):
            lines.append("")
            lines.append("[[tool.uv.index]]")
            lines.append(f'name = "custom-{idx}"')
            lines.append(f'url = "{url}"')
            lines.append("explicit = false")

    lines.append("")
    (folder / "pyproject.toml").write_text("\n".join(lines), encoding="utf-8")


def main():
    print("=" * 60)
    print("  Text.To.Speech.UV  -  Workspace Organizer & uv Bootstrap")
    print("=" * 60)
    uv_bin = check_uv()

    # Check shared local ffmpeg.exe in root
    root_ffmpeg = ROOT / "ffmpeg.exe"
    if not root_ffmpeg.exists():
        # Check if any subfolder or D:\TTS has ffmpeg.exe we can copy to root
        candidates = list(ROOT.rglob("ffmpeg.exe")) + [Path(r"D:\TTS\ffmpeg.exe")]
        for cand in candidates:
            if cand.exists():
                shutil.copy2(cand, root_ffmpeg)
                print(f"[*] Copied ffmpeg.exe to root: {root_ffmpeg}")
                break
        else:
            print("[!] Note: ffmpeg.exe not found in root (MP3 export will use system PATH if available).")

    # 1. Write Root Hub pyproject.toml
    write_pyproject(
        ROOT,
        "tts-studio-hub",
        ["customtkinter>=5.2.2", "psutil>=5.9.0"],
    )
    print("[*] Created root pyproject.toml (tts-studio-hub)")

    manifest = {
        "root": str(ROOT),
        "cache_dir": str(Path.home() / ".cache"),
        "engines": {},
    }

    # 2. Process each of the 9 active TTS folders
    for folder_name in ENGINES:
        folder = ROOT / folder_name
        if not folder.is_dir():
            print(f"[!] Missing expected folder: {folder_name}")
            continue

        bat_files = list(folder.glob("*.bat"))
        vbs_files = list(folder.glob("*.vbs"))
        old_py_files = list(folder.glob("*_old.py"))
        active_py = [p for p in folder.glob("*.py") if not p.name.endswith("_old.py")]

        bat_info = parse_bat_file(bat_files[0] if bat_files else None)
        py_meta = parse_py_metadata(active_py)

        # Classify scripts into CTK vs Classic/Pro
        ctk_script = next((p.name for p in active_py if p.name.endswith("_ctk.py")), None)
        classic_script = next((p.name for p in active_py if not p.name.endswith("_ctk.py")), None)

        # Patch *_ctk.py so it imports ctk_core.py from D:\Text.To.Speech.UV
        patched_ctk = False
        if ctk_script:
            patched_ctk = patch_ctk_sys_path(folder / ctk_script)

        # Build dependency list: parsed .bat packages -> fallback deps_missing() -> ensure customtkinter + pygame
        deps = list(bat_info["pip_pkgs"]) or list(py_meta["fallback_pkgs"])
        if ctk_script:
            deps.append("customtkinter>=5.2.2")
        if not any(d.lower().startswith("pygame") for d in deps):
            deps.append("pygame")

        proj_slug = folder_name.lower()
        write_pyproject(folder, proj_slug, deps, bat_info["extra_indexes"])

        # Archive legacy .bat, .vbs, and *_old.py files
        archived = []
        legacy_to_move = bat_files + vbs_files + old_py_files
        if legacy_to_move:
            dest_arch = ARCHIVE_DIR / folder_name
            dest_arch.mkdir(parents=True, exist_ok=True)
            for f in legacy_to_move:
                shutil.move(str(f), str(dest_arch / f.name))
                archived.append(f.name)

        display_name = py_meta["app_name"] or bat_info["app_name"] or folder_name
        accent = py_meta["accent"] or DEFAULT_ACCENTS.get(folder_name, "#a78bfa")

        manifest["engines"][folder_name] = {
            "display_name": display_name,
            "subtitle": py_meta["subtitle"],
            "accent": accent,
            "ctk_script": ctk_script,
            "classic_script": classic_script,
            "dependencies": deps,
            "import_check": bat_info["import_check"],
            "repo_url": bat_info["repo_url"],
            "cli_flags": py_meta["cli_flags"],
            "local_assets": [
                p.name for p in folder.iterdir()
                if p.is_file() and p.suffix not in (".py", ".toml", ".lock", ".json")
            ],
        }

        print(
            f"[+] {folder_name:<14} | CTK: {str(ctk_script):<25} | "
            f"Classic: {str(classic_script):<24} | Deps: {len(deps)} | "
            f"Archived: {len(archived)}{' (patched CTK path)' if patched_ctk else ''}"
        )

    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"\n[*] Saved workspace blueprint -> {MANIFEST_PATH.name}")

    # 3. Sync root uv environment for the Master Hub
    print("[*] Initializing root uv environment (customtkinter + psutil)...")
    res = run_cmd([uv_bin, "sync"], cwd=ROOT)
    if res.returncode == 0:
        print("[*] Root uv environment synced and ready!")
    else:
        print("[!] Root uv sync warning:\n", res.stderr.strip())

    print("\n" + "=" * 60)
    print("  Step 1 Complete! Ready for Step 2 (Engine uv Sync & Check).")
    print("=" * 60)


if __name__ == "__main__":
    main()