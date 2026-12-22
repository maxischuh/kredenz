"""Draws the Kredenz bowl as hand-guided brush strokes, written out as plain filled SVG paths."""
import math
import pathlib

INK, PAPER, TINT, ACCENT = '#7c2d12', '#fef2f2', '#fdd8be', '#f97316'


def bezier(p, t):
    u = 1 - t
    return tuple(u**3*p[0][k] + 3*u*u*t*p[1][k] + 3*u*t*t*p[2][k] + t**3*p[3][k] for k in (0, 1))


STEP, DIGITS = 4, 1


def brush(curves, width, press=(.55, 1, .9, .42), wiggle=3.6, seed=0.0):
    """One stroke: `press` is the brush pressure along it, `wiggle` how far the hand strays."""
    points = [bezier(c, i / 120) for n, c in enumerate(curves) for i in range(0 if n == 0 else 1, 121)]
    run = [0.0]
    for a, b in zip(points, points[1:]):
        run.append(run[-1] + math.dist(a, b))
    total = run[-1]
    count = max(16, int(total / STEP))
    spine, j = [], 0
    for i in range(count + 1):
        s = total * i / count
        while j < len(points) - 2 and run[j + 1] < s:
            j += 1
        f = (s - run[j]) / ((run[j + 1] - run[j]) or 1)
        spine.append(tuple(points[j][k] + (points[j + 1][k] - points[j][k]) * f for k in (0, 1)))
    left, right, radii, tangents = [], [], [], []
    for i, (x, y) in enumerate(spine):
        a, b = spine[max(i - 1, 0)], spine[min(i + 1, count)]
        length = math.dist(a, b) or 1
        tx, ty = (b[0] - a[0]) / length, (b[1] - a[1]) / length
        s, along = total * i / count, i / count
        stray = wiggle * (math.sin(s / 66 + seed) * .7 + math.sin(s / 31 + seed * 2.3) * .14)
        x, y = x - ty * stray, y + tx * stray
        x3 = along * 3
        k = min(int(x3), 2)
        f = x3 - k
        f = f * f * (3 - 2 * f)
        pressure = press[k] + (press[k + 1] - press[k]) * f
        r = width / 2 * pressure * (1 + .07 * math.sin(s / 31 + seed * 3.1))
        left.append((x - ty * r, y + tx * r))
        right.append((x + ty * r, y - tx * r))
        radii.append((x, y, r))
        tangents.append(math.atan2(ty, tx))

    def cap(index, start):
        x, y, r = radii[index]
        return [(x + r * math.cos(start - math.pi * i / 8), y + r * math.sin(start - math.pi * i / 8)) for i in range(1, 8)]

    outline = left + cap(count, tangents[count] + math.pi / 2) + right[::-1] + cap(0, tangents[0] - math.pi / 2)
    return 'M' + 'L'.join(f'{x:.{DIGITS}f} {y:.{DIGITS}f}' for x, y in outline) + 'Z'


def steam(x, foot, height, sway, width, seed):
    return brush([[(x + 6, foot), (x - sway, foot - height * .14), (x - sway, foot - height * .36), (x, foot - height * .52)],
                  [(x, foot - height * .52), (x + sway, foot - height * .68), (x + sway * .8, foot - height * .88), (x - 2, foot - height)]],
                 width, press=(.5, 1.05, .95, .4), wiggle=2.2, seed=seed)


def bowl_body(width):
    return brush([[(212, 510), (216, 668), (336, 788), (508, 790)], [(508, 790), (684, 794), (806, 674), (812, 506)]],
                 width, press=(.62, 1.12, 1, .6), seed=1.2)


def foot(width):
    return brush([[(418, 796), (414, 830), (430, 849), (464, 850)], [(464, 850), (502, 855), (540, 853), (570, 847)],
                  [(570, 847), (598, 840), (607, 824), (607, 794)]], width, press=(.7, 1, .95, .65), wiggle=1.8, seed=4)


def strokes(open_rim, width):
    if open_rim:
        k = .5523
        cx, cy, rx, ry = 512, 508, 304, 66
        rim = brush([[(cx + rx, cy), (cx + rx, cy + ry * k), (cx + rx * k, cy + ry), (cx, cy + ry)],
                     [(cx, cy + ry), (cx - rx * k, cy + ry), (cx - rx, cy + ry * k), (cx - rx, cy)],
                     [(cx - rx, cy), (cx - rx, cy - ry * k), (cx - rx * k, cy - ry), (cx, cy - ry)],
                     [(cx, cy - ry), (cx + rx * k, cy - ry - 4), (cx + rx + 8, cy - ry * k - 8), (cx + rx + 4, cy - 4)]],
                    width * .82, press=(.65, 1.1, .8, .55), seed=2.6)
        steam_foot = 396
    else:
        rim = brush([[(178, 508), (290, 494), (420, 500), (520, 499)], [(520, 499), (640, 497), (750, 492), (846, 501)]],
                    width, press=(.55, 1.05, 1, .55), seed=2.6)
        steam_foot = 434
    height = 196 if open_rim else 222
    return [rim, bowl_body(width), foot(width * .9),
            steam(392, steam_foot, height * .74, 42, width * .88, .4),
            steam(514, steam_foot - 4, height, 48, width * .95, 2.1),
            steam(636, steam_foot + 2, height * .74, 42, width * .88, 5.2)]


def icon(open_rim=False, width=44, colour=False, ink=INK, paper=PAPER):
    wash = ''
    if colour:
        soup = '<ellipse cx="512" cy="508" rx="286" ry="56" fill="%s"/>' % ACCENT if open_rim else ''
        body = (f'<path fill="{TINT}" d="M212 508C216 668 336 788 508 790C684 794 806 674 812 508'
                + ('C760 556 650 576 512 576C372 576 262 556 212 508Z"/>' if open_rim else 'Z"/>'))
        wash = f'\n <g transform="translate(18 12)">{body}{soup}</g>'
    shift = -2 if open_rim else -22
    shapes = ''.join(f'\n  <path d="{d}"/>' for d in strokes(open_rim, width))
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 1024">\n  <title>Kredenz</title>\n'
            f'  <rect width="1024" height="1024" fill="{paper}"/>\n <g transform="translate(0 {shift})">{wash}\n'
            f' <g fill="{ink}">{shapes}\n </g>\n </g>\n</svg>\n')


def mark_component(width=60):
    """The open bowl for the header, cropped to the drawing and coloured by the surrounding text."""
    global STEP, DIGITS
    STEP, DIGITS = 14, 0
    paths = strokes(True, width)
    STEP, DIGITS = 4, 1
    points = [tuple(map(float, pair.split())) for d in paths for pair in d[1:-1].split('L')]
    left, top = min(x for x, _ in points), min(y for _, y in points)
    right, bottom = max(x for x, _ in points), max(y for _, y in points)
    box = (round(left) - 2, round(top) - 2, round(right - left) + 4, round(bottom - top) + 4)
    body = ''.join(f"\n    <path d=\"{d}\"/>" for d in paths)
    return ('// Generated by design/icons/brush/build.py. Change the drawing there.\n'
            'export function BrandMark({size=32}:{size?:number}){\n'
            f'  return <svg aria-hidden="true" height={{size}} width={{Math.round(size*{box[2]}/{box[3]})}} viewBox="{box[0]} {box[1]} {box[2]} {box[3]}" fill="currentColor">{body}\n'
            '  </svg>\n}\n')


if __name__ == '__main__':
    folder = pathlib.Path(__file__).parent
    frontend = folder.parents[2]
    (frontend / 'public/icon.svg').write_text(icon(open_rim=True, width=52, colour=True))
    (frontend / 'src/BrandMark.tsx').write_text(mark_component())
