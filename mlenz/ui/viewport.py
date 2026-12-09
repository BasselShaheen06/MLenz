"""
mlenz.ui.viewport
~~~~~~~~~~~~~~~~~~~~~
SliceViewport — pyqtgraph MPR plane widget with embedded controls.

Bugs fixed vs previous version:
    - Duplicate _on_play method removed (second definition silently dropped first)
    - _live_item was set to None immediately after add — strokes now update
      in-place via setData() which is much faster and correct
    - _emit_play() dead method removed
    - _mini_slider now takes lo/hi/val parameters

Signals:
    slice_changed(int)
    crosshair_moved(float, float, int)
    play_toggled(int, bool)
    cmap_changed(int, str)
    wl_changed(int, float, float)
"""

from __future__ import annotations

import math

import numpy as np
import pyqtgraph as pg
from pyqtgraph import ImageView, InfiniteLine, ScatterPlotItem
from PySide6.QtCore import QEvent, QPointF, Qt, QTimer, Signal
from PySide6.QtGui import QCursor, QTransform
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QSlider,
    QStyle,
    QVBoxLayout,
    QWidget,
)

from mlenz.core.geometry import PLANES, aspect_scale
from mlenz.log import get_logger
from mlenz.ui.styles import (
    combo_style,
    mini_slider,
    slider_style,
    small_button,
    small_button_style,
)
from mlenz.ui.theme import RADIUS, theme

log = get_logger("viewport")

pg.setConfigOptions(imageAxisOrder="row-major", antialias=True)

COLORMAPS = ["gray", "viridis", "plasma", "inferno",
             "magma", "cividis", "hot", "bone", "jet"]

PRESET_PLACEHOLDER = "Preset"

# Canvas drawing colours are tuned for the black film background, which does
# not change with the theme. The palette's "crosshair" key is for chrome.
CROSSHAIR_COLOR = "#FF4FA3"   # pink: where you are
CROSSHAIR_HOVER = "#FF7FBB"
ANNOT_COLOR     = "#FFD166"   # amber: what you drew
ORIENT_COLOR    = "#A8AEC0"   # orientation letters sit on the film too
ANNOT_PEAK_ALPHA = 1.0
ANNOT_GAUSS_SIGMA = 3.0
ANNOT_GAUSS_EXTENT = 4


def wheel_step(event) -> int:
    """Slice direction for a wheel event: +1 forward, -1 back, 0 for no turn.

    pyqtgraph delivers ``QGraphicsSceneWheelEvent`` to the ViewBox, and that
    type exposes ``delta()`` — eighths of a degree, 120 per notch — rather
    than ``QWheelEvent.angleDelta()``.
    """
    delta = event.delta()
    if delta == 0:
        return 0
    return 1 if delta > 0 else -1


class SliceViewport(QWidget):

    slice_changed   = Signal(int)
    crosshair_moved = Signal(float, float, int)
    play_toggled    = Signal(int, bool)
    cmap_changed    = Signal(int, str)
    wl_changed      = Signal(int, float, float)
    preset_selected = Signal(int, str)

    def __init__(self, title: str, plane_index: int, parent=None):
        super().__init__(parent)
        self._title       = title
        self._plane_index = plane_index
        self._blocking    = False
        self._playing     = False
        self._annotating  = False
        self._applying_window = False
        self._annot_items: list[pg.PlotDataItem] = []
        self._live_item:   pg.PlotDataItem | None = None
        self._current_stroke: list[QPointF]       = []
        self._slice_annots: dict[int, list[pg.PlotDataItem]] = {}
        self._current_slice = 0
        self._cmap_cache: dict[str, object] = {}
        # Hover readout: the displayed slice is normalised, so keep the raw
        # range to report a real Hounsfield value rather than 0.63.
        self._slice_norm: np.ndarray | None = None
        self._value_range = (0.0, 1.0)
        self._value_unit = ""
        self._wl_drag: tuple[QPointF, int, int] | None = None

        T = theme.palette()
        self.setObjectName("sliceViewport")
        self.setStyleSheet(
            f"QWidget#sliceViewport {{ background:{T['surface']}; border:none; }}"
        )
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._build_title_bar())
        root.addWidget(self._build_canvas(), stretch=1)
        root.addWidget(self._build_slider_bar())

        # The control strip floats over the film instead of taking layout
        # space, so showing it on hover does not resize the image under the
        # cursor. It stays hidden until the pointer arrives, unless pinned.
        self._ctrl_bar = self._build_control_bar()
        self._ctrl_bar.setParent(self)
        self._ctrl_bar.setVisible(False)
        self._ctrl_bar.installEventFilter(self)
        self._controls_pinned = False
        self._hide_controls_timer = QTimer(self)
        self._hide_controls_timer.setSingleShot(True)
        self._hide_controls_timer.setInterval(220)
        self._hide_controls_timer.timeout.connect(self._maybe_hide_controls)

        self._build_orientation_labels()
        self._pg_view.installEventFilter(self)

    # ── build ─────────────────────────────────────────────────────────────────

    def _build_title_bar(self) -> QWidget:
        T = theme.palette()
        self._title_bar = QWidget()
        self._title_bar.setObjectName("viewportTitle")
        self._title_bar.setFixedHeight(22)
        self._title_bar.setStyleSheet(self._title_bar_style(T))
        lay = QHBoxLayout(self._title_bar)
        lay.setContentsMargins(8, 0, 8, 0)
        self._title_lbl = QLabel(self._title)
        self._title_lbl.setStyleSheet(
            f"color:{T['accent']}; font-size:11px; font-weight:700;"
            " background:transparent;"
        )
        self._slice_lbl = QLabel("—")
        self._slice_lbl.setStyleSheet(
            f"color:{T['text_sec']}; font-size:10px; background:transparent;"
        )
        self._value_lbl = QLabel("")
        self._value_lbl.setObjectName("valueReadout")
        lay.addWidget(self._title_lbl)
        lay.addStretch()
        lay.addWidget(self._value_lbl)
        lay.addSpacing(8)
        lay.addWidget(self._slice_lbl)
        return self._title_bar

    def _build_canvas(self) -> QWidget:
        self._pg_view = ImageView()
        self._pg_view.ui.histogram.hide()
        self._pg_view.ui.roiBtn.hide()
        self._pg_view.ui.menuBtn.hide()
        self._pg_view.ui.roiPlot.hide()
        self._pg_view.setStyleSheet("background:#000000;")
        self._pg_view.getView().setBackgroundColor("#000000")
        self._pg_view.getView().setMenuEnabled(False)
        self._pg_view.getView().setAspectLocked(True)

        pen  = pg.mkPen(CROSSHAIR_COLOR, width=1, style=Qt.DashLine)
        hpen = pg.mkPen(CROSSHAIR_HOVER, width=1.5, style=Qt.DashLine)
        self._vline = InfiniteLine(angle=90, movable=True, pen=pen, hoverPen=hpen)
        self._hline = InfiniteLine(angle=0,  movable=True, pen=pen, hoverPen=hpen)
        self._pg_view.addItem(self._vline)
        self._pg_view.addItem(self._hline)
        self._vline.sigPositionChanged.connect(self._on_drag)
        self._hline.sigPositionChanged.connect(self._on_drag)

        self._dot = ScatterPlotItem(
            size=10,
            pen=pg.mkPen(CROSSHAIR_COLOR, width=1.5),
            brush=pg.mkBrush(None),
            symbol="o",
        )
        self._pg_view.addItem(self._dot)

        # Click-to-jump — ViewBox scene signal
        self._pg_view.getView().scene().sigMouseClicked.connect(
            self._on_canvas_click
        )

        # Annotation mouse intercept
        vb = self._pg_view.getView()
        vb.mousePressEvent   = self._annot_press
        vb.mouseMoveEvent    = self._annot_move
        vb.mouseReleaseEvent = self._annot_release
        vb.wheelEvent        = self._wheel

        # The wheel walks slices, the way every other viewer works; holding
        # Ctrl keeps pyqtgraph's zoom for the rare time it is wanted.
        self._pg_view.getView().scene().sigMouseMoved.connect(
            self._hover_moved
        )

        return self._pg_view

    @staticmethod
    def _slice_arrow(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("sliceArrow")
        return label

    def _build_slider_bar(self) -> QWidget:
        T = theme.palette()
        self._slider_row = QWidget()
        self._slider_row.setObjectName("sliderRow")
        self._slider_row.setFixedHeight(26)
        self._slider_row.setStyleSheet(self._slider_row_style(T))
        lay = QHBoxLayout(self._slider_row)
        lay.setContentsMargins(6, 3, 6, 3)
        lay.setSpacing(4)
        lay.addWidget(self._slice_arrow("◀"))
        self._slider = QSlider(Qt.Horizontal)
        self._slider.setRange(0, 0)
        self._slider.setStyleSheet(slider_style(T))
        lay.addWidget(self._slider, stretch=1)
        lay.addWidget(self._slice_arrow("▶"))
        self._slider.valueChanged.connect(self._on_slider)
        return self._slider_row

    @staticmethod
    def _wl_label(text: str) -> QLabel:
        """The W and L keys of the window/level control.

        Styling comes from the strip's scoped sheet so a theme switch
        restyles these labels with everything else.
        """
        label = QLabel(text)
        label.setObjectName("wlKey")
        return label

    def _build_control_bar(self) -> QWidget:
        T = theme.palette()
        self._ctrl_bar = QWidget()
        self._ctrl_bar.setObjectName("ctrlBar")
        self._ctrl_bar.setAttribute(Qt.WA_StyledBackground, True)
        self._ctrl_bar.setStyleSheet(self._ctrl_bar_style(T))
        lay = QVBoxLayout(self._ctrl_bar)
        lay.setContentsMargins(6, 4, 6, 4)
        lay.setSpacing(3)

        # Row 1: ▶  [colormap]  W──  L──
        r1 = QHBoxLayout()
        r1.setSpacing(4)

        self._play_btn = small_button("", T)
        self._play_btn.setIcon(self._media_icon(False))
        self._play_btn.setFixedWidth(28)
        self._play_btn.setToolTip("Play/Pause cine through slices")
        self._play_btn.clicked.connect(self._toggle_play)
        r1.addWidget(self._play_btn)

        self._cmap_combo = QComboBox()
        self._cmap_combo.addItems(COLORMAPS)
        self._cmap_combo.setStyleSheet(combo_style(T, 10))
        self._cmap_combo.setToolTip("Colormap for this plane")
        self._cmap_combo.setFixedWidth(104)
        self._cmap_combo.currentTextChanged.connect(
            lambda name: self.cmap_changed.emit(self._plane_index, name)
        )
        r1.addWidget(self._cmap_combo)

        r1.addWidget(self._wl_label("W"))
        self._w_slider = mini_slider(1, 200, 100, T)
        self._w_slider.setToolTip("Window width — controls contrast")
        self._w_slider.valueChanged.connect(self._emit_wl)
        r1.addWidget(self._w_slider, stretch=1)

        r1.addWidget(self._wl_label("L"))
        self._l_slider = mini_slider(0, 100, 50, T)
        self._l_slider.setToolTip("Window level — controls brightness centre")
        self._l_slider.valueChanged.connect(self._emit_wl)
        r1.addWidget(self._l_slider, stretch=1)

        lay.addLayout(r1)

        # Row 2: [preset]  ✏ Annotate  🗑 Clear  💾 Save  [status]
        r2 = QHBoxLayout()
        r2.setSpacing(4)

        self._preset_combo = QComboBox()
        self._preset_combo.setStyleSheet(combo_style(T, 10))
        self._preset_combo.setToolTip(
            "Clinical window preset in Hounsfield units (CT only)"
        )
        self._preset_combo.addItem(PRESET_PLACEHOLDER)
        self._preset_combo.setVisible(False)
        self._preset_combo.currentTextChanged.connect(self._on_preset_changed)
        r2.addWidget(self._preset_combo)

        self._annot_btn = small_button("Annotate", T)
        self._annot_btn.setCheckable(True)
        self._annot_btn.setToolTip(
            "Toggle annotation mode — click and drag to draw"
        )
        self._annot_btn.toggled.connect(self._on_annot_toggle)
        r2.addWidget(self._annot_btn)

        self._clear_btn = small_button("Clear", T)
        self._clear_btn.setToolTip("Remove all annotations from this plane")
        self._clear_btn.clicked.connect(self.clear_annotations)
        r2.addWidget(self._clear_btn)

        self._save_btn = small_button("Save", T)
        self._save_btn.setToolTip("Export viewport (image + annotations) as PNG")
        self._save_btn.clicked.connect(self._save_annotated)
        r2.addWidget(self._save_btn)

        self._pin_btn = small_button("Pin", T)
        self._pin_btn.setCheckable(True)
        self._pin_btn.setToolTip("Keep this strip visible")
        self._pin_btn.toggled.connect(self._toggle_pin)
        r2.addWidget(self._pin_btn)

        r2.addStretch()

        self._hint_lbl = QLabel("wheel: slice   ·   right-drag: window / level")
        self._hint_lbl.setObjectName("stripHint")
        # One hint on screen is help; three is noise.
        self._hint_lbl.setVisible(self._plane_index == 0)
        r2.addWidget(self._hint_lbl)

        self._status_lbl = QLabel("")
        self._status_lbl.setObjectName("stripStatus")
        r2.addWidget(self._status_lbl)
        lay.addLayout(r2)
        return self._ctrl_bar

    # ── overlay chrome ────────────────────────────────────────────────────────

    # Container styles are scoped by object name on purpose. An unscoped
    # declaration block on a parent is inherited by every child: the control
    # strip once drew a 1 px box around the "W" and "L" labels this way.

    @staticmethod
    def _title_bar_style(T: dict) -> str:
        return (
            "QWidget#viewportTitle {"
            f" background:{T['panel']};"
            f" border-bottom:1px solid {T['border']};"
            " }"
            "QLabel#valueReadout {"
            f" color:{T['text']}; font-size:10px; font-weight:600;"
            " background:transparent; border:none;"
            " }"
        )

    @staticmethod
    def _ctrl_bar_style(T: dict) -> str:
        return (
            "QWidget#ctrlBar {"
            f" background:{T['panel']};"
            f" border:1px solid {T['border_med']};"
            f" border-radius:{RADIUS['md']}px;"
            " }"
            "QLabel#wlKey {"
            f" color:{T['text_sec']}; font-size:10px; font-weight:600;"
            " background:transparent; border:none;"
            " }"
            "QLabel#stripHint {"
            f" color:{T['text_ter']}; font-size:9px;"
            " background:transparent; border:none;"
            " }"
            "QLabel#stripStatus {"
            f" color:{T['accent']}; font-size:10px; font-style:italic;"
            " background:transparent; border:none;"
            " }"
        )

    @staticmethod
    def _slider_row_style(T: dict) -> str:
        return (
            "QWidget#sliderRow {"
            f" background:{T['panel']};"
            f" border-top:1px solid {T['border']};"
            " }"
            "QLabel#sliceArrow {"
            f" color:{T['text_ter']}; font-size:9px;"
            " background:transparent; border:none;"
            " }"
        )

    def _build_orientation_labels(self) -> None:
        """A/P, S/I, R/L at the edges, the way a lightbox is labelled."""
        plane = PLANES[self._plane_index]
        self._orient: dict[str, QLabel] = {}
        for side, text in zip(
            ("top", "bottom", "left", "right"), plane.orientation
        ):
            label = QLabel(text, self._pg_view)
            label.setAttribute(Qt.WA_TransparentForMouseEvents, True)
            label.setAlignment(Qt.AlignCenter)
            label.setFixedSize(16, 16)
            label.setStyleSheet(
                f"color:{ORIENT_COLOR}; font-size:10px; font-weight:600;"
                " background:transparent;"
            )
            label.show()
            self._orient[side] = label

    def eventFilter(self, obj, event):
        kind = event.type()
        if obj is self._pg_view:
            if kind == QEvent.Enter:
                self._show_controls()
            elif kind == QEvent.Leave:
                self._hide_controls_timer.start()
            elif kind == QEvent.Resize:
                self._position_overlays()
        elif obj is self._ctrl_bar:
            if kind == QEvent.Enter:
                self._hide_controls_timer.stop()
            elif kind == QEvent.Leave:
                self._hide_controls_timer.start()
        return super().eventFilter(obj, event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        # The layout has not necessarily placed the canvas yet when the
        # parent is resized, so ask again once the event loop turns.
        QTimer.singleShot(0, self._position_overlays)

    def _position_overlays(self) -> None:
        canvas = self._pg_view.geometry()
        if canvas.width() <= 0 or canvas.height() <= 0:
            return

        size = 16
        pad = 6
        mid_x = canvas.x() + canvas.width() // 2
        mid_y = canvas.y() + canvas.height() // 2
        right = canvas.x() + canvas.width()
        bottom = canvas.y() + canvas.height()

        self._orient["top"].move(mid_x - size // 2, canvas.y() + pad)
        self._orient["bottom"].move(mid_x - size // 2, bottom - size - pad)
        self._orient["left"].move(canvas.x() + pad, mid_y - size // 2)
        self._orient["right"].move(right - size - pad, mid_y - size // 2)

        height = self._ctrl_bar.sizeHint().height()
        self._ctrl_bar.setGeometry(
            canvas.x() + 8,
            bottom - height - 8,
            max(canvas.width() - 16, 120),
            height,
        )

    def _show_controls(self) -> None:
        self._hide_controls_timer.stop()
        if self._ctrl_bar.isVisible():
            return
        self._position_overlays()
        self._ctrl_bar.setVisible(True)
        self._ctrl_bar.raise_()

    def _maybe_hide_controls(self) -> None:
        if self._controls_pinned:
            return
        if self._ctrl_bar.underMouse() or self._pg_view.underMouse():
            return
        self._ctrl_bar.setVisible(False)

    def _toggle_pin(self, pinned: bool) -> None:
        self._controls_pinned = pinned
        if pinned:
            self._show_controls()
        else:
            self._hide_controls_timer.start()

    # ── public API ────────────────────────────────────────────────────────────

    def set_range(self, maximum: int) -> None:
        self._slider.setRange(0, maximum)

    def set_slice_index(self, index: int) -> None:
        self._slider.blockSignals(True)
        self._slider.setValue(index)
        self._slider.blockSignals(False)
        self._slice_lbl.setText(f"{index + 1} / {self._slider.maximum() + 1}")
        self._current_slice = index
        self._refresh_annotations_visibility()

    def set_crosshair(self, x: float, y: float) -> None:
        self._blocking = True
        self._vline.setValue(x)
        self._hline.setValue(y)
        self._dot.setData([x], [y])
        self._blocking = False

    def set_playing(self, playing: bool) -> None:
        self._playing = playing
        self._play_btn.setIcon(self._media_icon(playing))

    def _media_icon(self, playing: bool):
        """Play/pause from the platform theme — no emoji, no missing glyphs."""
        standard = QStyle.SP_MediaPause if playing else QStyle.SP_MediaPlay
        return self.style().standardIcon(standard)

    def window_level(self) -> tuple[float, float]:
        return self._l_slider.value() / 100.0, self._w_slider.value() / 100.0

    def reset_wl(self) -> None:
        for sl, val in [(self._w_slider, 100), (self._l_slider, 50)]:
            sl.blockSignals(True)
            sl.setValue(val)
            sl.blockSignals(False)
        self.clear_preset()

    def set_presets(self, names: list[str]) -> None:
        """Fill the preset selector, or hide it when there is nothing to offer."""
        self._preset_combo.blockSignals(True)
        self._preset_combo.clear()
        self._preset_combo.addItem(PRESET_PLACEHOLDER)
        self._preset_combo.addItems(names)
        self._preset_combo.setCurrentIndex(0)
        self._preset_combo.blockSignals(False)
        self._preset_combo.setVisible(bool(names))

    def clear_preset(self) -> None:
        """Return the selector to its placeholder without emitting a signal."""
        self._preset_combo.blockSignals(True)
        self._preset_combo.setCurrentIndex(0)
        self._preset_combo.blockSignals(False)

    def apply_window(self, center: float, width: float) -> None:
        """Drive both sliders from normalised values and emit a single update."""
        self._applying_window = True
        try:
            self._w_slider.blockSignals(True)
            self._l_slider.blockSignals(True)
            self._w_slider.setValue(int(round(width * 100)))
            self._l_slider.setValue(int(round(center * 100)))
            self._w_slider.blockSignals(False)
            self._l_slider.blockSignals(False)
            self._emit_wl()
        finally:
            self._applying_window = False

    def set_value_scale(self, lo: float, hi: float, unit: str = "") -> None:
        """Describe the raw range so hover can report real units, not [0, 1]."""
        self._value_range = (float(lo), float(hi))
        self._value_unit = unit
        self._value_lbl.setText("")

    def set_colormap(self, name: str) -> None:
        self._cmap_combo.blockSignals(True)
        self._cmap_combo.setCurrentText(name)
        self._cmap_combo.blockSignals(False)

    def reset_annotations(self) -> None:
        if self._annot_btn.isChecked():
            self._annot_btn.setChecked(False)
        self.clear_annotations()

    def display(
        self,
        slice_data: np.ndarray,
        crosshair_x: float,
        crosshair_y: float,
        pixel_spacing: tuple[float, float] = (1.0, 1.0),
        window_center: float = 0.5,
        window_width: float = 1.0,
        colormap: str = "gray",
    ) -> None:
        lo = window_center - window_width / 2.0
        hi = window_center + window_width / 2.0
        data = np.clip((slice_data - lo) / max(hi - lo, 1e-6), 0.0, 1.0)
        self._slice_norm = slice_data
        self._pg_view.setImage(
            data, autoRange=False, autoLevels=False, levels=(0.0, 1.0)
        )
        self._pg_view.setColorMap(self._colormap(colormap))
        self.set_crosshair(crosshair_x, crosshair_y)
        self._apply_aspect(pixel_spacing)

    def _colormap(self, name: str):
        """Return a colormap by name, building each one only once.

        ``display()`` runs on every slice change; looking the colormap up each
        time rebuilds a matplotlib LUT several times per second. An unknown
        name falls back to gray with a warning instead of failing silently.
        """
        cached = self._cmap_cache.get(name)
        if cached is not None:
            return cached
        try:
            cmap = pg.colormap.get(name, source="matplotlib")
        except (KeyError, ValueError):
            # matplotlib reports an unknown name as ValueError, pyqtgraph's
            # own sources as KeyError.
            log.warning("unknown colormap %r, using gray", name)
            cmap = pg.colormap.get("gray", source="matplotlib")
        self._cmap_cache[name] = cmap
        return cmap

    def _apply_aspect(self, pixel_spacing: tuple[float, float]) -> None:
        """Scale horizontally so voxels keep their physical proportions.

        pyqtgraph 0.14 no longer exposes ``ImageItem.scale(sx, sy)``, so the
        transform is set explicitly.
        """
        col_spacing, row_spacing = pixel_spacing
        item = self._pg_view.getImageItem()
        item.resetTransform()
        scale = aspect_scale(col_spacing, row_spacing)
        if abs(scale - 1.0) > 1e-4:
            item.setTransform(QTransform().scale(scale, 1.0))

    def reset_zoom(self) -> None:
        self._pg_view.autoRange()

    def pan(self, dx: float, dy: float) -> None:
        """Shift the visible region by ``dx``/``dy`` in image coordinates.

        The window drives this from the arrow keys; keeping it here means the
        viewport's pyqtgraph internals stay private.
        """
        view = self._pg_view.getView()
        x_range, y_range = view.viewRange()
        view.setXRange(x_range[0] + dx, x_range[1] + dx, padding=0)
        view.setYRange(y_range[0] + dy, y_range[1] + dy, padding=0)

    def clear_annotations(self) -> None:
        for items in self._slice_annots.values():
            for item in items:
                    if item.scene() is not None:
                        self._pg_view.removeItem(item)
        if self._live_item is not None and self._live_item.scene() is not None:
            self._pg_view.removeItem(self._live_item)
        self._annot_items.clear()
        self._slice_annots.clear()
        self._live_item = None
        self._current_stroke.clear()
        self._status_lbl.setText("")

    def apply_theme(self) -> None:
        T = theme.palette()
        self.setStyleSheet(
            f"QWidget#sliceViewport {{ background:{T['surface']}; border:none; }}"
        )
        self._title_bar.setStyleSheet(self._title_bar_style(T))
        self._title_lbl.setStyleSheet(
            f"color:{T['accent']}; font-size:11px; font-weight:700;"
            " background:transparent;"
        )
        self._slice_lbl.setStyleSheet(
            f"color:{T['text_sec']}; font-size:10px; background:transparent;"
        )
        self._slider_row.setStyleSheet(self._slider_row_style(T))
        self._ctrl_bar.setStyleSheet(self._ctrl_bar_style(T))
        self._slider.setStyleSheet(slider_style(T))
        self._w_slider.setStyleSheet(slider_style(T))
        self._l_slider.setStyleSheet(slider_style(T))
        self._cmap_combo.setStyleSheet(combo_style(T, 10))
        self._preset_combo.setStyleSheet(combo_style(T, 10))
        for btn in [self._play_btn, self._annot_btn,
                    self._clear_btn, self._save_btn, self._pin_btn]:
            btn.setStyleSheet(small_button_style(T))
        QTimer.singleShot(0, self._position_overlays)

    # ── annotation ────────────────────────────────────────────────────────────

    def _on_annot_toggle(self, checked: bool) -> None:
        self._annotating = checked
        vb = self._pg_view.getView()
        if checked:
            self._status_lbl.setText("Drawing mode")
            self._annot_btn.setText("Drawing")
            vb.setCursor(QCursor(Qt.CrossCursor))
            self._vline.setMovable(False)
            self._hline.setMovable(False)
        else:
            self._status_lbl.setText("")
            self._annot_btn.setText("Annotate")
            vb.setCursor(QCursor(Qt.ArrowCursor))
            self._vline.setMovable(True)
            self._hline.setMovable(True)
            self._current_stroke.clear()
            self._live_item = None

    def _annot_press(self, event) -> None:
        if event.button() == Qt.RightButton:
            # Radiology convention: right-drag adjusts window and level.
            self._wl_drag = (
                event.pos(), self._w_slider.value(), self._l_slider.value()
            )
            self._pg_view.getView().setCursor(Qt.SizeAllCursor)
            event.accept()
            return
        if not self._annotating or event.button() != Qt.LeftButton:
            type(self._pg_view.getView()).mousePressEvent(
                self._pg_view.getView(), event
            )
            return
        self._current_slice = self._slider.value()
        self._current_stroke = []
        self._live_item = None
        pos = self._pg_view.getView().mapToView(event.pos())
        self._current_stroke.append(QPointF(pos.x(), pos.y()))
        event.accept()

    def _annot_move(self, event) -> None:
        if self._wl_drag is not None:
            start, width0, centre0 = self._wl_drag
            delta = event.pos() - start
            # Right widens the window, up brightens the image.
            width = width0 + delta.x() * 0.5
            centre = centre0 - delta.y() * 0.5
            self._w_slider.setValue(int(max(1, min(200, width))))
            self._l_slider.setValue(int(max(0, min(100, centre))))
            event.accept()
            return
        if not self._annotating or not self._current_stroke:
            type(self._pg_view.getView()).mouseMoveEvent(
                self._pg_view.getView(), event
            )
            return
        pos = self._pg_view.getView().mapToView(event.pos())
        self._current_stroke.append(QPointF(pos.x(), pos.y()))
        self._update_live_stroke()
        event.accept()

    def _annot_release(self, event) -> None:
        if self._wl_drag is not None:
            self._wl_drag = None
            self._pg_view.getView().setCursor(
                Qt.CrossCursor if self._annotating else Qt.ArrowCursor
            )
            event.accept()
            return
        if not self._annotating:
            type(self._pg_view.getView()).mouseReleaseEvent(
                self._pg_view.getView(), event
            )
            return
        if len(self._current_stroke) > 1 and self._live_item is not None:
            self._annot_items.append(self._live_item)
            self._slice_annots.setdefault(self._current_slice, []).append(
                self._live_item
            )
        elif self._live_item is not None and self._live_item.scene() is not None:
            # A single click produces no stroke; drop the item it created.
            self._pg_view.removeItem(self._live_item)
        self._live_item = None
        self._current_stroke.clear()
        self._refresh_annotations_visibility()
        event.accept()

    def _wheel(self, event) -> None:
        """Wheel walks slices. Ctrl falls through to pyqtgraph's zoom."""
        if event.modifiers() & Qt.ControlModifier:
            # ``event`` is a scene event, which is what ViewBox.wheelEvent
            # expects; calling it through the class avoids the instance
            # attribute installed above (that attribute is this method).
            type(self._pg_view.getView()).wheelEvent(
                self._pg_view.getView(), event
            )
            return
        # Scene wheel events expose delta() — eighths of a degree, so 120 per
        # notch — while QWheelEvent has angleDelta(). See wheel_step().
        step = wheel_step(event)
        if not step:
            event.ignore()
            return
        self._slider.setValue(self._slider.value() + step)
        event.accept()

    def _hover_moved(self, scene_pos) -> None:
        """Report the value under the cursor in the title bar."""
        if self._slice_norm is None:
            return
        item = self._pg_view.getImageItem()
        if item is None:
            return
        local = item.mapFromScene(scene_pos)
        rows, cols = self._slice_norm.shape[:2]
        col, row = int(math.floor(local.x())), int(math.floor(local.y()))
        if not (0 <= col < cols and 0 <= row < rows):
            self._value_lbl.setText("")
            return
        lo, hi = self._value_range
        value = lo + float(self._slice_norm[row, col]) * (hi - lo)
        if self._value_unit:
            self._value_lbl.setText(f"{value:.0f} {self._value_unit}")
        else:
            self._value_lbl.setText(f"{value:.2f}")

    def _update_live_stroke(self) -> None:
        """Update the live stroke in-place — fast, no remove+add."""
        if len(self._current_stroke) < 2:
            return
        xs = [p.x() for p in self._current_stroke]
        ys = [p.y() for p in self._current_stroke]
        if self._live_item is not None:
            self._live_item.setData(xs, ys)   # update in-place
        else:
            self._live_item = pg.PlotDataItem(
                xs, ys, pen=pg.mkPen(ANNOT_COLOR, width=2)
            )
            self._pg_view.addItem(self._live_item)

    def _save_annotated(self) -> None:
        from PySide6.QtWidgets import QFileDialog
        path, _ = QFileDialog.getSaveFileName(
            self, f"Save {self._title} view",
            f"{self._title}_annotated.png",
            "PNG (*.png);;JPEG (*.jpg)",
        )
        if not path:
            return
        pixmap = self._pg_view.grab()
        if pixmap.save(path):
            self._status_lbl.setText("Saved")
        else:
            self._status_lbl.setText("Save failed")

    # ── internal handlers ──────────────────────────────────────────────────────

    def _on_slider(self, value: int) -> None:
        self._slice_lbl.setText(f"{value + 1} / {self._slider.maximum() + 1}")
        self._current_slice = value
        self._refresh_annotations_visibility()
        self.slice_changed.emit(value)

    def _on_drag(self) -> None:
        if self._blocking:
            return
        x = float(self._vline.value())
        y = float(self._hline.value())
        self._dot.setData([x], [y])
        self.crosshair_moved.emit(x, y, self._plane_index)

    def _on_canvas_click(self, event) -> None:
        if self._annotating or event.button() != Qt.LeftButton:
            return
        view_pos = self._pg_view.getView().mapSceneToView(event.scenePos())
        x, y = float(view_pos.x()), float(view_pos.y())
        img = self._pg_view.getImageItem()
        if img.image is None:
            return
        h, w = img.image.shape[:2]
        if 0 <= x < w and 0 <= y < h:
            self._blocking = True
            self._vline.setValue(x)
            self._hline.setValue(y)
            self._dot.setData([x], [y])
            self._blocking = False
            self.crosshair_moved.emit(x, y, self._plane_index)

    def _toggle_play(self) -> None:
        self._playing = not self._playing
        self.set_playing(self._playing)
        self.play_toggled.emit(self._plane_index, self._playing)

    def _emit_wl(self) -> None:
        if not self._applying_window:
            # A manual slider move means the preset no longer describes the view.
            self.clear_preset()
        center, width = self.window_level()
        self.wl_changed.emit(self._plane_index, center, width)

    def _on_preset_changed(self, name: str) -> None:
        if name and name != PRESET_PLACEHOLDER:
            self.preset_selected.emit(self._plane_index, name)

    def _refresh_annotations_visibility(self) -> None:
        for slice_idx, items in self._slice_annots.items():
            for item in items:
                if item.scene() is not None:
                    self._pg_view.removeItem(item)
                distance = abs(slice_idx - self._current_slice)
                if distance > ANNOT_GAUSS_EXTENT:
                    continue
                alpha = ANNOT_PEAK_ALPHA * math.exp(
                    -(distance ** 2) / (2.0 * ANNOT_GAUSS_SIGMA ** 2)
                )
                item.setOpacity(float(alpha))
                self._pg_view.addItem(item)
