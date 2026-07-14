#!/usr/bin/env python3
"""Draw the B1-014 application icon using Pillow only."""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter


SIZE = 1024
HERE = Path(__file__).resolve().parent
OUT = HERE / "assets" / "icon_1024.png"


def main() -> None:
    image = Image.new("RGBA", (SIZE, SIZE), "#11100d")
    draw = ImageDraw.Draw(image)

    # Ambient frame and scanner rings.
    draw.rounded_rectangle((36, 36, 988, 988), radius=170, fill="#171610", outline="#4a4230", width=10)
    for inset, color, width in ((150, "#403a2a", 5), (225, "#332f24", 4), (310, "#2b281f", 3)):
        draw.ellipse((inset, inset, SIZE - inset, SIZE - inset), outline=color, width=width)

    # Glow on a separate layer.
    glow = Image.new("RGBA", image.size, (0, 0, 0, 0))
    glow_draw = ImageDraw.Draw(glow)
    for x, y in ((417, 361), (611, 345), (512, 680)):
        glow_draw.ellipse((x - 42, y - 42, x + 42, y + 42), fill=(241, 197, 85, 160))
    glow = glow.filter(ImageFilter.GaussianBlur(28))
    image.alpha_composite(glow)
    draw = ImageDraw.Draw(image)

    metal = "#bca873"
    metal_light = "#d0ba82"
    metal_dark = "#716448"
    outline = "#443c2e"

    # Antenna and neck.
    draw.line((585, 247, 655, 92), fill=metal_dark, width=26)
    draw.ellipse((633, 66, 681, 114), fill="#d5ba72", outline=outline, width=12)
    draw.polygon(((442, 503), (582, 503), (607, 610), (416, 610)), fill=metal_dark, outline=outline)
    for y in (530, 565):
        draw.line((438, y, 588, y), fill=metal_light, width=14)

    # Head.
    head = ((275, 286), (331, 188), (475, 158), (625, 187), (699, 274), (668, 466), (590, 520), (407, 522), (305, 453))
    draw.polygon(head, fill=metal, outline=outline)
    draw.line(head + (head[0],), fill=outline, width=18, joint="curve")
    draw.polygon(((292, 300), (674, 250), (679, 383), (284, 416)), fill="#5e5540")
    draw.polygon(((287, 423), (671, 391), (639, 478), (325, 493)), fill=metal_light, outline="#766747")

    # Eyes.
    for x, y in ((417, 361), (611, 345)):
        draw.ellipse((x - 26, y - 26, x + 26, y + 26), fill="#f1c555")
        draw.ellipse((x - 8, y - 8, x + 8, y + 8), fill="#fff1ad")
    draw.line((399, 459, 580, 445), fill="#3f382b", width=18)

    # Compact torso mark for recognizability at larger sizes.
    draw.polygon(((382, 610), (641, 610), (690, 822), (334, 822)), fill="#9f8b5f", outline=outline)
    draw.line(((382, 610), (641, 610), (690, 822), (334, 822), (382, 610)), fill=outline, width=18)
    draw.rectangle((425, 650, 600, 779), fill="#282a22", outline="#c0a86f", width=14)
    draw.ellipse((477, 675, 549, 747), fill="#f1c555")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    image.save(OUT)
    print(OUT)


if __name__ == "__main__":
    main()
