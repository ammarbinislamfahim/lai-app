"""Automatic leaf segmentation.

A pixel is leaf when it differs from this photo's own paper in a way a shadow cannot explain:
- Masked normalized-convolution illumination correction evens out the lighting without using leaf pixels.
- Colour distance from paper of the same brightness finds green, yellow, red and brown tissue, pale or shiny parts too.
  A shadow dims red, green and blue by similar amounts, so it needs far more colour to count as leaf.
- Each edge pixel is compared with the midpoint between the tissue and the paper (or shadow) right beside it, so pale
  margins and thin stalks keep their full width.
- An enclosed patch is a hole only if it shows paper and has a sharp rim. A blown-out reflection fades in, and is leaf.
- A lace-like leaf (a net of fine veins with hundreds of tiny gaps) is measured by its outline.
- Extra calibration-sized squares, specks and leaves cut off by the image edge are left out.
"""

from dataclasses import dataclass, field

import cv2
import numpy as np
from skimage.filters import threshold_otsu

from app import config
from app.pipeline.calibration import is_calibration_sized_square_contour


@dataclass(frozen=True)
class SegmentationResult:
    """Result of automatic leaf segmentation."""

    leaf_mask: np.ndarray            # Binary uint8 mask (1 = leaf, 0 = background)
    color_threshold: float           # Smallest CIELAB colour distance from paper that counts as leaf in this photo
    edge_threshold: float            # Median RGB distance from paper at which leaf edges were placed
    border_objects_removed: int      # Count of objects removed because they touched the image border
    contrast_score: float            # Mean RGB distance of leaf from paper, minus that of the background
    extra_squares_removed: int = 0   # Count of extra calibration-sized squares excluded in segmentation
    glare_patches_filled: int = 0    # Blown-out reflections inside leaves that were counted as leaf
    lace_leaves: int = 0             # Lace-like leaves measured by their outline
    warnings: list[str] = field(default_factory=list)


def _remove_small_objects_cc(mask: np.ndarray, min_size_px: int) -> np.ndarray:
    """Remove connected foreground components smaller than `min_size_px` using OpenCV connectedComponentsWithStats."""
    mask_bool = np.asarray(mask, dtype=bool)
    if min_size_px <= 1 or not np.any(mask_bool):
        return mask_bool.copy()
    num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(
        mask_bool.astype(np.uint8), connectivity=config.CC_CONNECTIVITY
    )
    areas = stats[:, cv2.CC_STAT_AREA]
    keep_labels = areas >= min_size_px
    keep_labels[0] = False  # Background label 0 is always False
    res = keep_labels[labels]
    del labels, stats
    return res


def _remove_small_holes_cc(mask: np.ndarray, max_hole_px: int) -> np.ndarray:
    """Fill internal background holes smaller than or equal to `max_hole_px` using OpenCV connectedComponentsWithStats."""
    mask_bool = np.asarray(mask, dtype=bool)
    if max_hole_px <= 0 or not np.any(mask_bool):
        return mask_bool.copy()
    inv_u8 = (~mask_bool).astype(np.uint8)
    num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(
        inv_u8, connectivity=config.CC_CONNECTIVITY
    )
    del inv_u8
    h, w = mask_bool.shape[:2]
    border_labels = set(np.unique(labels[0, :]).tolist())
    border_labels.update(np.unique(labels[h - 1, :]).tolist())
    border_labels.update(np.unique(labels[:, 0]).tolist())
    border_labels.update(np.unique(labels[:, w - 1]).tolist())

    areas = stats[:, cv2.CC_STAT_AREA]
    fill_lut = np.zeros(num_labels, dtype=bool)
    for lbl in range(1, num_labels):
        if lbl not in border_labels and areas[lbl] <= max_hole_px:
            fill_lut[lbl] = True
    res = mask_bool | fill_lut[labels]
    del labels, stats
    return res


def _normalize_illumination_legacy(image_bgr: np.ndarray, calib_mask: np.ndarray) -> np.ndarray:
    """Legacy morphological-closing illumination estimate (kept only for regression comparison tests)."""
    h, w = image_bgr.shape[:2]
    k_size = max(
        config.SEG_ILLUMINATION_MIN_KERNEL_PX,
        int(min(h, w) * config.SEG_ILLUMINATION_KERNEL_FRACTION) | 1,
    )
    if k_size % 2 == 0:
        k_size += 1
    scale = config.SEG_ILLUM_DOWNSAMPLE_SCALE
    small_w = max(32, int(w * scale))
    small_h = max(32, int(h * scale))
    small_bgr = cv2.resize(image_bgr, (small_w, small_h), interpolation=cv2.INTER_AREA)
    small_k = max(15, int(k_size * scale) | 1)
    if small_k % 2 == 0:
        small_k += 1
    se = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (small_k, small_k))
    closed_small = cv2.morphologyEx(small_bgr, cv2.MORPH_CLOSE, se)
    bg_small = cv2.GaussianBlur(closed_small.astype(np.float32), (small_k, small_k), 0)
    bg_field = cv2.resize(bg_small, (w, h), interpolation=cv2.INTER_LINEAR)
    np.maximum(bg_field, 60.0, out=bg_field)
    target_white = np.float32(max(float(np.percentile(bg_small, config.SEG_BG_PERCENTILE)), 220.0))
    np.divide(target_white, bg_field, out=bg_field)
    np.multiply(bg_field, image_bgr, out=bg_field, casting="unsafe")
    np.clip(bg_field, 0.0, 255.0, out=bg_field)
    return bg_field.astype(np.uint8)


def _normalize_illumination(
    image_bgr: np.ndarray,
    calib_mask: np.ndarray,
    px_per_cm: float | None = None,
) -> np.ndarray:
    """Estimate smooth background illumination field using masked normalized convolution (Item 1.2 & Phase 9)."""
    h, w = image_bgr.shape[:2]
    scale = config.SEG_ILLUM_DOWNSAMPLE_SCALE
    small_w = max(32, int(round(w * scale)))
    small_h = max(32, int(round(h * scale)))
    small_bgr = cv2.resize(image_bgr, (small_w, small_h), interpolation=cv2.INTER_AREA).astype(np.float64)
    small_short = min(small_h, small_w)

    if calib_mask is not None and np.any(calib_mask):
        small_calib = (
            cv2.resize(calib_mask.astype(np.uint8), (small_w, small_h), interpolation=cv2.INTER_NEAREST) > 0
        )
        se_cal = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))
        small_calib = cv2.dilate(small_calib.astype(np.uint8), se_cal) > 0
    else:
        small_calib = np.zeros((small_h, small_w), dtype=bool)

    non_calib = ~small_calib
    gray_small = np.mean(small_bgr, axis=2)
    p50 = (
        float(np.percentile(gray_small[non_calib], config.SEG_ILLUM_BRIGHT_PERCENTILE))
        if np.any(non_calib)
        else 200.0
    )
    bright_half = non_calib & (gray_small >= p50)
    if np.any(bright_half):
        med_color = np.median(small_bgr[bright_half], axis=0)
    else:
        med_color = np.array([246.0, 248.0, 248.0], dtype=np.float64)

    dist = np.linalg.norm(small_bgr - med_color[None, None, :], axis=2)
    otsu_s = float(threshold_otsu(dist[non_calib])) if np.any(non_calib) else 20.0
    otsu_s = max(otsu_s, 14.0)
    # Pale tissue can be nearly as bright as paper, but it is off the paper's own colour axis
    axis = med_color / max(float(np.linalg.norm(med_color)), 1.0)
    off_axis = np.linalg.norm(small_bgr - (small_bgr @ axis)[:, :, None] * axis, axis=2)
    rough_fg = (dist > otsu_s) | (off_axis > config.SEG_ILLUM_OFF_AXIS) | small_calib

    if px_per_cm is not None and px_per_cm > 0:
        dilate_r = max(2, int(round(config.SEG_ILLUM_DILATE_CM * px_per_cm * scale)))
    else:
        dilate_r = max(2, int(round(config.SEG_ILLUM_FALLBACK_DILATE_FRAC * float(small_short))))
    k_dil = 2 * dilate_r + 1
    se_dil = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k_dil, k_dil))
    dilated_fg = cv2.dilate(rough_fg.astype(np.uint8), se_dil) > 0

    w_mask = (~dilated_fg).astype(np.float64)
    if np.count_nonzero(w_mask) < 16:
        w_mask = (~small_calib).astype(np.float64)

    sigma = max(3.0, config.SEG_ILLUM_SIGMA_FRAC * float(small_short))
    w_blur = cv2.GaussianBlur(w_mask, (0, 0), sigmaX=sigma, sigmaY=sigma, borderType=cv2.BORDER_REPLICATE)
    valid_w_base = w_blur >= config.SEG_ILLUM_MIN_WEIGHT

    bg_small = np.zeros_like(small_bgr, dtype=np.float64)
    for c in range(3):
        chan = small_bgr[:, :, c]
        num = cv2.GaussianBlur(
            chan * w_mask, (0, 0), sigmaX=sigma, sigmaY=sigma, borderType=cv2.BORDER_REPLICATE
        )
        field_c = np.zeros((small_h, small_w), dtype=np.float64)
        valid_w = valid_w_base.copy()
        field_c[valid_w] = num[valid_w] / w_blur[valid_w]
        if not np.all(valid_w):
            for mult in (2.5, 5.0, 10.0):
                still_missing = ~valid_w
                if not np.any(still_missing):
                    break
                wb2 = cv2.GaussianBlur(
                    w_mask, (0, 0), sigmaX=sigma * mult, sigmaY=sigma * mult, borderType=cv2.BORDER_REPLICATE
                )
                nm2 = cv2.GaussianBlur(
                    chan * w_mask, (0, 0), sigmaX=sigma * mult, sigmaY=sigma * mult, borderType=cv2.BORDER_REPLICATE
                )
                ok2 = still_missing & (wb2 >= 1e-5)
                field_c[ok2] = nm2[ok2] / wb2[ok2]
                valid_w = valid_w | ok2
            if not np.all(valid_w):
                field_c[~valid_w] = float(med_color[c])
        bg_small[:, :, c] = field_c

    target_white = np.maximum(np.median(bg_small, axis=(0, 1)), 180.0)

    # Upsample and normalize one channel at a time in-place (single 1-channel buffer instead of 4x 3-channel arrays)
    out_bgr = np.empty_like(image_bgr, dtype=np.uint8)
    for c in range(3):
        bg_c = cv2.resize(bg_small[:, :, c], (w, h), interpolation=cv2.INTER_LINEAR)
        np.maximum(bg_c, 40.0, out=bg_c)
        np.divide(float(target_white[c]), bg_c, out=bg_c)
        np.multiply(bg_c, image_bgr[:, :, c], out=bg_c, casting="unsafe")
        np.clip(bg_c, 0.0, 255.0, out=bg_c)
        out_bgr[:, :, c] = bg_c.astype(np.uint8)
        del bg_c

    return out_bgr


def _disk(radius: int) -> np.ndarray:
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * radius + 1, 2 * radius + 1))


def _leaf_evidence(
    norm_bgr: np.ndarray, calib_bool: np.ndarray
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, float]:
    """Compare every pixel with the photo's own paper.

    Returns colour distance from paper of the same brightness, darkness (L* below paper), RGB distance from paper,
    how much colour is needed per unit of darkness (high where the pixel looks like a shadow), and the colour threshold.
    """
    img = norm_bgr.astype(np.float32)
    soft = cv2.GaussianBlur(img, (0, 0), 1.0)
    lab = cv2.cvtColor(soft / 255.0, cv2.COLOR_BGR2LAB)

    # Paper colour from the brightest fifth of the sheet (every 4th pixel is plenty)
    s4 = (slice(None, None, 4), slice(None, None, 4))
    free = ~calib_bool[s4]
    if not np.any(free):
        free = np.ones_like(free)
    bright = free & (lab[s4][..., 0] >= np.percentile(lab[s4][..., 0][free], config.SEG_PAPER_PERCENTILE))
    paper_lab = np.median(lab[s4][bright], axis=0)
    paper_bgr = np.maximum(np.median(img[s4][bright], axis=0), 1.0)

    rgb_dist = np.zeros(img.shape[:2], dtype=np.float32)
    for c in range(3):
        rgb_dist += np.square(img[..., c] - np.float32(paper_bgr[c]))
    np.sqrt(rgb_dist, out=rgb_dist)
    del img

    rel = lab[..., 0] / np.float32(max(float(paper_lab[0]), 1.0))
    color = np.hypot(lab[..., 1] - np.float32(paper_lab[1]) * rel, lab[..., 2] - np.float32(paper_lab[2]) * rel)
    dark = np.maximum(np.float32(paper_lab[0]) - lab[..., 0], 0.0)
    del lab, rel

    quiet = free & (color[s4] < 8.0) & (dark[s4] < 8.0)
    noise = config.SEG_NOISE_P50_TO_P95 * float(np.median(color[s4][quiet])) if np.any(quiet) else 0.0
    color_threshold = max(config.SEG_MIN_COLOR_DIST, config.SEG_NOISE_FACTOR * noise)

    # Share of blue, green and red light missing at each pixel
    lost = [np.clip(1.0 - soft[..., c] / np.float32(paper_bgr[c]), 0.0, 1.0) for c in range(3)]
    del soft
    most = np.maximum(np.maximum(lost[0], lost[1]), lost[2])
    least = np.minimum(np.minimum(lost[0], lost[1]), lost[2])
    greenish = (lost[1] < lost[0] - 0.015) & (lost[1] < lost[2] - 0.015) & (least < 0.75 * most)
    even = (least > config.SHADOW_MIN_EVENNESS * most) & ~greenish
    bluish = (lost[0] <= lost[1]) & (lost[0] <= lost[2])   # no leaf reflects blue best; a shadow under blue sky does
    del lost, most, least, greenish
    slope = np.where(
        bluish, config.COLOR_PER_DARK_BLUISH, np.where(even, config.COLOR_PER_DARK_EVEN, config.COLOR_PER_DARK_LEAF)
    ).astype(np.float32)
    return color, dark, rgb_dist, slope, color_threshold


def _refine_edges(
    mask: np.ndarray, rgb_dist: np.ndarray, allowed: np.ndarray
) -> tuple[np.ndarray, float]:
    """Move each edge to the midpoint between the tissue and the background within 3 px of it."""
    disk = _disk(config.EDGE_REFINE_RADIUS_PX)
    background = cv2.erode(rgb_dist, disk)
    midpoint = background
    for _ in range(config.EDGE_REFINE_MAX_PASSES):
        mask_u8 = mask.astype(np.uint8)
        inner = cv2.erode(mask_u8, disk) > 0
        band = (cv2.dilate(mask_u8, _disk(1)) > 0) & ~inner
        midpoint = cv2.dilate(np.where(mask, rgb_dist, np.float32(0.0)), disk)
        midpoint += background
        midpoint *= 0.5
        refined = inner | (band & allowed & (rgb_dist > midpoint))
        changed = np.count_nonzero(refined ^ mask)
        mask = refined
        if changed < 1e-4 * max(1, np.count_nonzero(mask)):
            break
    level = float(np.median(midpoint[band])) if np.any(band) else 0.0
    return mask, level


def _enclosed_regions(mask: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Label the gaps in the mask. Returns labels, stats, and which labels do not reach the image border."""
    h, w = mask.shape
    num, labels, stats, _ = cv2.connectedComponentsWithStats((~mask).astype(np.uint8), connectivity=4)
    x, y = stats[:, cv2.CC_STAT_LEFT], stats[:, cv2.CC_STAT_TOP]
    inside = (x > 0) & (y > 0) & (x + stats[:, cv2.CC_STAT_WIDTH] < w) & (y + stats[:, cv2.CC_STAT_HEIGHT] < h)
    inside[0] = False
    return labels, stats, inside


def _fill_dull_patches(mask: np.ndarray, looks_like_paper: np.ndarray) -> np.ndarray:
    """Fill enclosed patches that show almost no paper: that is dull tissue, not a hole."""
    labels, stats, inside = _enclosed_regions(mask)
    paper_px = np.bincount(labels[looks_like_paper], minlength=len(stats))
    return mask | (inside & (paper_px < config.HOLE_MIN_PAPER_FRACTION * stats[:, cv2.CC_STAT_AREA]))[labels]


def _fill_glare(mask: np.ndarray, rgb_dist: np.ndarray, px_per_cm: float) -> int:
    """Fill blown-out reflections in place. They fade in gradually, while a real hole has a sharp rim."""
    labels, stats, inside = _enclosed_regions(mask)
    px2 = px_per_cm**2
    areas = stats[:, cv2.CC_STAT_AREA]
    near_px = max(3, int(round(config.GLARE_RIM_NEAR_CM * px_per_cm)))
    far_px = max(6, int(round(config.GLARE_RIM_FAR_CM * px_per_cm)))
    pad = far_px + 3
    filled = 0
    size_ok = (areas >= config.MAX_NOISE_HOLE_AREA_CM2 * px2) & (areas <= config.GLARE_MAX_AREA_CM2 * px2)
    for lbl in np.nonzero(inside & size_ok)[0]:
        x, y, w, h = (int(v) for v in stats[lbl, :4])
        roi = (slice(max(0, y - pad), y + h + pad), slice(max(0, x - pad), x + w + pad))
        gap = labels[roi] == lbl
        dist = cv2.distanceTransform((~gap).astype(np.uint8), cv2.DIST_L2, 5)
        near = mask[roi] & (dist > near_px - 1.5) & (dist <= near_px + 0.5)
        far = mask[roi] & (dist > far_px - 2.0) & (dist <= far_px + 1.0)
        if np.count_nonzero(near) < 8 or np.count_nonzero(far) < 8:
            continue
        # Upper quartile, because another reflection may lie next to this one
        vivid = max(1.0, float(np.percentile(rgb_dist[roi][far], 75)))
        rim_sharpness = float(np.median(rgb_dist[roi][near])) / vivid
        if rim_sharpness < config.GLARE_MAX_RIM_SHARPNESS:
            mask[roi] |= gap
            filled += 1
    return filled


def _lace_leaf_mask(
    norm_bgr: np.ndarray, mask: np.ndarray, calib_bool: np.ndarray, px_per_cm: float
) -> tuple[np.ndarray | None, int]:
    """Find lace-like (skeleton) leaves: thin dark veins enclosing many tiny gaps. Returns their filled outlines."""
    gray = cv2.cvtColor(norm_bgr, cv2.COLOR_BGR2GRAY)
    gray[calib_bool] = np.uint8(np.median(gray[::4, ::4]))
    factor = min(1.0, config.LACE_WORK_PX_PER_CM / px_per_cm)
    if factor < 1.0:
        gray = cv2.resize(gray, None, fx=factor, fy=factor, interpolation=cv2.INTER_AREA)
    p = px_per_cm * factor
    h, w = gray.shape
    solid = cv2.resize(mask.astype(np.uint8), (w, h), interpolation=cv2.INTER_NEAREST)
    veins = cv2.morphologyEx(gray, cv2.MORPH_BLACKHAT, _disk(max(2, int(round(0.05 * p))))) > config.LACE_MIN_VEIN_DEPTH
    net = cv2.morphologyEx((veins | (solid > 0)).astype(np.uint8), cv2.MORPH_CLOSE, _disk(max(1, int(round(0.02 * p)))))
    net = _remove_small_objects_cc(net, int(round(0.5 * p * p))).astype(np.uint8)

    num, labels, stats, _ = cv2.connectedComponentsWithStats(net, connectivity=8)
    out = np.zeros((h, w), dtype=np.uint8)
    found = 0
    for lbl in range(1, num):
        x, y, cw, ch = (int(v) for v in stats[lbl, :4])
        roi = (slice(y, y + ch), slice(x, x + cw))
        part = (labels[roi] == lbl).astype(np.uint8)
        contours, _ = cv2.findContours(part, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        full = np.zeros_like(part)
        cv2.drawContours(full, contours, -1, 1, thickness=-1)
        area_px = max(1, int(np.count_nonzero(full)))
        area_cm2 = area_px / (p * p)
        if area_cm2 < config.LACE_MIN_AREA_CM2:
            continue
        if np.count_nonzero(solid[roi] & full) > config.LACE_MAX_SOLID_FRACTION * area_px:
            continue
        gaps = cv2.connectedComponentsWithStats(((full > 0) & (part == 0)).astype(np.uint8), connectivity=4)[2]
        small_gaps = np.count_nonzero(gaps[1:, cv2.CC_STAT_AREA] < config.LACE_MAX_GAP_CM2 * p * p)
        if small_gaps >= config.LACE_MIN_GAPS_PER_CM2 * area_cm2:
            out[roi] |= full
            found += 1
    if not found:
        return None, 0
    r = max(2, int(round(0.06 * p)))   # shave off loose vein ends around the outline
    out = cv2.morphologyEx(cv2.copyMakeBorder(out, r, r, r, r, cv2.BORDER_REPLICATE), cv2.MORPH_OPEN, _disk(r))[r:-r, r:-r]
    return cv2.resize(out, (mask.shape[1], mask.shape[0]), interpolation=cv2.INTER_LINEAR) > 0, found


def _join_fragments(mask: np.ndarray, px_per_cm: float) -> None:
    """Link a crumb to the leaf it broke off from with a 1 px line, so that it is not counted as another leaf."""
    num, labels, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=config.CC_CONNECTIVITY)
    areas = stats[:, cv2.CC_STAT_AREA]
    reach = max(2, int(round(config.FRAGMENT_MAX_GAP_CM * px_per_cm)))
    for lbl in range(1, num):
        if areas[lbl] > config.FRAGMENT_MAX_AREA_CM2 * px_per_cm**2:
            continue
        x, y, w, h = (int(v) for v in stats[lbl, :4])
        y0, x0 = max(0, y - reach), max(0, x - reach)
        roi = labels[y0 : y + h + reach, x0 : x + w + reach]
        big = (areas[roi] * config.FRAGMENT_MAX_SHARE >= areas[lbl]) & (roi > 0) & (roi != lbl)
        if not np.any(big):
            continue
        dist = cv2.distanceTransform((roi != lbl).astype(np.uint8), cv2.DIST_L2, 5)
        dist[~big] = np.inf
        by, bx = np.unravel_index(int(np.argmin(dist)), dist.shape)
        if dist[by, bx] > reach:
            continue
        ys, xs = np.nonzero(roi == lbl)
        k = int(np.argmin((ys - by) ** 2 + (xs - bx) ** 2))
        line = np.zeros(roi.shape, dtype=np.uint8)
        cv2.line(line, (int(bx), int(by)), (int(xs[k]), int(ys[k])), 1, 1)
        mask[y0 : y + h + reach, x0 : x + w + reach] |= line > 0


def segment_leaves(
    image_bgr: np.ndarray,
    px_per_cm: float,
    calibration_square_mask: np.ndarray | None = None,
    known_side_cm: float = config.DEFAULT_CALIBRATION_SIDE_CM,
) -> SegmentationResult:
    """Segment leaves from white background with zero manual thresholds and <1 GB peak RAM on 12 MP images."""
    if px_per_cm <= 0:
        raise ValueError(f"px_per_cm must be positive for segmentation, got {px_per_cm}.")

    h, w = image_bgr.shape[:2]
    calib_bool = (
        (calibration_square_mask > 0)
        if calibration_square_mask is not None
        else np.zeros((h, w), dtype=bool)
    )
    warnings: list[str] = []

    # Step 1: Light Gaussian blur (3x3) on full-resolution image
    blurred_bgr = cv2.GaussianBlur(image_bgr, config.SEG_GAUSSIAN_BLUR_KERNEL, 0)

    # Step 2: Masked normalized-convolution illumination normalization
    try:
        norm_bgr = _normalize_illumination(blurred_bgr, calib_bool, px_per_cm)
    except TypeError:
        norm_bgr = _normalize_illumination(blurred_bgr, calib_bool)  # type: ignore[call-arg]
    del blurred_bgr

    # Step 3: Compare every pixel with this photo's paper
    color, dark, rgb_dist, slope, color_threshold = _leaf_evidence(norm_bgr, calib_bool)
    capped_dark = np.minimum(dark, 60.0)
    very_dark = dark > config.SEG_VERY_DARK_L
    needed = color_threshold + slope * capped_dark
    del slope
    looks_like_paper = (color <= color_threshold + config.COLOR_PER_DARK_LEAF * capped_dark) & ~very_dark
    del capped_dark

    # Step 4: Keep regions that differ from paper and contain at least some clearly coloured or very dark tissue
    differs = ((color > needed) | very_dark) & ~calib_bool
    clear = ((color > needed + config.SEG_CLEAR_MARGIN) | very_dark) & differs
    if np.any(clear):
        # JPEG leaves a faint coloured fringe beside vivid leaves: ask for a visible share of the leaf's own contrast
        typical = float(np.median(rgb_dist[clear]))
        faint = rgb_dist < min(config.SEG_FRINGE_MAX_RGB, config.SEG_FRINGE_SHARE * typical)
        differs &= ~faint
        clear &= ~faint
        del faint
    num, labels = cv2.connectedComponents(differs.astype(np.uint8), connectivity=8)
    keep = np.zeros(num, dtype=bool)
    keep[np.unique(labels[clear])] = True
    keep[0] = False
    mask = keep[labels]
    del labels, differs, clear

    # Step 5: Place the edges
    allowed = ((color > 0.5 * needed) | (dark > 30.0)) & ~calib_bool
    del color, dark, needed, very_dark
    mask, edge_threshold = _refine_edges(mask, rgb_dist, allowed)
    del allowed

    # Step 6: Remove specks, then decide which gaps are real holes
    px_per_cm2 = float(px_per_cm ** 2)
    min_speck_px = max(4, int(round(config.MIN_SPECK_AREA_CM2 * px_per_cm2)))
    max_hole_px = max(2, int(round(config.MAX_NOISE_HOLE_AREA_CM2 * px_per_cm2)))
    cleaned_bool = _remove_small_objects_cc(mask, min_size_px=min_speck_px)
    del mask
    cleaned_bool = _remove_small_holes_cc(cleaned_bool, max_hole_px=max_hole_px)
    cleaned_bool = _fill_dull_patches(cleaned_bool, looks_like_paper)
    del looks_like_paper
    glare_patches = _fill_glare(cleaned_bool, rgb_dist, px_per_cm)

    lace_mask, lace_leaves = _lace_leaf_mask(norm_bgr, cleaned_bool, calib_bool, px_per_cm)
    del norm_bgr
    if lace_mask is not None:
        cleaned_bool |= lace_mask
        max_gap_px = int(round(config.LACE_MAX_GAP_CM2 * px_per_cm2))
        cleaned_bool = _remove_small_holes_cc(cleaned_bool, max_hole_px=max_gap_px)
        cleaned_bool = _remove_small_objects_cc(cleaned_bool, min_size_px=min_speck_px)
    del lace_mask
    _join_fragments(cleaned_bool, px_per_cm)

    # Step 7: Ensure calibration square is excluded
    cleaned_bool[calib_bool] = False

    # Step 7b (Issue B safeguard in segmentation.py): Check remaining connected components for any
    # extra calibration-sized squares that were not already in calibration_square_mask
    target_calib_area_px = float((known_side_cm * px_per_cm) ** 2)
    num_cc, cc_labels, cc_stats, _ = cv2.connectedComponentsWithStats(
        cleaned_bool.astype(np.uint8), connectivity=config.CC_CONNECTIVITY
    )
    extra_seg_mask = np.zeros((h, w), dtype=np.uint8)
    extra_seg_count = 0
    for lbl in range(1, num_cc):
        comp_area = int(cc_stats[lbl, cv2.CC_STAT_AREA])
        x = int(cc_stats[lbl, cv2.CC_STAT_LEFT])
        y = int(cc_stats[lbl, cv2.CC_STAT_TOP])
        cw = int(cc_stats[lbl, cv2.CC_STAT_WIDTH])
        ch = int(cc_stats[lbl, cv2.CC_STAT_HEIGHT])
        roi = (cc_labels[y : y + ch, x : x + cw] == lbl).astype(np.uint8)
        contours, _ = cv2.findContours(roi, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        if not contours:
            continue
        cnt = max(contours, key=cv2.contourArea)
        if is_calibration_sized_square_contour(cnt, comp_area, target_calib_area_px):
            cnt_shifted = cnt + np.array([[[x, y]]], dtype=cnt.dtype)
            cv2.drawContours(extra_seg_mask, [cnt_shifted], -1, 1, thickness=-1)
            extra_seg_count += 1
    del cc_labels, cc_stats

    if extra_seg_count > 0:
        if config.CALIB_MASK_DILATION_PX > 0:
            d_size = 2 * config.CALIB_MASK_DILATION_PX + 1
            d_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (d_size, d_size))
            extra_seg_dilated = cv2.dilate(extra_seg_mask, d_kernel) > 0
        else:
            extra_seg_dilated = extra_seg_mask > 0
        cleaned_bool[extra_seg_dilated] = False
        calib_bool = calib_bool | extra_seg_dilated
        if calibration_square_mask is not None and calibration_square_mask.shape == (h, w):
            try:
                calibration_square_mask[extra_seg_dilated] = 1
            except ValueError:
                pass
        del extra_seg_dilated
        warnings.append(
            f"{extra_seg_count} extra calibration-sized square(s) detected and excluded from leaf area."
        )
    del extra_seg_mask

    # Step 8: Remove objects touching the image border and flag warning
    num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(
        cleaned_bool.astype(np.uint8), connectivity=config.CC_CONNECTIVITY
    )
    margin = config.BORDER_MARGIN_PX
    border_labels: set[int] = set()
    border_labels.update(int(x) for x in np.unique(labels[:margin, :]))
    border_labels.update(int(x) for x in np.unique(labels[h - margin :, :]))
    border_labels.update(int(x) for x in np.unique(labels[:, :margin]))
    border_labels.update(int(x) for x in np.unique(labels[:, w - margin :]))
    border_labels.discard(0)

    border_objects_removed = len(border_labels)
    if border_objects_removed > 0:
        for lbl in border_labels:
            cleaned_bool[labels == lbl] = False
        warnings.append(
            f"leaf cut off by image edge ({border_objects_removed} object(s) touching image border excluded)."
        )
    del labels, stats

    if not np.any(cleaned_bool):
        glare_patches = lace_leaves = 0
    if glare_patches > 0:
        warnings.append(f"{glare_patches} shiny patch(es) inside the leaves counted as leaf area, check the outlines.")
    if lace_leaves > 0:
        warnings.append("lace-like leaf, the gaps between its veins are counted as leaf area.")

    final_mask = cleaned_bool.astype(np.uint8)

    if np.any(cleaned_bool) and np.any(~cleaned_bool & (~calib_bool)):
        fg_mean = float(np.mean(rgb_dist[cleaned_bool]))
        bg_mean = float(np.mean(rgb_dist[~cleaned_bool & (~calib_bool)]))
        contrast_score = float(fg_mean - bg_mean)
    else:
        contrast_score = 0.0
    del rgb_dist, cleaned_bool, calib_bool

    return SegmentationResult(
        leaf_mask=final_mask,
        color_threshold=color_threshold,
        edge_threshold=edge_threshold,
        border_objects_removed=border_objects_removed,
        contrast_score=contrast_score,
        extra_squares_removed=extra_seg_count,
        glare_patches_filled=glare_patches,
        lace_leaves=lace_leaves,
        warnings=warnings,
    )
