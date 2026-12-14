from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import QPointF
from pytestqt.qtbot import QtBot

import labelme._utils
from labelme._app import MainWindow
from labelme._widgets._brightness_contrast_dialog import BrightnessContrastDialog
from labelme._widgets._brightness_contrast_dialog import adjusted_image

from ..conftest import close_or_pause
from .conftest import MainWinFactory
from .conftest import show_window_and_wait_for_imagedata


@pytest.mark.gui
def test_brightness_contrast_dialog(
    *,
    annotated_win: MainWindow,
    qtbot: QtBot,
    pause: bool,
) -> None:
    canvas = annotated_win._canvas_widgets.canvas
    original_pixmap = canvas.pixmap.copy()
    canvas.pan_view(step=QPointF(17, 23), constrain_to_center=False)
    expected_view_offset = canvas.get_view_offset()

    assert annotated_win._annotation is not None
    dialog = BrightnessContrastDialog(
        img=labelme._utils.img_data_to_pil(annotated_win._annotation.image_data),
        callback=annotated_win._on_brightness_contrast_changed,
        parent=annotated_win,
    )
    qtbot.addWidget(dialog)

    dialog.slider_brightness.setValue(150)
    dialog.slider_contrast.setValue(50)
    dialog.apply()

    updated_pixmap = canvas.pixmap
    assert original_pixmap.toImage() != updated_pixmap.toImage()
    assert canvas.get_view_offset() == expected_view_offset

    close_or_pause(qtbot=qtbot, widget=annotated_win, pause=pause)


@pytest.mark.gui
def test_carried_adjustment_leaves_no_dialog_behind(
    *,
    main_win: MainWinFactory,
    qtbot: QtBot,
    data_path: Path,
    pause: bool,
) -> None:
    win = main_win(
        file_or_dir=str(data_path / "raw"),
        config_overrides={"keep_prev_brightness_contrast": True},
    )
    show_window_and_wait_for_imagedata(qtbot=qtbot, win=win)
    first_image_path = win._image_path
    assert first_image_path is not None
    win._brightness_contrast_values[first_image_path] = (150, 100)

    win._open_next_image()
    qtbot.waitUntil(lambda: win._image_path != first_image_path)

    assert win._annotation is not None
    expected = adjusted_image(
        labelme._utils.img_data_to_pil(win._annotation.image_data),
        brightness=150,
    )
    actual = win._canvas_widgets.canvas.pixmap.toImage()
    assert actual.convertToFormat(expected.format()) == expected
    # A dialog parented to the window would outlive the load and pin a
    # full-size copy of the image for every navigated image.
    assert win.findChildren(BrightnessContrastDialog) == []

    close_or_pause(qtbot=qtbot, widget=win, pause=pause)
