#!/usr/bin/env python3
"""Convert the Batocera Club Reloaded theme.xml into an ES-DE theme (run from theme root).
   --set name=value picks a Batocera subset option (default: first listed, except colorset, credits and logos)."""
import argparse, base64, hashlib, io, json, math, os, re, shutil, subprocess, sys, xml.etree.ElementTree as ET
from xml.sax.saxutils import escape
from PIL import Image, ImageChops

ap = argparse.ArgumentParser(); ap.add_argument('--set', action='append', default=[])
ap.add_argument('--static', action='store_true', help='no Lottie animation'); a = ap.parse_args()
ANIMATE = not a.static
SRC = 'theme.batocera.xml'
if not os.path.exists(SRC): os.rename('theme.xml', SRC)
raw = open(SRC, encoding='utf-8-sig').read()
raw = re.sub(r'<!--.*?-->', '', raw, flags=re.S)  # source has comments strict XML rejects
root = ET.fromstring(raw[raw.index('<theme'):])
subsets = {s.get('name'): [i.get('name') for i in s.findall('include')] for s in root.findall('subset')}
chosen = {k: v[0] for k, v in subsets.items()}
# this fork's setup where it differs from the first listed option
chosen.update(colorset='default', credits='snakervill', logos='default')
for kv in a.set:
    k, v = kv.split('=', 1)
    if v not in subsets.get(k, []): sys.exit(f'bad --set {kv}; options: {subsets.get(k, list(subsets))}')
    chosen[k] = v

RATIOS = {'16:9': '169', '16:10': '161', '4:3': '43', '5:4': '54', '3:2': '32'}
VARS = {'resolution': '', 'video.resolution': ''}
skipped = set()

def active(el, sel):
    if el.get('tinyScreen') == 'true' or any(el.get(x) for x in ('region', 'lang', 'ifArch', 'ifNotArch', 'ifCheevos')): return False
    cond = el.get('ifSubset')
    return not cond or all(sel.get(c.split(':')[0].strip()) in c.split(':')[1].split('|') for c in cond.split(','))

def flatten(view, sel):
    out = {}
    for v in root.findall('view'):
        names = [x.strip() for x in v.get('name').split(',')]
        if not ({view, 'screen'} & set(names)) or not active(v, sel): continue
        for el in v:
            if not active(el, sel): continue
            if el.tag == 'control': skipped.add('storyboard animations'); continue
            for n in (x.strip() for x in el.get('name').split(',')):
                d = out.setdefault((el.tag, n), {'_type': el.tag})
                for p in el:
                    if p.tag == 'storyboard':
                        if active(p, sel) and not p.get('event'):
                            d['_loop'] = [dict(x.attrib) for x in p if x.get('repeat') == 'forever']
                        skipped.add('one-shot and view-event animations'); continue
                    if not active(p, sel): continue
                    val = (p.text or '').strip()
                    for k, r in VARS.items(): val = val.replace('${%s}' % k, r)
                    d[p.tag] = val.replace('${system.theme}', '${artDir}')
    return out

def num(s): return [float(x) for x in s.split()]
def el(tag, name, props):
    body = ''.join(f'\n         <{k}>{escape(str(v))}</{k}>' for k, v in props if v not in (None, ''))
    return f'      <{tag} name="{name}">{body}\n      </{tag}>\n'
def pick(d, *keys): return [(k, d.get(k)) for k in keys]
def geo(d):
    g = pick(d, 'pos', 'origin', 'size')
    if d.get('maxSize'): g.append(('maxSize', ' '.join(f'{min(x, 2):g}' for x in num(d['maxSize']))))
    return g
def offscreen(d):
    # off screen only if the left/top edge is past it; pos is where the origin sits
    if 'pos' not in d: return False
    size = num(d.get('size') or d.get('maxSize') or '0 0')
    return any(p - o * min(s, 1) >= 1 for p, o, s in zip(num(d['pos']), num(d.get('origin', '0 0')), size))
def static(p): return bool(p) and ('${artDir}' in p or ('$' not in p and os.path.exists(p)))

LABELS = {'md_lbl_players': 'Players:', 'md_lbl_releasedate': 'Released:', 'md_lbl_genre': 'Genre:', 'md_lbl_playcount': 'Play count:'}
META = {'md_name': 'name', 'md_players': 'players', 'md_genre': 'genre', 'md_playcount': 'playcount', 'md_description': 'description'}
MEDIA = {'md_image': 'screenshot,titlescreen', 'md_thumbnail': 'cover', 'md_marquee': 'marquee'}

def text_style(d):
    return pick(d, 'fontPath', 'fontSize', 'color', 'lineSpacing') + [('horizontalAlignment', d.get('alignment'))]

def convert(view, d, name):
    t = d['_type']; z = [('zIndex', d.get('zIndex'))]
    if d.get('visible') == 'false' or offscreen(d): return ''
    if name == 'scanlines': return ''  # offered as color schemes instead
    # in grid view the big preview would sit on top of the grid
    if view == 'grid' and name in ('md_video', 'md_image'): return ''
    if t == 'gamecarousel':
        side = d.get('logoAlignment', 'left'); n = int(float(d.get('maxLogoCount', 5))) // 2
        return el('carousel', name, [('type', 'verticalWheel')] + geo(d) + [('color', d.get('color')),
            ('imageType', d.get('imageSource', 'marquee')), ('fontPath', './_inc/fonts/gomarice_no_continue.ttf'),
            ('textColor', 'f4affc'), ('itemSize', d.get('logoSize')), ('itemScale', d.get('logoScale')),
            ('itemRotation', d.get('logoRotation')), ('itemRotationOrigin', d.get('logoRotationOrigin')),
            ('itemsBeforeCenter', n), ('itemsAfterCenter', n), ('itemHorizontalAlignment', side),
            ('wheelHorizontalAlignment', side), ('zIndex', d.get('zIndex'))])
    if t == 'imagegrid':
        size, gap = num(d['size']), num(d.get('margin', '0.01 0.02'))
        cols, rows = (int(x) for x in num(d.get('autoLayout', '3 2')))
        item = ((size[0] - gap[0] * (cols - 1)) / cols, (size[1] - gap[1] * (rows - 1)) / rows)
        return el('grid', name, geo(d) + [('imageType', 'cover,screenshot'), ('itemSize', f'{item[0]:.6g} {item[1]:.6g}'),
            ('itemSpacing', f'{gap[0]:g} {gap[1]:g}'), ('itemScale', '1.05'), ('selectorColor', '46dcdc66'),
            ('textColor', 'ffffff'), ('fontPath', './_inc/fonts/gomarice_no_continue.ttf'), ('zIndex', d.get('zIndex'))])
    if t == 'gridtile': return ''
    # launch-screen splash and near-invisible animated overlays would cover the UI without storyboards
    if name.startswith('openLogo') or (t in ('image', 'video') and float(d.get('opacity') or 1) < 0.05):
        skipped.add(f'{view}: {t} {name} (animated overlay)'); return ''
    # replaced by the ES-DE badges element
    if re.match(r'(0|md_)(manual|savestate|cheevos|kidgame|hidden)$', name): return ''
    if t == 'carousel' and name == 'systemcarousel':
        side = d.get('logoAlignment', 'left'); n = int(float(d.get('maxLogoCount', 5))) // 2
        return el('carousel', name, [('type', 'verticalWheel')] + geo(d) + [('color', d.get('color')),
            ('staticImage', './_inc/logos/${artDir}.png'),
            ('text', '${system.fullName}'), ('fontPath', './_inc/fonts/snes.ttf'), ('textColor', 'dddddd'),
            ('itemSize', d.get('logoSize')), ('itemScale', d.get('logoScale')), ('itemRotation', d.get('logoRotation')),
            ('itemRotationOrigin', d.get('logoRotationOrigin')), ('itemsBeforeCenter', n), ('itemsAfterCenter', n),
            ('itemHorizontalAlignment', side), ('wheelHorizontalAlignment', side)] + z)
    if t == 'textlist':
        ls = None
        if d.get('lines') and d.get('fontSize') and d.get('size'):
            ls = f"{num(d['size'])[1] / float(d['lines']) / float(d['fontSize']):.3f}"
        return el('textlist', name, geo(d) + pick(d, 'fontPath', 'fontSize', 'selectorColor', 'selectedColor', 'primaryColor',
            'secondaryColor', 'selectorImagePath', 'horizontalMargin') + [('horizontalAlignment', d.get('alignment')),
            ('lineSpacing', ls)] + [('zIndex', d.get('zIndex', 20))])
    if t == 'image':
        if name in ('logo', 'logo1'):
            if view == 'system': return ''
            paths = ['./_inc/logos/${artDir}.png', './${artDir}/_inc/system.png']
            if chosen['logos'] != 'classic': paths.reverse()
            return el('image', name, geo(d) + [('path', paths[0]), ('default', paths[1])] + z)
        if name in MEDIA:
            return el('image', name, geo(d) + [('imageType', MEDIA[name]), ('default', d.get('default')), ('color', d.get('color'))] + z)
        if static(d.get('path')):
            return el('image', name, geo(d) + pick(d, 'path', 'tile', 'color', 'colorEnd', 'gradientType') + [('zIndex', d.get('zIndex', 10))])
    if t == 'video':
        common = geo(d) + pick(d, 'delay', 'audio') + z
        if name == 'md_video': return el('video', name, common + [('imageType', 'screenshot,cover')])
        p = './${artDir}/_inc/system.mp4' if name == 'backgroundvideo' else d.get('path')
        if static(p):
            # sit above the backdrop image that shares its zIndex in the source
            if name == 'backgroundvideo': common = [(k, float(v) + 0.5 if k == 'zIndex' and v else v) for k, v in common]
            if name == 'wallpaperVideo': common = [('pos', '0 0'), ('origin', '0 0'), ('size', '1 1'), ('audio', 'false'), ('zIndex', 0.5)]
            return el('video', name, common + [('path', p), ('default', d.get('default'))])
    if t == 'text':
        if name in LABELS: return el('text', name, geo(d) + [('text', LABELS[name])] + text_style(d) + z)
        if name in META: return el('text', name, geo(d) + [('metadata', META[name])] + text_style(d) + z)
        if name == 'systemText':
            body = 'Manufacturer: ${systemManufacturer}\nReleased: ${systemReleaseYear}'
            return el('text', name, geo(d) + [('text', body)] + text_style(d) + z)
        if name == 'systemInfo': return el('text', name, geo(d) + [('systemdata', 'gamecount')] + text_style(d) + z)
    if t == 'datetime' and name == 'md_releasedate':
        return el('datetime', name, geo(d) + [('metadata', 'releasedate')] + text_style(d) + z)
    if t == 'rating' and name == 'md_rating':
        return el('rating', name, geo(d) + pick(d, 'filledPath', 'unfilledPath') + z)
    if name == 'clock':
        return el('clock', name, pick(d, 'pos', 'fontPath', 'fontSize', 'color'))
    if t == 'helpsystem':
        hidden = d.get('textColor') == '00000000'
        return '' if hidden else el('helpsystem', name, pick(d, 'pos', 'fontPath', 'fontSize', 'textColor', 'iconColor'))
    skipped.add(f'{view}: {t} {name}')
    return ''

# ES-DE has no storyboards, so looping ones become Lottie files with the artwork embedded
LOOPABLE = ('opacity', 'color', 'offsetX', 'offsetY')
FPS = 25

def track_value(t, track):
    """Value of one autoreversing track at time t in ms."""
    dur = float(track['duration']); ph = (t % (2 * dur)) / dur
    ph = ph if ph <= 1 else 2 - ph
    if track.get('mode', '').startswith('easeIn'): ph *= ph
    prop = track['property']
    if prop == 'color':  # these sources only change the tint's alpha
        a, b = 1.0, int(track['to'][6:8] or 'ff', 16) / 255
    else:
        a, b = float(track.get('from', 1 if prop == 'opacity' else 0)), float(track['to'])
    return a + (b - a) * ph

def moving(d):
    """Looping tracks of a full-art image, or [] if it should stay a plain image."""
    tracks = [t for t in d.get('_loop', []) if t.get('property') in LOOPABLE and float(t['duration']) >= 1000 / FPS]
    return tracks if d['_type'] == 'image' and os.path.exists(d.get('path', '')) else []

def lottie(layers, sel):
    """All moving images as one Lottie file.

    ES-DE 3.5.0 passes rlottie an empty cache key (LottieAnimComponent::setAnimation), so every
    animation element gets whichever composition loaded first. One shared file sidesteps that.
    """
    if not layers: return ''
    # canvas has the screen's shape, so it maps 1:1 onto a full-screen element
    ratio = next(r for r, k in RATIOS.items() if k == sel['screenRatio'])
    w_, h_ = (float(x) for x in ratio.split(':'))
    screen = (round(1080 * w_ / h_), 1080)
    frames = max(1, round(math.lcm(*(int(2 * float(t['duration'])) for _, d in layers for t in moving(d))) * FPS / 1000))
    def keys(vals):
        k = [{'t': i, 's': v, 'e': vals[i + 1], 'i': {'x': [1], 'y': [1]}, 'o': {'x': [0], 'y': [0]}}
             for i, v in enumerate(vals[:-1])]
        return {'a': 1, 'k': k + [{'t': frames}]}
    still = lambda v: {'a': 0, 'k': v}
    assets, out_layers = [], []
    # the first Lottie layer is drawn on top
    for name, d in sorted(layers, key=lambda x: -float(x[1].get('zIndex', 10))):
        img = Image.open(d['path']).convert('RGBA')
        color = d.get('color')
        if color:
            rgba = tuple(int(color[i:i + 2], 16) for i in range(0, len(color), 2))
            img = ImageChops.multiply(img, Image.new('RGBA', img.size, (rgba + (255,))[:4]))
        box = img.getchannel('A').getbbox()
        if not box: continue
        size, pos, origin = num(d.get('size', '1 1')), num(d.get('pos', '0 0')), num(d.get('origin', '0 0'))
        x0, x1 = (screen[0] * (pos[0] - origin[0] * size[0] + v / img.width * size[0]) for v in (box[0], box[2]))
        y0, y1 = (screen[1] * (pos[1] - origin[1] * size[1] + v / img.height * size[1]) for v in (box[1], box[3]))
        art = img.crop(box).resize((round(x1 - x0), round(y1 - y0)))
        buf = io.BytesIO(); art.save(buf, 'PNG')
        opac, place = [], []
        for f in range(frames + 1):
            o, dx, dy = 1.0, 0.0, 0.0
            for tr in moving(d):
                v = track_value(f * 1000 / FPS, tr)
                if tr['property'] in ('opacity', 'color'): o *= v
                elif tr['property'] == 'offsetX': dx = v * screen[0]
                else: dy = v * screen[1]
            opac.append([round(100 * o, 2)]); place.append([round(x0 + dx, 2), round(y0 + dy, 2), 0])
        assets.append({'id': name, 'w': art.width, 'h': art.height, 'u': '', 'e': 1,
                       'p': 'data:image/png;base64,' + base64.b64encode(buf.getvalue()).decode()})
        out_layers.append({'ddd': 0, 'ty': 2, 'ind': len(out_layers) + 1, 'refId': name, 'ip': 0, 'op': frames, 'st': 0,
                           'ks': {'o': keys(opac), 'p': keys(place), 'a': still([0, 0, 0]),
                                  's': still([100, 100, 100]), 'r': still(0)}})
    text = json.dumps({'v': '5.5.2', 'fr': FPS, 'ip': 0, 'op': frames, 'w': screen[0], 'h': screen[1],
                       'assets': assets, 'layers': out_layers}, separators=(',', ':'))
    os.makedirs('_inc/esde/anim', exist_ok=True)
    out = f'_inc/esde/anim/neon-{hashlib.sha1(text.encode()).hexdigest()[:8]}.json'
    with open(out, 'w') as fh: fh.write(text)
    # zIndex 110 keeps the glows under the static neon tube outlines (130, 140);
    # scaleFactor trades a little sharpness for much cheaper frames
    return el('animation', 'neon', [('pos', '0 0'), ('origin', '0 0'), ('size', '1 1'), ('path', './' + out),
        ('scaleFactor', '0.75'), ('zIndex', 110)])

# ES-DE themes have no music element, so the track rides on a tiny looping video
TRACK, MUSIC = '_inc/clubMusic/Jesse Kreidel  Booty Club.ogg', '_inc/esde/music.mp4'

def music_video():
    if not os.path.exists(MUSIC):
        os.makedirs(os.path.dirname(MUSIC), exist_ok=True)
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'color=c=black:s=32x32:r=10', '-i', TRACK,
            '-shortest', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '128k', MUSIC], check=True)
    return el('video', 'music', [('pos', '0 0'), ('origin', '0 0'), ('size', '0.01 0.01'), ('path', './' + MUSIC),
        ('audio', 'true'), ('delay', '0'), ('pillarboxes', 'false'), ('zIndex', 0)])

def layout(view, sel):
    els = flatten(view, sel)
    # Batocera styles date/rating fields through <text> groups; carry that onto the typed element
    for (tag, n) in list(els):
        if tag in ('datetime', 'rating') and ('text', n) in els:
            style = els.pop(('text', n))
            els[(tag, n)] = {**{k: v for k, v in style.items() if k in ('fontPath', 'fontSize', 'color')}, **els[(tag, n)]}
    layers = [(n, d) for (_, n), d in els.items() if ANIMATE and moving(d)]
    animated = {n for n, _ in layers}
    body = ''.join(convert(view, d, n) for (_, n), d in els.items() if n not in animated) + lottie(layers, sel)
    if view in ('video', 'gamecarousel'):
        body += el('badges', 'badges', [('pos', '0.339 0.31'), ('origin', '0 0'), ('size', '0.031 0.5'), ('direction', 'column'),
            ('lines', 1), ('itemsPerLine', 5), ('slots', 'manual,completed,favorite,kidgame,altemulator'), ('zIndex', 5)])
        icons = ''.join(f'\n         <customBadgeIcon badge="{b}">./_inc/images/{f}.png</customBadgeIcon>'
                        for b, f in (('manual', 'book'), ('favorite', 'Contest'), ('kidgame', 'kid')))
        body = body.replace('<slots>', icons.lstrip() + '\n         <slots>')
    # themed replacement for Batocera's battery indicator
    body += el('systemstatus', 'system-status', [('pos', '0.995 0.008'), ('origin', '1 0'), ('height', '0.028'),
        ('color', 'ffffff'), ('entries', 'all')])
    esde = 'system' if view == 'system' else 'gamelist'
    return f'   <view name="{esde}">\n{body}   </view>\n'

# No Batocera layout is wider than 16:9, so keep the 16:9 one centred at true proportions
WIDE = {'19.5:9': 19.5 / 9, '20:9': 20 / 9, '21:9': 21 / 9}
FULL_BLEED = ('wallpaper', 'wallpaperVideo', 'scratch', 'fx', 'music')
XSCALED = ('size', 'maxSize', 'itemSize', 'itemSpacing', 'horizontalMargin')

def widen(xml, ratio):
    k = (16 / 9) / ratio; off = (1 - k) / 2
    theme = ET.fromstring(xml)
    for e in theme.iter():
        if e.get('name') is None or e.tag in ('view', 'variant', 'helpsystem', 'systemstatus') or e.get('name') in FULL_BLEED: continue
        for c in e:
            if c.tag == 'horizontalMargin': c.text = f'{float(c.text) * k:.6g}'
            elif c.tag in XSCALED + ('pos',):
                x, y = num(c.text)
                c.text = f'{x * k + (off if c.tag == "pos" else 0):.6g} {y:.6g}'
    return ET.tostring(theme, encoding='unicode') + '\n'

VARIANTS = (('list', 'video', 'Game list'), ('carousel', 'gamecarousel', 'Carousel'), ('grid', 'grid', 'Grid'))
# Batocera's "static effect" option: (name, label, image, tint)
EFFECTS = (('none', 'No effect', 'white', 'ffffff00'), ('scanlines', 'Scanlines', 'scanlines', 'ffffffff'),
    ('scanlines-fine', 'Fine scanlines', 'scanlinesFine', 'ffffffff'),
    ('scanlines-vertical', 'Vertical scanlines', 'scanlinesVertical', 'ffffffff'),
    ('scanlines-vertical-fine', 'Fine vertical scanlines', 'scanlinesVerticalFine', 'ffffffff'),
    ('crt', 'CRT', 'crt', 'ffffff90'), ('phosphor', 'Phosphor', 'phosphore', 'ffffffff'),
    ('phosphor-plus', 'Phosphor plus', 'phosphorePlus', 'ffffffff'))
shutil.rmtree('_inc/esde/anim', ignore_errors=True)
os.makedirs('_inc/esde/systems', exist_ok=True)
for ratio, key in RATIOS.items():
    sel = dict(chosen, screenRatio=key)
    fx = el('image', 'fx', [('pos', '0 0'), ('size', '1 1'), ('path', './_inc/${fxFile}.png'), ('tile', 'true'),
        ('color', '${fxColor}'), ('zIndex', 6000)])
    def with_fx(view):
        extra = fx + (music_video() if view == 'system' else '')
        return layout(view, sel).replace('   </view>\n', extra + '   </view>\n')
    xml = ('<theme>\n' + with_fx('system')
        + ''.join(f'   <variant name="{n}">\n{with_fx(v)}   </variant>\n' for n, v, _ in VARIANTS) + '</theme>\n')
    # included files resolve ./ against their own folder
    xml = xml.replace('>./', '>./../../')
    open(f'_inc/esde/ratio-{key}.xml', 'w').write(xml)
    if ratio == '16:9':
        for name, value in WIDE.items():
            open(f'_inc/esde/ratio-{name.replace(":", "-")}.xml', 'w').write(widen(xml, value))

ALIAS = dict(n3ds='3ds', atarixe='atarixegs', cdimono1='cdi', cdtv='amigacdtv', mark3='mastersystem', megacdjp='megacd',
    megadrivejp='megadrive-japan', moto='thomson', pcenginecd='pce-cd', plus4='cplus4', saturnjp='saturn', sega32xjp='sega32x',
    sega32xna='sega32x', snesna='snes', stv='segastv', naomigd='naomi', neogeocdjp='neogeocd', tanodragon='dragon32',
    windows3x='w311', windows9x='windows', quake='tyrquake', cps='cps1', pcarcade='arcade', consolearcade='arcade',
    androidapps='android', androidgames='android', **{'vertical-arcade': 'auto-verticalarcade', 'type-x': 'teknoparrot'})
INFO = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'system_info.json')))
for name in sorted(set(ALIAS) | set(INFO)):
    v = {'artDir': ALIAS[name]} if name in ALIAS else {}
    if name in INFO: v.update(systemManufacturer=INFO[name]['manufacturer'], systemReleaseYear=INFO[name]['year'])
    body = ''.join(f'      <{k}>{escape(x)}</{k}>\n' for k, x in v.items())
    open(f'_inc/esde/systems/{name}.xml', 'w').write(f'<theme>\n   <variables>\n{body}   </variables>\n</theme>\n')
ALL = {**RATIOS, **{r: r.replace(':', '-') for r in WIDE}}
ratios = ''.join(f'   <aspectRatio name="{r}">\n      <include>./_inc/esde/ratio-{k}.xml</include>\n   </aspectRatio>\n' for r, k in ALL.items())
sounds = ''.join(f'      <sound name="{n}">\n         <path>./_inc/{f}.wav</path>\n      </sound>\n' for n, f in (('systembrowse', 'wheel'), ('scroll', 'gamelist')))
open('theme.xml', 'w').write('<theme>\n   <variables>\n      <artDir>${system.theme}</artDir>\n      <systemManufacturer>-</systemManufacturer>\n      <systemReleaseYear>-</systemReleaseYear>\n   </variables>\n'
    '   <include>./_inc/esde/systems/${system.theme}.xml</include>\n'
    + ''.join(f'   <colorScheme name="{n}">\n      <variables>\n         <fxFile>{f}</fxFile>\n         <fxColor>{c}</fxColor>\n      </variables>\n   </colorScheme>\n' for n, _, f, c in EFFECTS)
    + f'   <view name="all">\n{sounds}   </view>\n{ratios}</theme>\n')
open('capabilities.xml', 'w').write('<themeCapabilities>\n   <themeName>Batocera Club Reloaded</themeName>\n'
    + ''.join(f'   <aspectRatio>{r}</aspectRatio>\n' for r in ALL)
    + ''.join(f'   <colorScheme name="{n}">\n      <label>{l}</label>\n   </colorScheme>\n'
        for n, l, f, _ in sorted(EFFECTS, key=lambda e: e[2] != (chosen['staticEffect'] if chosen['staticEffect'] != 'no' else 'white')))
    + ''.join(f'   <variant name="{n}">\n      <label>{l}</label>\n      <selectable>true</selectable>\n   </variant>\n' for n, _, l in VARIANTS) + '</themeCapabilities>\n')

# ES-DE falls back to the root theme.xml when a system folder has none
removed = 0
for s in os.listdir('.'):
    f = os.path.join(s, 'theme.xml')
    if os.path.isfile(f): os.remove(f); removed += 1
print(f'wrote {len(ALL)} layouts, {len(ALIAS)} system aliases, removed {removed} per-system theme.xml')
print('not converted:', *sorted(skipped), sep='\n  ')
