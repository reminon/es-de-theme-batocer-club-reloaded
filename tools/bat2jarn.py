#!/usr/bin/env python3
"""Build a native Jarn (.jarntheme) layout from this theme's art.

Run from anywhere:  python3 tools/bat2jarn.py [out.jarntheme]

Static art is flattened into a few pictures and the game data is placed around
it. The neon loop is an animated WebP, which needs a Jarn build that animates
theme pictures (stock Jarn shows its first frame).
"""
import io
import json
import math
import re
import sys
import zipfile
from pathlib import Path

from PIL import Image, ImageChops

ROOT = Path(__file__).resolve().parent.parent
IMG = ROOT / '_inc/images'
FONTS = ROOT / '_inc/fonts'

# A Jarn view is the strip between its header and hint bar (Thor top screen).
CANVAS_W, CANVAS_H = 1920, 831
VISIBLE_H = CANVAS_H
# Brightness of the lit art that never moves (frame, sign, neon): less OLED ghosting.
GLOW = 0.55
# The system and game wheel: column width, slot spacing and turn per slot.
WHEEL_W, WHEEL_PITCH, WHEEL_DEGREES = 720, 190, 6.5
# The 16:9 art, scaled to the visible height and pushed to the right edge.
ART_W = round(VISIBLE_H * 16 / 9)
ART_X = CANVAS_W - ART_W

# ES-DE folder name -> other ids the same system can go by.
ALIASES = {
    'gamecube': ['gc'], 'gc': ['gamecube'], 'switch': ['nswitch'], '3ds': ['n3ds'],
    'n3ds': ['3ds'], 'megadrive': ['genesis', 'md'], 'genesis': ['megadrive'],
    'psx': ['ps1'], 'pcengine': ['tg16'], 'mame': ['arcade'], 'arcade': ['mame'],
}


def load(name):
    return Image.open(IMG / name).convert('RGBA')


def png(image, colors=None):
    if colors:
        image = image.quantize(colors, method=Image.Quantize.FASTOCTREE)
    out = io.BytesIO()
    image.save(out, 'PNG')
    return out.getvalue()


def dim(image):
    """Scale colour by GLOW; alpha stays, so nothing turns see-through."""
    r, g, b, a = image.split()
    return Image.merge('RGBA', [c.point(lambda v: round(v * GLOW)) for c in (r, g, b)] + [a])


def slow_club(doc):
    """The original flickers the CLUB glow about 8 times a second; make it a 2 s pulse instead."""
    keys = doc['layers'][2]['ks']['o']['k']  # snakervill, lightbatocera, lightclub, invader
    for key in keys:
        level = 87.5 + 12.5 * math.cos(2 * math.pi * key['t'] / (2 * doc['fr']))
        for part in ('s', 'e'):
            if part in key:
                key[part] = [round(level, 2)]


def neon_frames():
    """The ES-DE port's neon loop, rendered and placed in the art region."""
    from rlottie_python import LottieAnimation
    ratio = (ROOT / '_inc/esde/ratio-169.xml').read_text()
    name = re.search(r'anim/(neon-\w+\.json)', ratio).group(1)
    doc = json.loads((ROOT / '_inc/esde/anim' / name).read_text())
    slow_club(doc)
    with LottieAnimation.from_data(json.dumps(doc)) as anim:
        step = 1000 // anim.lottie_animation_get_framerate()
        frames = [place_art([anim.render_pillow_frame(frame_num=i, width=1920, height=1080).convert('RGBA')])
                  for i in range(anim.lottie_animation_get_totalframe())]
    return [dim(f) for f in frames], int(step)


def animated_webp(frames, step):
    out = io.BytesIO()
    frames[0].save(out, 'WEBP', save_all=True, append_images=frames[1:], duration=step,
                   loop=0, quality=80, method=4)
    return out.getvalue()


def cover(image, w, h):
    k = max(w / image.width, h / image.height)
    big = image.resize((round(image.width * k), round(image.height * k)), Image.LANCZOS)
    left, top = (big.width - w) // 2, (big.height - h) // 2
    return big.crop((left, top, left + w, top + h))


def place_art(layers):
    """Stack full-screen 16:9 layers and put the result in the art region."""
    art = Image.new('RGBA', (1920, 1080))
    for layer in layers:
        art.alpha_composite(layer)
    out = Image.new('RGBA', (CANVAS_W, VISIBLE_H))
    out.alpha_composite(art.resize((ART_W, VISIBLE_H), Image.LANCZOS), (ART_X, 0))
    return out


def rect(x, y, w, h, ox=0.0, oy=0.0):
    """Rect in canvas pixels -> Jarn screen fractions."""
    return {'x': round(x / CANVAS_W, 4), 'y': round(y / CANVAS_H, 4),
            'width': round(w / CANVAS_W, 4), 'height': round(h / CANVAS_H, 4),
            'originX': ox, 'originY': oy}


def art_rect(x, y, w, h, ox=0.0, oy=0.0):
    """Rect in the original theme's 16:9 fractions -> the art region."""
    return rect(ART_X + x * ART_W, y * VISIBLE_H, w * ART_W, h * VISIBLE_H, ox, oy)


def media(kind):
    return {'type': 'media', 'kind': kind}


def file(path):
    return {'type': 'file', 'path': path}


def picture(id_, r, source, z, **extra):
    return {'type': 'picture', 'id': id_, 'rect': r, 'z': z, 'source': source, **extra}


def text(id_, r, content, color='#FFFFFF', style='caption', **extra):
    return {'type': 'text', 'id': id_, 'rect': r, 'z': -1, 'content': content,
            'style': style, 'slotColor': color, **extra}


def game(field):
    return {'type': 'game', 'field': field}


def static(value):
    return {'type': 'static', 'text': value}


def full(id_, path, z, **extra):
    return picture(id_, rect(0, 0, CANVAS_W, VISIBLE_H), file(path), z, fit='crop', **extra)


def wheel(art, width, height):
    """The ES-DE port's vertical wheel: 6.5 degrees a slot, hub far off the left edge.

    width x height is the focused slot; Jarn insets a bare system logo to 80% of it.
    """
    # Hub distance that puts neighbouring slots WHEEL_PITCH canvas pixels apart.
    radius = WHEEL_PITCH / math.sin(math.radians(WHEEL_DEGREES))
    return {'type': 'shelf', 'box': rect(0, 0, WHEEL_W, VISIBLE_H), 'axis': 'vertical', 'art': art,
            'itemsBefore': 2, 'itemsAfter': 2, 'focusedScale': 1.5, 'showTitle': False,
            'itemSize': {'width': round(width / CANVAS_W, 4), 'height': round(height / CANVAS_H, 4)},
            'itemFit': 'fit', 'itemPlate': False, 'wheelRotation': WHEEL_DEGREES,
            'wheelOriginX': round(0.5 - radius / width, 2)}


def build_views():
    wall = picture('wall', rect(0, 0, CANVAS_W, CANVAS_H), file('art/wall.png'), -40, fit='crop')
    systems = {
        'primary': wheel({'type': 'system', 'kind': 'logo'}, 700, 300),
        'layers': [
            wall,
            # The frame's inner wall is opaque, so it sits under the video.
            full('wallinner', 'art/system_back.png', -30),
            # Played from the player's System videos folder: this repo's own folder.
            {'type': 'video', 'id': 'sysvideo', 'z': -20, 'delayMs': 400, 'audio': False,
             'rect': art_rect(0.6414, 0.5565, 0.6172, 0.713, 0.5, 0.5), 'fit': 'crop'},
            full('frame', 'art/system.png', -10),
            full('neon', 'art/neon.webp', -9),
            full('logos', 'art/logos.png', -8),
            text('syscount', art_rect(0.06, 0.9, 0.24, 0.05),
                 {'type': 'system', 'field': 'gameCount'}, color='#7FABFE', style='label'),
        ],
    }

    label = '#7FABFE'
    layers = [
        wall,
        full('backing', 'art/game_back.png', -30),
        picture('shot', art_rect(0.6414, 0.5565, 0.6172, 0.713, 0.5, 0.5),
                media('Screenshot'), -20, fit='crop', opacity=0.45,
                fallbacks=[media('Titlescreen'), media('Fanart')]),
        full('frame', 'art/game_front.png', -10),
        full('neon', 'art/neon.webp', -9),
        full('logos', 'art/logos.png', -8),
        {'type': 'video', 'id': 'preview', 'z': -5, 'delayMs': 1000, 'audio': False,
         'rect': art_rect(0.54, 0.396, 0.275, 0.305, 0.5, 0.5),
         'fallback': media('Screenshot'), 'fallbacks': [media('Cover')], 'fit': 'crop'},
        picture('boxart', art_rect(0.82, 0.4, 0.2, 0.36, 0.5, 0.5), media('Cover'), -4, fit='fit'),
        picture('marquee', art_rect(0.415, 0.535, 0.12, 0.05, 0.0, 1.0), media('Marquee'), -3, fit='fit'),
        picture('badge', art_rect(0.2, 0.02, 0.2, 0.11), {'type': 'system', 'kind': 'art'}, -3, fit='fit'),
        text('l_players', art_rect(0.38, 0.59, 0.11, 0.045), static('Players:'), label),
        text('players', art_rect(0.49, 0.59, 0.07, 0.045), game('players')),
        text('l_genre', art_rect(0.57, 0.59, 0.09, 0.045), static('Genre:'), label),
        text('genre', art_rect(0.66, 0.59, 0.27, 0.045), game('genre')),
        text('l_released', art_rect(0.38, 0.645, 0.11, 0.045), static('Released:'), label),
        {'type': 'date', 'id': 'released', 'z': -1, 'rect': art_rect(0.49, 0.645, 0.13, 0.045),
         'field': 'releaseDate', 'format': 'short', 'style': 'caption', 'slotColor': '#FFFFFF'},
        text('l_plays', art_rect(0.63, 0.645, 0.08, 0.045), static('Plays:'), label),
        text('plays', art_rect(0.71, 0.645, 0.05, 0.045), game('playCount')),
        {'type': 'rating', 'id': 'stars', 'z': -1, 'rect': art_rect(0.77, 0.64, 0.16, 0.055),
         'color': 'accent'},
        text('desc', art_rect(0.38, 0.715, 0.55, 0.2), game('description'),
             maxLines=4, verticalAlign='start'),
    ]
    games = {'primary': wheel(media('Marquee'), 560, 240), 'layers': layers}
    return {'systems': systems, 'games': games}


def main():
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'batocera-club.jarntheme'
    assets = {}

    assets['art/wall.png'] = png(cover(load('underground.jpg'), CANVAS_W, CANVAS_H).convert('RGB'))
    logos = [load(n) for n in ('batocera.png', 'club.png')]
    assets['art/neon.webp'] = animated_webp(*neon_frames())
    assets['art/system_back.png'] = png(place_art([load('background.png')]))
    assets['art/system.png'] = png(dim(place_art([load('overlay.png'), load('white.png')])))
    assets['art/logos.png'] = png(dim(place_art(logos)))

    back = load('backOverlay.png')
    back = ImageChops.multiply(back, Image.new('RGBA', back.size, (0x12, 0x12, 0x12, 255)))
    assets['art/game_back.png'] = png(place_art([back]))

    hud = Image.new('RGBA', (1920, 1080))
    frame = load('mdFrame.png').resize((round(0.32 * 1920), round(0.36 * 1080)), Image.LANCZOS)
    hud.alpha_composite(frame, (round(0.38 * 1920), round(0.22 * 1080)))
    hud.paste((255, 255, 255, 180), (730, 749, 1786, 752))
    assets['art/game_front.png'] = png(dim(place_art([hud, load('overlay.png'), load('white.png')])))

    system_art = {}
    found = sorted(ROOT.glob('*/_inc/system.png'))
    for path in found:
        name = path.parent.parent.name
        entry = system_art[name] = {}
        for key, source, prefix, size in (('art', path, 'badges', (440, 220)),
                                          ('logo', ROOT / '_inc/logos' / f'{name}.png', 'logos', (600, 300))):
            if source.exists():
                image = Image.open(source).convert('RGBA')
                image.thumbnail(size, Image.LANCZOS)
                entry[key] = f'{prefix}/{name}.png'
                assets[entry[key]] = png(image, colors=256)
        if (path.parent / 'system.mp4').exists():
            entry['video'] = f'{name}/_inc/system.mp4'
    for name in list(system_art):
        for alias in ALIASES.get(name, []):
            system_art.setdefault(alias, system_art[name])

    assets['fonts/list.ttf'] = (FONTS / 'DJB Get Digital.ttf').read_bytes()
    assets['fonts/body.ttf'] = (FONTS / 'gomarice_no_continue.ttf').read_bytes()

    def font(size, name='body'):
        return {'size': size, 'font': f'fonts/{name}.ttf'}

    theme = {
        'schema': 1,
        'meta': {'name': 'Batocera Club Reloaded', 'source': 'jarn'},
        'tokens': {
            'colors': {
                'bg': '#0B0B12', 'surface': '#15151F', 'raised': '#222232',
                'textHigh': '#FFFFFF', 'textMid': '#C9D8FF', 'textLow': '#8E9BC0',
                'accent': '#FFD800', 'danger': '#FF5C6C', 'success': '#5CE08A',
            },
            'type': {'body': font(13), 'label': font(13), 'labelStrong': font(16, 'list')},
        },
        'views': build_views(),
        'systemArt': system_art,
    }

    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('theme.json', json.dumps(theme, indent=1))
        for path, data in assets.items():
            z.writestr(path, data)

    biggest = max(len(d) for d in assets.values())
    print(f'{out}: {out.stat().st_size / 1e6:.1f} MB zipped, '
          f'{sum(map(len, assets.values())) / 1e6:.1f} MB unpacked, '
          f'largest file {biggest / 1e6:.1f} MB, {len(found)} systems')


if __name__ == '__main__':
    main()
