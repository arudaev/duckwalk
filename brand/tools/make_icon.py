"""Draw the desktop app's icon: Harold in colour, from his master drawing.

The Flipper sprites are 1-bit outlines; on a computer Harold gets his real
colours (docs/brand.md): `duck` yellow inside the outline, an orange beak,
`ink` lines and eye, and a white glint in the eye. The pixels stay sharp: each
grid cell becomes a square block, never smoothed.

    pip install pillow
    python brand/tools/make_icon.py

The tray icon's frames come from make_tray.py. Writes:
    desktop/app/assets/duckwalk.ico        16 to 256 px, for the Windows exe
    .claude-plugin/icon.png                the Claude Code plugin's icon, 512 px
    site/harold.png                        the website's logo and tab icon
"""

from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "brand" / "source" / "harold-24.txt"
OUT = ROOT / "desktop" / "app" / "assets"

INK = (0x1F, 0x1B, 0x16, 255)
DUCK = (0xFF, 0xD2, 0x3F, 255)
BEAK = (0xFE, 0x8A, 0x2C, 255)
GLINT = (0xFD, 0xFC, 0xF8, 255)
CLEAR = (0, 0, 0, 0)

# Christmas (#214): the Flipper app's hat (HAT and BOBBLE in app/home.c),
# pixel for pixel, sitting where it sits there: from six rows above the top
# of his head to two rows down. Worn in the tray (make_tray.py), the app icon
# and the website's logo. On for the season's release, then off.
CHRISTMAS = False
RED = (0xD8, 0x3A, 0x2E, 255)
DEEP_RED = (0x8C, 0x1F, 0x18, 255)
FLIPPER_HAT = [
    "......#####.........",
    ".....########.......",
    "....##..######......",
    "...#oo#..#######....",
    "...#oo#..########...",
    "....##..############",
    "........#oooooooooo#",
    "........############",
]
HAT_TOP = -6  # the hat's first row, against the top of his head


def hat_cells():
    """The Flipper's hat in colour. Where the Flipper's is black ('#') it is
    red inside and a deep red at its edge: that frames the white on a light
    taskbar and still shows on a dark one, where near-black ink would vanish,
    and the tip with it. 'o' is white."""
    rows = [row.ljust(24, ".") for row in FLIPPER_HAT]

    def at(y, x):
        return rows[y][x] if 0 <= y < len(rows) and 0 <= x < 24 else "."

    cells = {}
    for y, row in enumerate(rows):
        for x, ch in enumerate(row):
            if ch == "o":
                cells[(y, x)] = GLINT
            elif ch == "#":
                edge = any(at(y + dy, x + dx) != "#" for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)))
                cells[(y, x)] = DEEP_RED if edge else RED
    return cells


def grid() -> list[list[bool]]:
    rows = [line.strip() for line in SOURCE.read_text().splitlines() if line.strip()]
    return [[c == "#" for c in row] for row in rows]


def colours(ink: list[list[bool]]) -> list[list[tuple]]:
    """Ink stays ink; every enclosed area gets its colour: the biggest is the
    body, one right of the head is the beak, a single cell is the eye's glint."""
    h, w = len(ink), len(ink[0])
    label = [[-1] * w for _ in range(h)]
    areas = []
    for y in range(h):
        for x in range(w):
            if ink[y][x] or label[y][x] != -1:
                continue
            cells, stack, edge = [], [(x, y)], False
            label[y][x] = len(areas)
            while stack:
                cx, cy = stack.pop()
                cells.append((cx, cy))
                edge |= cx in (0, w - 1) or cy in (0, h - 1)
                for nx, ny in ((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)):
                    if 0 <= nx < w and 0 <= ny < h and not ink[ny][nx] and label[ny][nx] == -1:
                        label[ny][nx] = len(areas)
                        stack.append((nx, ny))
            areas.append((cells, edge))
    body = max((i for i, (cells, edge) in enumerate(areas) if not edge), key=lambda i: len(areas[i][0]))
    out = [[INK if ink[y][x] else CLEAR for x in range(w)] for y in range(h)]
    for i, (cells, edge) in enumerate(areas):
        if edge:
            continue  # outside Harold
        if i == body:
            fill = DUCK
        elif len(cells) <= 2:
            fill = GLINT
        elif min(x for x, _ in cells) >= w * 3 // 4:
            fill = BEAK
        else:
            fill = DUCK
        for x, y in cells:
            out[y][x] = fill
    return out


def render(pixels: list[list[tuple]], size: int, grey: bool = False) -> Image.Image:
    """Harold centred on a square canvas, each cell a whole number of pixels."""
    h, w = len(pixels), len(pixels[0])
    if size < max(w, h):
        # Smaller than the drawing (16 px): draw at 24 and scale down once.
        return render(pixels, max(w, h), grey).resize((size, size), Image.LANCZOS)
    cell = size // max(w, h)
    img = Image.new("RGBA", (size, size), CLEAR)
    ox, oy = (size - w * cell) // 2, (size - h * cell) // 2
    for y, row in enumerate(pixels):
        for x, c in enumerate(row):
            if c[3] == 0:
                continue
            if grey:
                level = (c[0] * 3 + c[1] * 6 + c[2]) // 10
                c = (level, level, level, 140)
            for dy in range(cell):
                for dx in range(cell):
                    img.putpixel((ox + x * cell + dx, oy + y * cell + dy), c)
    return img


def with_hat(pixels: list[list[tuple]]) -> list[list[tuple]]:
    """Harold with the hat on: six rows on top for it, the hat over his head."""
    w = len(pixels[0])
    out = [[CLEAR] * w for _ in range(-HAT_TOP)] + [row[:] for row in pixels]
    for (r, c), col in hat_cells().items():
        out[r][c] = col
    return out


def site_logo() -> None:
    """The website's logo and tab icon: the Flipper sprite in black, and with
    the hat on, the Flipper's hat in black too (the band and bobble stay
    open). His head starts a row down in the sprite."""
    sprite = Image.open(ROOT / "app" / "images" / "harold_idle_24x25.png").convert("RGBA")
    top = -HAT_TOP - 1 if CHRISTMAS else 0
    logo = Image.new("RGBA", (sprite.width, sprite.height + top), CLEAR)
    for y in range(sprite.height):
        for x in range(sprite.width):
            if sprite.getpixel((x, y))[0] < 128:
                logo.putpixel((x, y + top), (0, 0, 0, 255))
    if CHRISTMAS:
        for r, row in enumerate(FLIPPER_HAT):
            for c, ch in enumerate(row):
                if ch == "#":
                    logo.putpixel((c, r), (0, 0, 0, 255))
                elif ch == "o":
                    logo.putpixel((c, r), CLEAR)
    logo.save(ROOT / "site" / "harold.png")


def main() -> None:
    pixels = colours(grid())
    icon = with_hat(pixels) if CHRISTMAS else pixels
    OUT.mkdir(parents=True, exist_ok=True)
    sizes = [16, 24, 32, 48, 64, 128, 256]
    big = render(icon, 256)
    big.save(OUT / "duckwalk.ico", sizes=[(s, s) for s in sizes], append_images=[render(icon, s) for s in sizes])
    # The Claude Code plugin's icon (.claude-plugin/icon.png): 512 px, square,
    # and no hat: it isn't seasonal.
    render(pixels, 512).save(ROOT / ".claude-plugin" / "icon.png")
    site_logo()
    print(f"wrote {OUT.relative_to(ROOT)}: duckwalk.ico, site/harold.png")


if __name__ == "__main__":
    main()
