"""
phonon_studio.py  -  Phonon Studio Pro

The full-featured Phonon app (CustomTkinter edition: rounded, animated, TinyVoca-style look) (Gradium Phonon-31M English, Apache 2.0, 24 kHz, CPU only):
parts list, built-in player (skip 5/10/30s, seek bar, follow-along highlighting),
paste tools, part splitter, a serious text cleaner, CPU thread control and a benchmark.

Output names:  001.Default.2026-10-19.The_morning_the_river_froze.mp3
Launch it with phonon_pro.vbs / phonon_pro.bat (the .bat installs and downloads on first run).
"""
APP_NAME = 'Phonon Studio Pro'
APP_SLUG = 'phonon_pro'
SUBTITLE = '31M  ·  CPU only  ·  parts  ·  reader  ·  CustomTkinter'
TITLE_FONT = ('Georgia', 27, 'bold', 'italic')      # size in px (CustomTkinter style)
TEXT_FONT = ('Georgia', 12)                          # size in pt, converted to px on screen

DARK = dict(
    bg='#0a1514', surface='#10211f', surface2='#17302d', border='#245049',
    fg='#e3f6f3', muted='#80aaa4', accent='#2dd4bf', accent_hover='#5eead4',
    accent_fg='#03241f', text_bg='#081110', select='#14524c', hl='#14566a',
    ok='#86efac', err='#fb7185', warn='#fbbf24',
    btn='#183431', btn_hover='#21423e', btn_press='#2a5550', row_hover='#112826',
    accent_press='#22b8a5', err_press='#e0556b',
)
LIGHT = dict(
    bg='#eff7f6', surface='#ffffff', surface2='#dfeeec', border='#bcd9d4',
    fg='#0d2422', muted='#4f716d', accent='#0f766e', accent_hover='#115e59',
    accent_fg='#ffffff', text_bg='#fafefd', select='#c3ebe5', hl='#bfe9f2',
    ok='#15803d', err='#be123c', warn='#b45309',
    btn='#dcebe8', btn_hover='#cde3df', btn_press='#bcd9d4', row_hover='#edf6f4',
    accent_press='#0a5c55', err_press='#9f0f31',
)

import bisect
import importlib.util
import io
import json
import math
import os
import queue
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import unicodedata
import wave
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
import tkinter as tk
from tkinter import messagebox, filedialog, font as tkfont

import customtkinter as ctk

ROOT = Path(__file__).resolve().parent
SETTINGS_FILE = ROOT / f'{APP_SLUG}_settings.json'
SESSION_FILE = ROOT / f'{APP_SLUG}_session.json'
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


def find_ffmpeg():
    local = ROOT / 'ffmpeg.exe'
    if local.exists():
        return str(local)
    return shutil.which('ffmpeg')


def fmt_time(sec):
    sec = max(0, int(sec))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f'{h}:{m:02d}:{s:02d}' if h else f'{m:02d}:{s:02d}'


def unique_path(path):
    path = Path(path)
    if not path.exists():
        return path
    for i in range(2, 1000):
        c = path.with_name(f'{path.stem} ({i}){path.suffix}')
        if not c.exists():
            return c
    return path


def reveal_in_folder(path):
    path = Path(path)
    try:
        if sys.platform.startswith('win'):
            subprocess.Popen(['explorer', '/select,', os.path.normpath(str(path))])
        elif sys.platform == 'darwin':
            subprocess.Popen(['open', '-R', str(path)])
        else:
            subprocess.Popen(['xdg-open', str(path.parent)])
    except Exception:
        pass


# ============================================================
#  TEXT CLEANER v2
# ============================================================
LIGATURES = {'\ufb00': 'ff', '\ufb01': 'fi', '\ufb02': 'fl', '\ufb03': 'ffi',
             '\ufb04': 'ffl', '\ufb05': 'ft', '\ufb06': 'st'}

SMART = {
    '\u2018': "'", '\u2019': "'", '\u201a': "'", '\u201b': "'",
    '\u201c': '"', '\u201d': '"', '\u201e': '"', '\u201f': '"',
    '\u2032': "'", '\u2033': '"',
    '\u2013': '-', '\u2014': ' -- ', '\u2015': ' -- ', '\u2026': '...',
    '\u203c': '!!', '\u2049': '?!',
    '\u00a0': ' ', '\u2002': ' ', '\u2003': ' ', '\u2009': ' ', '\u200a': ' ',
    '\u202f': ' ', '\u3000': ' ',
    '\u200b': '', '\u200c': '', '\u2060': '', '\ufeff': '', '\u00ad': '',
    '\u00b0': ' degrees ',
    '\u2022': '. ', '\u25cf': '. ', '\u25aa': '. ', '\u00b7': ' ',
}

# Anything in these blocks is pictographic / decorative: always removed.
JUNK_RANGES = (
    (0x1F000, 0x1FAFF),   # all emoji, flags, pictographs, symbols
    (0x2190, 0x21FF),     # arrows
    (0x2300, 0x23FF),     # misc technical (watch, hourglass, play buttons...)
    (0x2600, 0x27BF),     # misc symbols + dingbats (stars, checks, hearts...)
    (0x2900, 0x297F),     # supplemental arrows
    (0x2B00, 0x2BFF),     # misc symbols and arrows (star, squares...)
    (0xFE00, 0xFE0F),     # variation selectors (emoji style)
    (0xE0000, 0xE01EF),   # tag characters + variation selectors supplement
)
JUNK_SINGLE = {0x200D, 0x20E3, 0x00A9, 0x00AE, 0x2122, 0x2139, 0x24C2,
               0x3030, 0x303D, 0x3297, 0x3299}
JUNK_CATEGORIES = {'So', 'Sk', 'Cs', 'Co', 'Cn', 'Cc', 'Cf', 'Me'}


def is_junk(ch):
    if ch in '\n\t ':
        return False
    o = ord(ch)
    if o in JUNK_SINGLE:
        return True
    for lo, hi in JUNK_RANGES:
        if lo <= o <= hi:
            return True
    return unicodedata.category(ch) in JUNK_CATEGORIES


_HR = re.compile(r'^\s*(?:[-*_=~]\s*){3,}$')
_HEAD = re.compile(r'^\s{0,3}#{1,6}\s+(.+?)\s*#*\s*$')
_QUOTE = re.compile(r'^\s*(?:>\s?)+')
_BULLET = re.compile(r'^\s*[-*+\u2022\u25cf\u25aa\u25e6\u2023\u2219\u25a0\u25ba]\s+(.*\S)\s*$')
_ENDERS = '.!?:;"\')\u201d\u2026'


def _end_sentence(s):
    s = s.strip()
    if s and s[-1] not in _ENDERS:
        s += '.'
    return s


def _strip_leading_junk(s):
    i = 0
    while i < len(s) and (is_junk(s[i]) or s[i].isspace()):
        i += 1
    return s[i:]


def _structure(text):
    """Headings / bullets / emoji-bullets become standalone sentences."""
    out = []
    for line in text.split('\n'):
        s = line.strip()
        if not s:
            out.append('')
            continue
        if _HR.match(s):
            out.append('')
            continue
        m = _HEAD.match(line)
        if m:
            out += ['', _end_sentence(_strip_leading_junk(m.group(1))), '']
            continue
        line = _QUOTE.sub('', line)
        s = line.strip()
        m = _BULLET.match(line)
        if m:
            out.append(_end_sentence(_strip_leading_junk(m.group(1))))
            continue
        if s and is_junk(s[0]):          # line starts with an emoji/symbol
            item = _strip_leading_junk(s)
            out.append(_end_sentence(item) if item else '')
            continue
        out.append(line)
    return '\n'.join(out)




CLEAN_DEFAULTS = dict(
    furniture=True,    # page numbers, "page 3/15", running headers/footers
    markdown=True,     # # headings, **bold**, bullets, links, html tags
    urls=True,         # bare links
    citations=True,    # [12] and 【4:0†source】
    caps=True,         # ALL CAPS lines -> Title Case, Chapter XII -> Chapter 12
    abbrev=True,       # e.g. -> for example, etc. -> et cetera, vs. -> versus
    ampersand=True,    # & -> and
    reflow=True,       # join hard-wrapped lines into flowing paragraphs
    paragraphs=True,   # detect paragraph/heading breaks in wrapped text
    finish=True,       # end headings/paragraphs with a full stop so the voice pauses
)
CLEAN_LABELS = [
    ('furniture', 'Remove page numbers ("page 3/15", bare numbers) and repeating headers/footers'),
    ('markdown', 'Strip markdown: # headings, **bold**, bullets, links, HTML tags'),
    ('urls', 'Remove web links'),
    ('citations', 'Remove citation marks like [12]'),
    ('caps', 'Fix ALL CAPS lines to Title Case, Chapter XII to Chapter 12'),
    ('abbrev', 'Spell out e.g.  i.e.  etc.  vs.'),
    ('ampersand', 'Read & as "and"'),
    ('reflow', 'Join broken lines into flowing paragraphs (and fix hyphenated line ends)'),
    ('paragraphs', 'Detect paragraph and heading breaks inside wrapped text'),
    ('finish', 'End headings and paragraphs with a full stop so the voice pauses'),
]

_PAGE_LINE = re.compile(r'^\s*(?:page|pg\.?|p\.)\s*\d+(?:\s*(?:/|of)\s*\d+)?\s*$', re.I)
_FRAC_LINE = re.compile(r'^\s*\d{1,4}\s*(?:/|of)\s*\d{1,4}\s*$', re.I)
_NUM_LINE = re.compile(r'^\s*[-\u2013\u2014\[(]?\s*\d{1,3}\s*[-\u2013\u2014\])]?\s*$')
_ROMAN_VALID = re.compile(r'^M{0,4}(CM|CD|D?C{0,3})(XC|XL|L?X{0,3})(IX|IV|V?I{0,3})$')
_ROMAN_LOWER = {'i', 'ii', 'iii', 'iv', 'v', 'vi', 'vii', 'viii', 'ix', 'x', 'xi', 'xii',
                'xiii', 'xiv', 'xv', 'xvi', 'xvii', 'xviii', 'xix', 'xx'}
_ROMAN_VALS = {'I': 1, 'V': 5, 'X': 10, 'L': 50, 'C': 100, 'D': 500, 'M': 1000}
_CHAPTER_WORDS = r'(?:chapter|part|book|volume|section|act|appendix)'


def roman_to_int(s):
    if not s or not _ROMAN_VALID.match(s):
        return None
    total = 0
    for i, ch in enumerate(s):
        v = _ROMAN_VALS[ch]
        total += -v if i + 1 < len(s) and _ROMAN_VALS[s[i + 1]] > v else v
    return total


def _strip_furniture(text, rep):
    removed = 0
    text, n = re.subn(r'(?i)\b(?:this is )?page\s+\d+\s*(?:/|of)\s*\d+\b[.,]?', '', text)
    removed += n
    lines = text.split('\n')
    keep = []
    for ln in lines:
        s = ln.strip()
        if s and (_PAGE_LINE.match(s) or _FRAC_LINE.match(s) or _NUM_LINE.match(s)
                  or (s.isupper() and len(s) <= 6 and roman_to_int(s) is not None)
                  or (len(s) >= 2 and s in _ROMAN_LOWER)):
            removed += 1
            continue
        keep.append(ln)
    lines = keep
    nonblank = [l.strip() for l in lines if l.strip()]
    if len(nonblank) >= 40:                       # repeating running headers / footers
        norm = lambda s: re.sub(r'\d+', '0', s.lower())
        counts = {}
        for s in nonblank:
            if 3 <= len(s) <= 80:
                counts[norm(s)] = counts.get(norm(s), 0) + 1
        drop = set()
        for s in nonblank:
            k = norm(s)
            if (counts.get(k, 0) >= 3 and 3 <= len(s) <= 80
                    and s[-1] not in '.!?,:;"\'\u201d)'
                    and (len(s.split()) >= 2 or s.isupper())):
                drop.add(k)
        if drop:
            kept = []
            for l in lines:
                if l.strip() and norm(l.strip()) in drop:
                    removed += 1
                else:
                    kept.append(l)
            lines = kept
    rep['furniture'] = rep.get('furniture', 0) + removed
    return '\n'.join(lines)


def _titlecase_line(s):
    out, prev = [], ''
    for m in re.finditer(r"[A-Za-z]+(?:'[A-Za-z]+)?|[^A-Za-z]+", s):
        tok = m.group(0)
        if tok[0].isalpha():
            if _ROMAN_VALID.match(tok) and re.fullmatch(_CHAPTER_WORDS, prev, re.I):
                out.append(tok)                       # keep, converted to digits later
            else:
                out.append(tok.capitalize())
            prev = tok
        else:
            out.append(tok)
    return ''.join(out)


def _fix_caps(text):
    lines = []
    for ln in text.split('\n'):
        letters = [c for c in ln if c.isalpha()]
        words = re.findall(r"[A-Za-z']+", ln)
        if (letters and ln.upper() == ln and ln.lower() != ln
                and (len(words) >= 2 or len(letters) >= 6)):
            ln = _titlecase_line(ln)
        lines.append(ln)
    text = '\n'.join(lines)

    def roman(m):
        n = roman_to_int(m.group(2))
        return f'{m.group(1)} {n}' if n else m.group(0)
    return re.sub(rf'(?i:\b({_CHAPTER_WORDS}))\s+([IVXLCDM]{{1,8}})\b', roman, text)


def _is_break(prev, nxt, med):
    if len(prev) >= 0.7 * med or not nxt:
        return False
    last = prev[-1]
    if last in ',;:-\u2013':
        return False
    if last in '.!?"\'\u201d)\u2026':
        return nxt[0].isupper() or nxt[0] in '"\'(['
    return len(prev) <= 70 and (nxt[0].isupper() or nxt[0].isdigit())   # heading-like


def _join_lines(lines):
    joined = ''
    for ln in lines:
        if re.search(r'[a-z]-$', joined) and ln[:1].islower():
            joined = joined[:-1] + ln                  # un-hyphenate
        else:
            joined = (joined + ' ' + ln).strip()
    return re.sub(r' {2,}', ' ', joined).strip()


def _paragraphs(text, o, finish):
    blocks = re.split(r'\n\s*\n', text)
    lens = [len(l.strip()) for b in blocks for l in b.split('\n') if len(l.strip()) > 25]
    med = statistics.median(lens) if len(lens) >= 6 else 0
    unwrapped = med > 115                              # lines are already whole paragraphs
    paras = []
    for b in blocks:
        lines = [l.strip() for l in b.split('\n') if l.strip()]
        if not lines:
            continue
        if not o['reflow']:
            paras.append('\n'.join(lines))
            continue
        cur, groups = [], []
        for ln in lines:
            if cur and o['paragraphs'] and (unwrapped or (med and _is_break(cur[-1], ln, med))):
                groups.append(cur)
                cur = []
            cur.append(ln)
        groups.append(cur)
        paras += [_join_lines(g) for g in groups]
    if finish:
        paras = [p + '.' if p and p[-1].isalnum() else p for p in paras]
    return paras


def apply_replacements(text, spec):
    for raw in (spec or '').split('\n'):
        raw = raw.strip()
        if not raw or raw.startswith('#') or '=>' not in raw:
            continue
        find, rep = (x.strip() for x in raw.split('=>', 1))
        if not find:
            continue
        pat = re.escape(find)
        if find[0].isalnum() and find[-1].isalnum():
            pat = rf'\b{pat}\b'
        text = re.sub(pat, lambda m, r=rep: r, text, flags=re.I)
    return text


def clean_text(text, opts=None, finish=True, report=None, repl=None):
    o = dict(CLEAN_DEFAULTS)
    o.update(opts or {})
    rep = report if report is not None else {}
    if not text:
        return ''
    text = unicodedata.normalize('NFC', text)
    text = text.replace('\r\n', '\n').replace('\r', '\n').replace('\t', ' ').replace('\f', '\n\n')
    for k, v in LIGATURES.items():
        text = text.replace(k, v)

    if o['furniture']:
        text = _strip_furniture(text, rep)
    if o['markdown']:
        text = _structure(text)
        text = re.sub(r'!\[[^\]]*\]\([^)]*\)', '', text)
        text = re.sub(r'\[([^\]]+)\]\([^)]*\)', r'\1', text)
        text = re.sub(r'</?[A-Za-z][^>]{0,60}>', ' ', text)
        text = re.sub(r'\*+|~~', '', text)
        text = re.sub(r'(?<![A-Za-z0-9])_+|_+(?![A-Za-z0-9])', '', text)
        text = re.sub(r'[|~]', ' ', text)
    if o['urls']:
        text, n = re.subn(r'(?:https?://|www\.)\S+', '', text)
        rep['urls'] = rep.get('urls', 0) + n
    if o['citations']:
        text = re.sub(r'\u3010[^\u3011]*\u3011', '', text)
        text = re.sub(r'\[\d{1,3}\]', '', text)

    for k, v in SMART.items():
        text = text.replace(k, v)
    if o['ampersand']:
        text = re.sub(r'\s&\s', ' and ', text)
    if o['abbrev']:
        text = re.sub(r'(?i)\be\.g\.,?', 'for example,', text)
        text = re.sub(r'(?i)\bi\.e\.,?', 'that is,', text)
        text = re.sub(r'\b(?i:etc)\.(?=\s+[A-Z"\'(]|\s*$)', 'et cetera.', text)
        text = re.sub(r'(?i)\betc\.', 'et cetera', text)
        text = re.sub(r'(?i)\bvs\.?(?=\s)', 'versus', text)

    junk = 0
    chars = []
    for ch in text:
        if is_junk(ch):
            junk += 1
            chars.append(' ')
        else:
            chars.append(ch)
    text = ''.join(chars)
    rep['symbols'] = rep.get('symbols', 0) + junk

    text = '\n'.join(re.sub(r'[ ]{2,}', ' ', l).strip() for l in text.split('\n'))

    text = re.sub(r'[ ]+([,.;:!?])', r'\1', text)
    text = re.sub(r'([,;:!?])(?=[A-Za-z])', r'\1 ', text)
    text = re.sub(r'(?<=[a-z]{2})\.(?=[A-Z][a-z])', '. ', text)
    text = re.sub(r'([.!?,])\1{3,}', r'\1\1\1', text)
    text = re.sub(r'([.!?])(?:\s+\.)+(?=\s|$)', r'\1', text)
    text = re.sub(r'\s*--\s*', ' -- ', text)
    text = re.sub(r'(?m)^ -- ', '-- ', text)

    if o['caps']:
        text = _fix_caps(text)

    paras = _paragraphs(text, o, finish and o['finish'])
    text = '\n\n'.join(paras).strip()
    if repl:
        text = apply_replacements(text, repl)
    return text


def report_text(rep):
    bits = []
    if rep.get('symbols'):
        bits.append(f"{rep['symbols']} emoji/symbols")
    if rep.get('furniture'):
        bits.append(f"{rep['furniture']} page-number/header lines")
    if rep.get('urls'):
        bits.append(f"{rep['urls']} links")
    return 'Cleaned.' + (' Removed ' + ', '.join(bits) + '.' if bits else '')


def estimate_seconds(text, wpm=160):
    return len(re.findall(r'\S+', text)) / wpm * 60


def start_slug(text, max_words=7, max_len=40):
    out = ''
    for w in re.findall(r"[^\W_]+", text[:300])[:max_words]:
        cand = f'{out}_{w}' if out else w
        if len(cand) > max_len:
            if not out:
                out = w[:max_len]
            break
        out = cand
    return out or 'untitled'


def next_number(folder):
    top = 0
    try:
        for p in Path(folder).iterdir():
            m = re.match(r'(\d+)\.', p.name)
            if m:
                top = max(top, int(m.group(1)))
    except OSError:
        pass
    return top + 1


# ============================================================
#  SENTENCE CHUNKER  (progress, ETA, cancel, follow-along map)
# ============================================================
ABBREV = {'mr', 'mrs', 'ms', 'dr', 'prof', 'sr', 'jr', 'st', 'vs', 'etc', 'inc', 'ltd', 'co',
          'no', 'fig', 'vol', 'approx', 'dept', 'est', 'mt', 'gen', 'col', 'sgt', 'capt',
          'lt', 'rev', 'hon', 'e.g', 'i.e'}


def split_sentences(par):
    """Return (start, end) spans of sentences inside one paragraph string."""
    spans, start = [], 0
    for m in re.finditer(r'[.!?\u2026]+["\')\]\u201d]*(?=\s)', par):
        end = m.end()
        nxt = par[end:].lstrip()[:1]
        if not nxt or not (nxt.isupper() or nxt.isdigit() or nxt in '"\'([\u201c'):
            continue
        tok = re.findall(r'[A-Za-z.]+$', par[:m.start()])
        if tok and '?' not in m.group(0) and '!' not in m.group(0):
            t = tok[0].strip('.').lower()
            if t in ABBREV or (len(t) == 1 and tok[0][0].isupper()):
                continue
        spans.append((start, end))
        start = end
    if start < len(par.rstrip()):
        spans.append((start, len(par.rstrip())))
    return [(a, b) for a, b in spans if par[a:b].strip()]


def _split_long(text, a, b, max_chars):
    out = []
    while b - a > max_chars:
        window = text[a:a + max_chars]
        cut = max(window.rfind(', '), window.rfind('; '), window.rfind(': '))
        if cut < max_chars * 0.4:
            cut = window.rfind(' ')
        if cut < max_chars * 0.2:
            cut = max_chars - 1
        out.append((a, a + cut + 1))
        a += cut + 1
    if b > a:
        out.append((a, b))
    return out


@dataclass
class Chunk:
    a: int
    b: int
    text: str
    para_end: bool


def chunk_text(text, max_chars=400):
    chunks = []
    for pm in re.finditer(r'(?:[^\n]|\n(?!\s*\n))+', text):
        raw = pm.group(0)
        lead = len(raw) - len(raw.lstrip())
        para = raw.strip()
        if not para:
            continue
        base = pm.start() + lead
        atoms = []
        for a, b in split_sentences(para):
            if b - a > max_chars:
                atoms += _split_long(text, base + a, base + b, max_chars)
            else:
                atoms.append((base + a, base + b))
        cur_a = cur_b = None
        para_chunks = []
        for a, b in atoms:
            if cur_a is None:
                cur_a, cur_b = a, b
            elif b - cur_a > max_chars:
                para_chunks.append((cur_a, cur_b))
                cur_a, cur_b = a, b
            else:
                cur_b = b
        if cur_a is not None:
            para_chunks.append((cur_a, cur_b))
        for i, (a, b) in enumerate(para_chunks):
            t = re.sub(r'\s+', ' ', text[a:b]).strip()
            if t:
                chunks.append(Chunk(a, b, t, i == len(para_chunks) - 1))
    return chunks


# ============================================================
#  PART SPLITTER  (long pastes -> audiobook-sized parts)
# ============================================================
CHAPTER_RE = re.compile(r'^\s*(?:chapter|part|book|section|prologue|epilogue|introduction|'
                        r'preface|appendix)\b.{0,70}$', re.I)


def _wc(s):
    return len(s.split())


def _pack(paras, max_words):
    pieces = []
    for p in paras:                                     # break oversize paragraphs
        if _wc(p) <= max_words:
            pieces.append(p)
            continue
        buf, n = [], 0
        for a, b in split_sentences(p):
            s = p[a:b].strip()
            if buf and n + _wc(s) > max_words:
                pieces.append(' '.join(buf))
                buf, n = [], 0
            buf.append(s)
            n += _wc(s)
        if buf:
            pieces.append(' '.join(buf))
    total = sum(_wc(p) for p in pieces)
    k = max(1, math.ceil(total / max_words))
    target = total / k
    out, buf, n = [], [], 0
    for p in pieces:
        w = _wc(p)
        if buf and n + w / 2 > target and len(out) < k - 1:
            out.append(buf)
            buf, n = [], 0
        buf.append(p)
        n += w
    if buf:
        out.append(buf)
    return ['\n\n'.join(g) for g in out]


def split_parts(text, max_words=1200, by_chapter=False):
    paras = [p.strip() for p in re.split(r'\n\s*\n', text.strip()) if p.strip()]
    if not paras:
        return []
    sections = [paras]
    if by_chapter:
        sections, cur = [], []
        for p in paras:
            if CHAPTER_RE.match(p) and cur:
                sections.append(cur)
                cur = []
            cur.append(p)
        if cur:
            sections.append(cur)
    out = []
    for sec in sections:
        out += _pack(sec, max_words)
    return out


# ============================================================
#  AUDIO FILE HELPERS
# ============================================================
def load_pcm_file(path, ffmpeg=None):
    """Decode wav/mp3 to (mono int16 bytes, sample_rate)."""
    path = str(path)
    if path.lower().endswith('.wav'):
        try:
            with wave.open(path, 'rb') as w:
                if w.getsampwidth() == 2 and w.getnchannels() == 1:
                    return w.readframes(w.getnframes()), w.getframerate()
        except Exception:
            pass
    try:
        import soundfile as sf
        data, sr = sf.read(path, dtype='int16', always_2d=True)
        if data.shape[1] > 1:
            data = data.mean(axis=1).astype('int16')
        else:
            data = data[:, 0]
        return data.tobytes(), int(sr)
    except Exception as e:
        err = e
    if ffmpeg:
        sr = 24000
        p = subprocess.run([ffmpeg, '-v', 'error', '-i', path, '-f', 's16le', '-ac', '1',
                            '-ar', str(sr), '-'], capture_output=True, creationflags=NO_WINDOW)
        if p.returncode == 0 and p.stdout:
            return p.stdout, sr
    raise RuntimeError(f'Could not decode {Path(path).name}: {err}')


def write_wav(path, pcm, sr):
    with wave.open(str(path), 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm)


# ============================================================
#  PLAYER  (own seek logic: works the same for mp3 and wav)
# ============================================================
class Player:
    def __init__(self):
        self.pg = None
        self.pcm = b''
        self.sr = 22050
        self.duration = 0.0
        self.state = 'stopped'          # stopped | playing | paused
        self.base = 0.0
        self._acc = 0.0
        self._t0 = 0.0
        self.volume = 0.9
        self.sound = None
        self.path = None

    def _init_mixer(self, sr):
        if self.pg is None:
            os.environ.setdefault('PYGAME_HIDE_SUPPORT_PROMPT', '1')
            import pygame
            self.pg = pygame
        m = self.pg.mixer.get_init()
        if not m or m[0] != sr or m[2] != 1:
            self.pg.mixer.quit()
            self.pg.mixer.init(frequency=sr, size=-16, channels=1, buffer=2048,
                               allowedchanges=0)

    @property
    def loaded(self):
        return bool(self.pcm)

    def load(self, pcm, sr, path):
        self.stop()
        self._init_mixer(sr)
        self.pcm, self.sr, self.path = pcm, sr, str(path)
        self.duration = len(pcm) / 2 / sr
        self.base = 0.0

    def _start(self, pos):
        pos = max(0.0, min(pos, max(0.0, self.duration - 0.05)))
        off = int(pos * self.sr) * 2
        snd = self.pg.mixer.Sound(buffer=memoryview(self.pcm)[off:])
        ch = self.pg.mixer.Channel(0)
        ch.set_volume(self.volume)
        ch.play(snd)
        self.sound = snd
        self.base, self._acc, self._t0 = pos, 0.0, time.monotonic()
        self.state = 'playing'

    def play(self, pos=None):
        if not self.loaded:
            return
        self._start(self.base if pos is None else pos)

    def pause(self):
        if self.state == 'playing':
            self.pg.mixer.Channel(0).pause()
            self._acc += time.monotonic() - self._t0
            self.state = 'paused'

    def resume(self):
        if self.state == 'paused':
            self.pg.mixer.Channel(0).unpause()
            self._t0 = time.monotonic()
            self.state = 'playing'

    def toggle(self):
        if self.state == 'playing':
            self.pause()
        elif self.state == 'paused':
            self.resume()
        else:
            self.play()

    def position(self):
        if self.state == 'playing':
            p = self.base + self._acc + (time.monotonic() - self._t0)
        else:
            p = self.base + self._acc
        return max(0.0, min(p, self.duration))

    def seek(self, pos):
        if not self.loaded:
            return
        pos = max(0.0, min(pos, self.duration))
        if self.state == 'playing':
            self._start(pos)
        elif self.state == 'paused':
            self._start(pos)
            self.pause()
        else:
            self.base, self._acc = pos, 0.0

    def skip(self, delta):
        self.seek(self.position() + delta)

    def stop(self):
        if self.pg is not None and self.pg.mixer.get_init():
            try:
                self.pg.mixer.Channel(0).stop()
            except Exception:
                pass
        self.state = 'stopped'
        self.base, self._acc = 0.0, 0.0

    def unload(self):
        self.stop()
        self.pcm, self.path, self.sound = b'', None, None
        self.duration = 0.0
        self.base = self._acc = 0.0

    def set_volume(self, v):
        self.volume = max(0.0, min(1.0, v))
        if self.pg is not None and self.pg.mixer.get_init():
            try:
                self.pg.mixer.Channel(0).set_volume(self.volume)
            except Exception:
                pass

    def poll_ended(self):
        if self.state == 'playing' and not self.pg.mixer.Channel(0).get_busy():
            self.state = 'stopped'
            self.base, self._acc = 0.0, 0.0
            return True
        return False

# ============================================================
#  THEME HELPERS
# ============================================================
def system_prefers_dark():
    try:
        import winreg
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r'Software\Microsoft\Windows\CurrentVersion\Themes\Personalize')
        return winreg.QueryValueEx(key, 'AppsUseLightTheme')[0] == 0
    except Exception:
        return True


# ============================================================
#  CUSTOMTKINTER KIT  -  rounded widgets, hover / press animation
# ============================================================
import weakref

C = {k: (LIGHT[k], DARK[k]) for k in LIGHT}      # (light, dark) pairs, CTk switches by itself
FONTS = {}
_APP = [None]


def _after(ms, fn, *a):
    """Always schedule on the main window, so a destroyed dialog can't leave a dead timer."""
    root = _APP[0]
    if root is not None:
        try:
            root.after(ms, fn, *a)
        except tk.TclError:
            pass


def _rez(c):
    if isinstance(c, (tuple, list)):
        return c[1] if ctk.get_appearance_mode() == 'Dark' else c[0]
    return c


def _lerp(a, b, t):
    a, b = a.lstrip('#'), b.lstrip('#')
    out = '#'
    for i in (0, 2, 4):
        x, y = int(a[i:i + 2], 16), int(b[i:i + 2], 16)
        out += f'{round(x + (y - x) * t):02x}'
    return out


class Fader:
    """Tiny colour tween. `target` is a tuple of hex colours, `snap` paints the final,
    theme-aware (light, dark) version so the widget still follows Dark mode afterwards."""

    def __init__(self, widget, paint):
        self.w, self.paint, self.cur, self.aid = widget, paint, None, 0

    def reset(self):
        self.aid += 1
        self.cur = None

    def go(self, target, snap, frames=7):
        self.aid += 1
        aid, start = self.aid, (self.cur or target)
        if start == target:
            self.cur = target
            snap()
            return

        def step(i):
            if aid != self.aid:
                return
            try:
                if not self.w.winfo_exists():
                    return
                if i >= frames:
                    self.cur = target
                    snap()
                    return
                t = 1 - (1 - i / frames) ** 3                 # ease-out
                self.cur = tuple(_lerp(a, b, t) for a, b in zip(start, target))
                self.paint(self.cur)
                _after(14, step, i + 1)
            except tk.TclError:
                pass
        step(1)


def _pointer_inside(w):
    x, y = w.winfo_pointerxy()
    rx, ry = w.winfo_rootx(), w.winfo_rooty()
    return rx <= x < rx + w.winfo_width() and ry <= y < ry + w.winfo_height()


class FxButton(ctk.CTkButton):
    """Flat rounded button that fades on hover, darkens while pressed and fires on release."""
    _all = weakref.WeakSet()
    SPEC = {   # state -> (fill, text, border) palette keys; 'BG' = the surface it sits on
        'soft':    {'rest': ('btn', 'fg', 'btn'), 'hover': ('btn_hover', 'fg', 'btn_hover'),
                    'press': ('btn_press', 'fg', 'btn_press')},
        'accent':  {'rest': ('accent', 'accent_fg', 'accent'),
                    'hover': ('accent_hover', 'accent_fg', 'accent_hover'),
                    'press': ('accent_press', 'accent_fg', 'accent_press')},
        'ghost':   {'rest': ('BG', 'muted', 'BG'), 'hover': ('btn', 'fg', 'btn'),
                    'press': ('btn_hover', 'fg', 'btn_hover')},
        'seg_off': {'rest': ('btn', 'muted', 'btn'), 'hover': ('btn_hover', 'fg', 'btn_hover'),
                    'press': ('btn_press', 'fg', 'btn_press')},
        'danger':  {'rest': ('surface', 'err', 'err'), 'hover': ('err', '#ffffff', 'err'),
                    'press': ('err_press', '#ffffff', 'err_press')},
    }
    SPEC['seg_on'] = SPEC['accent']

    def __init__(self, master, text='', command=None, kind='soft', bg='bg', width=None,
                 height=28, padx=14, radius=8, font=None, **kw):
        self._kind, self._bgk, self._padx = kind, bg, padx
        self._fnt = font or FONTS['ui']
        self._auto = width is None
        self._cmd = command
        self._down = False
        fill, txt, bd = self._tuples('rest')
        super().__init__(master, text=text, command=None, hover=False,
                         width=(self._fnt.measure(text) + 2 * padx) if self._auto else width,
                         height=height, corner_radius=radius,
                         border_width=1 if kind == 'danger' else 0,
                         fg_color=fill, text_color=txt, border_color=bd,
                         text_color_disabled=C['muted'], font=self._fnt, **kw)
        self._fader = Fader(self, self._paint)
        self._fader.cur = tuple(_rez(t) for t in (fill, txt, bd))
        for seq, fn in (('<Enter>', self._fx_enter), ('<Leave>', self._fx_leave),
                        ('<ButtonPress-1>', self._fx_press),
                        ('<ButtonRelease-1>', self._fx_release)):
            self.bind(seq, fn, add='+')
        try:
            ctk.CTkButton.configure(self, cursor='hand2')
        except Exception:
            pass
        FxButton._all.add(self)

    # CTk fires on mouse-DOWN and schedules timers; we do our own press / release handling.
    def _clicked(self, event=None):
        return None

    # ----- colours -----
    def _tuples(self, st):
        out = []
        for k in self.SPEC[self._kind][st]:
            k = self._bgk if k == 'BG' else k
            out.append(C.get(k, (k, k)))
        return out

    def _paint(self, cur):
        ctk.CTkButton.configure(self, fg_color=cur[0], text_color=cur[1], border_color=cur[2])

    def _snap(self, st):
        fill, txt, bd = self._tuples(st)
        ctk.CTkButton.configure(self, fg_color=fill, text_color=txt, border_color=bd)

    def _disabled(self):
        return self.cget('state') == 'disabled'

    def _go(self, st):
        tgt = tuple(_rez(t) for t in self._tuples(st))
        self._fader.go(tgt, lambda s=st: self._snap(s), frames=3 if st == 'press' else 7)

    def refresh(self):
        """Call after a theme switch: drop any in-flight tween and repaint the resting colours."""
        self._fader.reset()
        self._snap('rest')
        self._fader.cur = tuple(_rez(t) for t in self._tuples('rest'))

    def set_kind(self, kind):
        self._kind = kind
        ctk.CTkButton.configure(self, border_width=1 if kind == 'danger' else 0)
        self.refresh()

    def configure(self, **kw):
        if 'command' in kw:
            self._cmd = kw.pop('command')
        if 'text' in kw and self._auto:
            kw['width'] = self._fnt.measure(kw['text']) + 2 * self._padx
        ctk.CTkButton.configure(self, **kw)
        if kw.get('state') == 'disabled':
            self._fader.reset()
            self._snap('rest')

    # ----- events -----
    def sync_hover(self):
        try:
            if not self.winfo_exists() or self._down or self._disabled():
                return
            self._go('hover' if _pointer_inside(self) else 'rest')
        except tk.TclError:
            pass

    def _fx_enter(self, e=None):
        if not self._down and not self._disabled():
            self._go('hover')

    def _fx_leave(self, e=None):
        _after(12, self.sync_hover)

    def _fx_press(self, e=None):
        if self._disabled():
            return
        self._down = True
        self._go('press')

    def _fx_release(self, e=None):
        if not self._down:
            return
        self._down = False
        try:
            inside = _pointer_inside(self)
            self._go('hover' if inside else 'rest')
            self.update_idletasks()
        except tk.TclError:
            return
        if inside and self._cmd is not None and not self._disabled():
            self._cmd()


class Bar(ctk.CTkProgressBar):
    """Progress bar that still understands configure(value=0..100) like the old ttk one."""

    def configure(self, **kw):
        if 'value' in kw:
            self.set(max(0.0, min(1.0, float(kw.pop('value')) / 100.0)))
        if kw:
            super().configure(**kw)


def mk_label(master, text='', font='ui', color='fg', **kw):
    return ctk.CTkLabel(master, text=text, font=FONTS[font], text_color=C[color], **kw)


def mk_check(master, text, var, command=None, **kw):
    return ctk.CTkCheckBox(master, text=text, variable=var, command=command, font=FONTS['ui'],
                           checkbox_width=18, checkbox_height=18, corner_radius=5, border_width=2,
                           fg_color=C['accent'], hover_color=C['accent_hover'],
                           border_color=C['muted'], checkmark_color=C['accent_fg'],
                           text_color=C['fg'], text_color_disabled=C['muted'], **kw)


def mk_entry(master, var, width=200, **kw):
    return ctk.CTkEntry(master, textvariable=var, width=width, height=30, corner_radius=8,
                        border_width=1, fg_color=C['btn'], border_color=C['border'],
                        text_color=C['fg'], font=FONTS['ui'], **kw)


def mk_combo(master, width=200, **kw):
    return ctk.CTkComboBox(master, width=width, height=30, corner_radius=8, border_width=1,
                           fg_color=C['btn'], border_color=C['border'], button_color=C['btn_hover'],
                           button_hover_color=C['border'], text_color=C['fg'], font=FONTS['ui'],
                           dropdown_fg_color=C['surface'], dropdown_hover_color=C['select'],
                           dropdown_text_color=C['fg'], dropdown_font=FONTS['ui'], **kw)


def mk_slider(master, **kw):
    return ctk.CTkSlider(master, height=16, button_length=0, border_width=3,
                         fg_color=C['btn_hover'], progress_color=C['accent'],
                         button_color=C['accent'], button_hover_color=C['accent_hover'], **kw)


def mk_card(master, **kw):
    kw.setdefault('corner_radius', 12)
    return ctk.CTkFrame(master, fg_color=C['surface'], border_width=1,
                        border_color=C['border'], **kw)


def mk_flat(master, **kw):
    return ctk.CTkFrame(master, fg_color='transparent', **kw)


class _Row(ctk.CTkFrame):
    TXT = {'idle': 'fg', 'queued': 'muted', 'generating': 'accent', 'done': 'ok', 'error': 'err'}

    def __init__(self, lst, iid):
        super().__init__(lst.body, fg_color=C['surface'], corner_radius=7, height=30)
        self.grid_propagate(False)
        self.lst, self.iid = lst, iid
        self.sel = self.hov = False
        self.state, self._tc = 'idle', None
        PartList.grid_cols(self)
        self.grid_rowconfigure(0, weight=1)
        self.labs = []
        for i, a in enumerate(('w', 'w', 'e', 'w')):
            lab = mk_label(self, '', 'ui', 'fg', anchor=a, width=10, height=24)
            lab.grid(row=0, column=i, sticky='ew', padx=(10 if i == 0 else 4, 4))
            self.labs.append(lab)
        self.fader = Fader(self, lambda cur: ctk.CTkFrame.configure(self, fg_color=cur[0]))
        self.fader.cur = (_rez(C['surface']),)
        for w in [self] + self.labs:
            w.bind('<Button-1>', lambda e: lst._click(iid, e), add='+')
            w.bind('<Double-Button-1>', lambda e: lst.on_open(), add='+')
            w.bind('<Button-3>', lambda e: lst._menu(iid, e), add='+')
            w.bind('<Enter>', self._enter, add='+')
            w.bind('<Leave>', lambda e: _after(15, self._sync), add='+')

    def _enter(self, e=None):
        if not self.hov:
            self.hov = True
            self.look()

    def _sync(self):
        try:
            if not self.winfo_exists():
                return
            inside = _pointer_inside(self)
        except tk.TclError:
            return
        if inside != self.hov:
            self.hov = inside
            self.look()

    def look(self, instant=False):
        key = 'select' if self.sel else ('row_hover' if self.hov else 'surface')
        if instant:
            self.fader.reset()
            ctk.CTkFrame.configure(self, fg_color=C[key])
        else:
            self.fader.go((_rez(C[key]),),
                          lambda: ctk.CTkFrame.configure(self, fg_color=C[key]), frames=5)
        tk_key = 'fg' if self.sel else self.TXT.get(self.state, 'fg')
        if tk_key != self._tc:
            self._tc = tk_key
            for lab in self.labs:
                lab.configure(text_color=C[tk_key])


class PartList(ctk.CTkFrame):
    """Rounded parts list. Mirrors the bits of ttk.Treeview the app used
    (insert / delete / set / item / selection / see / move), so the rest of the code is unchanged."""
    COLS = (34, 0, 58, 98)           # fixed widths, 0 = stretches
    NAMES = {'n': 0, 'name': 1, 'words': 2, 'status': 3}

    @staticmethod
    def grid_cols(frame):
        for i, w in enumerate(PartList.COLS):
            frame.grid_columnconfigure(i, weight=1 if w == 0 else 0, minsize=w)

    def __init__(self, master, on_select, on_open, on_menu, on_delete, on_all):
        super().__init__(master, fg_color=C['surface'], border_width=1,
                         border_color=C['border'], corner_radius=12)
        self.on_select, self.on_open, self.on_menu = on_select, on_open, on_menu
        self.on_delete, self.on_all = on_delete, on_all
        self._rows, self._order, self._sel, self._anchor = {}, [], set(), None
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        head = ctk.CTkFrame(self, fg_color=C['btn'], corner_radius=8, height=30)
        head.grid(row=0, column=0, sticky='ew', padx=(8, 22), pady=(8, 4))
        head.grid_propagate(False)
        head.grid_rowconfigure(0, weight=1)
        self.grid_cols(head)
        for i, (t, a) in enumerate((('#', 'w'), ('Starts with', 'w'), ('Words', 'e'),
                                    ('Status', 'w'))):
            mk_label(head, t, 'small', 'muted', anchor=a, width=10, height=22).grid(
                row=0, column=i, sticky='ew', padx=(10 if i == 0 else 4, 4))
        self.body = ctk.CTkScrollableFrame(
            self, fg_color='transparent', corner_radius=0,
            scrollbar_button_color=C['border'], scrollbar_button_hover_color=C['muted'])
        self.body.grid(row=1, column=0, sticky='nsew', padx=(6, 2), pady=(0, 6))
        self.body.grid_columnconfigure(0, weight=1)
        cv = self.body._parent_canvas
        cv.bind('<Delete>', lambda e: (self.on_delete(), 'break')[1])
        cv.bind('<Control-a>', lambda e: (self.on_all(), 'break')[1])
        cv.bind('<Up>', lambda e: (self._step(-1), 'break')[1])
        cv.bind('<Down>', lambda e: (self._step(1), 'break')[1])
        cv.bind('<Button-3>', lambda e: self._menu('', e))
        cv.bind('<Button-1>', lambda e: cv.focus_set(), add='+')

    # ----- layout -----
    def _regrid(self):
        for i, iid in enumerate(self._order):
            self._rows[iid].grid(row=i, column=0, sticky='ew', pady=(0, 2))

    def _paint_sel(self):
        for iid, r in self._rows.items():
            s = iid in self._sel
            if r.sel != s:
                r.sel = s
                r.look()

    # ----- Treeview-like API -----
    def insert(self, parent, index, iid, values=(), tags=()):
        r = _Row(self, iid)
        self._rows[iid] = r
        if index in ('end', None) or index >= len(self._order):
            self._order.append(iid)
            r.grid(row=len(self._order) - 1, column=0, sticky='ew', pady=(0, 2))
        else:
            self._order.insert(index, iid)
            self._regrid()
        if tags:
            self.item(iid, tags=tags)
        return iid

    def delete(self, iid):
        r = self._rows.pop(iid, None)
        if r is None:
            return
        self._order.remove(iid)
        self._sel.discard(iid)
        r.fader.reset()
        r.destroy()
        self._regrid()

    def exists(self, iid):
        return iid in self._rows

    def move(self, iid, parent, index):
        self._order.remove(iid)
        self._order.insert(index, iid)
        self._regrid()

    def set(self, iid, col, text):
        r = self._rows.get(iid)
        if r is not None:
            lab = r.labs[self.NAMES[col]]
            if lab.cget('text') != text:
                lab.configure(text=text)

    def item(self, iid, tags=()):
        r = self._rows.get(iid)
        if r is not None and tags and r.state != tags[0]:
            r.state = tags[0]
            r._tc = None
            r.look()

    def selection(self):
        return tuple(i for i in self._order if i in self._sel)

    def selection_set(self, items):
        if isinstance(items, str):
            items = (items,)
        self._sel = {i for i in items if i in self._rows}
        if self._sel:
            self._anchor = next(i for i in self._order if i in self._sel)
        self._paint_sel()
        self.on_select()

    def see(self, iid):
        r = self._rows.get(iid)
        if r is None:
            return
        self.update_idletasks()
        cv = self.body._parent_canvas
        total = max(1, self.body.winfo_height())
        top, bot = r.winfo_y(), r.winfo_y() + r.winfo_height()
        v0, v1 = cv.yview()
        vt, vb = v0 * total, v1 * total
        if top < vt:
            cv.yview_moveto(top / total)
        elif bot > vb:
            cv.yview_moveto(max(0.0, (bot - (vb - vt)) / total))

    def refresh_theme(self):
        for r in self._rows.values():
            r.fader.reset()
            r._tc = None
            r.look(instant=True)

    # ----- mouse / keys -----
    def _click(self, iid, e):
        self.body._parent_canvas.focus_set()
        ctrl, shift = bool(e.state & 0x4), bool(e.state & 0x1)
        if shift and self._anchor in self._rows:
            a, b = self._order.index(self._anchor), self._order.index(iid)
            lo, hi = min(a, b), max(a, b)
            self._sel = set(self._order[lo:hi + 1])
        elif ctrl:
            self._sel ^= {iid}
            self._anchor = iid
        else:
            self._sel = {iid}
            self._anchor = iid
        self._paint_sel()
        self.on_select()

    def _menu(self, iid, e):
        if iid and iid not in self._sel:
            self._sel = {iid}
            self._anchor = iid
            self._paint_sel()
            self.on_select()
        self.on_menu(e.x_root, e.y_root, iid)

    def _step(self, d):
        if not self._order:
            return
        cur = self._anchor if self._anchor in self._rows else self._order[0]
        j = max(0, min(len(self._order) - 1, self._order.index(cur) + d))
        self.selection_set(self._order[j])
        self.see(self._order[j])


# ============================================================
#  MODELS
# ============================================================
class Cancelled(Exception):
    pass


class Part:
    _n = 1

    def __init__(self, text=''):
        self.uid = f'p{Part._n}'
        Part._n += 1
        self.text = text
        self.state = 'idle'            # idle | queued | generating | done | error
        self.audio = None              # Path of generated file
        self.number = None             # running number kept when regenerating
        self.error = ''
        self.progress = 0.0
        self.eta = ''
        self.map = []                  # follow-along: (t0, t1, a, b)
        self.starts = []
        self.map_text = None
        self.duration = 0.0
        self.job = None

    @property
    def map_valid(self):
        return bool(self.map) and self.map_text == self.text


class Job:
    def __init__(self, part, text, voice, speed, mp3):
        self.part, self.text, self.voice = part, text, voice
        self.speed, self.mp3 = speed, mp3
        self.slug = start_slug(text)
        self.cancel = threading.Event()


# ============================================================
#  APP
# ============================================================
class Studio(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title(APP_NAME)
        self.geometry('1240x900')
        self.minsize(1020, 720)

        self.cfg = self._load_cfg()
        self.ffmpeg = find_ffmpeg()
        self.out_dir = Path(self.cfg.get('output') or (ROOT / 'output'))
        self.parts = []
        self.sel = None
        self.player = Player()
        self.player_part = None
        self.jobs_q = queue.Queue()
        self.ui_q = queue.Queue()
        self.pending = 0
        self.active_job = None
        self._save_after = None
        self._dragging = False
        self._hl_idx = None
        self._loading_audio = False
        self._trash = []                 # last deleted batch, for Undo
        self._trash_after = None
        self._tot_after = None
        self._batch_total = 0
        self._batch_done = 0
        self._merging = False
        self._find_win = None

        theme = self.cfg.get('theme', 'light')               # light by default
        self.dark = theme == 'dark'
        self.mode = self.cfg.get('mode', 'parts')

        _APP[0] = self
        ctk.set_appearance_mode('dark' if self.dark else 'light')
        self._make_fonts()
        try:
            self._text_pt = max(9, min(32, int(self.cfg.get('text_size', TEXT_FONT[1]))))
        except (TypeError, ValueError):
            self._text_pt = TEXT_FONT[1]
        self.f_text.configure(size=round(self._text_pt * 4 / 3))
        self.backend = Backend(self)

        self.speed = tk.DoubleVar(value=float(self.cfg.get('speed', 1.0)))
        self.status = tk.StringVar(value='Starting ...')
        self.mp3 = tk.BooleanVar(value=bool(self.cfg.get('mp3', True)) and bool(self.ffmpeg))
        self.auto_clean = tk.BooleanVar(value=bool(self.cfg.get('auto_clean', True)))
        self.run_mode = tk.StringVar(
            value='auto' if self.cfg.get('run_mode') == 'auto' else 'manual')
        self.replace_old = tk.BooleanVar(value=bool(self.cfg.get('replace_old', True)))
        self.follow = tk.BooleanVar(value=bool(self.cfg.get('follow', True)))
        self.autonext = tk.BooleanVar(value=bool(self.cfg.get('autonext', False)))
        self.remember = tk.BooleanVar(value=bool(self.cfg.get('remember', True)))
        self.volume = tk.DoubleVar(value=float(self.cfg.get('volume', 0.9)))
        self.seek_var = tk.DoubleVar(value=0.0)
        self.menus = []

        self._build_ui()
        self._apply_theme()
        self._load_session()
        self._apply_mode()
        self.player.set_volume(self.volume.get())

        self.protocol('WM_DELETE_WINDOW', self._on_close)
        self._bind_keys()
        threading.Thread(target=self._worker, daemon=True).start()
        self.after(80, self._pump)
        self.after(200, self._tick)
        self.backend.start()
        self.set_status('Paste text, then Generate (Ctrl+Enter).')

    # ---------- settings ----------
    @staticmethod
    def _load_cfg():
        try:
            return json.loads(SETTINGS_FILE.read_text(encoding='utf-8'))
        except Exception:
            return {}

    def _save_cfg(self):
        try:
            self.cfg.update(
                theme='dark' if self.dark else 'light', mode=self.mode,
                voice=self.voice_id(), speed=round(self.speed.get(), 2),
                mp3=self.mp3.get(), auto_clean=self.auto_clean.get(), run_mode=self.run_mode.get(),
                replace_old=self.replace_old.get(), follow=self.follow.get(),
                autonext=self.autonext.get(), remember=self.remember.get(),
                volume=round(self.volume.get(), 2), output=str(self.out_dir))
            self.backend.save_settings(self.cfg)
            SETTINGS_FILE.write_text(json.dumps(self.cfg, indent=2), encoding='utf-8')
        except Exception:
            pass

    @property
    def clean_opts(self):
        o = dict(CLEAN_DEFAULTS)
        o.update(self.cfg.get('clean', {}))
        return o

    def _on_close(self):
        if self.pending and not messagebox.askyesno(
                'Still generating',
                f'{self.pending} job(s) still running or queued.\nQuit anyway?'):
            return
        self._sync_part_text()
        self._save_cfg()
        self._save_session(force=True)
        try:
            self.player.stop()
        except Exception:
            pass
        self.destroy()

    def report_callback_exception(self, exc, val, tb):
        messagebox.showerror(f'{APP_NAME} error',
                             ''.join(traceback.format_exception(exc, val, tb))[-1500:])

    # ---------- fonts ----------
    def _make_fonts(self):
        fam = 'Segoe UI'
        F = FONTS
        F['ui'] = ctk.CTkFont(family=fam, size=13)
        F['bold'] = ctk.CTkFont(family=fam, size=13, weight='bold')
        F['small'] = ctk.CTkFont(family=fam, size=12)
        F['h'] = ctk.CTkFont(family=fam, size=15, weight='bold')
        F['title'] = ctk.CTkFont(family=TITLE_FONT[0], size=TITLE_FONT[1],
                                 weight=TITLE_FONT[2], slant=TITLE_FONT[3])
        F['text'] = ctk.CTkFont(family=TEXT_FONT[0], size=round(TEXT_FONT[1] * 4 / 3))
        F['mono'] = ctk.CTkFont(family='Consolas', size=13)
        self.f_ui, self.f_bold, self.f_small = F['ui'], F['bold'], F['small']
        self.f_title, self.f_text, self.f_mono = F['title'], F['text'], F['mono']

    # ---------- UI ----------
    def _build_ui(self):
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        head = mk_flat(self)
        head.grid(row=0, column=0, sticky='ew', padx=22, pady=(14, 8))
        head.grid_columnconfigure(1, weight=1)
        mk_label(head, APP_NAME, 'title', 'accent').grid(row=0, column=0, sticky='w')
        mk_label(head, SUBTITLE, 'small', 'muted').grid(
            row=0, column=1, sticky='w', padx=14, pady=(10, 0))
        seg = mk_flat(head)
        seg.grid(row=0, column=2, padx=(0, 22))
        self.manual_btn = FxButton(seg, 'MANUAL', lambda: self._set_run_mode('manual'),
                                   kind='seg_off', width=100, height=32)
        self.manual_btn.pack(side='left', padx=(0, 4))
        self.auto_btn = FxButton(seg, 'AUTOMATIC', lambda: self._set_run_mode('auto'),
                                 kind='seg_off', width=118, height=32)
        self.auto_btn.pack(side='left')
        self._paint_run_mode()
        self.mode_btn = FxButton(head, '', self.toggle_mode, kind='ghost', height=32)
        self.mode_btn.grid(row=0, column=3, padx=(0, 4))
        self.theme_btn = FxButton(head, '', self._toggle_theme, kind='ghost', height=32)
        self.theme_btn.grid(row=0, column=4, padx=(0, 4))

        self.main_menu = tk.Menu(self, tearoff=0)
        self.menus.append(self.main_menu)
        mmn = self.main_menu
        mmn.add_command(label='Open output folder', command=self._open_output)
        mmn.add_command(label='Change output folder ...', command=self._change_output)
        mmn.add_command(label='Move all audio to a folder ...', command=self.move_all_audio)
        mmn.add_command(label='Merge all audio into one file ...', command=self.merge_all_audio)
        mmn.add_separator()
        mmn.add_command(label='Find and replace ...    Ctrl+F', command=self.open_find)
        mmn.add_command(label='Bigger text    Ctrl++', command=lambda: self.zoom_text(1))
        mmn.add_command(label='Smaller text    Ctrl+-', command=lambda: self.zoom_text(-1))
        mmn.add_separator()
        mmn.add_command(label='Delete all parts ...', command=self.delete_all_parts)
        mmn.add_command(label='Undo last delete', command=self.undo_delete)
        mmn.add_separator()
        mmn.add_checkbutton(label='Remember parts between sessions',
                            variable=self.remember, command=self._save_cfg)
        mmn.add_command(label='Forget saved parts', command=self._forget_session)
        mmn.add_separator()
        mmn.add_command(label='Keyboard shortcuts', command=self._show_shortcuts)
        self.main_menu.configure(postcommand=self._refresh_menus)
        self.menu_btn = FxButton(head, 'Menu', None, kind='ghost', height=32)
        self.menu_btn.configure(command=lambda: self._popdown(self.menu_btn, self.main_menu, 'right'))
        self.menu_btn.grid(row=0, column=5)

        body = mk_flat(self)
        body.grid(row=1, column=0, sticky='nsew', padx=20, pady=(0, 8))
        body.grid_columnconfigure(1, weight=1)
        body.grid_rowconfigure(0, weight=1)
        self.side = mk_flat(body, width=352)
        self.side.grid(row=0, column=0, sticky='ns', padx=(0, 16))
        self.side.grid_propagate(False)
        self.editor = mk_flat(body)
        self.editor.grid(row=0, column=1, sticky='nsew')
        self._build_side()
        self._build_editor()
        self._build_player()

        bar = ctk.CTkFrame(self, fg_color=C['btn'], corner_radius=0, height=38)
        bar.grid(row=3, column=0, sticky='ew')
        bar.grid_columnconfigure(0, weight=1)
        mk_label(bar, '', 'ui', 'fg', textvariable=self.status, anchor='w').grid(
            row=0, column=0, sticky='w', padx=22, pady=7)
        self.undo_btn = FxButton(bar, 'Undo delete', self.undo_delete, kind='accent', height=24,
                                 padx=12, bg='btn', font=FONTS['bold'])
        self.undo_btn.grid(row=0, column=1, padx=(10, 10))
        self.undo_btn.grid_remove()
        self.batch_bar = Bar(bar, width=150, height=8, corner_radius=4,
                             progress_color=C['accent'], fg_color=C['border'])
        self.batch_bar.set(0)
        self.batch_bar.grid(row=0, column=2, padx=(0, 10))
        self.batch_bar.grid_remove()
        self.queue_lbl = mk_label(bar, '', 'small', 'muted')
        self.queue_lbl.grid(row=0, column=3, sticky='e')
        self.cancel_all_btn = FxButton(bar, 'Cancel all', self.cancel_all, kind='accent',
                                       height=24, padx=12, bg='btn', font=FONTS['bold'])
        self.cancel_all_btn.grid(row=0, column=4, padx=(12, 22))
        self.cancel_all_btn.grid_remove()

    def _popdown(self, btn, menu, align='left'):
        """Open a tk menu right under a button (like a drop-down)."""
        try:
            self._refresh_menus()
            menu.update_idletasks()
            x = btn.winfo_rootx()
            if align == 'right':
                x = x + btn.winfo_width() - menu.winfo_reqwidth()
            menu.tk_popup(max(0, x), btn.winfo_rooty() + btn.winfo_height() + 4)
        finally:
            menu.grab_release()
            btn.sync_hover()

    def _build_side(self):
        s = self.side
        s.grid_columnconfigure(0, weight=1)
        s.grid_rowconfigure(1, weight=1)
        top = mk_flat(s)
        top.grid(row=0, column=0, sticky='ew', pady=(2, 8), padx=2)
        top.grid_columnconfigure(0, weight=1)
        mk_label(top, 'Parts', 'h').grid(row=0, column=0, sticky='w')
        self.count_lbl = mk_label(top, '', 'small', 'muted')
        self.count_lbl.grid(row=0, column=1, sticky='e')
        self.total_lbl = mk_label(top, '', 'small', 'muted')
        self.total_lbl.grid(row=1, column=0, columnspan=2, sticky='w')

        self.tree = PartList(s, on_select=self._on_tree_select, on_open=self.listen_selected,
                             on_menu=self._tree_menu, on_delete=self.delete_selected,
                             on_all=self.select_all_parts)
        self.tree.grid(row=1, column=0, sticky='nsew')

        # right-click menu on the parts list
        cm = self.part_ctx = tk.Menu(self, tearoff=0)
        self.menus.append(cm)
        cm.add_command(label='Listen', command=self.listen_selected)
        cm.add_command(label='Generate', command=self.generate_targets)
        cm.add_separator()
        cm.add_command(label='Duplicate', command=self.duplicate_part)
        cm.add_command(label='Merge selected (or with next)', command=self.merge_parts)
        cm.add_command(label='Move up    Alt+Up', command=lambda: self.move_parts(-1))
        cm.add_command(label='Move down    Alt+Down', command=lambda: self.move_parts(1))
        cm.add_separator()
        cm.add_command(label='Show audio in folder', command=self.reveal_selected_audio)
        cm.add_command(label='Delete audio only ...', command=self.delete_selected_audio)
        cm.add_command(label='Delete part ...    Del', command=self.delete_selected)

        # "More" menu: bulk tools
        mm = self.more_menu = tk.Menu(self, tearoff=0, postcommand=self._refresh_menus)
        self.menus.append(mm)
        mm.add_command(label='Select all parts    Ctrl+A', command=self.select_all_parts)
        mm.add_command(label='Merge selected parts', command=self.merge_parts)
        mm.add_command(label='Split part at cursor', command=self.split_at_cursor)
        mm.add_separator()
        mm.add_command(label='Generate parts without audio', command=self.generate_missing)
        mm.add_command(label='Retry failed parts', command=self.retry_failed)
        mm.add_separator()
        mm.add_command(label='Delete audio of selected parts ...', command=self.delete_selected_audio)
        mm.add_command(label='Delete finished parts ...', command=self.delete_finished)
        mm.add_command(label='Delete empty parts', command=self.delete_empty)
        mm.add_command(label='Delete all parts ...', command=self.delete_all_parts)
        mm.add_command(label='Undo last delete', command=self.undo_delete)
        mm.add_separator()
        mm.add_command(label='Move all audio to a folder ...', command=self.move_all_audio)
        mm.add_command(label='Merge all audio into one file ...', command=self.merge_all_audio)
        mm.add_command(label='Show audio in folder', command=self.reveal_selected_audio)

        btns = mk_flat(s)
        btns.grid(row=2, column=0, sticky='ew', pady=(10, 0))
        for c in range(3):
            btns.grid_columnconfigure(c, weight=1, uniform='sb')

        def put(widget, r, c, span=1, top=0):
            widget.grid(row=r, column=c, columnspan=span, sticky='ew', padx=3, pady=(top, 6))
        B = lambda text, cmd, **kw: FxButton(btns, text, cmd, width=10, height=30, **kw)
        put(B('Add part', self.add_part), 0, 0)
        put(B('Duplicate', self.duplicate_part), 0, 1)
        put(B('Delete', self.delete_selected), 0, 2)
        put(B('Move up', lambda: self.move_parts(-1)), 1, 0)
        put(B('Move down', lambda: self.move_parts(1)), 1, 1)
        put(B('Merge', self.merge_parts), 1, 2)
        self.more_btn = B('More  \u25be', self._popup_more)
        put(self.more_btn, 2, 0)
        put(B('Generate all', self.generate_all, kind='accent', font=FONTS['bold']), 2, 1, span=2)
        put(B('Delete ALL parts + audio', self.delete_everything, kind='danger',
              font=FONTS['bold']), 3, 0, span=3, top=10)

    def _build_editor(self):
        e = self.editor
        e.grid_columnconfigure(0, weight=1)
        e.grid_rowconfigure(2, weight=1)

        card = mk_card(e)
        card.grid(row=0, column=0, sticky='ew', pady=(0, 10))
        card.grid_columnconfigure(1, weight=1)
        mk_label(card, 'Voice', 'ui', 'muted').grid(row=0, column=0, sticky='w', padx=(14, 0),
                                                    pady=(14, 0))
        self.voice_box = mk_combo(card, state='readonly', values=[''],
                                  command=lambda v: self._save_cfg())
        self.voice_box.grid(row=0, column=1, sticky='ew', padx=(10, 26), pady=(14, 0))
        mk_label(card, 'Speed', 'ui', 'muted').grid(row=0, column=2, sticky='w', pady=(14, 0))
        mk_slider(card, from_=0.6, to=1.6, number_of_steps=20, variable=self.speed, width=150,
                  command=self._on_speed).grid(row=0, column=3, padx=(10, 8), pady=(14, 0))
        self.speed_lbl = mk_label(card, '', 'small', 'muted', width=46, anchor='e')
        self.speed_lbl.grid(row=0, column=4, padx=(0, 14), pady=(14, 0))

        extra = self.backend.build_controls(card)
        if extra is not None:
            extra.grid(row=1, column=0, columnspan=5, sticky='ew', padx=14, pady=(10, 0))

        opts = mk_flat(card)
        opts.grid(row=2, column=0, columnspan=5, sticky='ew', padx=14, pady=(12, 14))
        cb = mk_check(opts, 'Save as MP3' if self.ffmpeg else 'WAV only (no ffmpeg)', self.mp3)
        cb.grid(row=0, column=0, sticky='w')
        if not self.ffmpeg:
            cb.configure(state='disabled')
        mk_check(opts, 'Auto-clean on paste', self.auto_clean).grid(row=0, column=1, padx=(24, 0))
        mk_check(opts, 'Replace old audio when regenerating', self.replace_old).grid(
            row=0, column=2, padx=(24, 0))
        self._on_speed()

        meta = mk_flat(e)
        meta.grid(row=1, column=0, sticky='ew', pady=(2, 6), padx=2)
        meta.grid_columnconfigure(0, weight=1)
        self.part_lbl = mk_label(meta, '', 'h')
        self.part_lbl.grid(row=0, column=0, sticky='w')
        self.stats_lbl = mk_label(meta, '', 'small', 'muted')
        self.stats_lbl.grid(row=0, column=1, sticky='e')

        self.textbox = ctk.CTkTextbox(
            e, corner_radius=12, border_width=1, border_color=C['border'], fg_color=C['text_bg'],
            text_color=C['fg'], font=self.f_text, wrap='word', undo=True, maxundo=200,
            padx=22, pady=16, spacing1=2, spacing2=5, spacing3=6,
            scrollbar_button_color=C['border'], scrollbar_button_hover_color=C['muted'])
        self.textbox.grid(row=2, column=0, sticky='nsew')
        self.text = self.textbox._textbox            # the plain tk.Text inside: all old code uses it
        self.text.tag_configure('reading')
        self.text.bind('<<Paste>>', self._on_paste)
        self.text.bind('<<Modified>>', self._on_modified)
        self.text.bind('<Control-a>', self._select_all)
        self.text.bind('<Control-Button-1>', self._ctrl_click)
        self.text.bind('<Button-3>', self._context_menu)
        self.text.bind('<Control-MouseWheel>', self._zoom_wheel)
        self.ctx = tk.Menu(self, tearoff=0)
        self.menus.append(self.ctx)
        for lab, ev in (('Cut', '<<Cut>>'), ('Copy', '<<Copy>>'), ('Paste', '<<Paste>>')):
            self.ctx.add_command(label=lab, command=lambda v=ev: self.text.event_generate(v))
        self.ctx.add_separator()
        self.ctx.add_command(label='Select all', command=self._select_all)

        act = mk_flat(e)
        act.grid(row=3, column=0, sticky='ew', pady=(10, 0))
        act.grid_columnconfigure(5, weight=1)
        self.paste_menu = tk.Menu(self, tearoff=0)
        self.menus.append(self.paste_menu)
        pm = self.paste_menu
        pm.add_command(label='Paste clean at cursor    Ctrl+V', command=self.paste_cursor)
        pm.add_command(label='Replace everything with clipboard    Ctrl+Shift+V',
                       command=self.paste_replace)
        pm.add_command(label='Paste as a new part    Ctrl+N', command=self.paste_new_part)
        pm.add_command(label='Paste and split into parts ...', command=self.paste_split)
        pm.add_separator()
        pm.add_command(label='Load .txt file into this part ...', command=self.load_txt)
        pm.add_command(label='Load .txt file and split into parts ...', command=self.load_txt_split)
        self.clean_menu = tk.Menu(self, tearoff=0)
        self.menus.append(self.clean_menu)
        self.clean_menu.add_command(label='Clean this part now', command=self.clean_box)
        self.clean_menu.add_command(label='Cleaning options ...', command=self.open_clean_options)
        self.clean_menu.add_command(label='Pronunciation / replacements ...',
                                    command=self.open_replacements)
        self.text_menu = tk.Menu(self, tearoff=0)
        self.menus.append(self.text_menu)
        tm = self.text_menu
        tm.add_command(label='Find and replace ...    Ctrl+F', command=self.open_find)
        tm.add_separator()
        tm.add_command(label='Save this part as .txt ...', command=self.save_part_txt)
        tm.add_command(label='Save all parts as one .txt ...', command=self.save_all_txt)
        tm.add_separator()
        tm.add_command(label='Bigger text    Ctrl++', command=lambda: self.zoom_text(1))
        tm.add_command(label='Smaller text    Ctrl+-', command=lambda: self.zoom_text(-1))
        tm.add_command(label='Reset text size    Ctrl+0', command=lambda: self.zoom_text(0))

        def drop(col, text, menu):
            b = FxButton(act, text + ' \u25be', None, height=30, padx=12)
            b.configure(command=lambda: self._popdown(b, menu))
            b.grid(row=0, column=col, padx=(0, 6))
        drop(0, 'Paste', pm)
        drop(1, 'Clean', self.clean_menu)
        drop(2, 'Text', tm)
        FxButton(act, 'Split ...', self.split_current, height=30, padx=12).grid(
            row=0, column=3, padx=(0, 6))
        FxButton(act, 'Clear', self._clear, height=30, padx=12).grid(row=0, column=4)
        FxButton(act, 'Listen', self.listen_selected, height=32, padx=16).grid(
            row=0, column=6, padx=(0, 8))
        FxButton(act, 'Generate', self.generate_selected, kind='accent', height=32, padx=20,
                 font=FONTS['bold']).grid(row=0, column=7)

        pr = mk_flat(e)
        pr.grid(row=4, column=0, sticky='ew', pady=(12, 0))
        pr.grid_columnconfigure(0, weight=1)
        self.pbar = Bar(pr, height=10, corner_radius=5, progress_color=C['accent'],
                        fg_color=C['btn_hover'])
        self.pbar.set(0)
        self.pbar.grid(row=0, column=0, sticky='ew', padx=(2, 12))
        self.prog_lbl = mk_label(pr, '', 'small', 'muted', width=250, anchor='w')
        self.prog_lbl.grid(row=0, column=1, padx=(0, 8))
        FxButton(pr, 'Cancel', self.cancel_selected, height=28, padx=14).grid(row=0, column=2)

    def _build_player(self):
        pl = mk_card(self)
        pl.grid(row=2, column=0, sticky='ew', padx=20, pady=(4, 10))
        pl.grid_columnconfigure(0, weight=1)
        top = mk_flat(pl)
        top.grid(row=0, column=0, sticky='ew', padx=14, pady=(10, 0))
        top.grid_columnconfigure(0, weight=1)
        self.now_lbl = mk_label(top, 'Nothing loaded', 'ui', 'fg')
        self.now_lbl.grid(row=0, column=0, sticky='w')
        mk_check(top, 'Follow along', self.follow, self._save_cfg).grid(row=0, column=1)
        mk_check(top, 'Auto-play next part', self.autonext, self._save_cfg).grid(
            row=0, column=2, padx=(18, 22))
        mk_label(top, 'Volume', 'small', 'muted').grid(row=0, column=3)
        mk_slider(top, from_=0, to=1, variable=self.volume, width=110,
                  command=lambda v: self.player.set_volume(float(v))).grid(
            row=0, column=4, padx=(8, 0))

        row = mk_flat(pl)
        row.grid(row=1, column=0, sticky='ew', padx=14, pady=(8, 12))
        row.grid_columnconfigure(9, weight=1)
        col = 0
        small = lambda t, cmd: FxButton(row, t, cmd, width=44, height=28, padx=6)
        for label, delta in (('-30s', -30), ('-10s', -10), ('-5s', -5)):
            small(label, lambda d=delta: self.skip(d)).grid(row=0, column=col, padx=(0, 4))
            col += 1
        self.play_btn = FxButton(row, 'Play', self.toggle_play, kind='accent', width=72,
                                 height=30, font=FONTS['bold'])
        self.play_btn.grid(row=0, column=col, padx=(6, 4))
        col += 1
        small('Stop', self.stop_play).grid(row=0, column=col, padx=(0, 6))
        col += 1
        for label, delta in (('+5s', 5), ('+10s', 10), ('+30s', 30)):
            small(label, lambda d=delta: self.skip(d)).grid(row=0, column=col, padx=(4, 0))
            col += 1
        # columns so far: 0..7  ->  time label 8, slider 9, duration 10
        self.time_lbl = mk_label(row, '00:00', 'small', 'muted', width=48, anchor='e')
        self.time_lbl.grid(row=0, column=8, padx=(12, 2))
        self.seek = mk_slider(row, from_=0, to=1, variable=self.seek_var, command=self._seek_cmd)
        self.seek.grid(row=0, column=9, sticky='ew', padx=6)
        self.seek.bind('<ButtonRelease-1>', self._seek_release, add='+')
        self.dur_lbl = mk_label(row, '00:00', 'small', 'muted', width=48, anchor='w')
        self.dur_lbl.grid(row=0, column=10, padx=(2, 12))
        FxButton(row, 'Prev part', lambda: self.step_part(-1), height=28, padx=12).grid(
            row=0, column=11, padx=(0, 4))
        FxButton(row, 'Next part', lambda: self.step_part(1), height=28, padx=12).grid(
            row=0, column=12)

    # ---------- theming ----------
    def _apply_theme(self):
        P = self.P = DARK if self.dark else LIGHT
        ctk.set_appearance_mode('dark' if self.dark else 'light')   # every CTk widget follows
        self.configure(fg_color=C['bg'])
        for m in self.menus:
            m.configure(bg=P['surface'], fg=P['fg'], activebackground=P['accent'],
                        activeforeground=P['accent_fg'], bd=0, activeborderwidth=0,
                        font=self.f_ui, selectcolor=P['accent'])
        self.text.configure(insertbackground=P['accent'], selectbackground=P['select'],
                            selectforeground=P['fg'])
        self.text.tag_configure('reading', background=P['hl'], foreground=P['fg'])
        self.text.tag_raise('sel')
        self.theme_btn.configure(text='Dark mode' if not self.dark else 'Light mode')
        for b in list(FxButton._all):
            try:
                b.refresh()
            except tk.TclError:
                pass
        self.tree.refresh_theme()
        self.backend.apply_theme(P)

    def _toggle_theme(self):
        self.dark = not self.dark
        self._apply_theme()
        self._save_cfg()

    def toggle_mode(self):
        self._sync_part_text()
        self.mode = 'single' if self.mode == 'parts' else 'parts'
        self._apply_mode()
        self._save_cfg()

    def _apply_mode(self):
        if self.mode == 'parts':
            self.side.grid()
        else:
            self.side.grid_remove()
        self.mode_btn.configure(text='Switch to single view' if self.mode == 'parts'
                                else 'Switch to parts view')
        self._update_counts()

    # ---------- voices / speed ----------
    def fill_voices(self, ids, labels, prefer):
        self.voice_ids, self.voice_labels = list(ids), list(labels)
        self.voice_box.configure(values=self.voice_labels or [''])
        cur = self.voice_id() if getattr(self, '_voices_ready', False) else prefer
        self._voices_ready = True
        idx = ids.index(cur) if cur in ids else (ids.index(prefer) if prefer in ids else 0)
        if ids:
            self.voice_box.set(self.voice_labels[idx])

    def voice_id(self):
        ids = getattr(self, 'voice_ids', [])
        labels = getattr(self, 'voice_labels', [])
        cur = self.voice_box.get()
        if cur in labels:
            return ids[labels.index(cur)]
        return self.cfg.get('voice', self.backend.default_voice)

    def _on_speed(self, *_):
        v = round(self.speed.get() / 0.05) * 0.05
        self.speed.set(round(v, 2))
        self.speed_lbl.configure(text=f'{v:.2f}x')

    # ---------- parts ----------
    def _new_part(self, text='', select=True, index=None):
        p = Part(text)
        if index is None:
            self.parts.append(p)
        else:
            self.parts.insert(index, p)
        self.tree.insert('', 'end' if index is None else index, iid=p.uid,
                         values=('', '', '', ''), tags=('idle',))
        self._renumber()
        self._refresh_row(p)
        if select:
            self.select_part(p)
        return p

    def _blank_selected(self):
        """The selected part, if it is still completely empty (nothing typed, no audio)."""
        self._sync_part_text()
        p = self.sel
        if p in self.parts and not p.text.strip() and not p.audio and p.state == 'idle':
            return p
        return None

    def add_part(self):
        if self._blank_selected():
            self.text.focus_set()
            self.set_status('This part is already empty. Type or paste into it.')
            return
        self._sync_part_text()
        i = self.parts.index(self.sel) + 1 if self.sel in self.parts else None
        self._new_part('', index=i)
        self.text.focus_set()
        self._save_session_soon()

    # ---------- selection helpers ----------
    def _target_parts(self):
        """Parts highlighted in the list (in list order), else the one in the editor."""
        uids = set(self.tree.selection())
        parts = [p for p in self.parts if p.uid in uids]
        if parts:
            return parts
        return [self.sel] if self.sel in self.parts else []

    def select_all_parts(self):
        self.tree.selection_set(tuple(p.uid for p in self.parts))

    def _tree_menu(self, x, y, iid=''):
        try:
            self.part_ctx.tk_popup(x, y)
        finally:
            self.part_ctx.grab_release()

    def step_edit(self, d):
        if not self.parts or self.sel not in self.parts:
            return
        j = self.parts.index(self.sel) + d
        if 0 <= j < len(self.parts):
            self.select_part(self.parts[j])

    def _offset(self, index):
        r = self.text.count('1.0', index, 'chars')
        if not r:
            return 0
        return int(r[0] if isinstance(r, (tuple, list)) else r)

    def _popup_more(self):
        b, mm = self.more_btn, self.more_menu
        self._refresh_menus()
        mm.update_idletasks()
        h = mm.winfo_reqheight()
        if h < 60:
            h = 24 * (mm.index('end') + 1)
        x = b.winfo_rootx()
        y = max(0, b.winfo_rooty() - h - 6)
        try:
            mm.tk_popup(x, y)
        finally:
            mm.grab_release()

    def _refresh_menus(self):
        st = 'normal' if self._trash else 'disabled'
        for m in (getattr(self, 'more_menu', None), getattr(self, 'main_menu', None)):
            if m is None:
                continue
            try:
                m.entryconfigure('Undo last delete', state=st)
            except tk.TclError:
                pass

    # ---------- delete / undo ----------
    def _confirm_delete(self, heading, detail, n_audio=0):
        """Returns (confirmed, also_delete_audio_files)."""
        top, body = self._dialog('Confirm delete', 460)
        try:
            top.wait_visibility()
            top.grab_set()
        except tk.TclError:
            pass
        mk_label(body, heading, 'h', anchor='w', justify='left', wraplength=420).pack(anchor='w')
        mk_label(body, detail, 'small', 'muted', anchor='w', justify='left',
                 wraplength=420).pack(anchor='w', pady=(6, 0))
        audio = tk.BooleanVar(value=False)
        if n_audio:
            mk_check(body, f'Also delete the {n_audio} audio file{"s" if n_audio != 1 else ""} '
                           f'from disk', audio).pack(anchor='w', pady=(14, 0))
        result = {'ok': False}

        def ok():
            result['ok'] = True
            top.destroy()
        row = mk_flat(body)
        row.pack(fill='x', pady=(18, 0))
        FxButton(row, 'Delete', ok, kind='accent', height=32, font=FONTS['bold']).pack(side='right')
        FxButton(row, 'Cancel', top.destroy, height=32).pack(side='right', padx=8)
        top.bind('<Escape>', lambda e: top.destroy())
        self.wait_window(top)
        return result['ok'], bool(audio.get()) and result['ok']

    def _unload_player(self):
        self.player.unload()
        self.player_part = None
        self._clear_reading()
        self.now_lbl.configure(text='Nothing loaded')
        self.time_lbl.configure(text='00:00')
        self.dur_lbl.configure(text='00:00')
        self.seek_var.set(0)

    def _unlink_audio(self, path):
        path = Path(path)
        if self.player.path == str(path):
            self._unload_player()
        try:
            path.unlink(missing_ok=True)
            return True
        except OSError:
            return False

    def _drop_parts(self, parts):
        """Remove parts from the list and keep the editor on something sensible."""
        parts = [p for p in self.parts if p in parts]
        if not parts:
            return
        sel_idx = self.parts.index(self.sel) if self.sel in self.parts else 0
        sel_removed = self.sel in parts
        for p in parts:
            if p.state in ('queued', 'generating'):
                self.cancel_part(p)
            if self.player_part is p:
                self._unload_player()
            self.parts.remove(p)
            if self.tree.exists(p.uid):
                self.tree.delete(p.uid)
        if not self.parts:
            self.sel = None
            self._new_part('')
        elif sel_removed:
            self.sel = None
            self.select_part(self.parts[min(sel_idx, len(self.parts) - 1)])
        self._renumber()
        self._update_part_label()
        self._save_session_soon()

    def _remove_parts(self, parts, delete_audio=False):
        """Delete parts (and optionally their audio), remembering them for Undo."""
        parts = [p for p in self.parts if p in parts]
        if not parts:
            return 0, 0
        self._sync_part_text()
        snap, failed = [], 0
        for p in parts:
            keep_audio = bool(p.audio)
            if delete_audio and p.audio:
                if p.state not in ('queued', 'generating') and self._unlink_audio(p.audio):
                    keep_audio = False
                else:
                    failed += 1
            snap.append((self.parts.index(p), p.text, str(p.audio) if keep_audio else '',
                         p.number, p.duration))
        self._drop_parts(parts)
        if any(t.strip() or a for _, t, a, _, _ in snap):
            self._trash = snap
        self._offer_undo()
        return len(parts), failed

    def _offer_undo(self):
        if self._trash_after:
            self.after_cancel(self._trash_after)
            self._trash_after = None
        if self._trash:
            self.undo_btn.grid()
            self._trash_after = self.after(180000, self._expire_undo)
        else:
            self.undo_btn.grid_remove()

    def _expire_undo(self):
        self._trash_after = None
        self._trash = []
        self.undo_btn.grid_remove()

    def undo_delete(self):
        if not self._trash:
            self.set_status('Nothing to undo.')
            return
        snap, self._trash = self._trash, []
        self._offer_undo()
        self._sync_part_text()
        if (len(self.parts) == 1 and not self.parts[0].text.strip()
                and not self.parts[0].audio):                 # blank placeholder
            ph = self.parts[0]
            self.parts.remove(ph)
            self.tree.delete(ph.uid)
            if self.sel is ph:
                self.sel = None
        first = None
        for idx, text, audio, number, duration in sorted(snap, key=lambda r: r[0]):
            p = self._new_part(text, select=False, index=min(idx, len(self.parts)))
            p.number = number
            if audio and Path(audio).exists():
                p.audio, p.state, p.duration = Path(audio), 'done', float(duration or 0)
            self._refresh_row(p)
            first = first or p
        if first:
            self.select_part(first)
        self._renumber()
        self._save_session_soon()
        n = len(snap)
        self.set_status(f'Restored {n} part{"s" if n != 1 else ""}.')

    def _report_delete(self, removed, failed, with_audio):
        msg = f'Deleted {removed} part{"s" if removed != 1 else ""}'
        msg += ' and their audio.' if with_audio and not failed else '.'
        if failed:
            msg += (f' {failed} audio file{"s" if failed != 1 else ""} could not be deleted '
                    '(open in another app?).')
        if self._trash:
            msg += '  Undo is in the status bar.'
        self.set_status(msg)

    def _audio_count(self, parts):
        return sum(1 for p in parts if p.audio and Path(p.audio).exists())

    def _delete_with_confirm(self, parts, heading, detail):
        if not parts:
            return
        ok, with_audio = self._confirm_delete(heading, detail, self._audio_count(parts))
        if ok:
            self._report_delete(*self._remove_parts(parts, with_audio), with_audio)

    def delete_selected(self):
        parts = self._target_parts()
        if not parts:
            return
        if not any(p.text.strip() or p.audio for p in parts):
            self._remove_parts(parts)                       # blank, no need to ask
            return
        n = len(parts)
        self._delete_with_confirm(
            parts, 'Delete this part?' if n == 1 else f'Delete {n} parts?',
            'The text leaves the list. Audio files stay in the output folder unless you '
            'tick the box. Undo brings the parts back right after.')

    def delete_all_parts(self):
        self._sync_part_text()
        parts = list(self.parts)
        if not any(p.text.strip() or p.audio for p in parts):
            self.set_status('Nothing to delete.')
            return
        self._delete_with_confirm(
            parts, f'Delete all {len(parts)} part{"s" if len(parts) != 1 else ""}?',
            'This clears the whole list and cancels anything still queued. Audio files stay in '
            'the output folder unless you tick the box. Undo brings the parts back (audio '
            'deleted from disk cannot come back).')

    def delete_everything(self):
        self._sync_part_text()
        parts = list(self.parts)
        if not any(p.text.strip() or p.audio for p in parts):
            self.set_status('Nothing to delete.')
            return
        n_audio = self._audio_count(parts)
        ok, _ = self._confirm_delete(
            f'Delete ALL {len(parts)} part{"s" if len(parts) != 1 else ""} and '
            f'{n_audio} audio file{"s" if n_audio != 1 else ""}?',
            'Every part leaves the list and every audio file is deleted from disk. Anything '
            'still queued gets cancelled. Undo brings the text back, but deleted audio cannot '
            'come back.')
        if not ok:
            return
        self.config(cursor='watch')
        self.set_status('Deleting ...')
        self.update_idletasks()
        try:
            self._report_delete(*self._remove_parts(parts, True), True)
        finally:
            self.config(cursor='')

    def delete_finished(self):
        parts = [p for p in self.parts if p.state == 'done']
        if not parts:
            self.set_status('No finished parts to delete.')
            return
        n = len(parts)
        self._delete_with_confirm(
            parts, f'Delete {n} finished part{"s" if n != 1 else ""}?',
            'Only parts that already have audio. Audio files stay in the output folder '
            'unless you tick the box.')

    def delete_empty(self):
        parts = [p for p in self.parts if not p.text.strip() and not p.audio
                 and p.state not in ('queued', 'generating')]
        if not parts:
            self.set_status('No empty parts.')
            return
        n = len(parts)
        self._remove_parts(parts)
        self.set_status(f'Removed {n} empty part{"s" if n != 1 else ""}.')

    def delete_selected_audio(self):
        parts = [p for p in self._target_parts()
                 if p.audio and p.state not in ('queued', 'generating')]
        if not parts:
            self.set_status('The selected parts have no audio.')
            return
        n = len(parts)
        if not messagebox.askyesno(
                'Delete audio',
                f'Delete the audio file{"s" if n != 1 else ""} of {n} part{"s" if n != 1 else ""} '
                'from disk?\nThe text stays, so you can generate again.', parent=self):
            return
        failed = 0
        for p in parts:
            if self._unlink_audio(p.audio):
                p.audio, p.state, p.duration = None, 'idle', 0.0
                p.map, p.starts, p.map_text = [], [], None
            else:
                failed += 1
            self._refresh_row(p)
        self._update_progress_ui()
        self._update_counts()
        self._save_session_soon()
        self.set_status(f'Deleted audio of {n - failed} part{"s" if n - failed != 1 else ""}.'
                        + (f' {failed} could not be deleted (open in another app?).' if failed else ''))

    # ---------- part tools ----------
    def duplicate_part(self):
        self._sync_part_text()
        targets = self._target_parts()
        if not targets:
            return
        last = max(self.parts.index(p) for p in targets)
        first = None
        for k, p in enumerate(targets):
            c = self._new_part(p.text, select=False, index=last + 1 + k)
            first = first or c
        self._renumber()
        self.select_part(first)
        self._save_session_soon()
        self.set_status(f'Duplicated {len(targets)} part{"s" if len(targets) != 1 else ""}.')

    def merge_parts(self):
        self._sync_part_text()
        targets = self._target_parts()
        if len(targets) == 1:
            i = self.parts.index(targets[0])
            if i + 1 >= len(self.parts):
                self.set_status('Select two or more parts to merge, or a part that has one after it.')
                return
            targets = [targets[0], self.parts[i + 1]]
        if len(targets) < 2:
            return
        if any(p.state in ('queued', 'generating') for p in targets):
            self.set_status('Wait for the queue to finish before merging.')
            return
        if not messagebox.askyesno(
                'Merge parts', f'Join {len(targets)} parts into one?\n'
                'The merged part needs generating again. Old audio files stay in the output folder.',
                parent=self):
            return
        first = targets[0]
        text = '\n\n'.join(p.text.strip() for p in targets if p.text.strip())
        if self.player_part is first:
            self._unload_player()
        self._drop_parts(targets[1:])
        first.audio, first.state, first.duration = None, 'idle', 0.0
        first.map, first.starts, first.map_text = [], [], None
        if first is self.sel:
            self._set_editor_text(text)
        else:
            first.text = text
        self._refresh_row(first)
        self.select_part(first)
        self._update_counts()
        self._save_session_soon()
        self.set_status(f'Merged {len(targets)} parts.')

    def split_at_cursor(self):
        if not self.sel:
            return
        if self.sel.state in ('queued', 'generating'):
            self.set_status('Wait for this part to finish before splitting it.')
            return
        txt = self.text.get('1.0', 'end-1c')
        off = self._offset('insert')
        before, after = txt[:off].rstrip(), txt[off:].lstrip()
        if not before or not after:
            self.set_status('Click where the new part should begin, then split.')
            return
        self._set_editor_text(before)
        self._new_part(after, select=False, index=self.parts.index(self.sel) + 1)
        self._renumber()
        self.set_status('Split into two parts at the cursor.')

    def move_parts(self, d):
        targets = self._target_parts()
        if not targets:
            return
        idxs = sorted(self.parts.index(p) for p in targets)
        stuck = set()
        for i in (idxs if d < 0 else idxs[::-1]):
            j = i + d
            if not 0 <= j < len(self.parts) or j in stuck:
                stuck.add(i)
                continue
            self.parts[i], self.parts[j] = self.parts[j], self.parts[i]
            self.tree.move(self.parts[j].uid, '', j)
        self._renumber()
        self._update_part_label()
        if targets:
            self.tree.see(targets[0].uid)
        self._save_session_soon()

    def generate_targets(self):
        self._sync_part_text()
        n = sum(1 for p in self._target_parts() if self.generate_part(p, quiet=True))
        self.set_status(f'Queued {n} part{"s" if n != 1 else ""}.')

    def generate_missing(self):
        self._sync_part_text()
        n = 0
        for p in list(self.parts):
            has_audio = bool(p.audio and Path(p.audio).exists())
            if p.text.strip() and not has_audio and p.state not in ('queued', 'generating'):
                if self.generate_part(p, quiet=True):
                    n += 1
        self.set_status(f'Queued {n} part{"s" if n != 1 else ""} without audio.')

    def retry_failed(self):
        n = 0
        for p in list(self.parts):
            if p.state == 'error' and self.generate_part(p, quiet=True):
                n += 1
        self.set_status(f'Queued {n} failed part{"s" if n != 1 else ""} again.' if n
                        else 'No failed parts.')

    def reveal_selected_audio(self):
        p = next((p for p in self._target_parts()
                  if p.audio and Path(p.audio).exists()), None)
        if p:
            reveal_in_folder(p.audio)
        else:
            self.set_status('No audio file to show yet.')

    # ---------- audio library tools ----------
    def move_all_audio(self):
        parts = [p for p in self.parts if p.audio and Path(p.audio).exists()
                 and p.state not in ('queued', 'generating')]
        if not parts:
            self.set_status('No generated audio to move.')
            return
        d = filedialog.askdirectory(parent=self, title='Move all audio to ...',
                                    initialdir=str(self.out_dir))
        if not d:
            return
        dest = Path(d)
        if not messagebox.askyesno(
                'Move audio', f'Move {len(parts)} audio file{"s" if len(parts) != 1 else ""} to\n'
                f'{dest} ?', parent=self):
            return
        moved = failed = 0
        for p in parts:
            src = Path(p.audio)
            if src.parent == dest:
                continue
            target = unique_path(dest / src.name)
            try:
                dest.mkdir(parents=True, exist_ok=True)
                shutil.move(str(src), str(target))
            except OSError:
                failed += 1
                continue
            if self.player.path == str(src):
                self.player.path = str(target)
            p.audio = target
            moved += 1
        self._save_session_soon()
        self.set_status(f'Moved {moved} file{"s" if moved != 1 else ""} to {dest}.'
                        + (f' {failed} failed.' if failed else ''))

    def merge_all_audio(self):
        files = [Path(p.audio) for p in self.parts
                 if p.audio and Path(p.audio).exists() and p.state != 'generating']
        if not files:
            self.set_status('No generated audio to merge.')
            return
        if not self.ffmpeg:
            messagebox.showinfo('Merge audio', 'Merging needs ffmpeg. Put ffmpeg.exe next to '
                                'the script or add it to PATH.', parent=self)
            return
        if self._merging:
            self.set_status('A merge is already running.')
            return
        out = filedialog.asksaveasfilename(
            parent=self, title='Save merged audio', initialdir=str(self.out_dir),
            initialfile=f'audiobook.{datetime.now():%Y-%m-%d}.mp3', defaultextension='.mp3',
            filetypes=[('MP3', '*.mp3'), ('WAV', '*.wav')])
        if not out:
            return
        self._merging = True
        self.set_status(f'Merging {len(files)} files ...')

        def work():
            lst = None
            try:
                fd, lst = tempfile.mkstemp(suffix='.txt')
                with os.fdopen(fd, 'w', encoding='utf-8') as f:
                    for p in files:
                        f.write("file '" + p.resolve().as_posix().replace("'", "'\\''") + "'\n")
                codec = (['-codec:a', 'pcm_s16le'] if out.lower().endswith('.wav')
                         else ['-codec:a', 'libmp3lame', '-qscale:a', '4'])
                r = subprocess.run([self.ffmpeg, '-y', '-loglevel', 'error', '-f', 'concat',
                                    '-safe', '0', '-i', lst, '-vn'] + codec + [out],
                                   capture_output=True, text=True, creationflags=NO_WINDOW)
                if r.returncode != 0:
                    raise RuntimeError((r.stderr or 'ffmpeg failed').strip()[-600:])
                self.set_status(f'Merged {len(files)} files into {Path(out).name}')
            except Exception as e:
                err = str(e)
                self.ui(lambda: messagebox.showerror('Merge audio', err[-900:]))
                self.set_status('Merge failed.')
            finally:
                if lst:
                    try:
                        os.unlink(lst)
                    except OSError:
                        pass
                self._merging = False
        threading.Thread(target=work, daemon=True).start()

    # ---------- text files / zoom ----------
    def save_part_txt(self):
        self._sync_part_text()
        if not self.sel or not self.sel.text.strip():
            self.set_status('This part is empty.')
            return
        path = filedialog.asksaveasfilename(
            parent=self, title='Save part as text', defaultextension='.txt',
            initialfile=f'{start_slug(self.sel.text)}.txt', filetypes=[('Text', '*.txt')])
        if path:
            Path(path).write_text(self.sel.text, encoding='utf-8')
            self.set_status(f'Saved {Path(path).name}')

    def save_all_txt(self):
        self._sync_part_text()
        texts = [p.text.strip() for p in self.parts if p.text.strip()]
        if not texts:
            self.set_status('Nothing to save.')
            return
        path = filedialog.asksaveasfilename(
            parent=self, title='Save all parts as text', defaultextension='.txt',
            initialfile='all_parts.txt', filetypes=[('Text', '*.txt')])
        if path:
            Path(path).write_text('\n\n'.join(texts), encoding='utf-8')
            self.set_status(f'Saved {len(texts)} parts to {Path(path).name}')

    def zoom_text(self, d):
        pt = (TEXT_FONT[1] if d == 0
              else max(9, min(32, int(getattr(self, '_text_pt', TEXT_FONT[1])) + d)))
        self._text_pt = pt
        self.f_text.configure(size=round(pt * 4 / 3))
        self.cfg['text_size'] = pt
        self._save_cfg()
        self.set_status(f'Text size {pt}.')

    def _zoom_wheel(self, e):
        self.zoom_text(1 if e.delta > 0 else -1)
        return 'break'

    # ---------- find and replace ----------
    @staticmethod
    def _find_rx(find, case, word):
        if not find:
            return None
        pat = re.escape(find)
        if word and find[0].isalnum() and find[-1].isalnum():
            pat = rf'\b{pat}\b'
        return re.compile(pat, 0 if case else re.I)

    def _goto_match(self, part, a, b):
        if part is not self.sel:
            self.select_part(part)
        self.text.tag_remove('sel', '1.0', 'end')
        self.text.tag_add('sel', f'1.0+{a}c', f'1.0+{b}c')
        self.text.mark_set('insert', f'1.0+{b}c')
        self.text.see(f'1.0+{a}c')

    def open_find(self, event=None):
        if self._find_win is not None and self._find_win.winfo_exists():
            self._find_win.lift()
            self._find_entry.focus_set()
            self._find_entry.select_range(0, 'end')
            return
        top, body = self._dialog('Find and replace', 520)
        self._find_win = top
        pre = ''
        try:
            pre = self.text.get('sel.first', 'sel.last')
        except tk.TclError:
            pass
        if '\n' in pre or len(pre) > 80:
            pre = ''
        fv, rv = tk.StringVar(value=pre), tk.StringVar()
        case, word, allp = tk.BooleanVar(value=False), tk.BooleanVar(value=False), tk.BooleanVar(value=True)

        grid = mk_flat(body)
        grid.pack(fill='x')
        grid.grid_columnconfigure(1, weight=1)
        mk_label(grid, 'Find', 'ui', 'muted').grid(row=0, column=0, sticky='w', pady=4)
        self._find_entry = mk_entry(grid, fv, 360)
        self._find_entry.grid(row=0, column=1, sticky='ew', padx=(14, 0), pady=4)
        mk_label(grid, 'Replace with', 'ui', 'muted').grid(row=1, column=0, sticky='w', pady=4)
        mk_entry(grid, rv, 360).grid(row=1, column=1, sticky='ew', padx=(14, 0), pady=4)
        opts = mk_flat(body)
        opts.pack(fill='x', pady=(10, 0))
        mk_check(opts, 'Match case', case).pack(side='left')
        mk_check(opts, 'Whole words', word).pack(side='left', padx=18)
        mk_check(opts, 'All parts', allp).pack(side='left')
        info = mk_label(body, '', 'small', 'muted', anchor='w', height=18)
        info.pack(anchor='w', pady=(10, 0))

        def scope():
            self._sync_part_text()
            return list(self.parts) if allp.get() else ([self.sel] if self.sel else [])

        def count(*_):
            rx = self._find_rx(fv.get(), case.get(), word.get())
            if not rx:
                info.configure(text='')
                return
            tot = hit = 0
            for p in scope():
                n = len(rx.findall(p.text))
                if n:
                    tot, hit = tot + n, hit + 1
            info.configure(text=(f'{tot} match{"es" if tot != 1 else ""} in {hit} '
                                 f'part{"s" if hit != 1 else ""}') if tot else 'No matches.')

        def find_next(*_):
            rx = self._find_rx(fv.get(), case.get(), word.get())
            if not rx or not self.sel:
                return
            self._sync_part_text()
            cur, n = self.parts.index(self.sel), len(self.parts)
            try:
                off = self._offset('sel.last')
            except tk.TclError:
                off = self._offset('insert')
            order = [(cur, off)]
            if allp.get():
                order += [((cur + k) % n, 0) for k in range(1, n)]
            order.append((cur, 0))
            for idx, start in order:
                p = self.parts[idx]
                txt = self.text.get('1.0', 'end-1c') if p is self.sel else p.text
                m = rx.search(txt, start)
                if m:
                    self._goto_match(p, m.start(), m.end())
                    count()
                    return
            info.configure(text='No matches.')

        def replace_all():
            rx = self._find_rx(fv.get(), case.get(), word.get())
            if not rx:
                return
            with_text = rv.get()
            total = changed = 0
            for p in scope():
                new, k = rx.subn(lambda m: with_text, p.text)
                if k:
                    if p is self.sel:
                        self._set_editor_text(new)
                    else:
                        p.text = new
                        self._refresh_row(p)
                    total, changed = total + k, changed + 1
            self._save_session_soon()
            self._totals_soon()
            self.set_status(f'Replaced {total} in {changed} part{"s" if changed != 1 else ""}.'
                            if total else 'No matches.')
            count()

        for v in (fv, case, word, allp):
            v.trace_add('write', count)
        self._find_entry.bind('<Return>', find_next)
        top.bind('<Escape>', lambda e: top.destroy())
        row = mk_flat(body)
        row.pack(fill='x', pady=(16, 0))
        FxButton(row, 'Replace all', replace_all, kind='accent', height=32,
                 font=FONTS['bold']).pack(side='right')
        FxButton(row, 'Find next', find_next, height=32).pack(side='right', padx=8)
        FxButton(row, 'Close', top.destroy, height=32).pack(side='left')
        self._find_entry.focus_set()
        self._find_entry.select_range(0, 'end')
        count()

    def _renumber(self):
        for i, p in enumerate(self.parts):
            self.tree.set(p.uid, 'n', str(i + 1))
        self._update_counts()

    def _update_counts(self):
        n = len(self.parts)
        done = sum(1 for p in self.parts if p.state == 'done')
        self.count_lbl.configure(text=f'{done}/{n} generated')
        if self.pending:
            total = max(1, self._batch_total)
            self.queue_lbl.configure(text=f'{self._batch_done}/{total} done')
            self.batch_bar.configure(value=100 * self._batch_done / total)
            self.batch_bar.grid()
            self.cancel_all_btn.grid()
        else:
            self.cancel_all_btn.grid_remove()
            self.queue_lbl.configure(text='')
            self.batch_bar.grid_remove()
            self._batch_total = self._batch_done = 0
        self.mode_btn.configure(
            text=('Switch to single view' if self.mode == 'parts'
                  else f'Switch to parts view ({n})'))
        self._totals_soon()

    def _totals_soon(self):
        if self._tot_after:
            self.after_cancel(self._tot_after)
        self._tot_after = self.after(350, self._update_totals)

    def _update_totals(self):
        self._tot_after = None
        words = sum(len(p.text.split()) for p in self.parts)
        made = sum(p.duration for p in self.parts if p.state == 'done')
        self.total_lbl.configure(
            text=f'{words:,} words  \u00b7  about {fmt_time(words / 160 * 60)}  \u00b7  '
                 f'{fmt_time(made)} generated')

    def _refresh_row(self, p):
        if not self.tree.exists(p.uid):
            return
        name = re.sub(r'\s+', ' ', p.text.strip())[:40] or '(empty)'
        st = {'idle': '', 'queued': 'queued', 'error': 'failed',
              'generating': f'{int(p.progress * 100)}%',
              'done': f'done  {fmt_time(p.duration)}' if p.duration else 'done'}[p.state]
        words = len(p.text.split())
        self.tree.set(p.uid, 'name', name)
        self.tree.set(p.uid, 'words', f'{words:,}' if words else '')
        self.tree.set(p.uid, 'status', st)
        self.tree.item(p.uid, tags=(p.state,))

    def _on_tree_select(self, e=None):
        sel = self.tree.selection()
        if not sel:
            return
        if len(sel) > 1:
            self.set_status(f'{len(sel)} parts selected. Right-click the list for actions.')
            return
        part = next((p for p in self.parts if p.uid == sel[0]), None)
        if part and part is not self.sel:
            self.select_part(part)

    def select_part(self, part):
        if part is self.sel:
            return
        self._sync_part_text()
        self.sel = part
        self.text.delete('1.0', 'end')
        self.text.insert('1.0', part.text)
        self.text.edit_reset()
        self.text.edit_modified(False)
        self._hl_idx = None
        self._clear_reading()
        if self.tree.exists(part.uid) and self.tree.selection() != (part.uid,):
            self.tree.selection_set(part.uid)
            self.tree.see(part.uid)
        self._update_stats()
        self._update_part_label()
        self._update_progress_ui()

    def _update_part_label(self):
        p = self.sel
        if not p:
            return
        i = self.parts.index(p) + 1
        self.part_lbl.configure(text=f'Part {i} of {len(self.parts)}')

    # ---------- editor text ----------
    def _sync_part_text(self):
        if self.sel is None:
            return
        self.sel.text = self.text.get('1.0', 'end-1c')

    def _on_modified(self, e=None):
        if self.text.edit_modified():
            self.text.edit_modified(False)
            self._sync_part_text()
            if self.sel:
                self._refresh_row(self.sel)
            self._update_stats()
            self._save_session_soon()

    def _set_editor_text(self, txt):
        self.text.edit_separator()
        self.text.delete('1.0', 'end')
        self.text.insert('1.0', txt)
        self.text.edit_separator()
        self._sync_part_text()
        if self.sel:
            self._refresh_row(self.sel)
        self._update_stats()
        self._save_session_soon()

    def _clip(self):
        try:
            return self.clipboard_get()
        except tk.TclError:
            self.set_status('Clipboard is empty.')
            return ''

    def _clean_clip(self, force=False):
        raw = self._clip()
        if not raw:
            return ''
        if not (force or self.auto_clean.get()):
            return raw
        rep = {}
        txt = clean_text(raw, self.clean_opts, finish=True, report=rep,
                         repl=self.cfg.get('replacements', ''))
        self.set_status(report_text(rep))
        return txt

    def _on_paste(self, event=None):
        if self.run_mode.get() == 'auto':
            self.auto_paste()
        else:
            self.paste_cursor()
        return 'break'

    # ---------- manual / automatic ----------
    def _paint_run_mode(self):
        auto = self.run_mode.get() == 'auto'
        self.manual_btn.set_kind('seg_off' if auto else 'seg_on')
        self.auto_btn.set_kind('seg_on' if auto else 'seg_off')

    def _set_run_mode(self, mode):
        self.run_mode.set(mode)
        self._paint_run_mode()
        self._save_cfg()
        if mode == 'auto':
            self.set_status('AUTOMATIC: paste = clean + split if long + generate with the current '
                            'voice.')
        else:
            self.set_status('MANUAL: you drive. Paste, clean and generate yourself.')

    def auto_paste(self):
        """Paste -> full clean -> (split if long) -> generate, using the voice already picked."""
        txt = self._clean_clip(force=True)
        if not txt:
            return
        self._sync_part_text()
        limit = max(50, int(self.cfg.get('split_words', 1200)))
        if len(txt.split()) > limit:
            pieces = split_parts(txt, limit, bool(self.cfg.get('split_chapters', True)))
        else:
            pieces = [txt]
        if not pieces:
            return
        if len(pieces) > 1 and self.mode == 'single':
            self.mode = 'parts'
            self._apply_mode()
        created = []
        if self._blank_selected():
            cur = self.sel
            self._set_editor_text(pieces[0])
            created.append(cur)
            rest = pieces[1:]
            at = self.parts.index(cur) + 1
        else:
            rest = pieces
            at = self.parts.index(self.sel) + 1 if self.sel in self.parts else len(self.parts)
        for k, t in enumerate(rest):
            created.append(self._new_part(t, select=not created, index=at + k))
        self._renumber()
        queued = sum(1 for p in created if self.generate_part(p, quiet=True))
        self.set_status(f'Auto: cleaned and queued {queued} part{"s" if queued != 1 else ""}.')
        self._save_session_soon()

    def paste_cursor(self):
        txt = self._clean_clip()
        if not txt:
            return
        self.text.edit_separator()
        try:
            self.text.delete('sel.first', 'sel.last')
        except tk.TclError:
            pass
        self.text.insert('insert', txt)
        self.text.edit_separator()
        self.text.see('insert')
        self._sync_part_text()
        if self.sel:
            self._refresh_row(self.sel)
        self._update_stats()
        self._save_session_soon()

    def paste_replace(self):
        txt = self._clean_clip()
        if txt:
            self._set_editor_text(txt)

    def paste_new_part(self):
        txt = self._clean_clip()
        if not txt:
            return
        if self._blank_selected():
            self._set_editor_text(txt)
        else:
            i = self.parts.index(self.sel) + 1 if self.sel in self.parts else None
            self._new_part(txt, index=i)
        self._save_session_soon()

    def paste_split(self):
        txt = self._clean_clip()
        if txt:
            self._open_split(txt, replace_current=False)

    def load_txt(self):
        txt = self._read_txt()
        if txt:
            self._set_editor_text(txt)

    def load_txt_split(self):
        txt = self._read_txt()
        if txt:
            self._open_split(txt, replace_current=False)

    def _read_txt(self):
        path = filedialog.askopenfilename(parent=self, title='Open text file',
                                          filetypes=[('Text', '*.txt *.md'), ('All', '*.*')])
        if not path:
            return ''
        raw = None
        for enc in ('utf-8-sig', 'utf-16', 'cp1252'):
            try:
                raw = Path(path).read_text(encoding=enc)
                break
            except Exception:
                continue
        if raw is None:
            messagebox.showerror('Open file', 'Could not read that file.')
            return ''
        rep = {}
        txt = clean_text(raw, self.clean_opts, finish=False, report=rep,
                         repl=self.cfg.get('replacements', ''))
        self.set_status(f'Loaded {Path(path).name}. ' + report_text(rep))
        return txt

    def _select_all(self, event=None):
        self.text.tag_add('sel', '1.0', 'end-1c')
        return 'break'

    def _context_menu(self, event):
        self.text.focus_set()
        self.ctx.tk_popup(event.x_root, event.y_root)

    def _update_stats(self):
        t = self.text.get('1.0', 'end-1c').strip()
        words = len(re.findall(r'\S+', t))
        secs = estimate_seconds(t)
        self.stats_lbl.configure(
            text=f'{len(t):,} chars   {words:,} words   about {fmt_time(secs)} of audio')
        self._totals_soon()

    def clean_box(self):
        raw = self.text.get('1.0', 'end-1c')
        if not raw.strip():
            return
        rep = {}
        txt = clean_text(raw, self.clean_opts, report=rep,
                         repl=self.cfg.get('replacements', ''))
        self._set_editor_text(txt)
        self.set_status(report_text(rep) + '  (Ctrl+Z undoes it)')

    def _clear(self):
        self._set_editor_text('')
        self.text.focus_set()

    # ---------- dialogs ----------
    def _dialog(self, title, width=560):
        top = ctk.CTkToplevel(self)
        top.title(title)
        top.configure(fg_color=C['bg'])
        top.transient(self)
        top.resizable(False, False)
        body = mk_flat(top)
        body.pack(fill='both', expand=True, padx=22, pady=20)
        self.update_idletasks()
        x = self.winfo_rootx() + max(20, (self.winfo_width() - width) // 2)
        top.geometry(f'+{x}+{self.winfo_rooty() + 90}')
        top.after(60, lambda: (top.winfo_exists() and (top.lift(), top.focus_force())))
        return top, body

    def open_clean_options(self):
        top, body = self._dialog('Cleaning options')
        mk_label(body, 'Emoji, symbols and pictographs are always removed.', 'small', 'muted',
                 anchor='w').pack(anchor='w', pady=(0, 12))
        vars_ = {}
        cur = self.clean_opts
        for key, label in CLEAN_LABELS:
            v = tk.BooleanVar(value=cur.get(key, True))
            vars_[key] = v
            mk_check(body, label, v).pack(anchor='w', pady=4)

        def save():
            self.cfg['clean'] = {k: v.get() for k, v in vars_.items()}
            self._save_cfg()
            top.destroy()

        def reset():
            for k, v in vars_.items():
                v.set(CLEAN_DEFAULTS[k])
        row = mk_flat(body)
        row.pack(fill='x', pady=(18, 0))
        FxButton(row, 'Reset', reset, height=32).pack(side='left')
        FxButton(row, 'Save', save, kind='accent', height=32, font=FONTS['bold']).pack(side='right')
        FxButton(row, 'Cancel', top.destroy, height=32).pack(side='right', padx=8)

    def open_replacements(self):
        top, body = self._dialog('Pronunciation / replacements', 520)
        mk_label(body, (
            'One per line:  word => how it should be said\n'
            'Examples:   Nairobi => Nye-robi      GPU => G P U      Mt. => Mount\n'
            'Whole words, any capitalisation. Applied every time text is cleaned.'),
            'small', 'muted', anchor='w', justify='left').pack(anchor='w', pady=(0, 10))
        t = ctk.CTkTextbox(body, width=500, height=240, font=self.f_mono, corner_radius=10,
                           border_width=1, border_color=C['border'], fg_color=C['text_bg'],
                           text_color=C['fg'], undo=True, padx=10, pady=8)
        t.pack()
        t.insert('1.0', self.cfg.get('replacements', ''))

        def save():
            self.cfg['replacements'] = t.get('1.0', 'end-1c')
            self._save_cfg()
            top.destroy()
        row = mk_flat(body)
        row.pack(fill='x', pady=(14, 0))
        FxButton(row, 'Save', save, kind='accent', height=32, font=FONTS['bold']).pack(side='right')
        FxButton(row, 'Cancel', top.destroy, height=32).pack(side='right', padx=8)

    def split_current(self):
        txt = self.text.get('1.0', 'end-1c').strip()
        if not txt:
            self.set_status('Nothing to split.')
            return
        self._open_split(clean_text(txt, self.clean_opts, finish=False,
                                    repl=self.cfg.get('replacements', '')), replace_current=True)

    def _open_split(self, text, replace_current):
        top, body = self._dialog('Split into parts', 520)
        total = len(text.split())
        mk_label(body, f'{total:,} words  (about {fmt_time(estimate_seconds(text))} of audio)',
                 'h', anchor='w').pack(anchor='w')
        row = mk_flat(body)
        row.pack(fill='x', pady=(14, 6))
        mk_label(row, 'Words per part', 'ui', 'muted').pack(side='left')
        words = tk.IntVar(value=int(self.cfg.get('split_words', 1200)))

        def nudge(d):
            try:
                words.set(max(100, min(20000, int(words.get()) + d)))
            except (tk.TclError, ValueError):
                words.set(1200)
        FxButton(row, '-', lambda: nudge(-100), width=32, height=30, padx=0).pack(
            side='left', padx=(14, 4))
        mk_entry(row, words, 84, justify='center').pack(side='left')
        FxButton(row, '+', lambda: nudge(100), width=32, height=30, padx=0).pack(
            side='left', padx=(4, 0))
        chapters = tk.BooleanVar(value=bool(self.cfg.get('split_chapters', True)))
        mk_check(body, 'Start a new part at "Chapter / Part / Prologue ..." headings',
                 chapters).pack(anchor='w', pady=6)
        gen_now = tk.BooleanVar(value=False)
        mk_check(body, 'Generate all parts right away', gen_now).pack(anchor='w', pady=6)
        info = mk_label(body, '', 'small', 'muted', anchor='w', height=18)
        info.pack(anchor='w', pady=(8, 0))

        def preview(*_):
            try:
                n = len(split_parts(text, max(50, words.get()), chapters.get()))
                info.configure(text=f'Will make {n} part{"s" if n != 1 else ""}.')
            except tk.TclError:
                pass
        words.trace_add('write', preview)
        chapters.trace_add('write', preview)
        preview()

        def go():
            try:
                w = max(50, int(words.get()))
            except tk.TclError:
                return
            pieces = split_parts(text, w, chapters.get())
            self.cfg['split_words'], self.cfg['split_chapters'] = w, chapters.get()
            top.destroy()
            self._apply_split(pieces, replace_current, gen_now.get())
        r2 = mk_flat(body)
        r2.pack(fill='x', pady=(18, 0))
        FxButton(r2, 'Split', go, kind='accent', height=32, font=FONTS['bold']).pack(side='right')
        FxButton(r2, 'Cancel', top.destroy, height=32).pack(side='right', padx=8)

    def _apply_split(self, pieces, replace_current, gen_now):
        if not pieces:
            return
        self._sync_part_text()
        if self.mode == 'single':
            self.mode = 'parts'
            self._apply_mode()
        cur = self.sel
        created = []
        if cur is not None and (replace_current or not cur.text.strip()):
            self._set_editor_text(pieces[0])
            created.append(cur)
            rest = pieces[1:]
            at = self.parts.index(cur) + 1
        else:
            rest = pieces
            at = self.parts.index(cur) + 1 if cur in self.parts else len(self.parts)
        for k, txt in enumerate(rest):
            created.append(self._new_part(txt, select=False, index=at + k))
        self._renumber()
        self.set_status(f'Split into {len(pieces)} parts.')
        self._save_session_soon()
        if gen_now:
            for p in created:
                self.generate_part(p)

    def _show_shortcuts(self):
        messagebox.showinfo('Keyboard shortcuts', (
            'Ctrl+Enter           Generate this part\n'
            'Ctrl+Shift+Enter     Generate all parts\n'
            'Ctrl+V               Paste clean at cursor\n'
            'Ctrl+Shift+V         Replace everything with clipboard\n'
            'Ctrl+N               Paste clipboard as a new part\n'
            'Ctrl+Space           Play / pause\n'
            'Alt+Left / Right     Back / forward 5 seconds\n'
            'Alt+Shift+Left/Right Back / forward 10 seconds\n'
            'Ctrl+click in text   Jump playback to that sentence\n'
            'Ctrl+Z               Undo (also undoes Clean)\n'
            'Ctrl+F               Find and replace\n'
            'Ctrl + / - / 0       Bigger / smaller / reset text (or Ctrl+wheel)\n'
            'Alt+Up / Down        Move the selected parts up / down\n'
            'Alt+PageUp / Down    Open previous / next part\n'
            'In the parts list:   Ctrl+A select all, Del delete, right-click for more'))

    # ---------- keys ----------
    def _bind_keys(self):
        self.bind_all('<Control-Return>', lambda e: (self.generate_selected(), 'break')[1])
        self.bind_all('<Control-Shift-Return>', lambda e: (self.generate_all(), 'break')[1])
        self.bind_all('<Control-Shift-V>', lambda e: (self.paste_replace(), 'break')[1])
        self.bind_all('<Control-Shift-v>', lambda e: (self.paste_replace(), 'break')[1])
        self.bind_all('<Control-n>', lambda e: (self.paste_new_part(), 'break')[1])
        self.bind_all('<Control-space>', lambda e: (self.toggle_play(), 'break')[1])
        self.bind_all('<Alt-Left>', lambda e: (self.skip(-5), 'break')[1])
        self.bind_all('<Alt-Right>', lambda e: (self.skip(5), 'break')[1])
        self.bind_all('<Alt-Shift-Left>', lambda e: (self.skip(-10), 'break')[1])
        self.bind_all('<Alt-Shift-Right>', lambda e: (self.skip(10), 'break')[1])
        self.bind_all('<Control-f>', lambda e: (self.open_find(), 'break')[1])
        self.bind_all('<Control-equal>', lambda e: (self.zoom_text(1), 'break')[1])
        self.bind_all('<Control-plus>', lambda e: (self.zoom_text(1), 'break')[1])
        self.bind_all('<Control-minus>', lambda e: (self.zoom_text(-1), 'break')[1])
        self.bind_all('<Control-0>', lambda e: (self.zoom_text(0), 'break')[1])
        self.bind_all('<Alt-Up>', lambda e: (self.move_parts(-1), 'break')[1])
        self.bind_all('<Alt-Down>', lambda e: (self.move_parts(1), 'break')[1])
        self.bind_all('<Alt-Prior>', lambda e: (self.step_edit(-1), 'break')[1])
        self.bind_all('<Alt-Next>', lambda e: (self.step_edit(1), 'break')[1])

    # ---------- session ----------
    def _save_session_soon(self):
        if self._save_after:
            self.after_cancel(self._save_after)
        self._save_after = self.after(1500, self._save_session)

    def _save_session(self, force=False):
        self._save_after = None
        if not self.remember.get() and not force:
            return
        if not self.remember.get():
            return
        try:
            data = {'parts': [{'text': p.text, 'audio': str(p.audio) if p.audio else '',
                               'number': p.number, 'duration': p.duration}
                              for p in self.parts],
                    'selected': self.parts.index(self.sel) if self.sel in self.parts else 0}
            SESSION_FILE.write_text(json.dumps(data), encoding='utf-8')
        except Exception:
            pass

    def _load_session(self):
        data = {}
        if self.remember.get():
            try:
                data = json.loads(SESSION_FILE.read_text(encoding='utf-8'))
            except Exception:
                data = {}
        for d in data.get('parts', []):
            p = self._new_part(d.get('text', ''), select=False)
            p.number = d.get('number')
            a = d.get('audio')
            if a and Path(a).exists():
                p.audio, p.state, p.duration = Path(a), 'done', float(d.get('duration') or 0)
            self._refresh_row(p)
        if not self.parts:
            self._new_part('', select=False)
        i = min(int(data.get('selected', 0)), len(self.parts) - 1)
        self.select_part(self.parts[i])
        self._update_counts()

    def _forget_session(self):
        try:
            SESSION_FILE.unlink(missing_ok=True)
        except Exception:
            pass
        self.set_status('Saved parts forgotten (audio files are untouched).')

    # ---------- generate ----------
    def _prepare(self, text):
        return clean_text(text, self.clean_opts, repl=self.cfg.get('replacements', ''))

    def generate_selected(self):
        if self.sel:
            self.generate_part(self.sel)

    def generate_all(self):
        self._sync_part_text()
        n = 0
        for p in list(self.parts):
            if p.text.strip() and p.state not in ('queued', 'generating'):
                if self.generate_part(p, quiet=True):
                    n += 1
        self.set_status(f'Queued {n} part{"s" if n != 1 else ""}.')

    def generate_part(self, part, quiet=False):
        if part is self.sel:
            self._sync_part_text()
        if part.state in ('queued', 'generating'):
            return False
        text = self._prepare(part.text)
        if not text:
            if not quiet:
                self.set_status('Nothing to generate. Paste some text first.')
            return False
        part.text = text
        if part is self.sel:
            self._set_editor_text(text)
        job = Job(part, text, self.voice_id(), round(self.speed.get(), 2),
                  bool(self.mp3.get() and self.ffmpeg))
        part.job, part.state, part.progress, part.error = job, 'queued', 0.0, ''
        if self.pending == 0:
            self._batch_total = self._batch_done = 0
        self._batch_total += 1
        self.pending += 1
        self.jobs_q.put(job)
        self._refresh_row(part)
        self._update_progress_ui()
        self._update_counts()
        self._save_cfg()
        if not quiet:
            self.set_status('Queued.')
        if self.mode == 'single' and part is self.sel:
            self._sync_part_text()
            self._new_part('', index=self.parts.index(part) + 1)
            self.text.focus_set()
        return True

    def cancel_part(self, part):
        if part.job and part.state in ('queued', 'generating'):
            part.job.cancel.set()
            if part.state == 'queued':
                part.state = 'idle'
                self._refresh_row(part)
                self._update_progress_ui()

    def cancel_selected(self):
        if self.sel:
            self.cancel_part(self.sel)

    def cancel_all(self):
        if self.pending > 1 and not messagebox.askyesno(
                'Cancel all', f'Cancel {self.pending} queued/running jobs?', parent=self):
            return
        for p in self.parts:
            self.cancel_part(p)
        self.set_status('Cancelled the queue.')

    def _update_progress_ui(self):
        p = self.sel
        if not p:
            return
        if p.state == 'generating':
            self.pbar.configure(value=p.progress * 100)
            self.prog_lbl.configure(text=f'{int(p.progress * 100)}%   {p.eta}')
        elif p.state == 'queued':
            self.pbar.configure(value=0)
            self.prog_lbl.configure(text='Waiting in queue ...')
        elif p.state == 'done':
            self.pbar.configure(value=100)
            self.prog_lbl.configure(text=f'Done  {fmt_time(p.duration)} of audio')
        elif p.state == 'error':
            self.pbar.configure(value=0)
            self.prog_lbl.configure(text='Failed. ' + (p.error.splitlines() or [''])[0][:40])
        else:
            self.pbar.configure(value=0)
            self.prog_lbl.configure(text='')
        self._update_part_label()

    # ---------- worker ----------
    def _worker(self):
        while True:
            job = self.jobs_q.get()
            part = job.part
            try:
                if job.cancel.is_set():
                    continue
                self._run_job(job)
            except Cancelled:
                part.state = 'idle'
                self.set_status('Cancelled.')
            except Exception as e:
                part.state, part.error = 'error', str(e) or repr(e)
                self.set_status('Generation failed (double-click the part for details).')
            finally:
                def fin(part=part):
                    self.pending = max(0, self.pending - 1)
                    self._batch_done += 1
                    self._refresh_row(part)
                    if part is self.sel:
                        self._update_progress_ui()
                    self._update_counts()
                self.ui(fin)

    def _pick_number(self, part):
        n = part.number
        if n:
            pref = f'{n:03d}.'
            try:
                clash = any(p.name.startswith(pref) and p != part.audio
                            for p in self.out_dir.iterdir())
            except OSError:
                clash = False
            if not clash:
                return n
        return next_number(self.out_dir)

    def _run_job(self, job):
        part = job.part
        be = self.backend
        if not be.ready.is_set():
            self.set_status('Waiting for the engine ...')
            while not be.ready.wait(0.4):
                if job.cancel.is_set():
                    raise Cancelled()
        part.state, part.progress, part.eta = 'generating', 0.0, ''
        self.ui(lambda: (self._refresh_row(part), self._update_progress_ui()))
        t0 = time.time()
        chunks = chunk_text(job.text, be.max_chars)
        if not chunks:
            raise RuntimeError('No speakable text found.')
        total = sum(len(c.text) for c in chunks)
        pcm, mp, t, sr, done = [], [], 0.0, None, 0
        for i, c in enumerate(chunks):
            if job.cancel.is_set():
                raise Cancelled()
            if not re.search(r'\w', c.text):
                done += len(c.text)
                continue
            self.set_status(f'Generating part ... sentence {i + 1} of {len(chunks)}')
            data, sr_i = be.synth(c.text, job.voice, job.speed)
            if sr is None:
                sr = sr_i
            dur = len(data) / 2 / sr
            last = i == len(chunks) - 1
            gap = 0.35 if last else (be.gap_para if c.para_end else be.gap_sentence)
            pcm.append(data)
            pcm.append(b'\x00\x00' * int(sr * gap))
            mp.append((t, t + dur + gap, c.a, c.b))
            t += dur + gap
            done += len(c.text)
            frac = done / total
            elapsed = time.time() - t0
            eta = elapsed * (1 - frac) / frac if frac > 0 else 0
            part.progress = frac
            part.eta = f'about {fmt_time(eta)} left' if frac < 1 else ''
            self.ui(lambda p=part: (self._refresh_row(p),
                                    self._update_progress_ui() if p is self.sel else None))
        if job.cancel.is_set():
            raise Cancelled()
        if sr is None:
            raise RuntimeError('No speakable text found.')
        audio = b''.join(pcm)
        self.out_dir.mkdir(parents=True, exist_ok=True)
        num = self._pick_number(part)
        stem = f'{num:03d}.{be.short(job.voice)}.{datetime.now():%Y-%m-%d}.{job.slug}'
        wav = self.out_dir / f'{stem}.wav'
        write_wav(wav, audio, sr)
        final, note = wav, ''
        if job.mp3:
            self.set_status('Encoding MP3 ...')
            mp3 = wav.with_suffix('.mp3')
            try:
                subprocess.run([self.ffmpeg, '-y', '-loglevel', 'error', '-i', str(wav),
                                '-codec:a', 'libmp3lame', '-qscale:a', '4', str(mp3)],
                               check=True, creationflags=NO_WINDOW)
                wav.unlink(missing_ok=True)
                final = mp3
            except Exception:
                note = ' (MP3 failed, kept WAV)'
        old = part.audio
        if (self.replace_old.get() and old and Path(old).exists() and Path(old) != final
                and Path(old).parent == self.out_dir):
            try:
                Path(old).unlink()
            except OSError:
                pass
        part.audio, part.number, part.duration = final, num, len(audio) / 2 / sr
        part.map, part.map_text = mp, job.text
        part.starts = [m[0] for m in mp]
        part.state, part.progress = 'done', 1.0
        self.set_status(f'Saved {final.name}{note}')

        def after():
            be.after_job()
            if self.mode == 'single' and self.player.state == 'stopped' and not self._loading_audio:
                self._play_part(part, autoplay=False)
            self._save_session_soon()
        self.ui(after)

    # ---------- player ----------
    def _play_part(self, part, start=0.0, autoplay=True):
        if not part.audio or not Path(part.audio).exists():
            self.set_status('This part has no audio yet. Generate it first.')
            return
        path = str(part.audio)
        if self.player.path == path and self.player.loaded:
            self._after_load(part, None, None, start, autoplay)
            return
        self._loading_audio = True
        self.set_status('Loading audio ...')

        def work():
            try:
                pcm, sr = load_pcm_file(path, self.ffmpeg)
                self.ui(lambda: self._after_load(part, pcm, sr, start, autoplay))
            except Exception as e:
                err = str(e)
                self._loading_audio = False
                self.ui(lambda: messagebox.showerror('Audio', err[-800:]))
        threading.Thread(target=work, daemon=True).start()

    def _after_load(self, part, pcm, sr, start, autoplay):
        self._loading_audio = False
        try:
            if pcm is not None:
                self.player.load(pcm, sr, part.audio)
            self.player_part = part
            self._hl_idx = None
            self.now_lbl.configure(text=f'Part {self.parts.index(part) + 1 if part in self.parts else "?"}'
                                        f'   {Path(part.audio).name}')
            self.dur_lbl.configure(text=fmt_time(self.player.duration))
            self.seek.configure(to=max(1.0, self.player.duration))
            if autoplay:
                self.player.play(start)
            else:
                self.player.seek(start)
            self.set_status('Playing.' if autoplay else 'Loaded. Press Play.')
        except Exception as e:
            messagebox.showerror('Audio', f'Could not start playback.\n\n{e}\n\n'
                                          'Is pygame installed in this environment?')

    def listen_selected(self):
        if not self.sel:
            return
        if self.sel.state == 'error':
            self.part_error_dialog()
        else:
            self._play_part(self.sel)

    def toggle_play(self):
        if self.player.loaded:
            self.player.toggle()
        elif self.sel:
            self._play_part(self.sel)

    def stop_play(self):
        self.player.stop()
        self._clear_reading()

    def skip(self, delta):
        if self.player.loaded:
            self.player.skip(delta)
        elif self.sel and self.sel.audio:
            self._play_part(self.sel, autoplay=False)

    def step_part(self, d):
        if not self.parts:
            return
        cur = self.player_part if self.player_part in self.parts else self.sel
        i = self.parts.index(cur)
        j = i + d
        while 0 <= j < len(self.parts):
            if self.parts[j].audio:
                self.select_part(self.parts[j])
                self._play_part(self.parts[j])
                return
            j += d
        self.set_status('No more generated parts that way.')

    def _seek_cmd(self, value):
        self._dragging = True
        self.time_lbl.configure(text=fmt_time(value))

    def _seek_release(self, event=None):
        if not self._dragging:
            return
        self._dragging = False
        if self.player.loaded:
            self.player.seek(float(self.seek_var.get()))

    def _ctrl_click(self, event):
        part = self.sel
        if not part or not part.map_valid:
            return None
        off = self._offset(self.text.index(f'@{event.x},{event.y}'))
        k = 0
        for n, (t0, t1, a, b) in enumerate(part.map):
            if a <= off:
                k = n
        t = part.map[k][0]
        if self.player_part is part and self.player.loaded:
            self.player.seek(t)
            if self.player.state != 'playing':
                self.player.play(t)
        else:
            self._play_part(part, start=t)
        return 'break'

    def _clear_reading(self):
        self.text.tag_remove('reading', '1.0', 'end')
        self._hl_idx = None

    def _tick(self):
        pl = self.player
        try:
            if pl.loaded:
                pos = pl.position()
                if not self._dragging:
                    self.seek_var.set(pos)
                    self.time_lbl.configure(text=fmt_time(pos))
                want = 'Pause' if pl.state == 'playing' else 'Play'
                if self.play_btn.cget('text') != want:
                    self.play_btn.configure(text=want)
                if pl.poll_ended():
                    self._on_play_end()
                self._update_reading(pos)
            elif self.play_btn.cget('text') != 'Play':
                self.play_btn.configure(text='Play')
        finally:
            self.after(200, self._tick)

    def _update_reading(self, pos):
        part = self.player_part
        if (not self.follow.get() or part is None or part is not self.sel
                or self.player.state == 'stopped' or not part.map_valid):
            if self._hl_idx is not None:
                self._clear_reading()
            return
        k = max(0, bisect.bisect_right(part.starts, pos) - 1)
        if k != self._hl_idx:
            self._hl_idx = k
            a, b = part.map[k][2], part.map[k][3]
            self.text.tag_remove('reading', '1.0', 'end')
            self.text.tag_add('reading', f'1.0+{a}c', f'1.0+{b}c')
            self.text.see(f'1.0+{a}c')

    def _on_play_end(self):
        self.seek_var.set(0)
        self.time_lbl.configure(text='00:00')
        self._clear_reading()
        if self.autonext.get() and self.player_part in self.parts:
            i = self.parts.index(self.player_part)
            for p in self.parts[i + 1:]:
                if p.audio:
                    self.select_part(p)
                    self._play_part(p)
                    return
        self.set_status('Finished.')

    # ---------- thread-safe helpers ----------
    def ui(self, fn):
        self.ui_q.put(fn)

    def set_status(self, msg):
        self.ui(lambda: self.status.set(msg))

    def _pump(self):
        try:
            while True:
                self.ui_q.get_nowait()()
        except queue.Empty:
            pass
        except Exception:
            traceback.print_exc()
        self.after(80, self._pump)

    # ---------- misc ----------
    def _open_output(self):
        self.out_dir.mkdir(parents=True, exist_ok=True)
        try:
            os.startfile(self.out_dir)
        except AttributeError:
            subprocess.Popen(['xdg-open', str(self.out_dir)])

    def _change_output(self):
        d = filedialog.askdirectory(parent=self, title='Output folder',
                                    initialdir=str(self.out_dir))
        if d:
            self.out_dir = Path(d)
            self._save_cfg()
            self.set_status(f'Output folder: {d}')

    def part_error_dialog(self):
        p = self.sel
        if p and p.state == 'error':
            messagebox.showerror('Generation failed', p.error[-1500:])

# ============================================================
#  PHONON BACKEND
#  Phonon-31M English (Gradium, Apache 2.0) through Hugging Face
#  Transformers + PyTorch on the CPU.  Every name below was read
#  out of the upstream sources:
#    transformers  models/gradium_phonon_tts + models/pocket_tts
#    gradium-ai/xn-ptts  (voice catalog format, duration_delta)
# ============================================================
MODEL_REPO = 'gradium/phonon-31m-en'
MIMI_REPO = 'gradium/phonon-mimi'          # the audio decoder processor_config.json points to
VOICES_REPO = 'gradium/phonon-voices'      # catalog: voices.jsonl + voices/<id>.safetensors
CACHE_DIR = ROOT / 'hf_cache'              # everything downloaded lives next to the script
READY_FLAG = CACHE_DIR / 'phonon_ready.txt'
TRANSFORMERS_ZIP = 'transformers @ https://github.com/huggingface/transformers/archive/refs/heads/main.zip'

# The 31m repo also holds two GGUF files for the Rust runtime; we do not need them.
MODEL_PATTERNS = ['config.json', 'generation_config.json', 'model.safetensors',
                  'processor_config.json', 'chat_template.jinja', 'tokenizer*',
                  'default-voice.safetensors']
MIMI_PATTERNS = ['*.json', '*.safetensors', '*.jinja', '*.txt', '*.model']

MISSING_MSG = ('The Phonon model files are not downloaded yet.\n\n'
               'Close this app and double-click  phonon_pro.bat  once. It downloads them '
               'into the hf_cache folder next to this script. After that, use phonon_pro.vbs.')

# The packages the .bat installs (the app never installs anything itself).
PIP_NAMES = 'numpy soundfile pygame safetensors huggingface_hub torch customtkinter'

SAMPLE_RATE_FALLBACK = 24000
PAD_MS = 150            # silence returned for text with nothing speakable
PIECE_GAP = 0.12        # seconds between the sub-pieces of one GUI chunk
BENCH_TEXT = ("The quick brown fox jumps over the lazy dog. This sentence is here to "
              "measure how fast the model can speak on this exact machine, right now.")

torch = None
np = None
load_file = None
AutoProcessor = None
PhononModel = None


def _prepare_env(offline):
    """HF reads these when it is imported, so call this before importing it."""
    os.environ['HF_HUB_CACHE'] = str(CACHE_DIR)
    os.environ['HF_HUB_DISABLE_SYMLINKS_WARNING'] = '1'
    os.environ['HF_HUB_DISABLE_TELEMETRY'] = '1'
    if offline:
        os.environ['HF_HUB_OFFLINE'] = '1'
        os.environ['TRANSFORMERS_OFFLINE'] = '1'
    else:
        os.environ.pop('HF_HUB_OFFLINE', None)
        os.environ.pop('TRANSFORMERS_OFFLINE', None)


def import_runtime():
    global torch, np, load_file, AutoProcessor, PhononModel
    if torch is None:
        import numpy as _np
        import torch as _torch
        from safetensors.torch import load_file as _load_file
        try:
            from transformers import AutoProcessor as _AP
            from transformers import GradiumPhononTTSForConditionalGeneration as _PM
        except ImportError as e:
            raise RuntimeError(
                'The installed "transformers" is too old for Phonon (it needs the GitHub main '
                'version). Double-click phonon_pro.bat to fix it.\n\n' + str(e))
        np, torch, load_file, AutoProcessor, PhononModel = _np, _torch, _load_file, _AP, _PM


# ---------------- voice catalog ----------------
def read_catalog(path):
    """voices.jsonl: one JSON object per line: name, filename and (optionally) voice_id,
    language, locale, description  (format taken from ptts/src/voice_catalog.rs)."""
    out = []
    for line in Path(path).read_text(encoding='utf-8').splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if not isinstance(d, dict):
            continue
        vid = d.get('voice_id')
        fn = d.get('filename') or (f'voices/{vid}.safetensors' if vid else None)
        name = d.get('name') or vid
        if not fn or not name:
            continue
        out.append(dict(name=str(name), filename=str(fn), voice_id=str(vid or ''),
                        language=str(d.get('language') or ''), locale=str(d.get('locale') or ''),
                        description=str(d.get('description') or '').strip()))
    return out


def english_voices(entries):
    """This checkpoint is English only. If the catalog carries no language info at all,
    keep everything rather than show an empty list."""
    en = [e for e in entries
          if e['language'].lower().startswith('en') or e['locale'].lower().startswith('en')]
    return en or entries


_LAST_ERR = ''


def _local_file(repo, filename):
    """Path of a cached file, or None. Never touches the network."""
    global _LAST_ERR
    try:
        from huggingface_hub import hf_hub_download
        return hf_hub_download(repo, filename, cache_dir=str(CACHE_DIR), local_files_only=True)
    except Exception as e:
        _LAST_ERR = f'{repo}/{filename}: {type(e).__name__}: {str(e)[:200]}'
        return None


def local_voice_table():
    """[(key, label, path)] for every English catalog voice that is on disk, plus the
    checkpoint's own default voice first."""
    rows = []
    d = _local_file(MODEL_REPO, 'default-voice.safetensors')
    if d:
        rows.append(('Default', 'Default   -   checkpoint voice', d))
    cat = _local_file(VOICES_REPO, 'voices.jsonl')
    if cat:
        used = {'Default'}
        entries = sorted(english_voices(read_catalog(cat)), key=lambda e: e['name'].lower())
        for e in entries:
            p = _local_file(VOICES_REPO, e['filename'])
            if not p:
                continue
            key = re.sub(r'[^\w\-]', '', e['name']) or e['voice_id'] or 'voice'
            if key in used:
                key = f"{key}-{(e['voice_id'] or 'x')[:4]}"
            used.add(key)
            label = f"{e['name']}   -   {e['locale'] or e['language'] or 'en'}"
            if e['description'] and len(e['description']) <= 40:
                label += f", {e['description']}"
            rows.append((key, label, p))
    return rows


def check_files():
    """(ok, reason). The reason goes into the error dialog so a failure explains itself.
    The model/decoder files themselves are checked by the real load, which reports its own errors."""
    if not READY_FLAG.exists():
        return False, f'flag file not found: {READY_FLAG}'
    try:
        cat = _local_file(VOICES_REPO, 'voices.jsonl')
        if not cat:
            return False, f'voices.jsonl not found in {CACHE_DIR}  ({_LAST_ERR})'
        n = len(english_voices(read_catalog(cat)))
        if not local_voice_table():
            return False, f'{n} English voices in the catalog, 0 found on disk  ({_LAST_ERR})'
    except Exception as e:
        return False, f'{type(e).__name__}: {e}'
    return True, ''


def files_ready():
    return check_files()[0]


def download_models():
    """python phonon_studio.py --download   (run by the .bat, needs internet)."""
    _prepare_env(offline=False)
    try:
        from huggingface_hub import snapshot_download, hf_hub_download
    except ImportError as e:
        print('[X] huggingface_hub is not installed:', e)
        return 1
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    try:
        print(f'[*] Downloading {MODEL_REPO} (about 103 MB) ...')
        snapshot_download(MODEL_REPO, cache_dir=str(CACHE_DIR), allow_patterns=MODEL_PATTERNS)
        print(f'[*] Downloading {MIMI_REPO} (audio decoder) ...')
        snapshot_download(MIMI_REPO, cache_dir=str(CACHE_DIR), allow_patterns=MIMI_PATTERNS)
        print(f'[*] Downloading the voice list from {VOICES_REPO} ...')
        cat = hf_hub_download(VOICES_REPO, 'voices.jsonl', cache_dir=str(CACHE_DIR))
        entries = english_voices(read_catalog(cat))
        ok = 0
        for i, e in enumerate(entries, 1):
            print(f'    voice {i}/{len(entries)}: {e["name"]}')
            try:
                hf_hub_download(VOICES_REPO, e['filename'], cache_dir=str(CACHE_DIR))
                ok += 1
            except Exception as ex:
                print(f'    [!] skipped {e["name"]}: {ex}')
        if ok == 0:
            print('[X] No voice could be downloaded.')
            return 1
    except Exception as e:
        print(f'[X] Download failed: {e}')
        return 1
    READY_FLAG.write_text('ok\n', encoding='ascii')
    print('[*] All model files are in:', CACHE_DIR)
    return 0


# ---------------- text prep (the model does not read numbers or symbols) ----------------
_ONES = ('zero one two three four five six seven eight nine ten eleven twelve thirteen '
         'fourteen fifteen sixteen seventeen eighteen nineteen').split()
_TENS = 'zero ten twenty thirty forty fifty sixty seventy eighty ninety'.split()
_SCALES = ((10 ** 12, 'trillion'), (10 ** 9, 'billion'), (10 ** 6, 'million'), (10 ** 3, 'thousand'))
_ORD_IRREG = {'one': 'first', 'two': 'second', 'three': 'third', 'five': 'fifth',
              'eight': 'eighth', 'nine': 'ninth', 'twelve': 'twelfth'}
_CURRENCY = {'$': ('dollar', 'dollars', 'cent', 'cents'), '€': ('euro', 'euros', 'cent', 'cents'),
             '£': ('pound', 'pounds', 'penny', 'pence')}


def _int_words(n):
    if n < 0:
        return 'minus ' + _int_words(-n)
    if n < 20:
        return _ONES[n]
    if n < 100:
        t, o = divmod(n, 10)
        return _TENS[t] + ('-' + _ONES[o] if o else '')
    if n < 1000:
        h, r = divmod(n, 100)
        return _ONES[h] + ' hundred' + (' ' + _int_words(r) if r else '')
    for val, name in _SCALES:
        if n >= val:
            q, r = divmod(n, val)
            return _int_words(q) + ' ' + name + (' ' + _int_words(r) if r else '')
    return str(n)


def _digits_words(s):
    return ' '.join(_ONES[int(c)] for c in s if c.isdigit())


def _number_words(s):
    """s: digits only (commas already removed)."""
    if len(s) > 15 or (len(s) > 1 and s.startswith('0')):
        return _digits_words(s)
    return _int_words(int(s))


def _year_words(y):
    if 2000 <= y <= 2009:
        return 'two thousand' + (' ' + _ONES[y % 100] if y % 100 else '')
    a, b = divmod(y, 100)
    if b == 0:
        return _int_words(a) + ' hundred'
    return _int_words(a) + ' ' + ('oh ' + _ONES[b] if b < 10 else _int_words(b))


def _ordinal_words(n):
    words = _int_words(n)
    head, sep, last = words.rpartition(' ')
    head2, dash, last2 = last.rpartition('-')
    base = last2
    if base in _ORD_IRREG:
        new = _ORD_IRREG[base]
    elif base.endswith('y'):
        new = base[:-1] + 'ieth'
    else:
        new = base + 'th'
    return head + sep + head2 + dash + new


_COMMA_NUM = r'\d{1,3}(?:,\d{3})+|\d+'
_RE_EMAIL = re.compile(r'\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b')
_RE_URL = re.compile(r'\b(?:https?://)?(?:www\.)?[\w-]+(?:\.[\w-]+)*\.(?:com|org|net|io|ai|co|edu|gov|dev|app)\b(?:/[^\s]*)?',
                     re.I)
_RE_MONEY = re.compile(r'([$€£])\s?(' + _COMMA_NUM + r')(?:\.(\d{1,2}))?'
                       r'(?:\s?(thousand|million|billion|trillion)\b)?', re.I)
_RE_PERCENT = re.compile(r'(?<![\w.])(' + _COMMA_NUM + r')(?:\.(\d+))?\s?%')
_RE_ORDINAL = re.compile(r'(?<![\w.])(\d{1,12})(?:st|nd|rd|th)\b', re.I)
_RE_TIME = re.compile(r'(?<![\w:.])(\d{1,2}):(\d{2})\s?(a\.?m\.?|p\.?m\.?)?(?![\w:])', re.I)
_RE_NUMBER = re.compile(r'(?<![\w.])(-)?(' + _COMMA_NUM + r')(?:\.(\d+))?(?![\w])')
_ABBR = ((re.compile(r'\bMr\.'), 'Mister'), (re.compile(r'\bMrs\.'), 'Missus'),
         (re.compile(r'\bMs\.'), 'Miss'), (re.compile(r'\bDr\.'), 'Doctor'))


def _clean_commas(s):
    return s.replace(',', '')


def _money(m):
    sym, whole, cents, scale = m.group(1), m.group(2), m.group(3), m.group(4)
    one, many, c_one, c_many = _CURRENCY[sym]
    w = _clean_commas(whole)
    if scale:
        return f'{_number_words(w)} {scale.lower()} {many}'
    n = int(w) if len(w) <= 15 else 0
    out = f'{_number_words(w)} {one if n == 1 else many}'
    if cents:
        c = int((cents + '0')[:2])
        if c:
            out += f' and {_int_words(c)} {c_one if c == 1 else c_many}'
    return out


def _percent(m):
    out = _number_words(_clean_commas(m.group(1)))
    if m.group(2):
        out += ' point ' + _digits_words(m.group(2))
    return out + ' percent'


def _time(m):
    h, mi, ap = int(m.group(1)), int(m.group(2)), m.group(3)
    if h > 24 or mi > 59:
        return m.group(0)
    words = _int_words(h)
    if mi == 0:
        words += '' if ap else " o'clock"
    elif mi < 10:
        words += ' oh ' + _ONES[mi]
    else:
        words += ' ' + _int_words(mi)
    if ap:
        words += ' ' + ('A M' if ap.lower().startswith('a') else 'P M')
    return words


def _number(m):
    neg, whole, frac = m.group(1), m.group(2), m.group(3)
    plain = _clean_commas(whole)
    if not frac and not neg and ',' not in whole and len(plain) == 4 and 1100 <= int(plain) <= 2099:
        return _year_words(int(plain))
    out = _number_words(plain)
    if frac:
        out += ' point ' + _digits_words(frac)
    return ('minus ' + out) if neg else out


def normalize_en(text):
    """Spell out what the model cannot read: numbers, money, percents, times, ordinals,
    emails and urls, a few symbols. Everything else is left alone."""
    t = text
    for rx, rep in _ABBR:
        t = rx.sub(rep, t)
    t = _RE_EMAIL.sub(lambda m: m.group(0).replace('@', ' at ').replace('.', ' dot '), t)
    t = _RE_URL.sub(lambda m: re.sub(r'^https?://', '', m.group(0), flags=re.I)
                    .replace('.', ' dot ').replace('/', ' slash '), t)
    t = _RE_MONEY.sub(_money, t)
    t = _RE_PERCENT.sub(_percent, t)
    t = _RE_ORDINAL.sub(lambda m: _ordinal_words(int(m.group(1))), t)
    t = _RE_TIME.sub(_time, t)
    t = _RE_NUMBER.sub(_number, t)
    t = t.replace('°C', ' degrees Celsius').replace('°F', ' degrees Fahrenheit')
    t = t.replace('°', ' degrees ')
    t = re.sub(r'\s&\s', ' and ', t)
    t = re.sub(r'(?<=\w)\s?\+\s?(?=\w)', ' plus ', t)
    t = re.sub(r'(?<=\w)\s?=\s?(?=\w)', ' equals ', t)
    t = re.sub(r'#(?=\d)', 'number ', t)
    t = re.sub(r'@', ' at ', t)
    return re.sub(r'[ \t]+', ' ', t).strip()


def speed_to_delta(speed):
    """The GUI slider is 0.6x .. 1.6x. Phonon has no 'speed', it has the duration_delta
    condition: negative = faster, positive = slower, 0 = default, and small values work
    best (ptts docs). This mapping is approximate, not calibrated."""
    return max(-0.3, min(0.3, (1.0 - float(speed)) * 0.5))


def _hard_split(piece, limit=240):
    """Safety net for a piece with no punctuation at all."""
    out, cur = [], ''
    for w in piece.split(' '):
        if cur and len(cur) + 1 + len(w) > limit:
            out.append(cur)
            cur = w
        else:
            cur = f'{cur} {w}'.strip()
    if cur:
        out.append(cur)
    return out


def pcm16(audio):
    """float audio (any shape) -> mono int16 little-endian bytes, clipped."""
    a = np.nan_to_num(np.asarray(audio, dtype=np.float32).reshape(-1), nan=0.0,
                      posinf=1.0, neginf=-1.0)
    a = np.clip(a, -1.0, 1.0)
    return (a * 32767.0).astype('<i2').tobytes()


@dataclass
class BenchRow:
    threads: int
    ok: bool
    warm_s: float = 0.0
    audio_s: float = 0.0
    rtf: float = 0.0
    error: str = ''


class PhononEngine:
    def __init__(self, status=lambda m: None):
        self.status = status
        self.proc = None
        self.model = None
        self.sample_rate = SAMPLE_RATE_FALLBACK
        self.threads = 1
        self.voices = {}       # key -> (label, path)
        self._voice_cache = {}
        self._lock = threading.Lock()
        self.load_s = 0.0

    # ---- lifecycle ----
    def load(self, threads):
        t0 = time.time()
        self.set_threads(threads)
        self.status('Loading Phonon processor + decoder ...')
        self.proc = AutoProcessor.from_pretrained(MODEL_REPO)
        self.status('Loading Phonon model ...')
        try:
            model = PhononModel.from_pretrained(MODEL_REPO, dtype=torch.float32)
        except TypeError:
            model = PhononModel.from_pretrained(MODEL_REPO, torch_dtype=torch.float32)
        model.eval()
        self.model = model
        self.sample_rate = int(getattr(getattr(self.proc, 'feature_extractor', None),
                                       'sampling_rate', SAMPLE_RATE_FALLBACK)
                               or SAMPLE_RATE_FALLBACK)
        self.voices = {k: (lab, p) for k, lab, p in local_voice_table()}
        if not self.voices:
            raise FileNotFoundError(MISSING_MSG)
        self.load_s = time.time() - t0

    def set_threads(self, n):
        n = max(1, int(n))
        torch.set_num_threads(n)
        self.threads = n

    def voice_list(self):
        return [(k, lab) for k, (lab, _) in self.voices.items()]

    def _voice_tensor(self, key):
        if key not in self.voices:
            key = next(iter(self.voices))
        if key not in self._voice_cache:
            d = load_file(self.voices[key][1])
            t = d['speaker_wavs'] if 'speaker_wavs' in d else next(iter(d.values()))
            if t.ndim == 3:
                t = t[0].T                      # (1, 512, frames) -> (frames, 512), as the docs do
            elif t.ndim == 2 and t.shape[-1] != 512 and t.shape[0] == 512:
                t = t.T
            self._voice_cache[key] = t.float().contiguous()
        return self._voice_cache[key]

    # ---- synthesis ----
    def _one_piece(self, text, voice):
        conv = [{'role': 'user', 'content': [{'type': 'audio'}, {'type': 'text', 'text': text}]}]
        inputs = self.proc.apply_chat_template(
            conv, tokenize=True, return_dict=True, add_generation_prompt=True,
            processor_kwargs={'audio_prompt_latents': [voice]}).to(self.model.device)
        with torch.inference_mode():
            out = self.model.generate(**inputs)
            if isinstance(out, (list, tuple)):          # return_dict_in_generate was off
                wav = self.proc.decode(out[0])
            else:
                wav = self.proc.decode(out.audio_latents, out.audio_latents_mask)
        if isinstance(wav, (list, tuple)):
            wav = wav[0]
        a = wav.detach().float().cpu().numpy()
        if a.ndim > 1 and a.shape[0] > 1:           # stereo / multi-channel -> mono
            a = a.reshape(a.shape[0], -1).mean(axis=0)
        return a.reshape(-1)

    def synth_float(self, text, key, speed=1.0):
        """-> float32 mono numpy array at self.sample_rate. Thread-safe (one at a time)."""
        prep = normalize_en(text)
        sr = self.sample_rate
        if not re.search(r'[A-Za-z0-9]', prep):
            return np.zeros(int(sr * PAD_MS / 1000), dtype=np.float32)
        try:
            pieces = [p for p in self.proc.split_text(prep) if re.search(r'[A-Za-z0-9]', p)]
        except Exception:
            pieces = []
        pieces = pieces or [prep]
        flat = []
        for p in pieces:
            flat += _hard_split(p) if len(p) > 400 else [p]
        with self._lock:
            self.model.config.duration_delta = speed_to_delta(speed)
            voice = self._voice_tensor(key)
            parts = []
            for i, p in enumerate(flat):
                if i:
                    parts.append(np.zeros(int(sr * PIECE_GAP), dtype=np.float32))
                parts.append(self._one_piece(p, voice))
        return np.concatenate(parts) if parts else np.zeros(1, dtype=np.float32)

    def benchmark(self, key, thread_counts):
        rows = []
        saved = self.threads
        self.status('Benchmark: warm-up run ...')
        t0 = time.time()
        a = self.synth_float(BENCH_TEXT, key, 1.0)
        cold = time.time() - t0
        audio_s = len(a) / self.sample_rate
        try:
            for n in thread_counts:
                self.status(f'Benchmark: {n} thread(s) ...')
                try:
                    self.set_threads(n)
                    t0 = time.time()
                    b = self.synth_float(BENCH_TEXT, key, 1.0)
                    warm = time.time() - t0
                    dur = len(b) / self.sample_rate
                    rows.append(BenchRow(n, True, warm, dur, dur / warm if warm else 0.0))
                except Exception as e:
                    rows.append(BenchRow(n, False, error=str(e)))
        finally:
            self.set_threads(saved)
        return rows, cold, audio_s

    @staticmethod
    def format_bench(rows, load_s, cold_s):
        lines = [f'model load: {load_s:5.1f}s     first (cold) run: {cold_s:5.1f}s', '',
                 'threads     time    audio    speed']
        for r in rows:
            if r.ok:
                lines.append(f'{r.threads:<7} {r.warm_s:7.1f}s {r.audio_s:6.1f}s  '
                             f'{r.rtf:5.2f}x realtime')
            else:
                lines.append(f'{r.threads:<7} FAILED: {r.error[:80]}')
        ok = [r for r in rows if r.ok]
        if ok:
            best = max(ok, key=lambda r: r.rtf)
            lines += ['', f'Fastest: {best.threads} thread(s), {best.rtf:.2f}x realtime']
            if best.rtf < 1.0:
                lines.append('Below 1.0x: slower than the audio it makes (fine for batch).')
        return '\n'.join(lines)


class Backend:
    name = 'Phonon'
    default_voice = 'Default'
    max_chars = 200            # ~50 tokens, the chunk size the model was built around
    gap_sentence = 0.12
    gap_para = 0.50

    def __init__(self, app):
        self.app = app
        _prepare_env(offline=True)
        self.ready = threading.Event()
        self.engine = None
        self.loading = False
        self.cores = max(1, os.cpu_count() or 1)
        try:
            t = int(app.cfg.get('threads', self.cores))
        except (TypeError, ValueError):
            t = self.cores
        self.threads_var = tk.StringVar(value=str(max(1, min(self.cores, t))))

    @staticmethod
    def deps_missing():
        miss = [m for m in ('torch', 'transformers', 'numpy', 'safetensors',
                            'huggingface_hub', 'pygame', 'customtkinter')
                if importlib.util.find_spec(m) is None]
        return miss, PIP_NAMES + ' ' + TRANSFORMERS_ZIP

    def short(self, voice):
        return re.sub(r'[^\w\-]', '', voice)

    # ---- UI hooks ----
    def build_controls(self, card):
        eng = mk_flat(card)
        eng.grid_columnconfigure(3, weight=1)
        mk_label(eng, 'Threads', 'ui', 'muted').grid(row=0, column=0, sticky='w')
        self.threads_box = mk_combo(eng, width=78, state='readonly', variable=self.threads_var,
                                    values=[str(i) for i in range(1, self.cores + 1)])
        self.threads_box.grid(row=0, column=1, padx=(10, 14))
        self.reload_btn = FxButton(eng, 'Apply / reload', self.reload, height=30)
        self.reload_btn.grid(row=0, column=2, padx=(0, 8))
        self.bench_btn = FxButton(eng, 'Benchmark', self.run_benchmark, height=30)
        self.bench_btn.grid(row=0, column=3, sticky='w')
        self.engine_lbl = mk_label(eng, 'Engine: loading ...', 'small', 'muted')
        self.engine_lbl.grid(row=0, column=4, sticky='e')
        return eng

    def apply_theme(self, P):
        self._paint_label()

    def save_settings(self, cfg):
        cfg['threads'] = self._threads()

    def _threads(self):
        try:
            return max(1, min(self.cores, int(self.threads_var.get())))
        except (tk.TclError, ValueError):
            return self.cores

    def _paint_label(self):
        P = self.app.P
        if not self.ready.is_set() or not self.engine:
            return
        self.engine_lbl.configure(
            text=f'Engine: CPU, {self.engine.threads} threads, fp32', text_color=C['ok'])

    # ---- engine lifecycle ----
    def start(self):
        if self.loading:
            return
        self.loading = True
        self.ready.clear()
        n = self._threads()                   # read Tk variables on the main thread only
        self.threads_var.set(n)
        self.engine_lbl.configure(text='Engine: loading ...', text_color=C['muted'])
        self.reload_btn.configure(state='disabled')
        self.bench_btn.configure(state='disabled')
        self.app.set_status('Loading model ...')
        threading.Thread(target=self._load, args=(n,), daemon=True).start()

    def _load(self, threads):
        app = self.app
        try:
            ok, why = check_files()
            if not ok:
                raise FileNotFoundError(MISSING_MSG + '\n\nDetails: ' + why)
            app.set_status('Importing PyTorch + Transformers (slow on a cold start) ...')
            import_runtime()
            if self.engine is None:
                self.engine = PhononEngine(status=app.set_status)
            self.engine.load(threads)
            voices = self.engine.voice_list()
            ids = [k for k, _ in voices]
            labels = [lab for _, lab in voices]

            def ready():
                app.fill_voices(ids, labels, app.cfg.get('voice', self.default_voice))
                self.ready.set()
                self._paint_label()
                app.status.set(f'Ready, {len(ids)} voices, loaded in '
                               f'{self.engine.load_s:.1f}s.')
            app.ui(ready)
        except Exception as e:
            err = str(e)

            def failed():
                self.engine_lbl.configure(text='Engine: failed', text_color=C['err'])
                app.status.set('Model failed to load. Fix the problem, then Apply / reload.')
                messagebox.showerror('Model error', err[-1500:])
            app.ui(failed)
        finally:
            def done():
                self.loading = False
                self.reload_btn.configure(state='normal')
                self.bench_btn.configure(state='normal')
            app.ui(done)

    def reload(self):
        if self.app.pending:
            messagebox.showinfo('Busy', 'Wait for the queue to finish first.')
            return
        self.app._save_cfg()
        eng = self.engine
        if eng is not None and eng.model is not None and self.ready.is_set():
            eng.set_threads(self._threads())        # no need to reload weights for this
            self._paint_label()
            self.app.set_status(f'Using {eng.threads} threads.')
            return
        self.start()

    def run_benchmark(self):
        app = self.app
        if self.engine is None or self.loading or app.pending or not self.ready.is_set():
            messagebox.showinfo('Busy', 'Engine must be loaded and idle to benchmark.')
            return
        self.bench_btn.configure(state='disabled')
        self.reload_btn.configure(state='disabled')
        voice = app.voice_id()
        counts = sorted({1, max(1, self.cores // 2), self.cores})

        def work():
            try:
                rows, cold, _ = self.engine.benchmark(voice, counts)
                text = PhononEngine.format_bench(rows, self.engine.load_s, cold)
                app.ui(lambda: self._show_bench(text))
                app.set_status('Benchmark done.')
            except Exception as e:
                err = str(e)
                app.ui(lambda: messagebox.showerror('Benchmark error', err[-1200:]))
            finally:
                app.ui(lambda: (self.bench_btn.configure(state='normal'),
                                self.reload_btn.configure(state='normal'), self._paint_label()))
        threading.Thread(target=work, daemon=True).start()

    def _show_bench(self, body):
        top, frame = self.app._dialog('Benchmark', 640)
        t = ctk.CTkTextbox(frame, font=FONTS['mono'], fg_color=C['text_bg'], text_color=C['fg'],
                           border_width=1, border_color=C['border'], corner_radius=10,
                           width=660, height=max(120, 21 * (body.count('\n') + 2)), wrap='none')
        t.insert('1.0', body)
        t.configure(state='disabled')
        t.pack()
        FxButton(frame, 'Close', top.destroy, height=32).pack(pady=(14, 0))

    # ---- synthesis ----
    def after_job(self):
        self._paint_label()

    def synth(self, text, voice, speed):
        audio = self.engine.synth_float(text, voice, speed)
        return pcm16(audio), int(self.engine.sample_rate)


# ============================================================
#  ENTRY POINT  (any crash -> a dialog, no log files)
# ============================================================
def _fatal(msg):
    try:
        r = tk.Tk()
        r.withdraw()
        messagebox.showerror(f'{APP_NAME} crashed', msg[-1800:])
        r.destroy()
    except Exception:
        pass


def main():
    if '--download' in sys.argv:
        sys.exit(download_models())
    missing, pip_names = Backend.deps_missing()
    if missing:
        py = ROOT / '.venv' / 'Scripts' / 'python.exe'
        _fatal('Missing Python packages: ' + ', '.join(missing) + '\n\n'
               'Close this and double-click phonon_pro.bat once, it installs everything.\n\n'
               'Manual install:\n'
               f'"{py if py.exists() else "python"}" -m pip install {pip_names}')
        sys.exit(1)
    Studio().mainloop()


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(0)
    except Exception:
        _fatal(traceback.format_exc())
        sys.exit(1)