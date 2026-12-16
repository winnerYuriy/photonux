"""Фільтри «Розмиття», «Різкість», «Шум» і «Ослабити…» без вікон (етап 9б)."""

import numpy as np

from photonux.core import filters as fl
from photonux.core.adjust import adjust_command, invert_luts
from photonux.core.document import Document
from photonux.core.fade import fade_command, fade_source, faded
from photonux.core.history import History
from photonux.core.selection import Selection


def photo(w=60, h=40, seed=1):
    rng = np.random.default_rng(seed)
    rgba = np.empty((h, w, 4), np.uint8)
    rgba[..., :3] = rng.integers(0, 256, (h, w, 3))
    rgba[..., 3] = 255
    return rgba


def make(rgba):
    doc = Document.from_pixels("A", rgba)
    return doc, History(doc, "Відкрити")


def test_gaussian_keeps_average_and_flat_image():
    a = photo().astype(np.float32)[..., 0]
    for sigma in (0.5, 2.0, 8.0):
        out = fl.gaussian(a, sigma)
        assert out.shape == a.shape
        assert abs(out.mean() - a.mean()) < 3, sigma
        assert out.std() < a.std()
    # Великий радіус (через зменшену копію): розмір той самий, усе майже рівне
    big = fl.gaussian(np.tile(a, (4, 4)), 40.0)
    assert big.shape == (160, 240) and big.std() < 6
    flat = np.full((30, 50), 77, np.float32)
    for sigma in (5.0, 60.0):
        assert np.allclose(fl.gaussian(flat, sigma), 77, atol=0.05)


def test_gaussian_close_to_exact_kernel():
    a = np.zeros((81, 81), np.float32)
    a[40, 40] = 1000
    exact = fl.convolve1d(fl.convolve1d(a, fl._gauss_kernel(5.0), 1), fl._gauss_kernel(5.0), 0)
    boxes = fl.gaussian(a, 5.0)
    assert np.abs(exact - boxes).max() < 0.6   # три «рамки» ≈ Гаус


def test_small_radius_changes_little():
    rgba = photo()
    out = fl.apply_filter(fl.GAUSSIAN_BLUR, rgba, {"radius": 0.1})
    assert np.abs(out.astype(int) - rgba).max() <= 1


def test_blur_keeps_alpha_colour():
    # Розмиття напівпрозорого червоного краю не дає темної облямівки
    rgba = np.zeros((20, 20, 4), np.uint8)
    rgba[:, :10] = (255, 0, 0, 255)
    out = fl.apply_filter(fl.GAUSSIAN_BLUR, rgba, {"radius": 2.0})
    edge = out[:, 8:13]
    visible = edge[..., 3] > 10
    assert (edge[..., 0][visible] >= 250).all()
    assert 0 < out[10, 10, 3] < 255


def test_median_removes_single_dot_and_keeps_edges():
    gray = np.full((21, 21), 100, np.uint8)
    gray[10, 10] = 255
    gray[:, 15:] = 200
    out = fl.apply_filter(fl.MEDIAN, gray, {"radius": 1})
    assert out[10, 10] == 100
    assert (out[:, 16:] == 200).all() and (out[:, :14] == 100).all()


def test_median_large_radius_removes_spot():
    gray = np.full((300, 300), 50, np.uint8)
    gray[100:103, 100:103] = 255
    out = fl.apply_filter(fl.MEDIAN, gray, {"radius": 40})
    assert (out == 50).all()


def test_dust_threshold_keeps_texture():
    gray = np.full((15, 15), 100, np.uint8)
    gray[5, 5] = 110       # слабка фактура
    gray[9, 9] = 250       # пилинка
    out = fl.apply_filter(fl.DUST_AND_SCRATCHES, gray, {"radius": 1, "threshold": 20})
    assert out[5, 5] == 110 and out[9, 9] == 100


def test_unsharp_mask_raises_edge_contrast_with_threshold():
    gray = np.full((20, 20), 100, np.uint8)
    gray[:, 10:] = 150
    out = fl.apply_filter(fl.UNSHARP_MASK, gray, {"amount": 100, "radius": 1.0, "threshold": 0})
    assert out[5, 9] < 100 and out[5, 10] > 150
    calm = fl.apply_filter(fl.UNSHARP_MASK, gray, {"amount": 100, "radius": 1.0,
                                                    "threshold": 255})
    assert (calm == gray).all()


def test_sharpen_family_increases_contrast():
    gray = np.full((20, 20), 100, np.uint8)
    gray[:, 10:] = 150
    for key in (fl.SHARPEN, fl.SHARPEN_MORE, fl.SHARPEN_EDGES):
        out = fl.apply_filter(key, gray)
        assert out[5, 9] < 100 and out[5, 10] > 150, key
    assert fl.apply_filter(fl.SHARPEN_MORE, gray)[5, 10] > fl.apply_filter(fl.SHARPEN, gray)[5, 10]
    assert fl.apply_filter(fl.BLUR_MORE, gray)[5, 10] < fl.apply_filter(fl.BLUR, gray)[5, 10]


def test_add_noise_repeatable_and_monochromatic():
    rgba = np.full((30, 30, 4), 128, np.uint8)
    rgba[..., 3] = 255
    params = {"amount": 25, "distribution": fl.GAUSSIAN, "monochromatic": True, "seed": 7}
    a = fl.apply_filter(fl.ADD_NOISE, rgba, params)
    b = fl.apply_filter(fl.ADD_NOISE, rgba, params)
    assert (a == b).all() and a.std() > 5
    assert (a[..., 0] == a[..., 1]).all() and (a[..., 3] == 255).all()
    color = fl.apply_filter(fl.ADD_NOISE, rgba, {**params, "monochromatic": False})
    assert (color[..., 0] != color[..., 1]).any()


def test_filter_command_with_selection_and_undo():
    rgba = photo()
    doc, hist = make(rgba)
    doc.selection = Selection.rect(10, 10, 20, 15, doc.width, doc.height)
    command = fl.filter_command(doc, fl.GAUSSIAN_BLUR, {"radius": 3.0})
    hist.push(command)
    pixels = doc.layers[0].pixels
    assert (pixels[:10] == rgba[:10]).all() and (pixels[:, 30:] == rgba[:, 30:]).all()
    assert not (pixels[12:23, 12:28] == rgba[12:23, 12:28]).all()
    # Пікселі поза виділенням беруться до уваги: результат = фільтр усього фото
    full = fl.apply_filter(fl.GAUSSIAN_BLUR, rgba, {"radius": 3.0})
    assert np.abs(pixels[12:23, 12:28].astype(int) - full[12:23, 12:28]).max() <= 1
    hist.undo()
    assert (doc.layers[0].pixels == rgba).all()
    assert hist.steps[-1].name == fl.NAMES[fl.GAUSSIAN_BLUR]


def test_filter_on_mask():
    doc, hist = make(photo())
    doc.layers[0].is_background = False
    doc.layers[0].mask = np.full((doc.height, doc.width), 255, np.uint8)
    doc.layers[0].mask[:, :30] = 0
    doc.layers[0].edit_mask = True
    before = doc.layers[0].pixels.copy()
    hist.push(fl.filter_command(doc, fl.GAUSSIAN_BLUR, {"radius": 2.0}))
    assert (doc.layers[0].pixels == before).all()
    assert 0 < doc.layers[0].mask[5, 30] < 255


def test_fade_half_gives_average_and_is_one_step():
    rgba = photo()
    doc, hist = make(rgba)
    hist.push(fl.filter_command(doc, fl.GAUSSIAN_BLUR, {"radius": 2.0}))
    blurred = doc.layers[0].pixels.copy()
    assert fade_source(hist) is not None
    hist.push(fade_command(hist, 0.5, "normal"))
    expected = np.rint((rgba.astype(np.float32) + blurred) / 2)
    assert np.abs(doc.layers[0].pixels - expected).max() <= 1
    assert hist.names()[-1] == hist.steps[-1].title()
    assert hist.steps[-1].source_name == hist.steps[0].title()
    assert fade_source(hist) is None          # ослабити ослаблення не можна
    hist.undo()
    assert (doc.layers[0].pixels == blurred).all()


def test_fade_after_adjustment_and_not_after_undo():
    rgba = photo()
    doc, hist = make(rgba)
    hist.push(adjust_command(doc, invert_luts(), "Invert"))
    command = fade_command(hist, 0.0, "normal")
    hist.push(command)
    assert (doc.layers[0].pixels == rgba).all()
    hist.undo()
    hist.undo()
    assert fade_source(hist) is None


def test_faded_modes():
    b = np.full((2, 2, 4), 200, np.uint8)
    s = np.full((2, 2, 4), 100, np.uint8)
    assert (faded(b, s, 1.0, "darken") == s).all()
    assert (faded(b, s, 1.0, "lighten")[..., :3] == 200).all()
    mixed = faded(b, s, 0.5, "dissolve")
    assert set(np.unique(mixed)) <= {100, 200}
