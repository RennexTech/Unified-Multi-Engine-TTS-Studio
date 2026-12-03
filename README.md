# Multi-Engine Local TTS Studio Workspace

A unified, isolated `uv` workspace housing **10 local Text-to-Speech engines**, each running in its own dedicated `.venv` with dual UI support (**Classic `ttk`** and **Modern `CustomTkinter`**).

Working on version 2 to fix some issues I noticed after publishing this one. It might take a while before I push the updates.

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

<img width="890" height="632" alt="image" src="https://github.com/user-attachments/assets/5a7f7bab-b397-4c7c-a8c6-7fd6f46a0b2a" />

The tkinter version:

<img width="1680" height="1002" alt="image" src="https://github.com/user-attachments/assets/6f344a42-f822-4bbd-9eb5-73d1748878b0" />

The CustomTkinter version within the same python launcher py file.

<img width="1680" height="1002" alt="image" src="https://github.com/user-attachments/assets/4edbc51c-b4c7-4fc6-bbfc-fb5914450ab0" />

## Installed TTS Engines

| Engine | Directory | Available Studio Variants | Environment Status |
| :--- | :--- | :--- | :--- |
| **KittenTTS** | `KittenTTS/` | `kitten_studio.py` (TTK) | Ready |
| **KokoroTTS** | `KokoroTTS/` | `kokoro_studio_pro.py` (TTK), `kokoro_studio_ctk.py` (CTK) | Ready |
| **ParadeeTTS** | `ParadeeTTS/` | `paradee_studio.py` (TTK), `paradee_studio_ctk.py` (CTK) | Ready |
| **PhononTTS** | `PhononTTS/` | `phonon_studio.py` (CTK), `phonon_studio_ctk.py` (CTK) | Ready |
| **PiperTTS** | `PiperTTS/` | `piper_studio_pro.py` (TTK), `piper_studio_ctk.py` (CTK) | Ready |
| **PocketTTS** | `PocketTTS/` | `pocket_studio.py` (TTK) | Ready |
| **SopranoTTS** | `SopranoTTS/` | `soprano_studio.py` (TTK) | Ready |
| **SupertonicTTS** | `SupertonicTTS/` | `supertonic_studio_pro.py` (TTK), `supertonic_studio_ctk.py` (CTK) | Ready |
| **TinyVocaTTS** | `TinyVocaTTS/` | `tiny_voca_studio_ctk.py` (CTK) | Ready |
| **UnderdogTTS** | `UnderdogTTS/` | `underdog_studio_pro.py` (TTK) | Ready |

## Launching an Engine Manually

Because each engine runs in its own isolated `.venv` while importing `ctk_core.py` from the workspace root, always launch a studio using **that engine's** `.venv\Scripts\python.exe` with `PYTHONPATH` pointing to the workspace root:

```powershell
$env:PYTHONPATH = "D:\Text.To.Speech.UV"
.\SopranoTTS\.venv\Scripts\python.exe .\SopranoTTS\soprano_studio.py
```

Detects errors and tries to fix them before launching the TTS that was associated with those errrors:

<img width="682" height="492" alt="image" src="https://github.com/user-attachments/assets/cc28c126-76c0-490d-b44c-5119e7352adc" />

Finally, the TTS you want launches:

<img width="1242" height="932" alt="image" src="https://github.com/user-attachments/assets/5b4b89c2-1be9-4751-8f2c-5d29374858df" />

## Quirks, Gotchas & Edge Cases Encountered

Documented below are the packaging, runtime, and Windows environment issues encountered while uniting these 10 engines into one workspace, helpful if you add new engines or troubleshoot an existing one:

1. **Local Folder Name vs. Upstream Wheel Collision in `uv` (`KittenTTS`):**
   * *Issue:* Naming `[project] name = "kittentts"` inside `KittenTTS/pyproject.toml` caused `uv` to treat the local folder `D:/Text.To.Speech.UV/KittenTTS` itself as package `kittentts`, colliding with the GitHub `.whl` URL (`kittentts-0.8.1-py3-none-any.whl`).
   * *Fix:* Every engine's `pyproject.toml` uses `name = "<engine>-studio"` and sets `[tool.uv] package = false` so `uv` manages dependencies without building the folder itself as a package.

2. **Direct URL Dependencies Must Use PEP 508 `<name> @ <url>` Syntax (`PhononTTS`, `KittenTTS`):**
   * *Issue:* Bare `https://` URLs inside `dependencies = [...]` fail PEP 508 TOML validation (`project.dependencies[N] must be pep508`).
   * *Fix:* All GitHub archives and wheels are declared as explicit PEP 508 direct references (for example, `transformers @ https://github.com/huggingface/transformers/archive/refs/heads/main.zip`).

3. **Shared Workspace Modules vs. PyPI Packages (`ctk_core`, `paradee`, `underdog_woof`):**
   * *Issue:* Automated import scanners mistook local workspace files (`ctk_core.py`, `paradee.py`, `underdog_woof.py`) for PyPI packages, causing `uv sync` resolution failures.
   * *Fix:* Local workspace modules are excluded from `pyproject.toml` and resolved at runtime via `PYTHONPATH=D:\Text.To.Speech.UV`.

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

