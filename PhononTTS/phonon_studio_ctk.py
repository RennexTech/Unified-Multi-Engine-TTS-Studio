"""
phonon_studio_ctk.py  -  Phonon Studio Pro, CustomTkinter edition

Same app, new GUI.  Keep these in ONE folder:
    phonon_studio.py        (your original: model loading, cleaner, player stay as they are)
    ctk_core.py             (the shared CustomTkinter window)
    phonon_studio_ctk.py    (this file)

Needs:   python -m pip install customtkinter      (inside the same .venv as Phonon)
Run:     python phonon_studio_ctk.py
         python phonon_studio_ctk.py --download   (same model download switch as the original)

Shares phonon_pro_settings.json and phonon_pro_session.json with the original, so your voice,
speed, replacements and saved parts carry over.
"""
import sys
import tkinter as tk
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent))

import ctk_core as core            # shows a dialog and exits if customtkinter is missing

ctk = core.ctk
try:
    import phonon_studio as ps
except ImportError as e:
    core._fatal(f'Cannot load phonon_studio.py from this folder.\n\n{e}', 'Phonon CTk')
    sys.exit(1)

# Dark-mode readability patch (contrast-checked: every text colour is >= 7:1 on its surface).
DARK_PATCH = {'muted': '#8ab1ab', 'accent_text': '#2dd4bf', 'err': '#fc8596',
              'accent_fg': '#12080c'}
LIGHT_PATCH = {'accent_text': '#0d6861', 'muted': '#4c6c69'}


class PhononBackend(core.BackendMixin, ps.Backend):
    """The original Backend (loading, threads, benchmark, synth) with CTk controls."""

    def build_controls(self, parent):
        app = self.app
        eng = ctk.CTkFrame(parent, fg_color='transparent')
        eng.columnconfigure(4, weight=1)
        app.lbl(eng, 'Engine').grid(row=0, column=0, sticky='w')
        app.lbl(eng, 'CPU', muted=True).grid(row=0, column=1, padx=(10, 14))
        app.lbl(eng, 'Threads').grid(row=0, column=2)

        self._thr = tk.StringVar(value=str(self.threads_var.get()))
        app.optmenu(eng, self._thr, [str(i) for i in range(1, self.cores + 1)],
                    cmd=lambda v: self.threads_var.set(int(v)), width=70).grid(
            row=0, column=3, padx=(8, 14))
        self.threads_var.trace_add('write', lambda *_: self._sync_threads())

        btns = ctk.CTkFrame(eng, fg_color='transparent')
        btns.grid(row=0, column=4, sticky='w')
        rb = app.btn(btns, 'Apply / reload', self.reload, width=120)
        rb.grid(row=0, column=0, padx=(0, 8))
        bb = app.btn(btns, 'Benchmark', self.run_benchmark, width=100)
        bb.grid(row=0, column=1)
        self.reload_btn, self.bench_btn = core.ButtonShim(rb), core.ButtonShim(bb)

        lb = app.lbl(eng, 'Engine: loading ...', muted=True)      # own line: never clipped
        lb.grid(row=1, column=0, columnspan=6, sticky='w', pady=(6, 0))
        self.engine_lbl = core.LabelShim(lb)
        return eng

    def _sync_threads(self):
        try:
            self._thr.set(str(self.threads_var.get()))
        except Exception:
            pass


def precheck():
    if '--download' in sys.argv:
        sys.exit(ps.download_models())
    missing, pip_names = ps.Backend.deps_missing()
    if missing:
        py = ROOT / '.venv' / 'Scripts' / 'python.exe'
        core._fatal('Missing Python packages: ' + ', '.join(missing) + '\n\n'
                    'Close this and double-click phonon_pro.bat once, it installs everything.\n\n'
                    'Manual install:\n'
                    f'"{py if py.exists() else "python"}" -m pip install {pip_names}',
                    'Phonon CTk')
        sys.exit(1)


if __name__ == '__main__':
    core.launch(ps, PhononBackend, DARK_PATCH, LIGHT_PATCH, speed_range=(0.6, 1.6),
                precheck=precheck)
