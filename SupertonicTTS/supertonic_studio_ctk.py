"""
supertonic_studio_ctk.py  -  Supertonic Studio Pro, CustomTkinter edition

Keep these in ONE folder:
    supertonic_studio_pro.py   (your original: Supertonic backend, cleaner, player)
    ctk_core.py                (the shared CustomTkinter window)
    supertonic_studio_ctk.py   (this file)

Needs:   python -m pip install customtkinter      (inside the same .venv as Supertonic)
Run:     python supertonic_studio_ctk.py

Supertonic has no speed control, so this window has none either (same as the original).
Shares supertonic_pro_settings.json / supertonic_pro_session.json with the original.
This version also gains what the older Supertonic window never had: delete + undo, merge,
split at cursor, find and replace, single view, move / merge all audio.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent))

import ctk_core as core            # shows a dialog and exits if customtkinter is missing

ctk = core.ctk
try:
    import supertonic_studio_pro as su
except ImportError as e:
    core._fatal(f'Cannot load supertonic_studio_pro.py from this folder.\n\n{e}',
                'Supertonic CTk')
    sys.exit(1)

# Dark-mode readability patch (contrast-checked: every text colour is >= 7:1 on its surface).
DARK_PATCH = {'fg': '#fcfdfe', 'muted': '#aeb7c3', 'accent_text': '#4ac5dd', 'err': '#fa9e9e',
              'accent_fg': '#12080c', 'border': '#424c5a'}
LIGHT_PATCH = {'accent_text': '#056379', 'muted': '#5b6978'}


class SupertonicBackend(core.BackendMixin, su.Backend):
    """The original Backend (loading, voices, languages, synth) with a CTk language picker."""

    def build_controls(self, parent):
        app = self.app
        eng = ctk.CTkFrame(parent, fg_color='transparent')
        app.lbl(eng, 'Language').grid(row=0, column=0, sticky='w')
        menu = app.optmenu(eng, self.lang_var, self.langs, width=90,
                           cmd=lambda v: app._save_cfg())
        menu.grid(row=0, column=1, padx=(10, 16))
        self.lang_box = core.MenuShim(menu)           # the original adds languages after load
        return eng


def precheck():
    missing, pip_names = su.Backend.deps_missing()
    if missing:
        py = ROOT / '.venv' / 'Scripts' / 'python.exe'
        core._fatal('Missing Python packages: ' + ', '.join(missing) + '\n\nInstall with:\n\n'
                    f'"{py if py.exists() else "python"}" -m pip install {pip_names}\n\n'
                    'then launch again.', 'Supertonic CTk')
        sys.exit(1)


if __name__ == '__main__':
    core.launch(su, SupertonicBackend, DARK_PATCH, LIGHT_PATCH, speed_range=(0.6, 1.6),
                precheck=precheck)
