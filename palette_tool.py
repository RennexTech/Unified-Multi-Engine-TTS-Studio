"""Compute readable dark/light patches per app from WCAG contrast. Prints dicts + before/after."""
import re, sys, importlib.util, types

def load_pal(path):
    src = open(path, encoding='utf-8').read()
    m = re.search(r'^DARK = dict\((.*?)^\)\s*\nLIGHT = dict\((.*?)^\)', src, re.S | re.M)
    ns = {}
    exec('DARK = dict(' + m.group(1) + ')\nLIGHT = dict(' + m.group(2) + ')', ns)
    return ns['DARK'], ns['LIGHT']

def rgb(h): h = h.lstrip('#'); return tuple(int(h[i:i+2], 16) for i in (0, 2, 4))
def hexs(c): return '#%02x%02x%02x' % tuple(max(0, min(255, round(v))) for v in c)
def lum(h):
    def f(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = rgb(h)
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)
def cr(a, b):
    la, lb = lum(a), lum(b)
    if la < lb: la, lb = lb, la
    return (la + 0.05) / (lb + 0.05)
def mix(a, b, t): return hexs([x + (y - x) * t for x, y in zip(rgb(a), rgb(b))])

def toward(color, target, backs, need):
    """mix `color` toward `target` until contrast vs every colour in backs >= need"""
    for i in range(0, 101, 2):
        c = mix(color, target, i / 100)
        if all(cr(c, b) >= need for b in backs):
            return c
    return target

def dark_patch(D):
    surf = [D['surface'], D['text_bg'], D['bg']]
    p = {}
    p['fg'] = toward(D['fg'], '#ffffff', surf, 14)
    if cr(p['fg'], D['surface2']) < 10:
        p['fg'] = toward(p['fg'], '#ffffff', [D['surface2']], 10)
    p['muted'] = toward(D['muted'], '#ffffff', surf, 7)
    if cr(p['muted'], D['surface2']) < 4.5:
        p['muted'] = toward(p['muted'], '#ffffff', [D['surface2']], 4.5)
    p['accent_text'] = toward(D['accent'], '#ffffff', surf, 7)
    p['ok'] = toward(D['ok'], '#ffffff', surf, 7)
    p['err'] = toward(D['err'], '#ffffff', surf, 7)
    p['warn'] = toward(D['warn'], '#ffffff', surf, 7)
    # button label on the accent fill: pick the better of near-black / white, nudge until >= 6
    dark_lab, light_lab = '#12080c', '#ffffff'
    best = dark_lab if cr(dark_lab, D['accent']) >= cr(light_lab, D['accent']) else light_lab
    p['accent_fg'] = best
    if cr(D['accent_hover'], best) < 4.5:
        p['accent_hover'] = toward(D['accent_hover'], '#ffffff' if best == dark_lab else '#000000', [best], 4.5)
    if cr(D['border'], D['surface']) < 1.8:
        p['border'] = toward(D['border'], p['fg'], [D['surface']], 1.8)
    for k in ('select', 'hl'):
        if cr(p['fg'], D[k]) < 7:
            p[k] = toward(D[k], D['bg'], [p['fg']], 7)
    return {k: v for k, v in p.items() if v != D.get(k)}

def light_patch(L):
    p = {}
    p['accent_text'] = toward(L['accent'], '#000000', [L['surface'], L['bg']], 6)
    if cr(L['muted'], L['surface2']) < 4.8:
        p['muted'] = toward(L['muted'], '#000000', [L['surface2'], L['surface']], 4.8)
    return p

if __name__ == '__main__':
    for path in sys.argv[1:]:
        D, L = load_pal(path)
        dp, lp = dark_patch(D), light_patch(L)
        print('###', path)
        print('DARK_PATCH =', dp)
        print('LIGHT_PATCH =', lp)
        P = {**D, **dp}
        rows = [('fg on surface', 'fg', 'surface'), ('muted on surface', 'muted', 'surface'),
                ('accent text on surface', 'accent_text', 'surface'),
                ('ok on surface', 'ok', 'surface'), ('err on surface', 'err', 'surface'),
                ('warn on surface', 'warn', 'surface'), ('label on accent', 'accent_fg', 'accent'),
                ('fg on select', 'fg', 'select'), ('fg on hl', 'fg', 'hl')]
        for name, a, b in rows:
            old = cr(D.get(a, D['accent']), D[b])
            new = cr(P.get(a, P['accent']), P[b])
            print(f'   {name:24s} {old:5.1f} -> {new:5.1f}')
