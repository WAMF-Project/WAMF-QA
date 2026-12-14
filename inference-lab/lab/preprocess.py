"""Equivalent RGB preprocessing, without image EXIF/conversion for decoded video."""
import time
from PIL import Image
from lab.geometry import region_pixels


def prepare_rgb(rgb_bytes, width, height, region, *, as_array=False):
    begin = time.perf_counter_ns()
    if len(rgb_bytes) != width * height * 3:
        raise ValueError('RGB frame byte count differs from resolution')
    box = region_pixels(region, width, height)
    with Image.frombytes('RGB', (width, height), rgb_bytes) as source:
        loaded = time.perf_counter_ns()
        # Keep the existing exact crop + BICUBIC resize boundary behaviour.
        # RGB video already has canonical orientation/channel order.
        if box == (0, 0, width, height):
            crop = source
        else:
            crop = source.crop(box)
        cropped = time.perf_counter_ns()
        try:
            with crop.resize((320, 320), resample=Image.Resampling.BICUBIC) as resized:
                scaled = time.perf_counter_ns()
                tensor = resized.tobytes()
                if as_array:
                    import numpy as np
                    tensor = np.frombuffer(tensor, dtype=np.uint8).reshape((1,320,320,3))
                ready = time.perf_counter_ns()
        finally:
            if crop is not source:
                crop.close()
    return tensor, list(box), dict(rgb_image_ms=(loaded-begin)/1e6,
        crop_ms=(cropped-loaded)/1e6, resize_ms=(scaled-cropped)/1e6,
        tensor_prepare_ms=(ready-scaled)/1e6, video_preprocessing_ms=(time.perf_counter_ns()-begin)/1e6)
