"""
tts_launcher.py — Unified Master Launcher GUI for Multi-Engine TTS Workspace.

Features:
  - Reads `engine_registry.json` (with automatic live folder fallback) to display
    all 10 isolated TTS engines in a responsive 2-column studio card grid.
  - Launches either Classic (`ttk`) or Modern (`CustomTkinter`) studio variants
    using each engine's dedicated `.venv\\Scripts\\python.exe` with `PYTHONPATH`
    pointing to the workspace root so `ctk_core.py` and `palette_tool.py` load cleanly.
  - Redirects child stdout/stderr into an integrated Activity Console so no extra
    black command-prompt windows clutter your desktop while keeping full error logs.
  - Tracks live running studio processes, supports one-click `uv sync` per engine,
    and includes instant search and variant filtering.
"""

from __future__ import annotations

import ast
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import ttk


# ===========================================================================
# Theme & Design Tokens (Modern Dark Studio Palette)
# ===========================================================================

PALETTE = {
    "bg_root": "#0B1120",        # Deep slate canvas background
    "bg_header": "#111827",      # Elevated top bar
    "bg_card": "#1E293B",        # Engine card surface
    "bg_card_hover": "#263349",  # Subtle card hover highlight
    "bg_input": "#0F172A",       # Search input & console background
    "border": "#334155",         # Crisp 1px card border
    "border_active": "#38BDF8",  # Highlight border when engine is running
    "text_primary": "#F8FAFC",   # High-contrast title text
    "text_secondary": "#94A3B8", # Muted metadata & dependency text
    "text_muted": "#64748B",     # Subtle captions
    "accent_cyan": "#0284C7",    # Primary action fill
    "accent_cyan_hl": "#0369A1", # Primary hover
    "accent_indigo": "#4F46E5",  # Modern CTK variant button
    "accent_indigo_hl": "#4338CA",
    "accent_slate": "#334155",   # Classic TTK variant button
    "accent_slate_hl": "#475569",
    "status_ready_bg": "#064E3B",
    "status_ready_fg": "#34D399",
    "status_run_bg": "#1E3A8A",
    "status_run_fg": "#60A5FA",
    "status_warn_bg": "#7F1D1D",
    "status_warn_fg": "#FCA5A5",
}

FONT_FAMILY = "Segoe UI" if sys.platform == "win32" else "Helvetica"
MONO_FAMILY = "Consolas" if sys.platform == "win32" else "Courier"


# ===========================================================================
# Registry Loader & Fallback Discovery
# ===========================================================================

def detect_script_variant(py_file: Path) -> str:
    """Classify a studio script as 'ctk' or 'ttk' via filename and AST imports."""
    if "ctk" in py_file.stem.lower():
        return "ctk"
    try:
        source = py_file.read_text(encoding="utf-8", errors="replace")
        tree = ast.parse(source, filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                if any(a.name.split(".")[0] == "customtkinter" for a in node.names):
                    return "ctk"
            elif isinstance(node, ast.ImportFrom):
                if node.module and node.module.split(".")[0] == "customtkinter":
                    return "ctk"
    except (OSError, SyntaxError):
        pass
    return "ttk"


def load_or_discover_engines(workspace: Path) -> list[dict]:
    """
    Load engine definitions from `engine_registry.json` if present; otherwise
    scan the workspace directories directly as a resilient fallback.
    """
    registry_path = workspace / "engine_registry.json"
    if registry_path.exists():
        try:
            payload = json.loads(registry_path.read_text(encoding="utf-8"))
            engines = payload.get("engines", [])
            if isinstance(engines, list) and engines:
                # Re-verify .venv existence live on disk
                for eng in engines:
                    py_rel = eng.get("python", "")
                    py_abs = workspace / py_rel if py_rel else Path()
                    eng["ready"] = bool(py_rel) and py_abs.exists() and len(eng.get("variants", [])) > 0
                return engines
        except (OSError, json.JSONDecodeError):
            pass

    # Fallback live scan if engine_registry.json was deleted or corrupted
    discovered: list[dict] = []
    for sub in sorted(workspace.iterdir()):
        if not sub.is_dir() or sub.name.startswith((".", "_")):
            continue
        if not (sub / "pyproject.toml").exists():
            continue

        venv_py = sub / ".venv" / "Scripts" / "python.exe"
        if not venv_py.exists():
            venv_py = sub / ".venv" / "bin" / "python"

        variants: list[dict] = []
        for py_file in sorted(sub.glob("*.py")):
            if py_file.name.startswith("_") or py_file.name == "__init__.py":
                continue
            v_type = detect_script_variant(py_file)
            variants.append({
                "label": "Modern (CTK)" if v_type == "ctk" else "Classic (TTK)",
                "variant": v_type,
                "script": str(py_file.relative_to(workspace)).replace("\\", "/"),
                "filename": py_file.name,
            })

        variants.sort(key=lambda item: (0 if item["variant"] == "ttk" else 1, item["filename"]))
        rel_py = str(venv_py.relative_to(workspace)).replace("\\", "/") if venv_py.exists() else ""
        discovered.append({
            "name": sub.name,
            "folder": sub.name,
            "python": rel_py,
            "ready": bool(rel_py) and len(variants) > 0,
            "variants": variants,
            "dependencies": [],
        })

    return discovered


# ===========================================================================
# Custom Styled Widgets
# ===========================================================================

class HoverButton(tk.Button):
    """Flat, responsive button with smooth hover color transitions."""

    def __init__(
        self,
        master: tk.Misc,
        text: str,
        command=None,
        bg: str = PALETTE["accent_slate"],
        hover_bg: str = PALETTE["accent_slate_hl"],
        fg: str = PALETTE["text_primary"],
        font_size: int = 9,
        bold: bool = True,
        padx: int = 12,
        pady: int = 6,
        **kwargs,
    ) -> None:
        weight = "bold" if bold else "normal"
        super().__init__(
            master,
            text=text,
            command=command,
            bg=bg,
            fg=fg,
            activebackground=hover_bg,
            activeforeground=fg,
            relief=tk.FLAT,
            bd=0,
            cursor="hand2",
            font=(FONT_FAMILY, font_size, weight),
            padx=padx,
            pady=pady,
            **kwargs,
        )
        self._default_bg = bg
        self._hover_bg = hover_bg
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)

    def _on_enter(self, _event: tk.Event) -> None:
        if str(self["state"]) != tk.DISABLED:
            self.configure(bg=self._hover_bg)

    def _on_leave(self, _event: tk.Event) -> None:
        if str(self["state"]) != tk.DISABLED:
            self.configure(bg=self._default_bg)


# ===========================================================================
# Main Master Launcher Application
# ===========================================================================

class MasterTTSLauncher(tk.Tk):
    """Unified GUI for launching and managing isolated TTS studio environments."""

    def __init__(self, workspace: Path) -> None:
        super().__init__()
        self.workspace = workspace
        self.engines: list[dict] = []
        # Tracks active subprocesses: engine_name -> list[(subprocess.Popen, variant_label)]
        self.running_procs: dict[str, list[tuple[subprocess.Popen, str]]] = {}
        self.syncing_engines: set[str] = set()
        self.console_visible: bool = True
        self._card_columns: int = 2

        # Filter state variables
        self.search_var = tk.StringVar()
        self.filter_mode_var = tk.StringVar(value="all")

        self._configure_window()
        self._build_ui()
        self.reload_engines()

        # Start periodic process health monitor
        self.after(1200, self._poll_running_processes)

    def _configure_window(self) -> None:
        self.title("Multi-Engine TTS Studio Launcher")
        self.geometry("1120x780")
        self.minsize(820, 560)
        self.configure(bg=PALETTE["bg_root"])

        # Configure clean dark ttk scrollbar styling
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure(
            "Studio.Vertical.TScrollbar",
            gripcount=0,
            background=PALETTE["accent_slate"],
            darkcolor=PALETTE["bg_root"],
            lightcolor=PALETTE["bg_root"],
            troughcolor=PALETTE["bg_root"],
            bordercolor=PALETTE["bg_root"],
            arrowcolor=PALETTE["text_secondary"],
        )

    def _build_ui(self) -> None:
        # 1. Top Header Bar
        header = tk.Frame(self, bg=PALETTE["bg_header"], padx=22, pady=14)
        header.pack(fill=tk.X)

        left_hdr = tk.Frame(header, bg=PALETTE["bg_header"])
        left_hdr.pack(side=tk.LEFT, fill=tk.Y)

        title_row = tk.Frame(left_hdr, bg=PALETTE["bg_header"])
        title_row.pack(anchor="w")

        tk.Label(
            title_row,
            text="Multi-Engine TTS Studio",
            bg=PALETTE["bg_header"],
            fg=PALETTE["text_primary"],
            font=(FONT_FAMILY, 16, "bold"),
        ).pack(side=tk.LEFT)

        self.summary_badge = tk.Label(
            title_row,
            text="Loading...",
            bg=PALETTE["status_ready_bg"],
            fg=PALETTE["status_ready_fg"],
            font=(FONT_FAMILY, 9, "bold"),
            padx=10,
            pady=2,
        )
        self.summary_badge.pack(side=tk.LEFT, padx=(12, 0))

        tk.Label(
            left_hdr,
            text=f"Workspace: {self.workspace}   •   Isolated uv .venv per engine",
            bg=PALETTE["bg_header"],
            fg=PALETTE["text_secondary"],
            font=(FONT_FAMILY, 9),
        ).pack(anchor="w", pady=(3, 0))

        right_hdr = tk.Frame(header, bg=PALETTE["bg_header"])
        right_hdr.pack(side=tk.RIGHT)

        HoverButton(
            right_hdr,
            text="Open Workspace",
            command=self._open_workspace_folder,
            bg=PALETTE["accent_slate"],
            hover_bg=PALETTE["accent_slate_hl"],
        ).pack(side=tk.LEFT, padx=(0, 8))

        HoverButton(
            right_hdr,
            text="Reload Registry",
            command=self.reload_engines,
            bg=PALETTE["accent_slate"],
            hover_bg=PALETTE["accent_slate_hl"],
        ).pack(side=tk.LEFT, padx=(0, 8))

        self.console_toggle_btn = HoverButton(
            right_hdr,
            text="Hide Console",
            command=self._toggle_console,
            bg=PALETTE["accent_cyan"],
            hover_bg=PALETTE["accent_cyan_hl"],
        )
        self.console_toggle_btn.pack(side=tk.LEFT)

        # Subtle header divider
        tk.Frame(self, bg=PALETTE["border"], height=1).pack(fill=tk.X)

        # 2. Search & Filter Toolbar
        toolbar = tk.Frame(self, bg=PALETTE["bg_root"], padx=22, pady=12)
        toolbar.pack(fill=tk.X)

        search_wrap = tk.Frame(
            toolbar,
            bg=PALETTE["bg_input"],
            highlightbackground=PALETTE["border"],
            highlightthickness=1,
            padx=10,
            pady=5,
        )
        search_wrap.pack(side=tk.LEFT, fill=tk.X, expand=True)

        tk.Label(
            search_wrap,
            text="Search:",
            bg=PALETTE["bg_input"],
            fg=PALETTE["text_muted"],
            font=(FONT_FAMILY, 9, "bold"),
        ).pack(side=tk.LEFT, padx=(0, 6))

        self.search_entry = tk.Entry(
            search_wrap,
            textvariable=self.search_var,
            bg=PALETTE["bg_input"],
            fg=PALETTE["text_primary"],
            insertbackground=PALETTE["text_primary"],
            relief=tk.FLAT,
            font=(FONT_FAMILY, 10),
        )
        self.search_entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.search_var.trace_add("write", lambda *_: self._render_cards())

        clear_btn = tk.Label(
            search_wrap,
            text="✕",
            bg=PALETTE["bg_input"],
            fg=PALETTE["text_muted"],
            cursor="hand2",
            font=(FONT_FAMILY, 9, "bold"),
            padx=4,
        )
        clear_btn.pack(side=tk.RIGHT)
        clear_btn.bind("<Button-1>", lambda _e: self.search_var.set(""))

        # Filter pills on the right of toolbar
        filter_box = tk.Frame(toolbar, bg=PALETTE["bg_root"])
        filter_box.pack(side=tk.RIGHT, padx=(14, 0))

        self.filter_buttons: dict[str, HoverButton] = {}
        for key, label in [("all", "All Engines"), ("ready", "Ready"), ("running", "Active")]:
            btn = HoverButton(
                filter_box,
                text=label,
                command=lambda k=key: self._set_filter(k),
                bg=PALETTE["accent_cyan"] if key == "all" else PALETTE["bg_card"],
                hover_bg=PALETTE["accent_cyan_hl"],
                padx=11,
                pady=5,
            )
            btn.pack(side=tk.LEFT, padx=(6, 0))
            self.filter_buttons[key] = btn

        # 3. Scrollable Engine Cards Grid
        grid_outer = tk.Frame(self, bg=PALETTE["bg_root"])
        grid_outer.pack(fill=tk.BOTH, expand=True, padx=22, pady=(0, 10))

        self.canvas = tk.Canvas(
            grid_outer,
            bg=PALETTE["bg_root"],
            highlightthickness=0,
            bd=0,
        )
        self.scrollbar = ttk.Scrollbar(
            grid_outer,
            orient=tk.VERTICAL,
            command=self.canvas.yview,
            style="Studio.Vertical.TScrollbar",
        )
        self.canvas.configure(yscrollcommand=self.scrollbar.set)

        self.scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self.cards_container = tk.Frame(self.canvas, bg=PALETTE["bg_root"])
        self.canvas_window = self.canvas.create_window(
            (0, 0), window=self.cards_container, anchor="nw"
        )

        self.cards_container.bind("<Configure>", self._on_frame_configure)
        self.canvas.bind("<Configure>", self._on_canvas_configure)
        self._bind_mousewheel(self.canvas)
        self._bind_mousewheel(self.cards_container)

        # 4. Collapsible Bottom Activity Console
        self.console_frame = tk.Frame(
            self,
            bg=PALETTE["bg_header"],
            highlightbackground=PALETTE["border"],
            highlightthickness=1,
        )
        self.console_frame.pack(fill=tk.X, padx=22, pady=(0, 16))

        console_hdr = tk.Frame(self.console_frame, bg=PALETTE["bg_header"], padx=12, pady=6)
        console_hdr.pack(fill=tk.X)

        tk.Label(
            console_hdr,
            text="ACTIVITY & STUDIO PROCESS CONSOLE",
            bg=PALETTE["bg_header"],
            fg=PALETTE["text_secondary"],
            font=(FONT_FAMILY, 8, "bold"),
        ).pack(side=tk.LEFT)

        HoverButton(
            console_hdr,
            text="Clear Log",
            command=self._clear_console,
            bg=PALETTE["accent_slate"],
            hover_bg=PALETTE["accent_slate_hl"],
            font_size=8,
            padx=8,
            pady=2,
        ).pack(side=tk.RIGHT)

        self.console_text = tk.Text(
            self.console_frame,
            height=6,
            bg=PALETTE["bg_input"],
            fg="#CBD5E1",
            insertbackground=PALETTE["text_primary"],
            relief=tk.FLAT,
            font=(MONO_FAMILY, 9),
            padx=10,
            pady=8,
            state=tk.DISABLED,
            wrap=tk.WORD,
        )
        self.console_text.pack(fill=tk.X)

    # -----------------------------------------------------------------------
    # Scrolling & Responsive Layout Helpers
    # -----------------------------------------------------------------------

    def _bind_mousewheel(self, widget: tk.Misc) -> None:
        widget.bind("<MouseWheel>", self._on_mousewheel)
        widget.bind("<Button-4>", lambda _e: self.canvas.yview_scroll(-1, "units"))
        widget.bind("<Button-5>", lambda _e: self.canvas.yview_scroll(1, "units"))

    def _on_mousewheel(self, event: tk.Event) -> None:
        if self.canvas.bbox("all"):
            delta = -1 * (event.delta // 120) if event.delta else 0
            if delta:
                self.canvas.yview_scroll(delta, "units")

    def _on_frame_configure(self, _event: tk.Event) -> None:
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _on_canvas_configure(self, event: tk.Event) -> None:
        self.canvas.itemconfigure(self.canvas_window, width=event.width)
        desired_cols = 1 if event.width < 760 else 2
        if desired_cols != self._card_columns:
            self._card_columns = desired_cols
            self._render_cards()

    # -----------------------------------------------------------------------
    # Logging & Console Controls
    # -----------------------------------------------------------------------

    def log(self, message: str) -> None:
        """Thread-safe append to the Activity Console."""
        stamp = dt.datetime.now().strftime("%H:%M:%S")
        line = f"[{stamp}] {message}\n"

        def _append() -> None:
            self.console_text.configure(state=tk.NORMAL)
            self.console_text.insert(tk.END, line)
            self.console_text.see(tk.END)
            self.console_text.configure(state=tk.DISABLED)

        self.after(0, _append)

    def _clear_console(self) -> None:
        self.console_text.configure(state=tk.NORMAL)
        self.console_text.delete("1.0", tk.END)
        self.console_text.configure(state=tk.DISABLED)

    def _toggle_console(self) -> None:
        if self.console_visible:
            self.console_frame.pack_forget()
            self.console_toggle_btn.configure(text="Show Console")
            self.console_visible = False
        else:
            self.console_frame.pack(fill=tk.X, padx=22, pady=(0, 16))
            self.console_toggle_btn.configure(text="Hide Console")
            self.console_visible = True

    def _open_workspace_folder(self) -> None:
        try:
            if sys.platform == "win32":
                os.startfile(str(self.workspace))
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(self.workspace)])
            else:
                subprocess.Popen(["xdg-open", str(self.workspace)])
        except OSError as exc:
            self.log(f"Could not open folder: {exc}")

    # -----------------------------------------------------------------------
    # Registry Reload & Filtering
    # -----------------------------------------------------------------------

    def reload_engines(self) -> None:
        self.engines = load_or_discover_engines(self.workspace)
        self._update_summary_badge()
        self._render_cards()
        self.log(f"Loaded {len(self.engines)} TTS engines from workspace registry.")

    def _set_filter(self, mode: str) -> None:
        self.filter_mode_var.set(mode)
        for key, btn in self.filter_buttons.items():
            if key == mode:
                btn._default_bg = PALETTE["accent_cyan"]
                btn.configure(bg=PALETTE["accent_cyan"])
            else:
                btn._default_bg = PALETTE["bg_card"]
                btn.configure(bg=PALETTE["bg_card"])
        self._render_cards()

    def _update_summary_badge(self) -> None:
        total = len(self.engines)
        ready_count = sum(1 for e in self.engines if e.get("ready"))
        active_count = sum(len(procs) for procs in self.running_procs.values())
        self.summary_badge.configure(
            text=f"{ready_count}/{total} Ready  •  {active_count} Active"
        )

    # -----------------------------------------------------------------------
    # Card Rendering
    # -----------------------------------------------------------------------

    def _filtered_engines(self) -> list[dict]:
        query = self.search_var.get().strip().lower()
        mode = self.filter_mode_var.get()
        result: list[dict] = []

        for eng in self.engines:
            name = eng.get("name", "")
            is_ready = bool(eng.get("ready"))
            is_running = len(self.running_procs.get(name, [])) > 0

            if mode == "ready" and not is_ready:
                continue
            if mode == "running" and not is_running:
                continue

            if query:
                haystack = " ".join([
                    name.lower(),
                    " ".join(v.get("filename", "").lower() for v in eng.get("variants", [])),
                    " ".join(d.lower() for d in eng.get("dependencies", [])),
                ])
                if query not in haystack:
                    continue

            result.append(eng)

        return result

    def _render_cards(self) -> None:
        for child in self.cards_container.winfo_children():
            child.destroy()

        visible_engines = self._filtered_engines()
        cols = self._card_columns

        for c in range(cols):
            self.cards_container.columnconfigure(c, weight=1, uniform="engine_col")

        if not visible_engines:
            empty_lbl = tk.Label(
                self.cards_container,
                text="No TTS engines match your current search or filter.",
                bg=PALETTE["bg_root"],
                fg=PALETTE["text_secondary"],
                font=(FONT_FAMILY, 11),
                pady=40,
            )
            empty_lbl.grid(row=0, column=0, columnspan=cols, sticky="ew")
            return

        for idx, eng in enumerate(visible_engines):
            row = idx // cols
            col = idx % cols
            pad_right = 8 if (cols == 2 and col == 0) else 0
            pad_left = 8 if (cols == 2 and col == 1) else 0

            card = self._create_engine_card(self.cards_container, eng)
            card.grid(
                row=row,
                column=col,
                sticky="nsew",
                padx=(pad_left, pad_right),
                pady=(0, 12),
            )

    def _create_engine_card(self, parent: tk.Misc, eng: dict) -> tk.Frame:
        name = eng.get("name", "Unknown")
        is_ready = bool(eng.get("ready"))
        active_list = self.running_procs.get(name, [])
        is_syncing = name in self.syncing_engines

        border_color = PALETTE["border_active"] if active_list else PALETTE["border"]
        card = tk.Frame(
            parent,
            bg=PALETTE["bg_card"],
            highlightbackground=border_color,
            highlightthickness=1,
            padx=16,
            pady=14,
        )
        self._bind_mousewheel(card)

        # Card Top Row: Engine Name + Status Pill
        top_row = tk.Frame(card, bg=PALETTE["bg_card"])
        top_row.pack(fill=tk.X)
        self._bind_mousewheel(top_row)

        tk.Label(
            top_row,
            text=name,
            bg=PALETTE["bg_card"],
            fg=PALETTE["text_primary"],
            font=(FONT_FAMILY, 13, "bold"),
        ).pack(side=tk.LEFT)

        if is_syncing:
            pill_bg, pill_fg, pill_txt = PALETTE["status_run_bg"], PALETTE["status_run_fg"], "SYNCING..."
        elif active_list:
            pill_bg, pill_fg, pill_txt = (
                PALETTE["status_run_bg"],
                PALETTE["status_run_fg"],
                f"RUNNING ({len(active_list)})",
            )
        elif is_ready:
            pill_bg, pill_fg, pill_txt = PALETTE["status_ready_bg"], PALETTE["status_ready_fg"], "READY"
        else:
            pill_bg, pill_fg, pill_txt = PALETTE["status_warn_bg"], PALETTE["status_warn_fg"], "NO .VENV"

        tk.Label(
            top_row,
            text=pill_txt,
            bg=pill_bg,
            fg=pill_fg,
            font=(FONT_FAMILY, 8, "bold"),
            padx=8,
            pady=2,
        ).pack(side=tk.RIGHT)

        # Environment & Dependency Subtitle
        deps = eng.get("dependencies", [])
        clean_dep_names = [d.split("@")[0].split(">=")[0].split("==")[0].strip() for d in deps]
        dep_preview = ", ".join(clean_dep_names[:5])
        if len(clean_dep_names) > 5:
            dep_preview += f" +{len(clean_dep_names) - 5} more"
        if not dep_preview:
            dep_preview = eng.get("python", "Isolated .venv")

        sub_lbl = tk.Label(
            card,
            text=dep_preview,
            bg=PALETTE["bg_card"],
            fg=PALETTE["text_secondary"],
            font=(FONT_FAMILY, 9),
            anchor="w",
        )
        sub_lbl.pack(fill=tk.X, pady=(4, 12))
        self._bind_mousewheel(sub_lbl)

        # Action Buttons Row (Launch Variants + Sync Utility)
        btn_row = tk.Frame(card, bg=PALETTE["bg_card"])
        btn_row.pack(fill=tk.X)
        self._bind_mousewheel(btn_row)

        variants = eng.get("variants", [])
        if not variants:
            tk.Label(
                btn_row,
                text="No studio scripts found in directory",
                bg=PALETTE["bg_card"],
                fg=PALETTE["text_muted"],
                font=(FONT_FAMILY, 9, "italic"),
            ).pack(side=tk.LEFT)
        else:
            for var in variants:
                is_ctk = var.get("variant") == "ctk"
                btn_bg = PALETTE["accent_indigo"] if is_ctk else PALETTE["accent_slate"]
                btn_hl = PALETTE["accent_indigo_hl"] if is_ctk else PALETTE["accent_slate_hl"]
                btn_text = f"▶  {var.get('label', 'Launch')}"

                launch_btn = HoverButton(
                    btn_row,
                    text=btn_text,
                    command=lambda e=eng, v=var: self.launch_variant(e, v),
                    bg=btn_bg,
                    hover_bg=btn_hl,
                    padx=12,
                    pady=6,
                )
                if not is_ready:
                    launch_btn.configure(state=tk.DISABLED, cursor="arrow")
                launch_btn.pack(side=tk.LEFT, padx=(0, 8))

        # Right-side utility buttons: Stop (if running) + uv sync
        if active_list:
            HoverButton(
                btn_row,
                text="■ Stop",
                command=lambda n=name: self.stop_engine_processes(n),
                bg=PALETTE["status_warn_bg"],
                hover_bg="#991B1B",
                fg=PALETTE["status_warn_fg"],
                padx=9,
                pady=6,
            ).pack(side=tk.RIGHT, padx=(6, 0))

        sync_btn = HoverButton(
            btn_row,
            text="uv sync",
            command=lambda e=eng: self.run_uv_sync(e),
            bg=PALETTE["bg_input"],
            hover_bg=PALETTE["accent_slate"],
            fg=PALETTE["text_secondary"],
            bold=False,
            font_size=8,
            padx=9,
            pady=6,
        )
        if is_syncing:
            sync_btn.configure(state=tk.DISABLED)
        sync_btn.pack(side=tk.RIGHT)

        return card

    # -----------------------------------------------------------------------
    # Subprocess Launching, Streaming & Lifecycle Management
    # -----------------------------------------------------------------------

    def launch_variant(self, eng: dict, variant: dict) -> None:
        """Spawn a TTS studio script inside its isolated .venv with PYTHONPATH set."""
        name = eng.get("name", "Engine")
        py_rel = eng.get("python", "")
        script_rel = variant.get("script", "")
        label = variant.get("label", "Studio")

        py_exe = (self.workspace / py_rel).resolve()
        script_path = (self.workspace / script_rel).resolve()
        engine_dir = (self.workspace / eng.get("folder", name)).resolve()

        if not py_exe.exists():
            self.log(f"[ERROR] {name}: Missing isolated interpreter at {py_exe}")
            return
        if not script_path.exists():
            self.log(f"[ERROR] {name}: Missing script at {script_path}")
            return

        env = os.environ.copy()
        existing_pp = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = (
            f"{self.workspace}{os.pathsep}{existing_pp}" if existing_pp else str(self.workspace)
        )
        env["PYTHONUNBUFFERED"] = "1"

        cmd = [str(py_exe), str(script_path)]
        self.log(f"Launching {name} [{label}] -> {script_path.name}")

        try:
            proc = subprocess.Popen(
                cmd,
                cwd=str(engine_dir),
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
        except OSError as exc:
            self.log(f"[ERROR] Failed to start {name}: {exc}")
            return

        self.running_procs.setdefault(name, []).append((proc, label))
        self._update_summary_badge()
        self._render_cards()

        # Stream stdout/stderr asynchronously into Activity Console
        threading.Thread(
            target=self._stream_process_output,
            args=(name, label, proc),
            daemon=True,
        ).start()

    def _stream_process_output(self, name: str, label: str, proc: subprocess.Popen) -> None:
        """Forward child process console lines to the GUI log without blocking UI."""
        if proc.stdout is None:
            return
        try:
            for raw_line in proc.stdout:
                line = raw_line.rstrip()
                if line:
                    self.log(f"[{name} | {label}] {line}")
        except Exception:
            pass

    def stop_engine_processes(self, name: str) -> None:
        """Terminate active studio windows belonging to a specific engine."""
        procs = self.running_procs.get(name, [])
        for proc, label in procs:
            if proc.poll() is None:
                try:
                    proc.terminate()
                    self.log(f"Sent stop signal to {name} [{label}] (PID {proc.pid}).")
                except OSError as exc:
                    self.log(f"[ERROR] Could not stop {name}: {exc}")

    def _poll_running_processes(self) -> None:
        """Reap exited studio subprocesses and refresh card states automatically."""
        changed = False
        for name in list(self.running_procs.keys()):
            alive: list[tuple[subprocess.Popen, str]] = []
            for proc, label in self.running_procs[name]:
                code = proc.poll()
                if code is None:
                    alive.append((proc, label))
                else:
                    changed = True
                    self.log(f"Closed {name} [{label}] (exit code {code}).")
            if alive:
                self.running_procs[name] = alive
            else:
                del self.running_procs[name]

        if changed:
            self._update_summary_badge()
            self._render_cards()

        self.after(1200, self._poll_running_processes)

    # -----------------------------------------------------------------------
    # Background `uv sync` Runner
    # -----------------------------------------------------------------------

    def run_uv_sync(self, eng: dict) -> None:
        """Run `uv sync` inside an engine's folder on a background thread."""
        name = eng.get("name", "Engine")
        if name in self.syncing_engines:
            return

        uv_exe = shutil.which("uv")
        if not uv_exe:
            self.log("[ERROR] `uv` executable was not found on system PATH.")
            return

        engine_dir = (self.workspace / eng.get("folder", name)).resolve()
        self.syncing_engines.add(name)
        self._render_cards()
        self.log(f"Running `uv sync` for {name}...")

        def _worker() -> None:
            try:
                res = subprocess.run(
                    [uv_exe, "sync"],
                    cwd=str(engine_dir),
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                )
                if res.returncode == 0:
                    self.log(f"[OK] `uv sync` completed for {name}.")
                else:
                    err = (res.stderr or res.stdout).strip().splitlines()
                    tail = err[-1] if err else "Unknown error"
                    self.log(f"[FAIL] `uv sync` failed for {name}: {tail}")
            except OSError as exc:
                self.log(f"[ERROR] `uv sync` execution error for {name}: {exc}")
            finally:
                self.after(0, lambda: self._finish_uv_sync(name))

        threading.Thread(target=_worker, daemon=True).start()

    def _finish_uv_sync(self, name: str) -> None:
        self.syncing_engines.discard(name)
        self.reload_engines()


# ===========================================================================
# Entrypoint
# ===========================================================================

def main() -> int:
    workspace = Path(__file__).resolve().parent
    app = MasterTTSLauncher(workspace)
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())