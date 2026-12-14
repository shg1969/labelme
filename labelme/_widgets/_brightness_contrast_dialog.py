from __future__ import annotations

from collections.abc import Callable
from typing import Final

import PIL.Image
import PIL.ImageEnhance
import PIL.ImageStat
from PySide6 import QtWidgets
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage

_NEUTRAL: Final = 100


def is_neutral(*, brightness: int | None, contrast: int | None) -> bool:
    """Whether these values describe the image as-is, needing no render."""
    return brightness in (None, _NEUTRAL) and contrast in (None, _NEUTRAL)


def adjusted_image(
    img: PIL.Image.Image,
    /,
    *,
    brightness: int | None = None,
    contrast: int | None = None,
) -> QImage:
    """Renders the adjustment without a dialog, for loads the user did not ask."""
    return _render(
        _prepare(img),
        gain=(_NEUTRAL if brightness is None else brightness) / _NEUTRAL,
        spread=(_NEUTRAL if contrast is None else contrast) / _NEUTRAL,
    )


def _prepare(img: PIL.Image.Image, /) -> PIL.Image.Image:
    # Alpha rides along as an untouched band; every other mode collapses
    # to RGB so one lookup table covers all color channels.
    return img.convert("RGBA" if "A" in img.getbands() else "RGB")


def _render(img: PIL.Image.Image, /, *, gain: float, spread: float) -> QImage:
    identity = list(range(256))
    alpha_lut = identity if img.mode == "RGBA" else []
    ramp = PIL.Image.frombytes("L", (256, 1), bytes(identity))
    bright_ramp = PIL.ImageEnhance.Brightness(ramp).enhance(gain)
    bright_lut = list(bright_ramp.tobytes())
    bright_img = img if gain == 1.0 else img.point(bright_lut * 3 + alpha_lut)

    if spread == 1.0:
        adjusted = bright_img
    else:
        # Pillow derives the contrast pivot after brightness has clipped
        # and rounded, so the combined table must use that intermediate.
        pivot = int(PIL.ImageStat.Stat(bright_img.convert("L")).mean[0] + 0.5)
        contrast_ramp = PIL.Image.blend(
            PIL.Image.new("L", ramp.size, pivot), bright_ramp, spread
        )
        contrast_lut = list(contrast_ramp.tobytes())
        # One full-size copy is already gigabytes on a large image, so drop the
        # intermediate before allocating the contrast-adjusted one.
        if bright_img is not img:
            del bright_img
        adjusted = img.point(contrast_lut * 3 + alpha_lut)

    image_format = (
        QImage.Format.Format_RGBA8888
        if adjusted.mode == "RGBA"
        else QImage.Format.Format_RGB888
    )
    return QImage(
        adjusted.tobytes(),
        adjusted.width,
        adjusted.height,
        adjusted.width * len(adjusted.getbands()),
        image_format,
    )


class BrightnessContrastDialog(QtWidgets.QDialog):
    slider_brightness: QtWidgets.QSlider
    slider_contrast: QtWidgets.QSlider

    def __init__(
        self,
        *,
        img: PIL.Image.Image,
        callback: Callable[[QImage], None],
        parent: QtWidgets.QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Brightness/Contrast"))
        self._publish = callback

        self._img = _prepare(img)
        # Seeding remembered values must not re-render: the canvas already
        # shows their result, and each render costs a full-size image copy.
        self._seeding = False
        self.slider_brightness = QtWidgets.QSlider(Qt.Orientation.Horizontal)
        self.slider_contrast = QtWidgets.QSlider(Qt.Orientation.Horizontal)

        grid = QtWidgets.QGridLayout(self)
        grid.setColumnStretch(1, 1)
        captioned = (
            (self.tr("Brightness:"), self.slider_brightness),
            (self.tr("Contrast:"), self.slider_contrast),
        )
        for row, (caption, slider) in enumerate(captioned):
            slider.setRange(0, 3 * _NEUTRAL)
            slider.setSingleStep(2)
            slider.setPageStep(20)
            slider.setValue(_NEUTRAL)
            readout = QtWidgets.QLabel(_as_percent(slider.value()))
            readout.setAlignment(Qt.AlignmentFlag.AlignRight)
            slider.valueChanged.connect(
                lambda value, readout=readout: readout.setText(_as_percent(value))
            )
            slider.valueChanged.connect(lambda _value: self.apply())
            label = QtWidgets.QLabel(caption)
            label.setBuddy(slider)
            grid.addWidget(label, row, 0)
            grid.addWidget(slider, row, 1)
            grid.addWidget(readout, row, 2)

        buttons = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.StandardButton.RestoreDefaults
            | QtWidgets.QDialogButtonBox.StandardButton.Close
        )
        restore = buttons.button(
            QtWidgets.QDialogButtonBox.StandardButton.RestoreDefaults
        )
        assert restore is not None
        restore.clicked.connect(self._restore_defaults)
        buttons.rejected.connect(self.close)
        grid.addWidget(buttons, len(captioned), 0, 1, 3)
        self.setMinimumWidth(360)

    def set_values(
        self,
        *,
        brightness: int | None = None,
        contrast: int | None = None,
    ) -> None:
        """Seeds the sliders without publishing a render for each change."""
        self._seeding = True
        try:
            if brightness is not None:
                self.slider_brightness.setValue(brightness)
            if contrast is not None:
                self.slider_contrast.setValue(contrast)
        finally:
            self._seeding = False

    def _restore_defaults(self) -> None:
        self.slider_brightness.setValue(_NEUTRAL)
        self.slider_contrast.setValue(_NEUTRAL)

    def apply(self) -> None:
        if self._seeding:
            return
        self._publish(
            _render(
                self._img,
                gain=self.slider_brightness.value() / _NEUTRAL,
                spread=self.slider_contrast.value() / _NEUTRAL,
            )
        )


def _as_percent(value: int, /) -> str:
    return f"{value}%"
