"""Render original folder covers and a cold-start Classic Home study."""
import argparse
import json
from functools import lru_cache
from io import BytesIO
from PIL import Image, ImageDraw, ImageFont, ImageOps
import requests

from build import DOCS, GENRES, HOME, NEW_GENRES, ROOT, catalog_path

INK = "#F7F5F3"
FONT_URL = ("https://raw.githubusercontent.com/google/fonts/main/ofl/inter/"
            "Inter%5Bopsz%2Cwght%5D.ttf")
COVERS = DOCS / "covers"
# Field, projection beam, highlight and type. Each set uses the same aperture.
PALETTES = {
    "action": ("#AE351F", "#F25635", "#FF9C56", "#FFF4E7"),
    "comedy": ("#A32668", "#E44F8F", "#FFABCE", "#FFF3F8"),
    "thriller": ("#4F296A", "#8951AC", "#D59FEB", "#FFF4FF"),
    "sci-fi": ("#06567F", "#138EB5", "#78DEF9", "#EBFBFF"),
    "horror": ("#164B38", "#23825D", "#80D5A1", "#F3FFF5"),
    "drama": ("#632F21", "#B56B3E", "#FFBD7B", "#FFF2E4"),
    "romance": ("#821F42", "#C94C6F", "#FFA3AC", "#FFF3F5"),
    "documentary": ("#214B4B", "#3F8282", "#A0DBCA", "#F1FFFB"),
}


BEAM_ANGLES = {
    "action": (435, 435), "comedy": (625, 353), "thriller": (730, 532),
    "sci-fi": (505, 398), "horror": (325, 339),
    "drama": (410, 355), "romance": (645, 470), "documentary": (440, 540),
}


def download(session, url):
    response = session.get(url, timeout=(8, 20))
    response.raise_for_status()
    return BytesIO(response.content)


def load_fonts(session):
    font_bytes = download(session, FONT_URL).getvalue()

    @lru_cache(maxsize=None)
    def font(size, weight=500):
        face = ImageFont.truetype(BytesIO(font_bytes), size)
        face.set_variation_by_axes([24, weight])
        return face

    return font


def render_cover(font, title, palette, angle):
    field, beam, highlight, ink = palette
    image = Image.new("RGB", (1280, 720), field)
    draw = ImageDraw.Draw(image)
    # One cropped beam, with a hard bright edge as it crosses the frame.
    left, height = angle
    origin = (1490, height)
    draw.polygon([(left, 0), (1180, 0), origin], fill=beam)
    draw.polygon([(1000, 0), (1180, 0), origin], fill=highlight)
    size = 172
    while font(size, 775).getlength(title) > 1100:
        size -= 2
    draw.text((82, 568), title, font=font(size, 775), fill=ink, anchor="ls")
    return image.resize((640, 360), Image.Resampling.LANCZOS)


def paste_card(canvas, image, box, focused=False, radius=10):
    x, y, width, height = box
    card = ImageOps.fit(image.convert("RGB"), (width, height), Image.Resampling.LANCZOS)
    mask = Image.new("L", (width, height))
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, width - 1, height - 1), radius, fill=255)
    canvas.paste(card, (x, y), mask)
    draw = ImageDraw.Draw(canvas)
    if focused:
        draw.rounded_rectangle((x - 5, y - 5, x + width + 4, y + height + 4),
                               radius + 5, outline="#FBFAF6", width=4)
    else:
        draw.rounded_rectangle((x, y, x + width - 1, y + height - 1),
                               radius, outline="#555860", width=1)


def sidebar(draw):
    draw.line((105, 50, 105, 1030), fill="#212226", width=1)
    color = "#9C9CA5"
    draw.ellipse((34, 55, 70, 91), outline=color, width=2)
    draw.ellipse((47, 64, 57, 74), outline=color, width=2)
    draw.arc((42, 76, 62, 87), 195, 345, fill=color, width=2)
    draw.ellipse((41, 127, 58, 144), outline=color, width=3)
    draw.line((55, 142, 64, 151), fill=color, width=3)
    draw.rounded_rectangle((27, 171, 79, 223), radius=15, fill="#282A30")
    draw.line([(40, 195), (53, 184), (67, 195), (64, 197), (64, 208),
               (56, 208), (56, 201), (50, 201), (50, 208), (43, 208),
               (43, 197), (40, 195)], fill=INK, width=2, joint="curve")
    for x, y in ((43, 252), (55, 252), (43, 264), (55, 264)):
        draw.rounded_rectangle((x, y, x + 9, y + 9), radius=2, outline=color, width=2)
    draw.rounded_rectangle((42, 303, 64, 324), radius=3, outline=color, width=2)
    draw.line((47, 310, 59, 310), fill=color, width=2)
    draw.line((47, 317, 59, 317), fill=color, width=2)
    draw.ellipse((42, 987, 64, 1009), outline=color, width=2)
    draw.ellipse((49, 994, 57, 1002), outline=color, width=2)


def mockup(session, font, covers, shelves, output):
    canvas = Image.new("RGB", (1920, 1080), "#000000")
    draw = ImageDraw.Draw(canvas)
    sidebar(draw)

    for kind, title, items, y, selected in shelves:
        draw.text((145, y - 23), title, font=font(37, 665), fill=INK, anchor="ls")
        for i, item in enumerate(items):
            if kind == "posters":
                with Image.open(download(session, item["poster"])) as image:
                    paste_card(canvas, image, (145 + i * 215, y, 180, 270), selected and i == 0)
            else:
                paste_card(canvas, covers[item], (145 + i * 343, y, 315, 177), selected and i == 0)

    canvas.save(ROOT / output, quality=94, subsampling=0, optimize=True)


def posters(slug, title, kind, y, selected=False):
    data = json.loads(catalog_path(kind, slug).read_text(encoding="utf-8"))
    return "posters", title, data["metas"][:8], y, selected


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--covers-only", action="store_true", help="Skip Home study mockups")
    args = parser.parse_args()
    COVERS.mkdir(parents=True, exist_ok=True)
    with requests.Session() as session:
        font = load_fonts(session)
        covers = {}
        for slug, title, _ in GENRES + NEW_GENRES:
            path = COVERS / f"{slug}.jpg"
            if not path.exists():
                cover = render_cover(font, title, PALETTES[slug], BEAM_ANGLES[slug])
                cover.save(path, quality=89, subsampling=0, optimize=True)
            with Image.open(path) as image:
                covers[slug] = image.copy()
        if args.covers_only:
            print(f"Ready: {len(covers)} landscape covers.")
            return
        browse = ("covers", "Browse by Genre", [slug for slug, _, _ in GENRES + NEW_GENRES][:5], 842, False)
        mockup(session, font, covers, [
            posters(*HOME[0], 134, True),
            posters(*HOME[1], 488),
            posters(*HOME[2], 842),
        ], "mockup.jpg")
        mockup(session, font, covers, [
            posters(*HOME[2], 134, True),
            posters(*HOME[3], 488),
            browse,
        ], "mockup-2.jpg")
    print("Prepared eight landscape covers and rendered two 1920 x 1080 Home mockups.")


if __name__ == "__main__":
    main()
