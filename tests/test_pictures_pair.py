"""The change picture between the page's before and after pictures."""

import io

import numpy as np
from PIL import Image

from orbitrust import pictures


def picture(rgb, alpha=255):
    array = np.zeros((40, 60, 4), dtype="u1")
    array[..., :3] = rgb
    array[..., 3] = alpha
    out = io.BytesIO()
    Image.fromarray(array, "RGBA").save(out, format="PNG")
    return out.getvalue()


def pixels(data):
    with Image.open(io.BytesIO(data)) as image:
        return image.size, image.mode, np.asarray(image, dtype=int)


def test_unchanged_pair_is_the_after_picture():
    size, mode, out = pixels(pictures.pair_change(picture(90), picture(90), 2.5))
    assert size == (60, 40) and mode == "RGB"
    assert (out == 90).all()


def test_changed_block_turns_purple_where_it_changed():
    before = np.full((40, 60, 4), 90, dtype="u1")
    before[..., 3] = 255
    after = before.copy()
    after[10:20, 10:20, :3] = 20  # dark: burned roof, 0.11 reflectance per band
    encode = [io.BytesIO(), io.BytesIO()]
    Image.fromarray(before, "RGBA").save(encode[0], format="PNG")
    Image.fromarray(after, "RGBA").save(encode[1], format="PNG")
    _, _, out = pixels(pictures.pair_change(encode[0].getvalue(), encode[1].getvalue(), 2.5))
    changed = out[15, 15]
    assert changed[2] > changed[1] + 60 and changed[0] > changed[1]  # purple
    assert (out[30, 40] == 90).all()


def test_no_data_in_either_picture_counts_as_unchanged():
    _, _, out = pixels(pictures.pair_change(picture(90, alpha=0), picture(200), 2.5))
    assert (out == 200).all()
