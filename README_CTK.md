# Studio family, CustomTkinter edition

One shared window (`ctk_core.py`) + one tiny launcher per engine. Every launcher imports **your
original app file**, so model loading, text cleaner, chunker, player and voice code are untouched.
The launchers only supply the engine controls (threads, GPU, language ...) and the colours.

## Put these in the SAME folder as your originals

```
phonon_studio.py         phonon_studio_ctk.py       <- run this
kokoro_studio_pro.py     kokoro_studio_ctk.py       <- run this
piper_studio_pro.py      piper_studio_ctk.py        <- run this
paradee_studio.py        paradee_studio_ctk.py      <- run this
supertonic_studio_pro.py supertonic_studio_ctk.py   <- run this
                         ctk_core.py                (shared, do not run)
```

```
python -m pip install customtkinter      # once, inside each app's own venv
python phonon_studio_ctk.py
```

Settings and saved parts are shared with the originals (same `*_settings.json` / `*_session.json`),
so your voice, speed, replacements and parts carry over. Run either version, they do not conflict.

Each CTk window has everything the newest original has: Manual/Automatic, Find and replace (Ctrl+F),
single view, delete + undo, merge/split, move all audio, merge all audio, follow-along, zoom.
Supertonic gains all of these (its original window lacked most). Supertonic has no speed slider,
same as before. Paradee's speed range is 0.7 to 1.4, the rest 0.6 to 1.6.

## The dark-mode font fix (the "red you can't read")

Cause: ONE accent colour was used for both button fills and text. `#e11d48` on the dark card is only
3.7:1 contrast, below the 4.5:1 minimum for text. The patch adds a separate light `accent_text` colour
for text, keeps the strong accent for fills, and lifts the dim greys. Every value below is checked by
`palette_tool.py` (text >= 7:1 on its surface).

```python
# Tiny Voca (rose)         accent_text was 3.7:1 -> 7.8:1
DARK_PATCH = dict(bg='#171014', surface='#241a22', surface2='#3a2733', border='#6b4658',
                  fg='#fff3f6', muted='#d1b5c0', accent='#f43f5e', accent_hover='#fb7185',
                  accent_fg='#1a0a10', accent_text='#ff9bb0', text_bg='#120c0f',
                  select='#7a2a40', hl='#6b5416', ok='#6ee7a0', err='#ff9a9a', warn='#fde047')
LIGHT_PATCH = dict(accent_text='#be123c')

# Phonon (teal)
DARK_PATCH = {'muted': '#8ab1ab', 'accent_text': '#2dd4bf', 'err': '#fc8596', 'accent_fg': '#12080c'}
LIGHT_PATCH = {'accent_text': '#0d6861', 'muted': '#4c6c69'}

# Kokoro (violet)
DARK_PATCH = {'fg': '#f7f4fb', 'muted': '#b4acc5', 'accent_text': '#baa5fb', 'err': '#fc90a0',
              'accent_fg': '#12080c', 'border': '#4a415e'}
LIGHT_PATCH = {'accent_text': '#6d28d9'}

# Piper and Supertonic (cyan)
DARK_PATCH = {'fg': '#fcfdfe', 'muted': '#aeb7c3', 'accent_text': '#4ac5dd', 'err': '#fa9e9e',
              'accent_fg': '#12080c', 'border': '#424c5a'}
LIGHT_PATCH = {'accent_text': '#056379', 'muted': '#5b6978'}

# Paradee (sky)
DARK_PATCH = {'fg': '#fbfcfc', 'muted': '#aeb4bd', 'accent_text': '#38c5dd', 'err': '#fa9999',
              'accent_fg': '#12080c'}
LIGHT_PATCH = {'accent_text': '#026497', 'muted': '#5e6d83'}
```

Each launcher has its own `DARK_PATCH` / `LIGHT_PATCH` near the top, edit them there.
To get a different colour scheme, change `accent` / `accent_hover` / `accent_text` in that dict.

Use the same dictionaries in the ORIGINAL tkinter apps: paste right after the `LIGHT = dict(...)`
block, then use `P['accent_text']` (not `P['accent']`) wherever the accent colours TEXT:

```python
DARK.update(DARK_PATCH)
LIGHT.update(LIGHT_PATCH)
```

Make a patch for any palette: `python palette_tool.py some_app.py` prints the dicts and a
before/after contrast table.

## How to learn CustomTkinter

You do not need to master tkinter first. CustomTkinter is tkinter with nicer widgets, so you learn
them together. What you DO need from tkinter (everything below is already used in these apps):

1. Layout: `grid()` with `row/column/sticky/padx` and `columnconfigure(weight=1)`. This is 80% of GUI work.
2. Variables: `StringVar / IntVar / BooleanVar` bound to widgets.
3. Events: `widget.bind('<Control-Return>', fn)`, and `after(ms, fn)` for timers.
4. Threads: never touch a widget from a worker thread. Push a function on a queue and let the
   main thread run it (`self.ui(fn)` + `_pump()` in `ctk_core.py`).
5. The `Text` widget: tags, marks, `'1.0+5c'` indexes (the follow-along highlight).

Suggested path (about a week of evenings):
- Day 1-2: tkinter basics, build a window with a label, entry, button, `grid()`.
- Day 3: variables, `bind`, `after`, then the thread + queue pattern.
- Day 4-5: CustomTkinter docs (customtkinter.tomschimansky.com), rebuild a small form with CTk widgets.
- Day 6-7: read `ctk_core.py` top to bottom: `btn()`, `lbl()`, `slider()`, `optmenu()` are tiny
  wrappers, then `_build_editor()`.

tkinter -> CustomTkinter cheat sheet:

| tkinter / ttk          | CustomTkinter                      |
|------------------------|------------------------------------|
| `Tk`                   | `CTk`                              |
| `ttk.Button`           | `CTkButton`                        |
| `ttk.Label`            | `CTkLabel`                         |
| `ttk.Entry`            | `CTkEntry`                         |
| `ttk.Combobox`         | `CTkOptionMenu` / `CTkComboBox`    |
| `ttk.Checkbutton`      | `CTkCheckBox`                      |
| `ttk.Scale`            | `CTkSlider`                        |
| `ttk.Progressbar`      | `CTkProgressBar` (value 0..1)      |
| `Text`                 | `CTkTextbox` (raw widget: `._textbox`) |
| `ttk.Treeview`         | no CTk version, keep `ttk.Treeview` |
| styles (`ttk.Style`)   | arguments: `fg_color=`, `text_color=`, `corner_radius=` |

Things that bite (all handled in `ctk_core.py`):
- Colours can be a `(light, dark)` pair and CustomTkinter switches them with the appearance mode.
  `C('accent')` in the core returns that pair.
- `CTkFont(size=14)` is in pixels, tkinter fonts use points.
- `CTkTextbox` hides tag/mark features: use `box._textbox` for those.
- `CTkOptionMenu` dropdowns are plain `tk.Menu`s, so they follow `menu.configure(bg=...)`, not CTk colours.
- Long labels clip if `width` is fixed. Use `width=0` to fit the text, and give long status text
  its own row.
