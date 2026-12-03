"""
paradee_studio_ctk.py  -  Paradee Studio Pro, CustomTkinter edition

Keep these in ONE folder:
    paradee_studio.py        (your original: Paradee backend, cleaner, player)
    ctk_core.py              (the shared CustomTkinter window)
    paradee_studio_ctk.py    (this file)

Needs:   python -m pip install customtkinter      (inside the same venv as Paradee)
Run:     python paradee_studio_ctk.py

Shares paradee_pro_settings.json / paradee_pro_session.json with the original.
"""
import statistics
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent))

import ctk_core as core            # shows a dialog and exits if customtkinter is missing

ctk = core.ctk
try:
    import paradee_studio as pa
except ImportError as e:
    core._fatal(f'Cannot load paradee_studio.py from this folder.\n\n{e}', 'Paradee CTk')
    sys.exit(1)

# Dark-mode readability patch (contrast-checked: every text colour is >= 7:1 on its surface).
DARK_PATCH = {'fg': '#fbfcfc', 'muted': '#aeb4bd', 'accent_text': '#38c5dd', 'err': '#fa9999',
              'accent_fg': '#12080c'}
LIGHT_PATCH = {'accent_text': '#026497', 'muted': '#5e6d83'}


class ParadeeBackend(pa.ParadeeBackend):
    """The original ParadeeBackend plus the few attributes the shared window asks for."""
    name = 'Paradee'
    default_voice = 'af_heart'
    max_chars = 400                   # same chunk size the original Studio used
    gap_sentence = 0.12
    gap_para = 0.30

    def start(self):
        self.app.fill_voices(pa.PARADEE_VOICE_IDS, [lab for _, lab in pa.PARADEE_VOICES],
                             self.app.cfg.get('voice', self.default_voice))
        super().start()

    def short(self, voice):
        return pa.re.sub(r'[^\w\-]', '', voice)

    def after_job(self):
        pass

    def save_settings(self, cfg):
        pass

    def apply_theme(self, P):
        pass

    def build_controls(self, parent):
        app = self.app
        eng = ctk.CTkFrame(parent, fg_color='transparent')
        eng.columnconfigure(1, weight=1)
        app.lbl(eng, 'Speed is applied by resampling (pitch will shift slightly).',
                muted=True).grid(row=0, column=0, sticky='w')
        self.bench_btn_w = app.btn(eng, 'Benchmark', self.run_bench, width=100)
        self.bench_btn_w.grid(row=0, column=2, sticky='e')
        return eng

    def run_bench(self):
        app = self.app
        if self.tts is None or not self.ready.is_set():
            core.messagebox.showinfo('Busy', 'Wait for Paradee to finish loading.')
            return
        voice = app.voice_id()
        self.bench_btn_w.configure(state='disabled')

        def work():
            try:
                text = "The quick brown fox jumps over the lazy dog. " * 3
                t0 = time.time()
                audio = self.tts(text, voice=voice)
                cold = time.time() - t0
                audio_s = len(audio) / self.sample_rate
                warm = []
                for _ in range(3):
                    t0 = time.time()
                    self.tts(text, voice=voice)
                    warm.append(time.time() - t0)
                med = statistics.median(warm)
                body = (f'Paradee benchmark\n\n'
                        f'Voice:        {voice}\n'
                        f'Sample rate:  {self.sample_rate} Hz\n'
                        f'Native speed: {self.has_speed}\n\n'
                        f'Cold run:     {cold:.2f}s\n'
                        f'Warm (med):   {med:.2f}s\n'
                        f'Audio made:   {audio_s:.1f}s\n'
                        f'Realtime:     {audio_s / med:.2f}x\n')
                app.ui(lambda: app._show_text('Benchmark', body, mono=True))
            except Exception as e:
                err = str(e)
                app.ui(lambda: core.messagebox.showerror('Benchmark', err[-800:]))
            finally:
                app.ui(lambda: self.bench_btn_w.configure(state='normal'))
        threading.Thread(target=work, daemon=True).start()


def precheck():
    if pa.np is None:
        core._fatal('numpy is not installed.\n\nRun paradee_pro.bat to install everything.',
                    'Paradee CTk')
        sys.exit(1)
    missing, pip_names = pa.ParadeeBackend.deps_missing()
    if missing:
        py = ROOT / 'venv' / 'Scripts' / 'python.exe'
        core._fatal('Missing Python packages: ' + ', '.join(missing) + '\n\nInstall with:\n\n'
                    f'"{py if py.exists() else "python"}" -m pip install {pip_names}\n\n'
                    'then launch again.', 'Paradee CTk')
        sys.exit(1)


if __name__ == '__main__':
    core.launch(pa, ParadeeBackend, DARK_PATCH, LIGHT_PATCH, speed_range=(0.7, 1.4),
                precheck=precheck)
