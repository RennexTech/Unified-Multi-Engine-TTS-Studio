"""
kokoro_studio_ctk.py  -  Kokoro Studio Pro, CustomTkinter edition

Keep these in ONE folder:
    kokoro_studio_pro.py     (your original: engine, cleaner, player stay as they are)
    ctk_core.py              (the shared CustomTkinter window)
    kokoro_studio_ctk.py     (this file)

Needs:   python -m pip install customtkinter      (inside the same .venv as Kokoro)
Run:     python kokoro_studio_ctk.py

Shares kokoro_pro_settings.json / kokoro_pro_session.json with the original.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent))

import ctk_core as core            # shows a dialog and exits if customtkinter is missing

ctk = core.ctk
try:
    import kokoro_studio_pro as ks
except ImportError as e:
    core._fatal(f'Cannot load kokoro_studio_pro.py from this folder.\n\n{e}', 'Kokoro CTk')
    sys.exit(1)

# Dark-mode readability patch (contrast-checked: every text colour is >= 7:1 on its surface).
DARK_PATCH = {'fg': '#f7f4fb', 'muted': '#b4acc5', 'accent_text': '#baa5fb', 'err': '#fc90a0',
              'accent_fg': '#12080c', 'border': '#4a415e'}
LIGHT_PATCH = {'accent_text': '#6d28d9'}


class KokoroBackend(core.BackendMixin, ks.Backend):
    """The original Backend (GPU/CPU provider, loading, benchmark, synth) with CTk controls."""

    def build_controls(self, parent):
        app = self.app
        eng = ctk.CTkFrame(parent, fg_color='transparent')
        eng.columnconfigure(5, weight=1)
        app.lbl(eng, 'Engine').grid(row=0, column=0, sticky='w')
        bm = app.optmenu(eng, self.backend_var, ['auto', 'cpu', 'dml', 'cuda'], width=90)
        bm.grid(row=0, column=1, padx=(10, 14))
        self.backend_box = core.MenuShim(bm)          # the original refreshes its values after load

        app.lbl(eng, 'GPU #').grid(row=0, column=2)
        self._gpu_s = core.tk.StringVar(value=str(int(self.gpu_var.get())))
        app.optmenu(eng, self._gpu_s, [str(i) for i in range(8)], width=64,
                    cmd=lambda v: self.gpu_var.set(int(v))).grid(row=0, column=3, padx=(8, 14))

        rb = app.btn(eng, 'Apply / reload', self.reload, width=120)
        rb.grid(row=0, column=4, padx=(0, 8))
        bb = app.btn(eng, 'Benchmark', self.run_benchmark, width=100)
        bb.grid(row=0, column=5, sticky='w')
        self.reload_btn, self.bench_btn = core.ButtonShim(rb), core.ButtonShim(bb)

        lb = app.lbl(eng, 'Engine: loading ...', muted=True)      # own line: never clipped
        lb.grid(row=1, column=0, columnspan=7, sticky='w', pady=(6, 0))
        self.engine_lbl = core.LabelShim(lb)
        return eng


def precheck():
    missing, pip_names = ks.Backend.deps_missing()
    if missing:
        py = ROOT / '.venv' / 'Scripts' / 'python.exe'
        core._fatal('Missing Python packages: ' + ', '.join(missing) + '\n\nInstall with:\n\n'
                    f'"{py if py.exists() else "python"}" -m pip install {pip_names}\n\n'
                    'then launch again.', 'Kokoro CTk')
        sys.exit(1)


if __name__ == '__main__':
    core.launch(ks, KokoroBackend, DARK_PATCH, LIGHT_PATCH, speed_range=(0.6, 1.6),
                precheck=precheck)
