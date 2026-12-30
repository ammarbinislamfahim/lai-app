"""Test photos made from real leaves.

Every leaf is a cut-out from an openly licensed flatbed scan (`tests/leaves/`, credits in `tests/leaves/CREDITS.md`).
A scene lays those leaves on white paper beside a printed calibration square, at a scale we choose. Nothing here is a
drawn leaf: colour, veins, spots, serrated edges, stems and insect holes all come from the scans.

Reference area: each cut-out is stored at 400 dpi with an alpha channel holding the exact pixel coverage of a mask taken
on the original 800 or 1200 dpi scan, with a fixed colour-distance threshold that is not the app's own method, leaving out
the scanner's gray shadow. The sum
of that alpha is the leaf's area in cm², whatever scale or angle it is later placed at. Moving the threshold by a
quarter either way changes the area by less than 1 % (2 % for the maple, whose sheet was lit from the side).

Run `python -m tests.leaf_scenes` to rebuild `sample_images/` and the sample photos built into the app.
"""

from dataclasses import dataclass
from functools import lru_cache
import json
import math
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image

LEAF_DIR: Path = Path(__file__).resolve().parent / "leaves"
CUTOUT_PX_PER_CM: float = 400.0 / 2.54

SCENE_WIDTH_PX: int = 3000
SCENE_HEIGHT_PX: int = 2000
TRUE_PX_PER_CM: float = 100.0
CALIB_SIDE_CM: float = 2.00

# Colors in BGR
PAPER_WHITE_BGR: tuple[int, int, int] = (248, 248, 246)
BLUE_SQUARE_BGR: tuple[int, int, int] = (210, 60, 15)     # Strong royal blue (HSV ~111, 236, 210)
RED_SQUARE_BGR: tuple[int, int, int] = (25, 25, 215)      # Strong red (HSV ~0, 223, 215)


@dataclass(frozen=True)
class Leaf:
    """One real leaf: premultiplied BGR and coverage at 400 dpi, and its reference area."""

    name: str
    bgr_pre: np.ndarray
    coverage: np.ndarray
    area_cm2: float


@lru_cache(maxsize=None)
def load_leaf(name: str) -> Leaf:
    """Load a leaf cut-out by file name (for example `oak`)."""
    rgba = np.asarray(Image.open(LEAF_DIR / f"{name}.webp").convert("RGBA"), dtype=np.float32)
    coverage = rgba[:, :, 3] / 255.0
    area = float(coverage.sum(dtype=np.float64)) / CUTOUT_PX_PER_CM**2
    return Leaf(name, rgba[:, :, 2::-1] * coverage[:, :, None], coverage, area)


def blank_paper(width: int = SCENE_WIDTH_PX, height: int = SCENE_HEIGHT_PX) -> np.ndarray:
    """Return an empty sheet of white paper."""
    return np.full((height, width, 3), PAPER_WHITE_BGR, dtype=np.uint8)


def place_leaf(
    canvas: np.ndarray,
    name: str,
    center_px: tuple[float, float],
    px_per_cm: float,
    angle_deg: float = 0.0,
) -> tuple[np.ndarray, float]:
    """Lay a real leaf on `canvas` at true size. Returns its coverage (0..1, full frame) and its area in cm²."""
    leaf = load_leaf(name)
    src_h, src_w = leaf.coverage.shape
    h, w = canvas.shape[:2]
    # Warp at or above the cut-out's own resolution, then average down, so that area is preserved.
    ss = max(1, math.ceil(CUTOUT_PX_PER_CM / px_per_cm))
    k = px_per_cm * ss / CUTOUT_PX_PER_CM
    reach = math.ceil(0.5 * math.hypot(src_w, src_h) * k / ss) + 3
    x0, y0 = int(center_px[0]) - reach, int(center_px[1]) - reach
    side = 2 * reach
    c, s = math.cos(math.radians(angle_deg)) * k, math.sin(math.radians(angle_deg)) * k
    tx, ty = (center_px[0] - x0) * ss, (center_px[1] - y0) * ss
    m = np.array([
        [c, -s, tx - c * src_w / 2 + s * src_h / 2],
        [s, c, ty - s * src_w / 2 - c * src_h / 2],
    ])
    size = (side * ss, side * ss)
    alpha = cv2.warpAffine(leaf.coverage, m, size, flags=cv2.INTER_LINEAR)
    color = cv2.warpAffine(leaf.bgr_pre, m, size, flags=cv2.INTER_LINEAR)
    if ss > 1:
        alpha = cv2.resize(alpha, (side, side), interpolation=cv2.INTER_AREA)
        color = cv2.resize(color, (side, side), interpolation=cv2.INTER_AREA)

    cx0, cy0, cx1, cy1 = max(0, x0), max(0, y0), min(w, x0 + side), min(h, y0 + side)
    part = (slice(cy0 - y0, cy1 - y0), slice(cx0 - x0, cx1 - x0))
    frame = (slice(cy0, cy1), slice(cx0, cx1))
    a = alpha[part][:, :, None]
    canvas[frame] = np.clip(np.round(canvas[frame] * (1.0 - a) + color[part]), 0, 255).astype(np.uint8)
    coverage = np.zeros((h, w), dtype=np.float32)
    coverage[frame] = alpha[part]
    return coverage, leaf.area_cm2


def leaf_mask(name: str, px_per_cm: float = 100.0, angle_deg: float = 0.0, margin_px: int = 40) -> np.ndarray:
    """Return the binary mask (uint8 0/1) of one real leaf with an empty margin around it."""
    src_h, src_w = load_leaf(name).coverage.shape
    side = math.ceil(math.hypot(src_w, src_h) * px_per_cm / CUTOUT_PX_PER_CM) + 2 * margin_px
    coverage, _ = place_leaf(blank_paper(side, side), name, (side / 2, side / 2), px_per_cm, angle_deg)
    return (coverage >= 0.5).astype(np.uint8)


def draw_aa_rotated_square(
    canvas: np.ndarray,
    center_px: tuple[float, float],
    side_px: float,
    angle_deg: float,
    color_bgr: tuple[int, int, int] = BLUE_SQUARE_BGR,
    ss: int = 4,
) -> None:
    """Print a calibration square of exact side `side_px`, anti-aliased by supersampling."""
    h, w = canvas.shape[:2]
    cx, cy = center_px
    r_bound = int(math.ceil(side_px * 0.85)) + 4
    x0, y0 = max(0, int(cx) - r_bound), max(0, int(cy) - r_bound)
    x1, y1 = min(w, int(cx) + r_bound), min(h, int(cy) + r_bound)
    if x1 <= x0 or y1 <= y0:
        return

    xs = (np.arange(x0 * ss, x1 * ss, dtype=np.float32) + 0.5) / float(ss) - float(cx)
    ys = (np.arange(y0 * ss, y1 * ss, dtype=np.float32) + 0.5) / float(ss) - float(cy)
    rad = math.radians(angle_deg)
    ca, sa = float(math.cos(rad)), float(math.sin(rad))
    ux = xs[None, :] * ca + ys[:, None] * sa
    uy = -xs[None, :] * sa + ys[:, None] * ca
    half = 0.5 * float(side_px)
    inside = (np.abs(ux) <= half) & (np.abs(uy) <= half)
    alpha = inside.reshape(y1 - y0, ss, x1 - x0, ss).mean(axis=(1, 3))[:, :, None]
    roi = canvas[y0:y1, x0:x1].astype(np.float32)
    col = np.array(color_bgr, dtype=np.float32)[None, None, :]
    canvas[y0:y1, x0:x1] = np.round(roi * (1.0 - alpha) + col * alpha).astype(np.uint8)


def _cast_shadow(canvas: np.ndarray, coverages: list[np.ndarray], shift_px: float, blur_px: float, depth: float) -> None:
    """Darken the paper beside the leaves with a soft gray shadow. The leaves themselves are left alone."""
    leaves = np.maximum.reduce(coverages)
    move = np.array([[1, 0, shift_px], [0, 1, shift_px]], dtype=np.float64)
    shadow = cv2.GaussianBlur(cv2.warpAffine(leaves, move, leaves.shape[::-1]), (0, 0), blur_px)
    canvas[:] = np.clip(canvas * (1.0 - depth * shadow * (1.0 - leaves))[:, :, None], 0, 255).astype(np.uint8)


def _uneven_light(canvas: np.ndarray, x: tuple[float, float], y: tuple[float, float]) -> None:
    """Apply a left-to-right and top-to-bottom brightness gradient."""
    h, w = canvas.shape[:2]
    light = np.linspace(*x, w)[None, :, None] * np.linspace(*y, h)[:, None, None]
    canvas[:] = np.clip(canvas * light, 0, 255).astype(np.uint8)


# (leaf, x, y, angle) on the 30 x 20 cm sheet, in px at 100 px/cm
FOUR_LEAVES = (("oak", 760, 1120, -14), ("aronia", 1330, 800, 9), ("red_leaf", 1950, 1240, -20), ("ninebark_yellow", 2540, 760, 14))


def _scene(
    leaves: tuple[tuple[str, float, float, float], ...],
    square_bgr: tuple[int, int, int] = BLUE_SQUARE_BGR,
    square_at: tuple[float, float] = (280.0, 280.0),
    turn_deg: float = 0.0,
) -> tuple[np.ndarray, list[np.ndarray], list[float]]:
    """Lay leaves and one 2 cm square on the standard sheet, optionally turning the whole arrangement."""
    canvas = blank_paper()
    ca, sa = math.cos(math.radians(turn_deg)), math.sin(math.radians(turn_deg))
    mid_x, mid_y = SCENE_WIDTH_PX / 2, SCENE_HEIGHT_PX / 2

    def turned(x: float, y: float) -> tuple[float, float]:
        return mid_x + (x - mid_x) * ca - (y - mid_y) * sa, mid_y + (x - mid_x) * sa + (y - mid_y) * ca

    draw_aa_rotated_square(canvas, turned(*square_at), CALIB_SIDE_CM * TRUE_PX_PER_CM, turn_deg, square_bgr)
    placed = [place_leaf(canvas, n, turned(x, y), TRUE_PX_PER_CM, a + turn_deg) for n, x, y, a in leaves]
    return canvas, [p[0] for p in placed], [p[1] for p in placed]


def _save_case(
    output_dir: Path,
    name: str,
    canvas: np.ndarray,
    areas_cm2: list[float],
    description: str,
    px_per_cm: float = TRUE_PX_PER_CM,
    calib_color: str = "blue",
    **extra: Any,
) -> dict[str, Any]:
    """Save a scene as lossless PNG with a JSON file holding its reference values."""
    path = output_dir / f"{name}.png"
    dpi = px_per_cm * 2.54
    Image.fromarray(canvas[:, :, ::-1]).save(path, format="PNG", dpi=(dpi, dpi), optimize=True)
    meta: dict[str, Any] = {
        "image_filename": path.name,
        "description": description,
        "width_px": int(canvas.shape[1]),
        "height_px": int(canvas.shape[0]),
        "true_px_per_cm": float(px_per_cm),
        "calib_side_cm": CALIB_SIDE_CM,
        "calib_color": calib_color,
        "true_leaf_count": len(areas_cm2),
        "true_area_cm2": float(sum(areas_cm2)),
        "per_leaf_areas_cm2": areas_cm2,
        **extra,
    }
    path.with_suffix(".json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return meta


def render_sheet_59(px_per_cm: float = 59.1) -> tuple[np.ndarray, float]:
    """Issue E: one large leaf with a blue and a red 2.00 cm square, turned 2.5°, at 59.1 px/cm."""
    canvas = blank_paper(1600, 1200)
    draw_aa_rotated_square(canvas, (180.0, 180.0), 2.0 * px_per_cm, 2.5, BLUE_SQUARE_BGR, ss=8)
    draw_aa_rotated_square(canvas, (450.0, 180.0), 2.0 * px_per_cm, 2.5, RED_SQUARE_BGR, ss=8)
    _, area = place_leaf(canvas, "knotweed", (960.0, 660.0), px_per_cm, 2.5)
    return canvas, area


LARGE_CASES: dict[str, tuple[str, tuple[tuple[str, float, float, float], ...]]] = {
    "A": ("one large leaf", (("knotweed", 17.0, 16.5, 0),)),
    "B": ("three leaves, 5 to 11 cm wide", (("red_leaf", 11.5, 10.0, 0), ("ninebark_brown", 23.5, 10.0, 0), ("knotweed", 16.0, 22.0, 90))),
    "C": ("one very large, spiky leaf with holes", (("maple", 17.5, 18.0, 0),)),
    "D": ("case B with a cast shadow and uneven light", ()),
}


def render_large_leaf_scene(
    case_id: str,
    scale_px_per_cm: float,
    angle_deg: float = 0.0,
    degraded: bool = False,
    rng_seed: int = 123,
) -> tuple[np.ndarray, dict[str, Any]]:
    """Render large real leaves (cases A to D) on a 32 x 32 cm sheet. Returns `(image_bgr, reference values)`."""
    case = case_id.upper().strip()
    if case not in LARGE_CASES:
        raise ValueError(f"Unknown large-leaf case_id: {case_id}")
    side = max(800, int(round(32.0 * scale_px_per_cm)))
    canvas = blank_paper(side, side)
    ca, sa = math.cos(math.radians(angle_deg)), math.sin(math.radians(angle_deg))

    def to_px(x_cm: float, y_cm: float) -> tuple[float, float]:
        dx, dy = x_cm - 16.0, y_cm - 16.0
        return (16.0 + dx * ca - dy * sa) * scale_px_per_cm, (16.0 + dx * sa + dy * ca) * scale_px_per_cm

    draw_aa_rotated_square(canvas, to_px(4.2, 4.2), CALIB_SIDE_CM * scale_px_per_cm, angle_deg)
    leaves = LARGE_CASES["B" if case == "D" else case][1]
    placed = [place_leaf(canvas, n, to_px(x, y), scale_px_per_cm, a + angle_deg) for n, x, y, a in leaves]
    if case == "D":
        _cast_shadow(canvas, [p[0] for p in placed], 0.4 * scale_px_per_cm, 0.12 * scale_px_per_cm, 0.22)
        _uneven_light(canvas, (0.78, 1.04), (0.84, 1.02))
    if degraded:
        soft = cv2.GaussianBlur(canvas.astype(np.float64), (0, 0), sigmaX=0.8, sigmaY=0.8)
        soft += np.random.default_rng(rng_seed).normal(0.0, 2.5, size=canvas.shape)
        ok, buf = cv2.imencode(".jpg", np.clip(soft, 0, 255).astype(np.uint8), [int(cv2.IMWRITE_JPEG_QUALITY), 90])
        assert ok
        canvas = cv2.imdecode(buf, cv2.IMREAD_COLOR)

    areas = [p[1] for p in placed]
    return canvas, {
        "case_id": case,
        "description": LARGE_CASES[case][0],
        "true_px_per_cm": float(scale_px_per_cm),
        "degraded": degraded,
        "true_leaf_count": len(areas),
        "true_area_cm2": float(sum(areas)),
        "per_leaf_areas_cm2": areas,
    }


def generate_leaf_images(output_dir: Path | str) -> dict[str, dict[str, Any]]:
    """Write the numbered test photos and their reference values to `output_dir`."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    done: dict[str, dict[str, Any]] = {}

    def save(name: str, canvas: np.ndarray, areas: list[float], description: str, **extra: Any) -> None:
        done[name] = _save_case(out, name, canvas, areas, description, **extra)

    clean, covers, areas = _scene(FOUR_LEAVES)
    save("01_clean_standard", clean, areas, "Four real leaves (green, orange, red, yellow) and a blue 2 cm square")

    canvas, _, one = _scene((("boxelder", 1500, 1000, 90),))
    canvas[1030:1034, 960:964] = PAPER_WHITE_BGR  # a speck of glare, too small to be a hole
    save("02_leaf_with_hole", canvas, one, "Real leaf with insect holes, which must stay excluded, and one 4 px speck of glare")

    noise = np.random.default_rng(42).normal(0.0, 4.5, size=clean.shape)
    save("03_mild_gaussian_noise", np.clip(clean + noise, 0, 255).astype(np.uint8), areas, "Scene 01 with sensor noise (sigma 4.5)")

    canvas = clean.copy()
    _cast_shadow(canvas, covers, 38.0, 18.0, 0.26)
    save("04_soft_gray_shadow", canvas, areas, "Scene 01 with soft gray shadows beside the leaves")

    canvas = clean.copy()
    _uneven_light(canvas, (0.82, 1.04), (0.88, 1.02))
    save("05_brightness_gradient", canvas, areas, "Scene 01 under uneven light")

    canvas, _, turned = _scene(FOUR_LEAVES, square_at=(420.0, 330.0), turn_deg=7.0)
    save("06_rotated_image", canvas, turned, "Square and leaves turned by 7 degrees")

    canvas = clean.copy()
    for x, y, r in ((450, 620, 8), (1130, 1500, 6), (1900, 500, 9), (2500, 1500, 7), (1500, 1700, 5), (300, 1750, 10)):
        cv2.circle(canvas, (x, y), r, (40, 80, 50), thickness=-1)
    save("07_dust_specks", canvas, areas, "Scene 01 with six specks of soil (under 0.05 cm² each) that must be ignored")

    canvas, _, dry = _scene((("oak", 800, 1100, 0), ("ninebark_yellow", 1550, 900, 0), ("ninebark_brown", 2300, 1050, 0)))
    save("08_yellow_brown_leaves", canvas, dry, "Green, yellow and brown leaves together")

    canvas, _, both = _scene((("oak", 1400, 1000, 0), ("aronia", 2900, 1000, 0)), square_bgr=RED_SQUARE_BGR)
    save("09_border_and_red_calib", canvas, both[:1], "Red square, one whole leaf, and one leaf cut off by the edge of the photo",
         calib_color="red", expects_border_warning=True)

    canvas, _, big = _scene((("knotweed", 1700, 1050, 0),))
    draw_aa_rotated_square(canvas, (620.0, 280.0), 200.0, 0.0, RED_SQUARE_BGR)
    save("10_extra_calib_square", canvas, big, "Blue square, an extra red square that must be excluded, and one large leaf",
         expects_extra_square_warning=True)

    canvas, _, red = _scene((("red_leaf", 1500, 1000, 0),))
    save("11_red_leaf", canvas, red, "Blue square and a red leaf, which must be measured and not taken for a square")

    canvas, sheet = render_sheet_59()
    save("12_sheet_59_1_px_per_cm", canvas, [sheet], "One large leaf, blue and red squares, at 59.1 px/cm", px_per_cm=59.1)
    return done


def build_app_samples(output_dir: Path | str) -> None:
    """Write the sample photos shown on the app's start screen (200 dpi) and their thumbnails."""
    out, s = Path(output_dir), 200 / 2.54
    (out / "thumbs").mkdir(parents=True, exist_ok=True)

    def sheet(w_cm: float, h_cm: float, square: tuple[float, float], color: tuple[int, int, int], *leaves: tuple[str, float, float, float]) -> np.ndarray:
        canvas = np.full((round(h_cm * s), round(w_cm * s), 3), 254, dtype=np.uint8)
        draw_aa_rotated_square(canvas, (square[0] * s, square[1] * s), 2.0 * s, 0.0, color, ss=8)
        for name, x, y, angle in leaves:
            place_leaf(canvas, name, (x * s, y * s), s, angle)
        return canvas

    tilted = sheet(27, 19, (3, 3), BLUE_SQUARE_BGR, ("oak", 7.6, 9.6, -8), ("knotweed", 15.2, 9.8, 0), ("aronia", 23.4, 9.2, 8))
    h, w = tilted.shape[:2]
    seen = np.array([[w * 0.046, h * 0.05], [w * 0.954, h * 0.0375], [w * 0.992, h * 0.975], [w * 0.008, h * 0.9875]], dtype=np.float32)
    flat = np.array([[0, 0], [w, 0], [w, h], [0, h]], dtype=np.float32)
    tilted = cv2.warpPerspective(tilted, cv2.getPerspectiveTransform(flat, seen), (w, h), borderValue=(254, 254, 254))

    photos = {
        "22_autumn_leaves": sheet(26, 17, (2.6, 2.6), BLUE_SQUARE_BGR, ("aronia", 6.0, 9.6, -8), ("ninebark_yellow", 12.0, 7.4, 6), ("ninebark_brown", 17.6, 9.8, -6), ("red_leaf", 22.8, 7.4, 10)),
        "23_maple_with_holes": sheet(20, 18, (2.4, 2.4), BLUE_SQUARE_BGR, ("maple", 11.0, 9.6, 0)),
        "24_red_leaf": sheet(14, 12, (2.4, 2.4), BLUE_SQUARE_BGR, ("red_leaf", 8.0, 6.2, 0)),
        "25_oak_red_square": sheet(14, 13, (2.4, 2.4), RED_SQUARE_BGR, ("oak", 8.0, 6.5, 0)),
        "26_tilted_photo": tilted,
    }
    for name, canvas in photos.items():
        photo = Image.fromarray(canvas[:, :, ::-1])
        photo.save(out / f"{name}.jpg", quality=90, dpi=(200, 200), optimize=True)
        photo.thumbnail((216, 216), Image.Resampling.LANCZOS)
        photo.save(out / "thumbs" / f"{name}.jpg", quality=86, optimize=True)


if __name__ == "__main__":
    ROOT = Path(__file__).resolve().parent.parent
    print(f"Wrote {len(generate_leaf_images(ROOT / 'sample_images'))} test photos.")
    build_app_samples(ROOT / "app" / "static" / "samples")
