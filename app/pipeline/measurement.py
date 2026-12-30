"""Connected components leaf area measurement, per-leaf morphometrics, and touching-leaf detection (Phase 5)."""

from dataclasses import dataclass, field

import cv2
import numpy as np

from app import config


@dataclass(frozen=True)
class LeafObject:
    """Single connected leaf object measurements (float64 accuracy)."""

    leaf_id: int
    area_px: int
    area_cm2: float
    perimeter_px: float
    perimeter_cm: float
    bbox: tuple[int, int, int, int]  # (x, y, width, height) in px
    length_cm: float
    width_cm: float
    centroid_px: tuple[float, float]
    solidity: float
    is_possible_touching: bool = False


@dataclass(frozen=True)
class MeasurementResult:
    """Aggregate and per-leaf measurements for a single image."""

    leaves: list[LeafObject]
    total_area_px: int
    total_area_cm2: float
    total_perimeter_px: float
    leaf_count: int
    mean_area_cm2: float
    std_area_cm2: float
    touching_leaves_detected: bool
    labeled_mask: np.ndarray
    warnings: list[str] = field(default_factory=list)


def _convexity(mask: np.ndarray) -> float:
    """Share of its convex hull that a region fills."""
    contours, _ = cv2.findContours(mask.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if not contours:
        return 1.0
    hull = cv2.convexHull(np.vstack(contours))
    return min(1.0, float(np.count_nonzero(mask)) / max(1.0, float(cv2.contourArea(hull))))


def _is_several_leaves(roi_mask: np.ndarray, px_per_cm: float) -> bool:
    """Check whether one object is really several leaves that touch, overlap or hang on one stalk.

    The object is cut in two at its narrowest neck. If it was two leaves, both parts are clearly simpler (more convex)
    than the whole. Cutting a single lobed or spiky leaf leaves two parts that are as ragged as before.
    """
    factor = min(1.0, config.MERGED_LEAF_WORK_PX_PER_CM / px_per_cm)
    m = cv2.resize(roi_mask * 255, None, fx=factor, fy=factor, interpolation=cv2.INTER_AREA) > 127
    m = np.pad(m, 2).astype(np.uint8)
    contours, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if not contours:
        return False
    cv2.drawContours(m, contours, -1, 1, thickness=-1)  # insect holes do not matter here

    dist = cv2.distanceTransform(m, cv2.DIST_L2, 5)
    thickest = float(dist.max())
    if thickest < 3.0:
        return False
    r = int(0.25 * thickest)
    body = cv2.morphologyEx(m, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1)))
    body_px = int(np.count_nonzero(body))
    if body_px == 0:
        return False
    min_part = config.MERGED_LEAF_MIN_SHARE * body_px

    # Without its stalks the object falls apart into several blades
    pieces = cv2.connectedComponentsWithStats(body, connectivity=8)[2]
    if np.count_nonzero(pieces[1:, cv2.CC_STAT_AREA] >= min_part) > 1:
        return True

    whole = _convexity(body)
    if whole > 1.0 - config.MERGED_LEAF_MIN_GAIN:
        return False
    for level in np.arange(0.95, 0.04, -0.03) * thickest:
        num, labels = cv2.connectedComponents((dist > level).astype(np.uint8), connectivity=8)
        if num < 3:
            continue
        peaks = sorted(((float(dist[labels == i].max()), i) for i in range(1, num)), reverse=True)[:2]
        if peaks[1][0] <= 0.4 * thickest:
            continue
        to_first, to_second = (
            cv2.distanceTransform((labels != i).astype(np.uint8), cv2.DIST_L2, 5) for _, i in peaks
        )
        first, second = (body > 0) & (to_first <= to_second), (body > 0) & (to_first > to_second)
        n1, n2 = int(np.count_nonzero(first)), int(np.count_nonzero(second))
        if min(n1, n2) < min_part:
            continue
        if (_convexity(first) * n1 + _convexity(second) * n2) / body_px - whole >= config.MERGED_LEAF_MIN_GAIN:
            return True
    return False


def measure_leaves(
    leaf_mask: np.ndarray,
    px_per_cm: float,
) -> MeasurementResult:
    """Measure connected leaf objects using 8-connectivity and float64 precision.

    Rules enforced:
    - Area always comes from exact pixel counts converted with `px_per_cm^2`.
    - Each pixel is counted at most once (no double counting).
    - Touching or overlapping leaves are flagged when cutting the object at its neck gives simpler shapes.
      Single spiky or lobed leaves are not flagged. Leaflets on thin stalks are.
    """
    if px_per_cm <= 0:
        raise ValueError(f"px_per_cm must be positive, got {px_per_cm}.")

    mask_u8 = (leaf_mask > 0).astype(np.uint8)
    px_per_cm_f64 = np.float64(px_per_cm)
    px_per_cm2_f64 = np.float64(px_per_cm_f64 * px_per_cm_f64)

    num_labels, labels, stats, centroids = cv2.connectedComponentsWithStats(
        mask_u8, connectivity=config.CC_CONNECTIVITY
    )

    raw_objects: list[dict] = []
    for label_idx in range(1, num_labels):
        area_px = int(stats[label_idx, cv2.CC_STAT_AREA])
        if area_px <= 0:
            continue
        x = int(stats[label_idx, cv2.CC_STAT_LEFT])
        y = int(stats[label_idx, cv2.CC_STAT_TOP])
        w = int(stats[label_idx, cv2.CC_STAT_WIDTH])
        h = int(stats[label_idx, cv2.CC_STAT_HEIGHT])
        cx, cy = float(centroids[label_idx][0]), float(centroids[label_idx][1])

        roi_mask = (labels[y : y + h, x : x + w] == label_idx).astype(np.uint8)
        contours, _ = cv2.findContours(roi_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        if not contours:
            continue
        main_cnt = max(contours, key=cv2.contourArea)
        peri_px = float(cv2.arcLength(main_cnt, True))

        hull = cv2.convexHull(main_cnt)
        hull_area = float(cv2.contourArea(hull))
        cnt_area = float(cv2.contourArea(main_cnt))
        solidity = float(cnt_area / hull_area) if hull_area > 0 else 1.0

        _, (rect_w, rect_h), _ = cv2.minAreaRect(main_cnt)
        dim1_px = float(rect_w + 1.0)
        dim2_px = float(rect_h + 1.0)
        length_px = max(dim1_px, dim2_px)
        width_px = min(dim1_px, dim2_px)

        pinch = _is_several_leaves(roi_mask, px_per_cm)

        raw_objects.append({
            "label_idx": label_idx,
            "area_px": area_px,
            "area_cm2": float(np.float64(area_px) / px_per_cm2_f64),
            "perimeter_px": peri_px,
            "perimeter_cm": float(np.float64(peri_px) / px_per_cm_f64),
            "bbox": (x, y, w, h),
            "length_cm": float(np.float64(length_px) / px_per_cm_f64),
            "width_cm": float(np.float64(width_px) / px_per_cm_f64),
            "centroid_px": (cx, cy),
            "solidity": solidity,
            "pinch": pinch,
        })

    raw_objects.sort(key=lambda o: (round(o["centroid_px"][1] / 100.0), o["centroid_px"][0]))

    leaves: list[LeafObject] = []
    relabeled_mask = np.zeros_like(labels, dtype=np.int32)
    touching_detected = False

    for idx, obj in enumerate(raw_objects, start=1):
        is_touching = bool(obj["pinch"])
        if is_touching:
            touching_detected = True

        relabeled_mask[labels == obj["label_idx"]] = idx
        leaves.append(
            LeafObject(
                leaf_id=idx,
                area_px=obj["area_px"],
                area_cm2=obj["area_cm2"],
                perimeter_px=obj["perimeter_px"],
                perimeter_cm=obj["perimeter_cm"],
                bbox=obj["bbox"],
                length_cm=obj["length_cm"],
                width_cm=obj["width_cm"],
                centroid_px=obj["centroid_px"],
                solidity=obj["solidity"],
                is_possible_touching=is_touching,
            )
        )

    total_area_px = int(np.count_nonzero(mask_u8))
    total_area_cm2 = float(np.float64(total_area_px) / px_per_cm2_f64)
    total_perimeter_px = float(np.sum([l.perimeter_px for l in leaves], dtype=np.float64))
    leaf_count = len(leaves)

    if leaf_count > 0:
        arr_f64 = np.array([l.area_cm2 for l in leaves], dtype=np.float64)
        mean_area_cm2 = float(np.mean(arr_f64))
        std_area_cm2 = float(np.std(arr_f64, ddof=0))
    else:
        mean_area_cm2 = 0.0
        std_area_cm2 = 0.0

    warnings: list[str] = []
    if touching_detected:
        warnings.append("possible touching leaves, per-leaf values may be unreliable.")

    return MeasurementResult(
        leaves=leaves,
        total_area_px=total_area_px,
        total_area_cm2=total_area_cm2,
        total_perimeter_px=total_perimeter_px,
        leaf_count=leaf_count,
        mean_area_cm2=mean_area_cm2,
        std_area_cm2=std_area_cm2,
        touching_leaves_detected=touching_detected,
        labeled_mask=relabeled_mask,
        warnings=warnings,
    )
