"""
piper_studio_ctk.py  -  Piper Studio Pro, CustomTkinter edition

Keep these in ONE folder:
    piper_studio_pro.py      (your original: Piper engine, voice downloads, cleaner, player)
    ctk_core.py              (the shared CustomTkinter window)
    piper_studio_ctk.py      (this file)

Needs:   python -m pip install customtkinter      (inside the same .venv as Piper)
Run:     python piper_studio_ctk.py

Shares piper_pro_settings.json / piper_pro_session.json and the piper_voices folder with the original.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent))

import ctk_core as core            # shows a dialog and exits if customtkinter is missing

try:
    import piper_studio_pro as pi
except ImportError as e:
    core._fatal(f'Cannot load piper_studio_pro.py from this folder.\n\n{e}', 'Piper CTk')
    sys.exit(1)

# Dark-mode readability patch (contrast-checked: every text colour is >= 7:1 on its surface).
DARK_PATCH = {'fg': '#fcfdfe', 'muted': '#aeb7c3', 'accent_text': '#4ac5dd', 'err': '#fa9e9e',
              'accent_fg': '#12080c', 'border': '#424c5a'}
LIGHT_PATCH = {'accent_text': '#056379', 'muted': '#5b6978'}


class PiperBackend(core.BackendMixin, pi.Backend):
    """Piper has no engine controls: the original Backend works as is (voices download on first use)."""

    def build_controls(self, parent):
        return None


def precheck():
    missing, pip_names = pi.Backend.deps_missing()
    if missing:
        py = ROOT / '.venv' / 'Scripts' / 'python.exe'
        core._fatal('Missing Python packages: ' + ', '.join(missing) + '\n\nInstall with:\n\n'
                    f'"{py if py.exists() else "python"}" -m pip install {pip_names}\n\n'
                    'then launch again.', 'Piper CTk')
        sys.exit(1)


if __name__ == '__main__':
    core.launch(pi, PiperBackend, DARK_PATCH, LIGHT_PATCH, speed_range=(0.6, 1.6),
                precheck=precheck)
