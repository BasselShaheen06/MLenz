"""
mlenz.ui.controls
~~~~~~~~~~~~~~~~~~~~~
TopBar controls for the 4-panel grid layout.

All terminology follows radiological convention:
    "Window/Level" not "Brightness/Contrast"
    W = window width  (contrast)
    L = window level  (center/brightness)
"""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QWidget,
)

from mlenz.ui.styles import (
    apply_checkbox,
    apply_combo,
    apply_primary_button,
    apply_secondary_button,
    combo,
    primary_button,
    secondary_button,
    vertical_separator,
)
from mlenz.ui.theme import theme


class TopBar(QWidget):
    """Top bar for global actions and rendering toggles."""

    load_requested = Signal()
    dicom_load_requested = Signal()
    series_load_requested = Signal()
    global_play_toggled = Signal(bool)
    tour_requested = Signal()
    reset_requested = Signal()
    theme_toggled = Signal()
    vr_visibility_changed = Signal(bool)
    vr_preset_changed = Signal(str)

    def __init__(self, preset_names: list[str] | None = None, parent=None):
        super().__init__(parent)
        # Supplied by the window from the renderer itself, so adding a
        # transfer function does not require editing a second list.
        self._preset_names = list(preset_names or [])
        self._build()

    def _build(self) -> None:
        T = theme.palette()
        self.setFixedHeight(52)
        self.setStyleSheet(f"background:{T['panel']};")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 8, 16, 8)
        layout.setSpacing(12)

        title = QLabel("MLenz")
        title.setStyleSheet(
            f"color:{T['accent']}; font-size:15px; font-weight:800;"
            "background: transparent;"
        )
        layout.addWidget(title)

        layout.addWidget(vertical_separator(T))

        self._load_btn = primary_button("Load NIfTI", T)
        self._dicom_btn = secondary_button("Load DICOM", T)
        self._series_btn = secondary_button("Load Series", T)
        self._load_btn.setToolTip("Load .nii or .nii.gz file")
        self._dicom_btn.setToolTip("Load a single .dcm file")
        self._series_btn.setToolTip("Load a folder of DICOM slices as one volume")
        layout.addWidget(self._load_btn)
        layout.addWidget(self._dicom_btn)
        layout.addWidget(self._series_btn)

        self._play_all_btn = secondary_button("Play all", T)
        self._play_all_btn.setCheckable(True)
        self._play_all_btn.setToolTip("Play/Pause cine on all planes")
        self._play_all_btn.toggled.connect(self._on_play_all_toggle)
        layout.addWidget(self._play_all_btn)

        layout.addStretch()

        self._vr_cb = QCheckBox("3D")
        apply_checkbox(self._vr_cb, T)
        self._vr_cb.setToolTip("Toggle 3D volume view")
        layout.addWidget(self._vr_cb)

        self._vr_preset_combo = combo(self._preset_names, T)
        self._vr_preset_combo.setToolTip("Transfer function preset")
        layout.addWidget(self._vr_preset_combo)

        self._reset_btn = secondary_button("Reset", T)
        self._reset_btn.setToolTip("Reset window/level and crosshair")
        layout.addWidget(self._reset_btn)

        self._tour_btn = secondary_button("Tour", T)
        self._tour_btn.setToolTip("Guided tour of the interface")
        layout.addWidget(self._tour_btn)

        self._theme_btn = secondary_button("Light", T)
        self._theme_btn.setFixedWidth(56)
        self._theme_btn.setToolTip("Toggle light / dark mode")
        self._update_theme_icon()
        layout.addWidget(self._theme_btn)

        self._load_btn.clicked.connect(self.load_requested)
        self._dicom_btn.clicked.connect(self.dicom_load_requested)
        self._series_btn.clicked.connect(self.series_load_requested)
        self._reset_btn.clicked.connect(self.reset_requested)
        self._tour_btn.clicked.connect(self.tour_requested)
        self._theme_btn.clicked.connect(self._on_theme)
        self._vr_cb.toggled.connect(self.vr_visibility_changed)
        self._vr_preset_combo.currentTextChanged.connect(self.vr_preset_changed)

    def set_controls_enabled(self, enabled: bool) -> None:
        for widget in [
            self._load_btn,
            self._dicom_btn,
            self._series_btn,
            self._play_all_btn,
            self._vr_cb,
            self._vr_preset_combo,
            self._reset_btn,
            self._tour_btn,
            self._theme_btn,
        ]:
            widget.setEnabled(enabled)

    def set_play_all(self, playing: bool) -> None:
        self._play_all_btn.blockSignals(True)
        self._play_all_btn.setChecked(playing)
        self._play_all_btn.blockSignals(False)
        self._play_all_btn.setText("Pause all" if playing else "Play all")

    def set_vr_preset(self, name: str) -> None:
        self._vr_preset_combo.blockSignals(True)
        self._vr_preset_combo.setCurrentText(name)
        self._vr_preset_combo.blockSignals(False)

    def set_vr_checked(self, checked: bool) -> None:
        """Turn volume rendering on or off, emitting the usual signal."""
        self._vr_cb.setChecked(checked)

    def apply_theme(self) -> None:
        self._update_theme_icon()
        T = theme.palette()
        self.setStyleSheet(f"background:{T['panel']};")
        apply_primary_button(self._load_btn, T)
        apply_secondary_button(self._dicom_btn, T)
        apply_secondary_button(self._series_btn, T)
        apply_secondary_button(self._play_all_btn, T)
        apply_secondary_button(self._reset_btn, T)
        apply_secondary_button(self._tour_btn, T)
        apply_secondary_button(self._theme_btn, T)
        apply_combo(self._vr_preset_combo, T)
        apply_checkbox(self._vr_cb, T)

    def _on_theme(self) -> None:
        self.theme_toggled.emit()
        self._update_theme_icon()

    def _update_theme_icon(self) -> None:
        """Label the mode the button switches *to*."""
        self._theme_btn.setText("Light" if theme.is_dark() else "Dark")
        self._theme_btn.setToolTip(
            "Switch to light mode" if theme.is_dark() else "Switch to dark mode"
        )

    def _on_play_all_toggle(self, checked: bool) -> None:
        self._play_all_btn.setText("Pause all" if checked else "Play all")
        self.global_play_toggled.emit(checked)

    def tour_targets(self) -> dict[str, QWidget]:
        return {
            "load_nifti": self._load_btn,
            "load_dicom": self._dicom_btn,
            "play_all": self._play_all_btn,
            "vr_toggle": self._vr_cb,
            "vr_preset": self._vr_preset_combo,
            "reset": self._reset_btn,
            "tour": self._tour_btn,
            "theme": self._theme_btn,
        }
