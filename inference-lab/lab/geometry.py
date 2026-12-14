"""Source coordinates: RGB pixels, x/y/width/height; regions normalized xyxy."""
import math
from copy import deepcopy


def validate_region(region):
    if region is None:
        return None
    if (not isinstance(region, list) or len(region) != 4 or
        any(isinstance(v, bool) or not isinstance(v, (int, float)) or
            not math.isfinite(v) or not 0 <= v <= 1 for v in region)):
        raise ValueError("Region must be four normalized xyxy coordinates")
    x0, y0, x1, y1 = region
    if x1 <= x0 or y1 <= y0:
        raise ValueError("Region must have positive dimensions")
    return list(region)


def region_pixels(region, width, height):
    region = validate_region(region)
    if region is None:
        return (0, 0, width, height)
    x0, y0, x1, y1 = region
    box = (math.floor(x0*width), math.floor(y0*height),
           math.ceil(x1*width), math.ceil(y1*height))
    if box[2]-box[0] < 8 or box[3]-box[1] < 8:
        raise ValueError("Region must be at least 8 × 8 source pixels")
    return box


def remap(detections, crop):
    result = deepcopy(detections)
    for d in result:
        d['box_pixels']['x'] += crop[0]
        d['box_pixels']['y'] += crop[1]
    return result


def filter_classes(detections, classes):
    return [d for d in detections if classes is None or d['class_id'] in classes]


def box_iou(a, b):
    """IoU of source-pixel xywh boxes; zero-area boxes never suppress others."""
    overlap = max(0, min(a['x']+a['width'], b['x']+b['width'])-max(a['x'], b['x'])) * max(0, min(a['y']+a['height'], b['y']+b['height'])-max(a['y'], b['y']))
    union = a['width']*a['height'] + b['width']*b['height'] - overlap
    return overlap/union if union > 0 else 0.0


def suppress(detections, threshold=None):
    """Optional greedy class-aware NMS after model-integrated postprocessing.

    Off by default. This is an experiment: high overlap is not proof that two
    boxes represent the same animal. Raw/threshold/target results stay available.
    Stable score/index sorting makes ties deterministic. Suppress only IoU > t.
    """
    if threshold is None:
        return list(detections), []
    if isinstance(threshold, bool) or not isinstance(threshold, (int, float)) or not math.isfinite(threshold) or not 0 < threshold <= 1:
        raise ValueError('NMS IoU must be greater than zero and at most one')
    kept, removed = [], []
    for d in sorted(detections, key=lambda d: (-d['confidence'], d['index'])):
        match = next((k for k in kept if k['class_id'] == d['class_id'] and box_iou(k['box_pixels'],d['box_pixels']) > threshold), None)
        if match is None:
            kept.append(d)
        else:
            removed.append(dict(index=d['index'],kept_index=match['index'],iou=box_iou(match['box_pixels'],d['box_pixels'])))
    return kept, removed
