"""Pipeline tests on photos made from real leaves (see `tests/leaf_scenes.py`).

The limits below are what the app achieves on real leaves. Two faults found with real photos are covered here: shiny or
pale parts of a leaf dropped from the area, and coloured shadows counted as leaf.

- Item 1.3: large leaves (cases A to D at 100, 60, 40 and 25 px/cm, 0° and 17°, clean and JPEG 90 + blur + noise).
- Item 5: ImageJ validation template, guide, and `compare.py`.
- Item 6: no deprecation warnings during segmentation cleanup.
- Issue B and Item C: an extra calibration square is excluded with a warning; a red leaf is not.
- Issue E: area-based scale stays exact at 59.1 px/cm.
"""

import json
from pathlib import Path
import warnings

import cv2
import numpy as np
import pytest

from app import config
from app.pipeline import segmentation as seg_mod
from app.pipeline.calibration import CalibrationResult, detect_calibration
from app.pipeline.lai import calculate_lai
from app.pipeline.loader import load_image
from app.pipeline.measurement import MeasurementResult, measure_leaves
from app.pipeline.quality import evaluate_quality
from app.pipeline.segmentation import SegmentationResult, _normalize_illumination_legacy, segment_leaves
from tests.leaf_scenes import (
    BLUE_SQUARE_BGR,
    PAPER_WHITE_BGR,
    blank_paper,
    draw_aa_rotated_square,
    generate_leaf_images,
    leaf_mask,
    load_leaf,
    place_leaf,
    render_large_leaf_scene,
    render_sheet_59,
)
from validation.compare import compare_validation_csv

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "sample_images"
VALIDATION_DIR = Path(__file__).resolve().parent.parent / "validation"

MAX_AREA_ERROR_PCT = 0.5          # one photo, at or above the app's 50 px/cm resolution warning
MAX_AREA_ERROR_LOW_RES_PCT = 1.0  # one photo, below it
MAX_MEAN_BIAS_PCT = 0.3


@pytest.fixture(scope="session", autouse=True)
def ensure_leaf_images() -> None:
    if not (SAMPLE_DIR / "10_extra_calib_square.json").exists():
        generate_leaf_images(SAMPLE_DIR)


def _measure(image_bgr: np.ndarray, color: str = "blue") -> tuple[CalibrationResult, SegmentationResult, MeasurementResult]:
    cal = detect_calibration(image_bgr, known_side_cm=2.0, color=color)
    assert cal.px_per_cm is not None
    seg = segment_leaves(image_bgr, cal.px_per_cm, cal.calibration_square_mask, known_side_cm=2.0)
    return cal, seg, measure_leaves(seg.leaf_mask, cal.px_per_cm)


def _error_pct(measured: float, true: float) -> float:
    return (measured - true) / true * 100.0


def _photo(name: str) -> tuple[np.ndarray, dict]:
    meta = json.loads((SAMPLE_DIR / f"{name}.json").read_text(encoding="utf-8"))
    return load_image(SAMPLE_DIR / meta["image_filename"]).image_bgr, meta


def test_area_and_count_on_every_leaf_photo() -> None:
    """Photos 01 to 09: right number of leaves, area within the limit, and no deprecation warnings."""
    errors: list[float] = []
    names = sorted(p.stem for p in SAMPLE_DIR.glob("0*.json"))
    assert len(names) == 9
    for name in names:
        image, meta = _photo(name)
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", DeprecationWarning)
            _, seg, meas = _measure(image, meta["calib_color"])
        assert not [w for w in caught if issubclass(w.category, DeprecationWarning)]
        assert seg.edge_threshold > 0

        err = _error_pct(meas.total_area_cm2, meta["true_area_cm2"])
        errors.append(err)
        assert abs(err) <= MAX_AREA_ERROR_PCT, f"{name}: area error {err:+.3f}%"
        assert meas.leaf_count == meta["true_leaf_count"], f"{name}: found {meas.leaf_count} leaves"
        if meta.get("expects_border_warning"):
            assert seg.border_objects_removed >= 1
            assert any("leaf cut off by image edge" in w for w in seg.warnings)

    assert abs(float(np.mean(errors))) <= MAX_MEAN_BIAS_PCT


def test_item_c1_extra_calibration_square_excluded_and_warned() -> None:
    """Item C.1 & Issue B: the red square beside the blue one is not counted as leaf, and the user is told."""
    image, meta = _photo("10_extra_calib_square")
    cal, seg, meas = _measure(image)
    assert cal.px_per_cm == pytest.approx(100.0, rel=0.005)
    assert cal.extra_squares_excluded == 1
    assert meas.leaf_count == 1
    assert abs(_error_pct(meas.total_area_cm2, meta["true_area_cm2"])) <= MAX_AREA_ERROR_PCT
    qual = evaluate_quality(image.shape[1], image.shape[0], cal, seg, meas)
    assert any("1 extra calibration-sized square(s) detected and excluded from leaf area." in w for w in qual.warnings)


def test_item_c2_red_leaf_is_measured_not_excluded() -> None:
    """Item C.2 & Issue B.4: a red leaf is measured, and is not taken for a calibration square."""
    image, meta = _photo("11_red_leaf")
    cal, seg, meas = _measure(image)
    assert cal.px_per_cm == pytest.approx(100.0, rel=0.005)
    assert cal.extra_squares_excluded == 0
    assert meas.leaf_count == 1
    assert abs(_error_pct(meas.total_area_cm2, meta["true_area_cm2"])) <= MAX_AREA_ERROR_PCT
    qual = evaluate_quality(image.shape[1], image.shape[0], cal, seg, meas)
    assert not any("extra calibration-sized square" in w for w in qual.warnings)


def test_issue_e_sheet_at_59_1_px_per_cm_scale_precision() -> None:
    """Issue E: area-based scale is within 0.1 % at 59.1 px/cm, and both scale estimates are reported."""
    canvas, true_area = render_sheet_59()
    cal, _, meas = _measure(canvas)
    assert cal.area_px_per_cm is not None
    assert cal.edge_px_per_cm is not None
    assert cal.extra_squares_excluded == 1
    assert abs(_error_pct(cal.px_per_cm, 59.1)) <= 0.1
    assert meas.leaf_count == 1
    assert abs(_error_pct(meas.total_area_cm2, true_area)) <= 0.5


def test_item1_old_illumination_code_hollows_out_large_leaves() -> None:
    """Item 1.3: the replaced closing-based code loses over 5 % of a large maple leaf, so these photos do test the fix."""
    canvas, meta = render_large_leaf_scene("C", scale_px_per_cm=60.0)
    orig_fn, orig_frac = seg_mod._normalize_illumination, config.SEG_ILLUMINATION_KERNEL_FRACTION
    try:
        config.SEG_ILLUMINATION_KERNEL_FRACTION = 0.12  # type: ignore[misc]
        seg_mod._normalize_illumination = _normalize_illumination_legacy
        _, _, meas = _measure(canvas)
    finally:
        config.SEG_ILLUMINATION_KERNEL_FRACTION = orig_frac  # type: ignore[misc]
        seg_mod._normalize_illumination = orig_fn
    assert _error_pct(meas.total_area_cm2, meta["true_area_cm2"]) < -5.0


@pytest.mark.parametrize("case_id", ["A", "B", "C", "D"])
def test_item1_large_leaves(case_id: str) -> None:
    """Item 1.3: large leaves keep their area and number at every scale, angle and image quality."""
    errors: list[float] = []
    for scale in (100.0, 60.0, 40.0, 25.0):
        limit = MAX_AREA_ERROR_PCT if scale >= config.LOW_RESOLUTION_PX_PER_CM else MAX_AREA_ERROR_LOW_RES_PCT
        for angle in (0.0, 17.0):
            for degraded in (False, True):
                canvas, meta = render_large_leaf_scene(case_id, scale, angle, degraded)
                cal, _, meas = _measure(canvas)
                label = f"case {case_id}, {scale:.0f} px/cm, {angle:.0f}°, {'degraded' if degraded else 'clean'}"
                assert abs(_error_pct(cal.px_per_cm, scale)) <= 0.5, label
                err = _error_pct(meas.total_area_cm2, meta["true_area_cm2"])
                errors.append(err)
                assert abs(err) <= limit, f"{label}: area error {err:+.3f}%"
                assert meas.leaf_count == meta["true_leaf_count"], label
    assert abs(float(np.mean(errors))) <= MAX_MEAN_BIAS_PCT


def test_real_holes_preserved_and_tiny_noise_holes_filled() -> None:
    """Insect holes stay out of the leaf area; a 4 px speck of glare does not make a hole."""
    image, _ = _photo("02_leaf_with_hole")
    _, seg, _ = _measure(image)
    truth = leaf_mask("boxelder", 100.0, 90.0, margin_px=0)
    top, left = 1000 - truth.shape[0] // 2, 1500 - truth.shape[1] // 2

    num, labels, stats, _ = cv2.connectedComponentsWithStats(1 - truth, connectivity=4)
    outside = labels[0, 0]
    holes = [i for i in range(num) if i not in (outside, labels[truth > 0][0]) and stats[i, cv2.CC_STAT_AREA] >= 700]
    assert len(holes) >= 3, "the leaf in this photo has at least three clear insect holes"
    for i in holes:
        ys, xs = np.nonzero(labels == i)
        filled = float(seg.leaf_mask[ys + top, xs + left].mean())
        assert filled < 0.05, f"insect hole of {len(ys) / 1e4:.2f} cm² was filled"
    assert seg.leaf_mask[1030:1034, 960:964].all(), "the speck of glare was not filled"


def test_touching_leaves_detection_and_total_area_integrity() -> None:
    """When two real leaves touch, the total stays exact and a warning is raised."""
    oak = leaf_mask("oak", margin_px=0)
    oak = oak[np.ix_(oak.any(axis=1), oak.any(axis=0))]
    h, w = oak.shape
    for overlap in range(0, w // 2, 4):  # slide the second leaf in until the lobes meet
        both = np.zeros((h + 80, 2 * w + 80), dtype=np.uint8)
        both[40 : 40 + h, 40 : 40 + w] = oak
        both[40 : 40 + h, 40 + w - overlap : 40 + 2 * w - overlap] |= oak
        if cv2.connectedComponents(both, connectivity=8)[0] == 2:
            break

    meas = measure_leaves(both, px_per_cm=100.0)
    assert meas.leaf_count == 1
    assert meas.touching_leaves_detected is True
    assert any("possible touching leaves" in w for w in meas.warnings)
    assert meas.total_area_cm2 == pytest.approx(float(np.count_nonzero(both)) / 10000.0, rel=1e-6)


def _touching_pair(first: str, second: str, angle: float, overlap: float) -> np.ndarray:
    """Lay two real leaves side by side and slide the second one in until `overlap` of its width is covered."""
    a, b = (m[np.ix_(m.any(axis=1), m.any(axis=0))] for m in (leaf_mask(first, 60.0), leaf_mask(second, 60.0, angle)))
    h = max(a.shape[0], b.shape[0])
    both = np.zeros((h + 8, a.shape[1] + b.shape[1] + 8), dtype=np.uint8)
    ya, yb = 4 + (h - a.shape[0]) // 2, 4 + (h - b.shape[0]) // 2
    both[ya : ya + a.shape[0], 4 : 4 + a.shape[1]] = a
    x = 4 + a.shape[1]
    while not (both[yb : yb + b.shape[0], x : x + b.shape[1]] & b).any():
        x -= 2
    x -= int(overlap * b.shape[1])
    both[yb : yb + b.shape[0], x : x + b.shape[1]] |= b
    return both


@pytest.mark.parametrize(("first", "second", "angle"), [
    ("aronia", "aronia", 0.0), ("ninebark_yellow", "aronia", 40.0), ("red_leaf", "oak", 100.0), ("maple", "aronia", 0.0),
])
def test_touching_pairs_are_flagged(first: str, second: str, angle: float) -> None:
    """Two leaves whose edges overlap slightly must raise the touching-leaves warning."""
    assert measure_leaves(_touching_pair(first, second, angle, 0.05), px_per_cm=60.0).touching_leaves_detected is True


@pytest.mark.parametrize(
    "name", ["oak", "aronia", "red_leaf", "ninebark_yellow", "ninebark_brown", "knotweed", "maple", "mulberry"]
)
@pytest.mark.parametrize("angle", [0.0, 35.0, 80.0])
def test_single_leaf_is_not_flagged_as_touching(name: str, angle: float) -> None:
    """One leaf, however lobed or spiky, must not raise the touching-leaves warning."""
    meas = measure_leaves(leaf_mask(name, angle_deg=angle), px_per_cm=100.0)
    assert meas.leaf_count == 1
    assert meas.touching_leaves_detected is False


# ---- Difficult light -------------------------------------------------------------------------------------------------

def _photo_under(light: str, name: str, scale: float = 70.0) -> tuple[np.ndarray, float]:
    """Photograph one real leaf under difficult light, with sensor noise and JPEG compression."""
    leaf = load_leaf(name)
    side = int(max(leaf.coverage.shape) / (400.0 / 2.54) * scale * 1.3 + 3.4 * scale)
    canvas = blank_paper(side, side)
    draw_aa_rotated_square(canvas, (1.5 * scale, 1.5 * scale), 2.0 * scale, 0.0, BLUE_SQUARE_BGR)
    coverage, area = place_leaf(canvas, name, (side / 2 + scale, side / 2 + scale), scale, 20.0)
    img, cover = canvas.astype(np.float32), coverage[:, :, None]

    dimmed = {"gray shadow": (0.35, 0.35, 0.35), "blue shadow": (0.18, 0.27, 0.36), "warm shadow": (0.36, 0.29, 0.24)}
    if light in dimmed:
        move = np.float32([[1, 0, 0.15 * scale], [0, 1, 0.15 * scale]])
        shadow = cv2.GaussianBlur(cv2.warpAffine(coverage, move, (side, side)), (0, 0), 0.08 * scale)[:, :, None]
        img *= 1.0 - np.float32(dimmed[light]) * shadow * (1.0 - cover)
    elif light in ("glare", "white glare"):
        rng = np.random.default_rng(3)
        ys, xs = np.nonzero(cv2.erode((coverage > 0.9).astype(np.uint8), np.ones((int(0.7 * scale),) * 2, np.uint8)))
        yy, xx = np.mgrid[:side, :side].astype(np.float32)
        shine = np.zeros((side, side), dtype=np.float32)
        for i in rng.integers(0, len(ys), 7):
            t, dx, dy = rng.uniform(0, 3.1), xx - xs[i], yy - ys[i]
            along, across = dx * np.cos(t) + dy * np.sin(t), dy * np.cos(t) - dx * np.sin(t)
            shine = np.maximum(shine, np.exp(-((along / (0.75 * scale)) ** 2 + (across / (0.28 * scale)) ** 2)))
        shine = np.clip(shine * (0.82 if light == "glare" else 1.15), 0.0, 1.0)[:, :, None] * cover
        img = img * (1.0 - shine) + 249.0 * shine
    elif light == "out of focus":
        img = cv2.GaussianBlur(img, (0, 0), 0.03 * scale)
    elif light == "yellow light":
        img *= np.float32([0.72, 0.90, 1.0])

    img += np.random.default_rng(7).normal(0.0, 2.5, img.shape)
    ok, jpg = cv2.imencode(".jpg", np.clip(img, 0, 255).astype(np.uint8), [cv2.IMWRITE_JPEG_QUALITY, 88])
    assert ok
    return cv2.imdecode(jpg, cv2.IMREAD_COLOR), area


@pytest.mark.parametrize("name", ["oak", "ninebark_yellow", "red_leaf", "boxelder"])
@pytest.mark.parametrize("light", ["gray shadow", "blue shadow", "warm shadow", "glare", "out of focus", "yellow light"])
def test_difficult_light_does_not_change_the_area(light: str, name: str) -> None:
    """Shiny leaves keep their shine, and shadows of any colour stay out of the leaf area."""
    image, area = _photo_under(light, name)
    _, _, meas = _measure(image)
    assert meas.leaf_count == 1
    assert abs(_error_pct(meas.total_area_cm2, area)) <= 1.0


@pytest.mark.parametrize("name", ["oak", "ninebark_yellow", "red_leaf"])
def test_white_reflections_are_filled_and_reported(name: str) -> None:
    """Reflections as white as the paper are counted as leaf, and the user is asked to check the outline."""
    image, area = _photo_under("white glare", name)
    cal, seg, meas = _measure(image)
    assert seg.glare_patches_filled >= 1
    assert abs(_error_pct(meas.total_area_cm2, area)) <= 1.0
    qual = evaluate_quality(image.shape[1], image.shape[0], cal, seg, meas)
    assert qual.confidence != "HIGH"
    assert any("shiny patch" in w for w in qual.warnings)


@pytest.mark.parametrize("name", ["maple", "mulberry", "boxelder"])
@pytest.mark.parametrize("blur_cm", [0.0, 0.03])
def test_real_holes_are_never_taken_for_reflections(name: str, blur_cm: float) -> None:
    """Insect holes and gaps between lobes stay open, also in a slightly blurred photo."""
    canvas = blank_paper(1400, 1400)
    _, area = place_leaf(canvas, name, (700.0, 700.0), 60.0, 20.0)
    if blur_cm:
        canvas = cv2.GaussianBlur(canvas, (0, 0), blur_cm * 60.0)
    seg = segment_leaves(canvas, 60.0)
    assert seg.glare_patches_filled == 0
    assert abs(_error_pct(np.count_nonzero(seg.leaf_mask) / 3600.0, area)) <= 1.5


def test_lace_like_leaf_is_measured_by_its_outline() -> None:
    """A real leaf bleached down to its veins is one leaf with its full outline, not dozens of vein pieces."""
    scale = 60.0
    canvas = blank_paper(1000, 1000)
    draw_aa_rotated_square(canvas, (100.0, 100.0), 2.0 * scale, 0.0, BLUE_SQUARE_BGR)
    paper = canvas.copy()
    coverage, _ = place_leaf(canvas, "knotweed", (560.0, 560.0), scale)
    inside = coverage > 0.5
    # Open the tissue between veins: a net of 0.2 cm cells following the leaf's own outline
    net = np.zeros(inside.shape, dtype=np.uint8)
    for k in range(-1000, 2000, 12):
        cv2.line(net, (k, 0), (k + 1000, 1000), 1, 2)
        cv2.line(net, (k, 1000), (k + 1000, 0), 1, 2)
    rim = inside & ~(cv2.erode(inside.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0)
    veins = inside & ((net > 0) | rim)
    paper[veins] = (95, 125, 120)
    cal, seg, meas = _measure(cv2.GaussianBlur(paper, (3, 3), 0))
    assert seg.lace_leaves == 1
    assert meas.leaf_count == 1
    assert meas.total_area_cm2 == pytest.approx(np.count_nonzero(inside) / scale**2, rel=0.02)
    assert any("lace-like" in w for w in evaluate_quality(1000, 1000, cal, seg, meas).warnings)


def test_lai_calculation_modes_and_validation() -> None:
    """Test Mode 1, Mode 2, batch summation, and input validation in lai.py."""
    res1 = calculate_lai(leaf_areas_cm2=5000.0, ground_area_m2=0.25, uncertainty_cm2=25.0)
    assert res1.mode_used == "mode_1"
    assert res1.lai == pytest.approx(2.0)
    assert res1.lai_uncertainty == pytest.approx(0.01)

    res2 = calculate_lai(
        leaf_areas_cm2=[3000.0, 3000.0],
        num_plants=4,
        area_per_plant_m2=0.10,
    )
    assert res2.mode_used == "mode_2"
    assert res2.total_leaf_area_cm2 == pytest.approx(6000.0)
    assert res2.ground_area_m2 == pytest.approx(0.40)
    assert res2.lai == pytest.approx(1.5)

    with pytest.raises(ValueError, match="positive"):
        calculate_lai(100.0, ground_area_m2=0.0)
    with pytest.raises(ValueError, match="Mode 2 requires both"):
        calculate_lai(100.0, num_plants=3)


def test_quality_warnings_low_resolution_and_blank_image() -> None:
    """Verify quality module flags low resolution (<50 px/cm) and blank images (0 leaves)."""
    canvas = np.full((1000, 1000, 3), PAPER_WHITE_BGR, dtype=np.uint8)
    cal = detect_calibration(canvas, manual_px_per_cm=30.0)
    seg = segment_leaves(canvas, cal.px_per_cm, cal.calibration_square_mask)
    meas = measure_leaves(seg.leaf_mask, cal.px_per_cm)
    qual = evaluate_quality(1000, 1000, cal, seg, meas)

    assert qual.confidence == "LOW"
    assert any("low image resolution" in w for w in qual.warnings)
    assert any("no leaves detected" in w for w in qual.warnings)


def test_item5_imagej_validation_folder_and_compare_script() -> None:
    """Item 5: Verify validation_template.csv, validation_guide.md, and compare.py exist and work."""
    csv_file = VALIDATION_DIR / "validation_template.csv"
    guide_file = VALIDATION_DIR / "validation_guide.md"
    comp_file = VALIDATION_DIR / "compare.py"

    assert csv_file.is_file()
    assert guide_file.is_file()
    assert comp_file.is_file()

    stats = compare_validation_csv(csv_file)
    assert stats["count"] >= 3
    assert stats["max_abs_diff_pct"] < 1.0


def test_phase9_memory_under_1gb_on_12mp_image() -> None:
    """Phase 9: peak pipeline memory on a 12 MP (4000x3000) photo stays well under 1 GB."""
    import tracemalloc

    canvas = blank_paper(4000, 3000)
    draw_aa_rotated_square(canvas, (250.0, 250.0), 200.0, 0.0, BLUE_SQUARE_BGR)
    place_leaf(canvas, "knotweed", (1500.0, 1500.0), 100.0, 12.0)
    place_leaf(canvas, "ninebark_brown", (3000.0, 1700.0), 100.0, -18.0)
    true_area = load_leaf("knotweed").area_cm2 + load_leaf("ninebark_brown").area_cm2

    tracemalloc.start()
    try:
        _, _, meas = _measure(canvas)
        _, peak_bytes = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()

    peak_mb = peak_bytes / (1024.0 * 1024.0)
    assert peak_mb < 1024.0, f"12 MP peak memory {peak_mb:.1f} MB exceeded 1024 MB limit"
    assert meas.leaf_count == 2
    assert abs(_error_pct(meas.total_area_cm2, true_area)) <= MAX_AREA_ERROR_PCT
