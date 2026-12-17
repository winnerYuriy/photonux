"""Градієнти в стилях шару (етап 12а): «Накладання градієнта», світіння й обведення
градієнтом — малювання, вікно «Стиль шару», PSD і .asl."""

import numpy as np
from psd_tools import PSDImage
from psd_tools.constants import Tag
from PySide6.QtCore import Qt

from photonux.core import effects as fx
from photonux.core import gradient as gr
from photonux.core.compositor import composite
from photonux.core.document import Document
from photonux.core.layer import Layer
from photonux.core.layer_style import LayerStyle
from photonux.io import psd as psdio
from photonux.ui.new_dialog import NewDocumentParams


def square_doc(style):
    doc = Document.new("т", 60, 40)
    pixels = np.zeros((40, 60, 4), np.uint8)
    pixels[10:30, 10:50] = (255, 0, 0, 255)
    layer = Layer("Квадрат", pixels)
    layer.style = style
    doc.layers.append(layer)
    return doc


def styled(**effects):
    style = LayerStyle()
    for key, params in effects.items():
        effect = style.effects[key]
        effect.enabled = effect.present = True
        effect.params.update(params)
    style.touch()
    return style


def test_overlay_aligned_with_layer_goes_black_to_white():
    out = composite(square_doc(styled(gradient_overlay={"angle": 0})))
    row = out[20, 10:50, 0].astype(int)
    assert row[0] < 10 and row[-1] > 240
    assert (np.diff(row) >= 0).all()
    assert (out[20, 5, :3] == 255).all()      # поза шаром — тло


def test_overlay_not_aligned_uses_canvas():
    out = composite(square_doc(styled(gradient_overlay={"angle": 0, "align": False})))
    # На полотні 60 px градієнт іде від 0 до 59: на лівому краї шару (x = 10) уже сірий
    assert 30 < out[20, 10, 0] < 60


def test_overlay_reverse_and_offset():
    out = composite(square_doc(styled(gradient_overlay={"angle": 0, "reverse": True})))
    assert out[20, 10, 0] > 240 and out[20, 49, 0] < 10
    shifted = composite(square_doc(styled(gradient_overlay={"angle": 0,
                                                            "offset": (0.25, 0.0)})))
    assert shifted[20, 30, 0] < out[20, 30, 0] or shifted[20, 30, 0] < 128


def test_overlay_under_color_overlay():
    """Як у CS5: «Накладання кольору» лежить над «Накладанням градієнта»."""
    out = composite(square_doc(styled(gradient_overlay={}, color_overlay={
        "color": (0, 255, 0)})))
    assert tuple(out[20, 30, :3]) == (0, 255, 0)


def test_overlay_frame_follows_layer_content():
    """Шар змінився — градієнт «Вирівняти по шару» перераховується весь."""
    doc = square_doc(styled(gradient_overlay={"angle": 0}))
    composite(doc)
    layer = doc.layers[1]
    layer.pixels[10:30, 50:58] = (255, 0, 0, 255)
    layer.touch((50, 10, 8, 20))
    out = composite(doc)
    assert out[20, 57, 0] > 240 and out[20, 49, 0] < 240


def test_stroke_gradient_and_shape_burst():
    out = composite(square_doc(styled(stroke={"fill_type": "gradient", "size": 4,
                                              "style": gr.SHAPE_BURST})))
    # Зовні 4 px: від зовнішнього краю (чорний) до шару (світліший)
    values = out[20, 6:10, 0].astype(int)
    assert values[0] < 10 and (np.diff(values) > 0).all()
    assert fx.shape_burst_t(np.array([0.0]), 4, False)[0] == 0


def test_glow_gradient_uses_gradient_colors():
    red_to_clear = gr.Gradient("т", colors=[gr.ColorStop(0, (0, 0, 255)),
                                            gr.ColorStop(1, (0, 0, 255))],
                               opacities=[gr.OpacityStop(0, 1.0), gr.OpacityStop(1, 0.0)])
    out = composite(square_doc(styled(outer_glow={
        "fill_type": "gradient", "gradient": red_to_clear, "mode": "normal",
        "opacity": 100, "size": 8})))
    near, far = out[20, 9], out[20, 3]
    assert near[2] > near[0] and near[0] < 200     # синій біля краю
    assert far[0] > near[0]                          # далі слабшає


def test_create_layers_from_gradient_effect():
    from photonux.core.history import History
    from photonux.core.style_commands import CreateLayersCommand

    doc = square_doc(styled(gradient_overlay={"angle": 0}))
    doc.select_layers([1])
    History(doc, "Новий").push(CreateLayersCommand())
    made = [layer for layer in doc.layers if layer.name != "Квадрат" and layer.style is None
            and not layer.is_background and layer is not doc.layers[0]]
    pixels = made[-1].pixels
    assert pixels[20, 10, 0] < 10 and pixels[20, 49, 0] > 240 and pixels[20, 30, 3] == 255


def test_style_dict_round_trip_keeps_gradient():
    style = styled(gradient_overlay={"gradient": gr.two_color("Мій", (1, 2, 3), (4, 5, 6)),
                                     "offset": (0.1, 0.2)})
    again = LayerStyle.from_dict(style.to_dict())
    params = again.effects["gradient_overlay"].params
    assert params["gradient"] == style.effects["gradient_overlay"].params["gradient"]
    assert params["offset"] == (0.1, 0.2)
    assert again == style


# --- PSD і .asl ----------------------------------------------------------------------


def test_psd_round_trip_and_written_like_cs5(tmp_path):
    style = styled(
        gradient_overlay={"angle": 45, "scale": 80, "style": "diamond", "offset": (0.25, 0.0)},
        stroke={"fill_type": "gradient", "style": gr.SHAPE_BURST, "reverse": True},
        outer_glow={"fill_type": "gradient"})
    doc = square_doc(style)
    path = tmp_path / "fx.psd"
    psdio.save(doc, path)
    again = psdio.load(path)
    got = again.layers[1].style
    for key in ("gradient_overlay", "stroke", "outer_glow"):
        assert got.effects[key].params == style.effects[key].params, key
    lfx2 = list(PSDImage.open(path))[1]._record.tagged_blocks.get_data(
        Tag.OBJECT_BASED_EFFECTS_LAYER_INFO)
    overlay = lfx2[b"GrFl"]
    assert list(overlay.keys())[-7:] == [b"Grad", b"Angl", b"Type", b"Rvrs", b"Algn",
                                         b"Scl ", b"Ofst"]
    assert b"Dthr" not in overlay                        # «Дизеринг» ефекту — з CS6
    assert bytes(lfx2[b"FrFX"][b"PntT"].enum) == b"GrFl"
    assert bytes(lfx2[b"FrFX"][b"Type"].enum) == b"shapeburst"
    assert b"Grad" in lfx2[b"OrGl"] and b"Clr " not in lfx2[b"OrGl"]


def test_noise_gradient_effect_note(tmp_path):
    noise = gr.Gradient("Шум", gr.NOISE)
    doc = square_doc(styled(gradient_overlay={"gradient": noise}))
    path = tmp_path / "n.psd"
    psdio.save(doc, path)
    again = psdio.load(path)
    assert any("noise" in n.lower() for n in again.import_notes)


def test_asl_keeps_gradient(tmp_path):
    from photonux.core.style_library import StylePreset
    from photonux.io import asl

    style = styled(gradient_overlay={"gradient": gr.two_color("Мій", (9, 8, 7), (1, 2, 3))})
    path = tmp_path / "s.asl"
    asl.save(path, [StylePreset("Градієнт", style)])
    loaded = asl.load(path)
    params = loaded[0].style.effects["gradient_overlay"].params
    assert params["gradient"].colors[0].color == (9, 8, 7)


# --- вікно «Стиль шару» ----------------------------------------------------------------


def test_dialog_gradient_overlay_page(window, qtbot):
    from PySide6.QtWidgets import QCheckBox, QComboBox

    from photonux.ui.layer_style_dialog import LayerStyleDialog

    canvas = window.create_document(NewDocumentParams(width=40, height=30))
    layer = canvas.document.layers[0]
    dialog = LayerStyleDialog(layer, "gradient_overlay", None, window.ask_color,
                              window.style_library, (120, 30), window,
                              gradients=window.gradient_library, colors=window.current_colors)
    qtbot.addWidget(dialog)
    effect = dialog.result_style().effects["gradient_overlay"]
    assert effect.enabled                          # клік по назві вмикає ефект
    style = dialog.findChild(QComboBox, "gradient_overlay_style")
    style.setCurrentIndex(style.findData("radial"))
    style.activated.emit(style.currentIndex())
    assert effect.params["style"] == "radial"
    dialog.findChild(QCheckBox, "gradient_overlay_reverse").setChecked(True)
    assert effect.params["reverse"]
    # Набір: «Основний → фоновий» підставляється кольорами
    picker = dialog.findChild(object, "gradient_overlay_gradient")
    picker.set_gradient(gr.foreground_to_background(), emit=True)
    assert all(s.kind == gr.USER for s in effect.params["gradient"].colors)
    dialog.reject()


def test_dialog_stroke_and_glow_gradient(window, qtbot):
    from PySide6.QtWidgets import QComboBox, QRadioButton

    from photonux.ui.layer_style_dialog import LayerStyleDialog

    canvas = window.create_document(NewDocumentParams(width=40, height=30))
    dialog = LayerStyleDialog(canvas.document.layers[0], "stroke", None, window.ask_color,
                              None, (120, 30), window)
    qtbot.addWidget(dialog)
    fill = dialog.findChild(QComboBox, "stroke_fill_type")
    assert fill.model().item(1).isEnabled() and not fill.model().item(2).isEnabled()
    fill.setCurrentIndex(1)
    fill.activated.emit(1)
    params = dialog.result_style().effects["stroke"].params
    assert params["fill_type"] == "gradient"
    burst = dialog.findChild(QComboBox, "stroke_style")
    assert burst.findData(gr.SHAPE_BURST) >= 0
    dialog.show_page("outer_glow")
    dialog.findChild(QRadioButton, "outer_glow_fill_gradient").setChecked(True)
    glow = dialog.result_style().effects["outer_glow"].params
    assert glow["fill_type"] == "gradient"
    jitter = dialog.findChild(object, "outer_glow_jitter")
    assert jitter is not None
    dialog.reject()


def test_overlay_drag_on_image_moves_gradient(window, qtbot):
    from PySide6.QtCore import QEvent, QPointF
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication

    from photonux.ui.layer_style_dialog import LayerStyleDialog

    canvas = window.create_document(NewDocumentParams(width=40, height=30))
    canvas.set_zoom(1.0)
    dialog = LayerStyleDialog(canvas.document.layers[0], "gradient_overlay", None,
                              window.ask_color, None, (120, 30), window, canvas=canvas)
    qtbot.addWidget(dialog)

    def send(kind, x, y, buttons):
        pos = canvas.mapFromScene(QPointF(x, y))
        event = QMouseEvent(kind, QPointF(pos), QPointF(canvas.viewport().mapToGlobal(pos)),
                            Qt.MouseButton.LeftButton, buttons, Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(canvas.viewport(), event)

    send(QEvent.Type.MouseButtonPress, 10, 10, Qt.MouseButton.LeftButton)
    send(QEvent.Type.MouseMove, 20, 10, Qt.MouseButton.LeftButton)
    send(QEvent.Type.MouseButtonRelease, 20, 10, Qt.MouseButton.NoButton)
    ox, oy = dialog.result_style().effects["gradient_overlay"].params["offset"]
    assert abs(ox - 10 / 40) < 0.05 and abs(oy) < 0.05
    dialog.reject()

