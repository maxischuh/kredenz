#!/usr/bin/env python3
"""Builds the app icons as layered Icon Composer files, plus the pictures for the settings.

python3 ios/Tools/icons.py [--out FOLDER]   needs fontTools, Pillow and Xcode 27

The bowl and its steam come from frontend/public/icon.svg, the letters from the bundled fonts.
Every icon has its own dark colors; iOS makes the clear and tinted looks from the same layers.
"""
import argparse, json, re, shutil, subprocess, sys
from pathlib import Path

from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
FONTS = ROOT / "ios/Kredenz/Resources/Fonts"
DRAWN = re.findall(r'<path[^>]*\sd="([^"]+)"', (ROOT / "frontend/public/icon.svg").read_text())
BODY, INK, CURLS = DRAWN[0], DRAWN[1:4], DRAWN[4:7]


def path(*shapes, move="translate(0 -2)"):
    return f'<g transform="{move}">' + "".join(f'<path d="{d}"/>' for d in shapes) + "</g>"


def letter(font, character, height, x, y, weight=None):
    """One letter as a shape, centered on x and standing on y."""
    face = TTFont(FONTS / font)
    if weight:
        face = instantiateVariableFont(face, {"wght": weight})
    glyphs = face.getGlyphSet()
    glyph = glyphs[face.getBestCmap()[ord(character)]]
    box = BoundsPen(glyphs)
    glyph.draw(box)
    left, bottom, right, top = box.bounds
    scale = height / (top - bottom)
    pen = SVGPathPen(glyphs, lambda value: f"{value:.1f}")
    glyph.draw(TransformPen(pen, (scale, 0, 0, -scale, x - scale * (left + right) / 2, y + scale * bottom)))
    return f'<path d="{pen.getCommands()}"/>'


# The smooth bowl: one closed shape, so the glass has a broad surface to bend light in.
BOWL = '<path d="M164 520Q164 492 192 492H832Q860 492 860 520C860 672 760 776 652 806V826Q652 852 626 852H398Q372 852 372 826V806C264 776 164 672 164 520Z"/>'
SOUP = '<ellipse cx="512" cy="492" rx="286" ry="78"/>'
STEAM = path(*CURLS, move="translate(0 -8)")


def layer(name, art, day, night, plain="#ffffff"):
    """`plain` is the gray for the clear and tinted looks, where only brightness tells shapes apart."""
    return {"name": name, "art": art, "day": day, "night": night, "plain": plain}


def group(*layers, translucency=0.0, shadow=0.4):
    return {"layers": layers, "translucency": translucency, "shadow": shadow}


def bowl(day, night):
    """The smooth bowl in three colors: bowl, soup and steam."""
    return [group(layer("steam", STEAM, day[2], night[2])),
            group(layer("bowl", BOWL, day[0], night[0]), translucency=0.35),
            group(layer("soup", SOUP, day[1], night[1], "#b4b4b4"))]


# From front to back, as in Icon Composer. A background is one color or a gradient from top to bottom.
ICONS = {
    "AppIcon": (("#fff7f5", "#fde3dc"), ("#4a1a0c", "#210a05"), [
        group(layer("lines", path(*INK), "#7c2d12", "#ffd9bd"), layer("steam", path(*CURLS), "#7c2d12", "#ffd9bd")),
        group(layer("soup", '<ellipse cx="530" cy="518" rx="286" ry="56"/>', "#f97316", "#ff8a35", "#c4c4c4")),
        group(layer("body", path(BODY, move="translate(18 10)"), "#fdd8be", "#8f3d1c", "#7d7d7d"), shadow=0.2)]),
    "IconOrange": (("#ff9a4a", "#ee5a08"), ("#5c2006", "#260b02"), bowl(("#fff6ee", "#ffd08a", "#fff6ee"), ("#ff8a35", "#ffd08a", "#ffc59a"))),
    "IconSage": (("#c9dcc0", "#8fb088"), ("#26402b", "#0e1c12"), bowl(("#2f5a3b", "#fff1c9", "#2f5a3b"), ("#a9cfa2", "#fff1c9", "#d3e8cd"))),
    "IconPlum": (("#7a2450", "#43102d"), ("#33091f", "#12030b"), bowl(("#ffd3df", "#f97316", "#ffd3df"), ("#d9698f", "#ff9a4a", "#ffc2d3"))),
    "IconInitial": (("#fff7f5", "#fde3dc"), ("#4a1a0c", "#210a05"), [
        group(layer("letter", letter("Federo-Regular.ttf", "K", 610, 520, 817), "#f26a10", "#ff9a4a"))]),
    "IconItalic": (("#8a3416", "#541c0a"), ("#2a0f07", "#0f0502"), [
        group(layer("letter", letter("EBGaramond-Italic.ttf", "k", 660, 512, 842, 700), "#ffe9da", "#ffb27d"))]),
    "IconSoup": (("#ffd9bd", "#ffb27d"), ("#4a1a0c", "#210a05"), [
        group(layer("bowl", BOWL, "#f26a10", "#e8620c", "#d0d0d0"), translucency=0.5),
        group(layer("letter", letter("Federo-Regular.ttf", "K", 530, 520, 712), "#7c2d12", "#ffe3cf"))]),
    "IconSteam": (("#ffe9da", "#ffc59a"), ("#3a1409", "#160603"), [
        group(layer("steam", path(*CURLS, move="translate(-572 -118) scale(2.1)"), "#c2410c", "#ff9a4a"))]),
}


def composer():
    """The renderer inside Icon Composer; the tool of the same name for xcrun is another one."""
    developer = Path(subprocess.run(["xcode-select", "-p"], capture_output=True, text=True, check=True).stdout.strip())
    return developer.parent / "Applications/Icon Composer.app/Contents/Executables/ictool"


def color(code):
    return "srgb:" + ",".join(f"{int(code[i:i + 2], 16) / 255:.5f}" for i in (1, 3, 5)) + ",1.00000"


def looks(day, night, plain=None):
    found = [{"value": fill(day)}, {"appearance": "dark", "value": fill(night)}]
    return {"fill-specializations": found + ([{"appearance": "tinted", "value": fill(plain)}] if plain else [])}


def fill(value):
    if isinstance(value, str):
        return {"solid": color(value)}
    return {"linear-gradient": [color(value[0]), color(value[1])], "orientation": {"start": {"x": 0.5, "y": 0}, "stop": {"x": 0.5, "y": 1}}}


def write(folder, name, icon):
    day, night, groups = icon
    target = folder / f"{name}.icon"
    shutil.rmtree(target, ignore_errors=True)
    (target / "Assets").mkdir(parents=True)
    described = []
    for number, part in enumerate(groups):
        layers = []
        for item in part["layers"]:
            file = f"{item['name']}.svg"
            (target / "Assets" / file).write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="1024" height="1024" viewBox="0 0 1024 1024">{item["art"]}</svg>\n')
            layers.append({"image-name": file, "name": item["name"], "glass": True, **looks(item["day"], item["night"], item["plain"])})
        described.append({"layers": layers, "shadow": {"kind": "neutral", "opacity": part["shadow"]}, "specular": True,
                          "translucency": {"enabled": part["translucency"] > 0, "value": part["translucency"] or 0.5}})
    content = {**looks(day, night), "groups": described, "supported-platforms": {"squares": ["iOS"]}}
    (target / "icon.json").write_text(json.dumps(content, indent=2, sort_keys=True) + "\n")
    return target


def render(icon, look, size, file):
    done = subprocess.run([str(composer()), str(icon), "--export-image", "--output-file", str(file), "--platform", "iOS", "--rendition", look,
                           "--width", str(size), "--height", str(size), "--scale", "1"], capture_output=True, text=True)
    if done.returncode or not file.exists():
        sys.exit(f"{icon.name} {look}: {done.stdout}{done.stderr}")
    with Image.open(file) as picture:  # eight bits per color are plenty and a fraction of the size
        profile, small = picture.info.get("icc_profile"), picture.convert("RGBA")
    small.save(file, optimize=True, icc_profile=profile)


def main():
    options = argparse.ArgumentParser(description=__doc__)
    options.add_argument("--out", type=Path, help="write icons and all looks here instead of into the app")
    out = options.parse_args().out
    if out:
        out.mkdir(parents=True, exist_ok=True)
        for name, icon in ICONS.items():
            file = write(out, name, icon)
            for look in ("Default", "Dark", "ClearLight", "ClearDark", "TintedLight", "TintedDark"):
                render(file, look, 256, out / f"{name}-{look}.png")
        return
    resources = ROOT / "ios/Kredenz/Resources"
    for name, icon in ICONS.items():
        file = write(resources, name, icon)
        pictures = resources / "Assets.xcassets/Icons" / f"{name}Preview.imageset"
        pictures.mkdir(parents=True, exist_ok=True)
        render(file, "Default", 216, pictures / "light.png")
        render(file, "Dark", 216, pictures / "dark.png")
        dark = [{"appearance": "luminosity", "value": "dark"}]
        (pictures / "Contents.json").write_text(json.dumps({"images": [
            {"filename": "light.png", "idiom": "universal", "scale": "3x"},
            {"appearances": dark, "filename": "dark.png", "idiom": "universal", "scale": "3x"},
        ], "info": {"author": "xcode", "version": 1}}, indent=2) + "\n")


if __name__ == "__main__":
    main()
