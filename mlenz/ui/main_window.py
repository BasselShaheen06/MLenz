"""
mlenz.ui.main_window
~~~~~~~~~~~~~~~~~~~~~~~~
MainWindow — top-level Qt window that wires together:
    ControlPanel  (left sidebar)
    SliceViewport × 3  (Axial, Coronal, Sagittal)
    VTK QVTKRenderWindowInteractor  (embedded volume rendering, 4th panel)

Crosshair synchronisation logic lives here because it touches all three
viewports and needs knowledge of the volume shape.

Cine playback timer also lives here for the same reason.
"""

from __future__ import annotations

from collections import OrderedDict
from pathlib import Path

import numpy as np
from PySide6.QtCore import QObject, QSettings, Qt, QThread, QTimer, Signal
from PySide6.QtWidgets import (
    QApplication,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QStatusBar,
    QVBoxLayout,
    QWidget,
)

try:
    from vtkmodules.qt.QVTKRenderWindowInteractor import QVTKRenderWindowInteractor
    _VTK_QT_AVAILABLE = True
except ImportError:
    _VTK_QT_AVAILABLE = False

from mlenz.core.geometry import PLANES
from mlenz.core.loader import (
    VolumeData,
    guess_loader,
    volume_from_array,
)
from mlenz.core.renderer import VolumeRenderer
from mlenz.core.windowing import (
    PRESETS,
    get_preset,
    looks_like_ct,
    to_normalised_window,
)
from mlenz.log import get_logger
from mlenz.ui.controls import TopBar
from mlenz.ui.start import StartScreen
from mlenz.ui.styles import secondary_button
from mlenz.ui.theme import DARK, theme
from mlenz.ui.tour import TourOverlay, TourStep
from mlenz.ui.viewport import SliceViewport

log = get_logger("ui")

# Plane indices
AXIAL    = 0
CORONAL  = 1
SAGITTAL = 2


class MainWindow(QMainWindow):

    def __init__(self):
        super().__init__()
        self.setWindowTitle("MLenz")
        self.setGeometry(80, 80, 1480, 880)
        self.setAcceptDrops(True)

        # Volume state
        self._volume:     np.ndarray | None = None
        self._volume_data: VolumeData | None = None
        self._spacing: tuple[float, float, float] = (1.0, 1.0, 1.0)
        self._crosshair = [0, 0, 0]   # [x, y, z] in voxel coordinates
        self._wl: list[tuple[float, float]] = [
            (0.5, 1.0), (0.5, 1.0), (0.5, 1.0)
        ]                              # [(center, width)] per plane
        self._colormaps: list[str] = ["gray", "gray", "gray"]
        self._active_plane = AXIAL   # the plane arrow keys pan

        # Render caching + update throttling
        self._slice_cache: OrderedDict[tuple[int, int], np.ndarray] = OrderedDict()
        self._cache_max = 36
        self._prefetch_radius = 2
        self._update_timer = QTimer()
        self._update_timer.setInterval(30)
        self._update_timer.setSingleShot(True)
        self._update_timer.timeout.connect(self._update_all)

        # Background loading state
        self._loading = False
        self._load_thread: QThread | None = None
        self._load_worker: LoadWorker | None = None
        self._recent: list[str] = []

        # VTK renderer
        self._renderer = VolumeRenderer()

        # Cine timers (per plane)
        self._cine_timers: list[QTimer] = []
        for plane in (AXIAL, CORONAL, SAGITTAL):
            timer = QTimer()
            timer.setInterval(50)
            timer.timeout.connect(lambda p=plane: self._cine_step(p))
            self._cine_timers.append(timer)

        self._build_ui()
        self._wire_signals()
        self._apply_theme()

    # =========================================================================
    # Build
    # =========================================================================

    def _build_ui(self):
        T = theme.palette()

        # Status bar
        self._status = QStatusBar()
        self._status.setStyleSheet(
            f"background:{T['status_bg']}; color:{T['text_sec']}; "
            f"font-size:11px; border-top:1px solid {T['border']};"
        )
        self.setStatusBar(self._status)
        self._status.showMessage(
            "Open a study to begin — DICOM series, NIfTI, NRRD, or the sample CT"
        )

        # Root widget
        root = QWidget()
        root.setObjectName("root")
        root.setStyleSheet(
            f"QWidget#root {{ background:{T['bg']}; }}"
        )
        self.setCentralWidget(root)
        root_lay = QVBoxLayout(root)
        root_lay.setContentsMargins(0, 0, 0, 0)
        root_lay.setSpacing(0)

        # Top bar
        self._top_bar = TopBar(self._renderer.preset_names())
        root_lay.addWidget(self._top_bar)

        # Content row
        content = QWidget()
        content_lay = QHBoxLayout(content)
        content_lay.setContentsMargins(0, 0, 0, 0)
        content_lay.setSpacing(0)
        root_lay.addWidget(content, stretch=1)

        # Viewport area
        self._vp_area = QWidget()
        self._vp_area.setStyleSheet(f"background:{T['bg']};")
        vp_lay = QVBoxLayout(self._vp_area)
        vp_lay.setContentsMargins(0, 0, 0, 0)
        vp_lay.setSpacing(0)
        content_lay.addWidget(self._vp_area, stretch=1)

        # Start screen: an empty state, not a timed splash.
        self._start_screen = StartScreen(root)
        self._start_screen.setVisible(True)
        self._start_screen.open_file.connect(self._open_file_dialog)
        self._start_screen.open_folder.connect(self._open_folder_dialog)
        self._start_screen.try_sample.connect(self._load_sample)
        self._start_screen.recent_selected.connect(self._open_path)
        self._start_screen.setGeometry(root.rect())
        self._recent = self._read_recent()
        self._start_screen.set_recent([Path(p) for p in self._recent])

        # Tour overlay
        self._tour_overlay = TourOverlay(root)
        self._tour_overlay.setGeometry(root.rect())

        # Loading overlay
        self._loading_overlay = QWidget(self._vp_area)
        self._loading_overlay.setVisible(False)
        self._loading_overlay.setStyleSheet(
            f"background:{T['overlay_bg']};"
        )
        overlay_lay = QVBoxLayout(self._loading_overlay)
        overlay_lay.setContentsMargins(0, 0, 0, 0)
        overlay_lay.setAlignment(Qt.AlignCenter)
        self._loading_label = QLabel("Loading volume…")
        self._loading_label.setStyleSheet(
            f"color:{T['text']}; font-size:14px; font-weight:600;"
        )
        overlay_lay.addWidget(self._loading_label)

        # 2×2 grid: [Axial | Sagittal] / [Coronal | VTK]
        self._grid = QGridLayout()
        self._grid.setSpacing(2)
        self._grid.setContentsMargins(4, 4, 4, 4)

        self._vp: list[SliceViewport] = [
            SliceViewport("Axial",    AXIAL),
            SliceViewport("Coronal",  CORONAL),
            SliceViewport("Sagittal", SAGITTAL),
        ]
        self._grid.addWidget(self._vp[AXIAL],    0, 0)
        self._grid.addWidget(self._vp[SAGITTAL], 0, 1)
        self._grid.addWidget(self._vp[CORONAL],  1, 0)

        # VTK panel (4th cell)
        self._vtk_container = QWidget()
        self._vtk_container.setStyleSheet("background:#000000;")
        vtk_lay = QVBoxLayout(self._vtk_container)
        vtk_lay.setContentsMargins(0, 0, 0, 0)

        # Title bar for VTK panel
        self._vtk_bar = QWidget()
        self._vtk_bar.setObjectName("vtkBar")
        self._vtk_bar.setFixedHeight(24)
        self._vtk_bar.setStyleSheet(
            f"QWidget#vtkBar {{"
            f" background:{T['panel']};"
            f" border-bottom:1px solid {T['border']};"
            " }"
        )
        vtk_bar_lay = QHBoxLayout(self._vtk_bar)
        vtk_bar_lay.setContentsMargins(10, 0, 10, 0)
        self._vtk_lbl = QLabel("3D Volume")
        self._vtk_lbl.setStyleSheet(
            f"color:{T['accent']}; font-size:11px; font-weight:700; "
            "background:transparent;"
        )
        vtk_bar_lay.addWidget(self._vtk_lbl)
        vtk_lay.addWidget(self._vtk_bar)

        # Embed QVTKRenderWindowInteractor if available
        if _VTK_QT_AVAILABLE:
            self._vtk_widget = QVTKRenderWindowInteractor(self._vtk_container)
            self._vtk_widget.GetRenderWindow().AddRenderer(
                self._renderer.vtk_renderer
            )
            import vtk
            style = vtk.vtkInteractorStyleTrackballCamera()
            self._vtk_widget.GetRenderWindow().GetInteractor().SetInteractorStyle(
                style
            )
            vtk_lay.addWidget(self._vtk_widget, stretch=1)
        else:
            self._vtk_widget = None

        # Empty state for the fourth cell. Hiding the panel left a blank
        # rectangle with nothing explaining why; this advertises the feature
        # and provides the switch, so the cell is never dead space.
        self._vtk_placeholder = self._build_vtk_placeholder()
        vtk_lay.addWidget(self._vtk_placeholder, stretch=1)

        self._grid.addWidget(self._vtk_container, 1, 1)
        self._grid.setRowStretch(0, 1)
        self._grid.setRowStretch(1, 1)
        self._grid.setColumnStretch(0, 1)
        self._grid.setColumnStretch(1, 1)

        self._set_vtk_visible(False)

        vp_lay.addLayout(self._grid, stretch=1)
        self._start_screen.raise_()

    def _build_vtk_placeholder(self) -> QWidget:
        """Card shown in the 3D cell while volume rendering is off.

        The cell is a canvas, so it is black in both themes and its contents
        are styled from the dark palette. Using the light chrome colours here
        put near-black text on black.
        """
        T = DARK
        card = QWidget()
        card.setObjectName("vtkCard")
        card.setAttribute(Qt.WA_StyledBackground, True)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(24, 24, 24, 24)
        lay.setSpacing(6)
        lay.setAlignment(Qt.AlignCenter)

        glyph = QLabel("3D")
        glyph.setObjectName("vtkGlyph")
        glyph.setAlignment(Qt.AlignCenter)
        lay.addWidget(glyph)

        title = QLabel("Volume rendering")
        title.setObjectName("vtkTitle")
        title.setAlignment(Qt.AlignCenter)
        lay.addWidget(title)

        hint = QLabel("Nothing is rendered until you ask for it.")
        hint.setObjectName("vtkHint")
        hint.setAlignment(Qt.AlignCenter)
        lay.addWidget(hint)

        lay.addSpacing(6)
        self._vtk_enable_btn = secondary_button("Enable 3D", T, height="sm")
        self._vtk_enable_btn.setToolTip("Same as ticking 3D in the toolbar")
        self._vtk_enable_btn.clicked.connect(self._enable_vr)
        lay.addWidget(self._vtk_enable_btn, alignment=Qt.AlignHCenter)

        card.setStyleSheet(self._vtk_placeholder_style())
        return card

    def _vtk_placeholder_style(self) -> str:
        T = DARK
        return f"""
            QWidget#vtkCard {{
                background:#000000;
                border:1px dashed {T['border_med']};
            }}
            QLabel#vtkGlyph {{
                color:{T['accent']}; font-size:28px; font-weight:800;
                background:transparent; border:none;
            }}
            QLabel#vtkTitle {{
                color:{T['text']}; font-size:13px; font-weight:600;
                background:transparent; border:none;
            }}
            QLabel#vtkHint {{
                color:{T['text_ter']}; font-size:10px;
                background:transparent; border:none;
            }}
        """

    def _enable_vr(self) -> None:
        self._top_bar.set_vr_checked(True)

    def _set_vtk_visible(self, visible: bool) -> None:
        """Toggle the renderer and the empty state inside the same cell."""
        if self._vtk_widget is not None:
            self._vtk_widget.setVisible(visible)
        self._vtk_placeholder.setVisible(not visible)
        self._vtk_container.setVisible(True)


    # =========================================================================
    # Signal wiring
    # =========================================================================

    def _wire_signals(self):
        self._top_bar.load_requested.connect(self._load_nifti)
        self._top_bar.dicom_load_requested.connect(self._load_dicom)
        self._top_bar.series_load_requested.connect(self._load_series)
        self._top_bar.global_play_toggled.connect(self._on_global_play_toggled)
        self._top_bar.tour_requested.connect(self._start_tour)
        self._top_bar.reset_requested.connect(self._reset)
        self._top_bar.theme_toggled.connect(self._toggle_theme)
        self._top_bar.vr_visibility_changed.connect(self._on_vr_visibility)
        self._top_bar.vr_preset_changed.connect(self._on_vr_preset)

        for vp in self._vp:
            vp.slice_changed.connect(self._on_slice_changed)
            vp.crosshair_moved.connect(self._on_crosshair_moved)
            vp.play_toggled.connect(self._on_play_toggled)
            vp.cmap_changed.connect(self._on_colormap_changed)
            vp.wl_changed.connect(self._on_wl_changed)
            vp.preset_selected.connect(self._on_preset_selected)

    # =========================================================================
    # Opening studies
    # =========================================================================

    def _open_file_dialog(self) -> None:
        from PySide6.QtWidgets import QFileDialog

        path, _ = QFileDialog.getOpenFileName(
            self,
            "Open a study",
            "",
            "Medical images (*.dcm *.nii *.nii.gz *.nrrd *.mha *.mhd)"
            ";;All files (*)",
        )
        if path:
            self._open_path(path)

    def _open_folder_dialog(self) -> None:
        from PySide6.QtWidgets import QFileDialog

        directory = QFileDialog.getExistingDirectory(
            self, "Open a folder of DICOM slices", ""
        )
        if directory:
            self._open_path(directory)

    def _open_path(self, path: str | Path) -> None:
        """Open whatever the user pointed at: a file or a series folder.

        Every entry point funnels through here — toolbar buttons, the start
        screen, recents and drag-and-drop — so they cannot disagree about
        what a given path means.
        """
        if self._loading:
            self._status.showMessage("Loading already in progress")
            return
        target = Path(path)
        if not target.exists():
            self._forget_recent(target)
            self._status.showMessage(f"Not found: {target}")
            return
        name = target.name or str(target)
        self._start_load(name, lambda: guess_loader(target), f"Loading {name} …")
        self._remember(target)

    def _load_sample(self) -> None:
        """Open a synthetic head CT generated in memory.

        This is the trial: it needs no download, no sample file and no
        patient data, and it is the same phantom used by the tests.
        """
        if self._loading:
            return
        from mlenz.core.phantom import head_ct

        volume = volume_from_array(
            head_ct(),
            (1.5, 1.5, 3.0),
            modality="CT",
            orientation="LPS",
            meta={"SeriesDescription": "Synthetic head CT"},
            rescale_applied=True,
        )
        self._hide_start_screen()
        self._on_load_finished(volume, "Synthetic head CT")

    # -- recents ------------------------------------------------------------

    def _read_recent(self) -> list[str]:
        saved = QSettings("MLenz", "MLenz").value("recent", [])
        if isinstance(saved, str):
            saved = [saved]
        return [str(item) for item in (saved or [])][:6]

    def _remember(self, path: Path) -> None:
        entry = str(path)
        recent = [item for item in self._recent if item != entry]
        recent.insert(0, entry)
        self._recent = recent[:6]
        self._save_recent()

    def _forget_recent(self, path: Path) -> None:
        entry = str(path)
        if entry in self._recent:
            self._recent.remove(entry)
            self._save_recent()

    def _save_recent(self) -> None:
        QSettings("MLenz", "MLenz").setValue("recent", self._recent)
        screen = getattr(self, "_start_screen", None)
        if screen is not None:
            screen.set_recent([Path(item) for item in self._recent])

    # -- drag and drop ------------------------------------------------------

    def dragEnterEvent(self, event) -> None:
        if self._has_local_files(event):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:
        if self._has_local_files(event):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event) -> None:
        paths = [
            url.toLocalFile()
            for url in event.mimeData().urls()
            if url.isLocalFile()
        ]
        if not paths:
            event.ignore()
            return
        event.acceptProposedAction()
        self._open_path(paths[0])

    @staticmethod
    def _has_local_files(event) -> bool:
        return any(url.isLocalFile() for url in event.mimeData().urls())

    def _start_load(self, source_name: str, loader_fn, status_message: str):
        if self._loading:
            self._status.showMessage("Loading already in progress")
            return
        self._set_loading_state(True, status_message)

        self._load_thread = QThread()
        self._load_worker = LoadWorker(loader_fn, source_name)
        self._load_worker.moveToThread(self._load_thread)

        self._load_thread.started.connect(self._load_worker.run)
        self._load_worker.finished.connect(self._on_load_finished)
        self._load_worker.failed.connect(self._on_load_failed)
        self._load_worker.finished.connect(self._load_thread.quit)
        self._load_worker.failed.connect(self._load_thread.quit)
        self._load_thread.finished.connect(self._load_worker.deleteLater)
        self._load_thread.finished.connect(self._load_thread.deleteLater)
        self._load_thread.finished.connect(self._on_load_thread_finished)

        self._load_thread.start()

    def _load_nifti(self):
        from PySide6.QtWidgets import QFileDialog
        path, _ = QFileDialog.getOpenFileName(
            self, "Open NIfTI file", "",
            "NIfTI files (*.nii *.nii.gz);;All files (*)",
        )
        if not path:
            return
        suffix = "".join(Path(path).suffixes).lower()
        if suffix == ".dcm":
            QMessageBox.warning(
                self,
                "Wrong file type",
                "This button is for NIfTI only. Use Load DICOM for .dcm files.",
            )
            return
        if suffix not in (".nii", ".nii.gz"):
            QMessageBox.warning(
                self,
                "Unsupported file",
                "Please select a .nii or .nii.gz file.",
            )
            return
        self._open_path(path)

    def _load_dicom(self):
        from PySide6.QtWidgets import QFileDialog
        path, _ = QFileDialog.getOpenFileName(
            self, "Open DICOM file", "",
            "DICOM files (*.dcm);;All files (*)",
        )
        if not path:
            return
        if Path(path).suffix.lower() != ".dcm":
            QMessageBox.warning(
                self,
                "Unsupported file",
                "Please select a .dcm file.",
            )
            return
        self._open_path(path)

    def _load_series(self):
        if self._loading:
            return
        from PySide6.QtWidgets import QFileDialog

        directory = QFileDialog.getExistingDirectory(
            self, "Open a folder of DICOM slices", ""
        )
        if not directory:
            return
        self._open_path(directory)

    def _on_load_finished(self, volume: VolumeData, name: str):
        self._volume = volume.data
        self._volume_data = volume
        self._spacing = volume.spacing
        # A window chosen for the previous volume is meaningless for this one:
        # a Bone preset left over from a CT would blow out an MRI completely.
        self._wl = [(0.5, 1.0)] * len(self._vp)
        unit = "HU" if looks_like_ct(volume) else ""
        for vp in self._vp:
            vp.reset_wl()
            vp.set_value_scale(volume.raw_min, volume.raw_max, unit)
        self._on_volume_loaded(name)
        self._setup_presets()
        self._hide_start_screen()
        self._set_loading_state(False, None)

    def _on_load_failed(self, message: str):
        self._set_loading_state(False, f"Error: {message}")
        if self._volume is None:
            self._show_start_screen()

    def _set_loading_state(self, loading: bool, message: str | None):
        self._loading = loading
        if message:
            self._status.showMessage(message)
        self._top_bar.set_controls_enabled(not loading)
        self._loading_overlay.setVisible(loading)
        if loading:
            # The loading overlay lives under the viewports, so a start
            # screen left on top would hide the only sign that work is
            # happening.
            self._hide_start_screen()
            QApplication.setOverrideCursor(Qt.WaitCursor)
            self._loading_overlay.raise_()
        else:
            QApplication.restoreOverrideCursor()

    def _hide_start_screen(self) -> None:
        if self._start_screen is not None:
            self._start_screen.setVisible(False)

    def _show_start_screen(self) -> None:
        screen = getattr(self, "_start_screen", None)
        if screen is not None:
            screen.set_recent([Path(item) for item in self._recent])
            screen.setVisible(True)
            screen.raise_()

    def _on_load_thread_finished(self) -> None:
        self._load_thread = None
        self._load_worker = None

    def _on_volume_loaded(self, name: str):
        vol = self._volume
        z, y, x = vol.shape

        self._slice_cache.clear()

        # Set slider ranges
        self._vp[AXIAL].set_range(z - 1)
        self._vp[CORONAL].set_range(y - 1)
        self._vp[SAGITTAL].set_range(x - 1)

        # Centre crosshairs
        self._crosshair = [x // 2, y // 2, z // 2]

        # Sync sliders silently
        self._vp[AXIAL].set_slice_index(self._crosshair[2])
        self._vp[CORONAL].set_slice_index(self._crosshair[1])
        self._vp[SAGITTAL].set_slice_index(self._crosshair[0])

        self._prefetch_neighbors()

        # Load into VTK renderer
        self._renderer.set_volume(vol, spacing=self._spacing)
        if self._vtk_widget is not None:
            self._vtk_widget.GetRenderWindow().Render()

        self._update_all()
        sx, sy, sz = self._spacing
        self._status.showMessage(
            f"Loaded '{name}'  —  {x} × {y} × {z} voxels  "
            f"| spacing {sx:.2f} × {sy:.2f} × {sz:.2f}"
        )

    # =========================================================================
    # Slice updates
    # =========================================================================

    def _on_slice_changed(self, value: int):
        """Slider moved on one of the viewports."""
        sender = self.sender()
        plane = next((p for p in PLANES if self._vp[p.index] is sender), None)
        if plane is None:
            return
        self._active_plane = plane.index
        self._crosshair[plane.crosshair_axis] = value
        self._prefetch_neighbors()
        self._schedule_update()

    def _on_crosshair_moved(self, x: float, y: float, plane: int):
        """User clicked in a viewport canvas — update crosshair position."""
        if self._volume is None:
            return
        vol = self._volume
        self._active_plane = plane

        for axis, value in PLANES[plane].crosshair_update(x, y, vol.shape):
            self._crosshair[axis] = value

        # Sync sliders
        self._vp[AXIAL].set_slice_index(self._crosshair[2])
        self._vp[CORONAL].set_slice_index(self._crosshair[1])
        self._vp[SAGITTAL].set_slice_index(self._crosshair[0])

        self._prefetch_neighbors()
        self._update_all()
        cx, cy, cz = self._crosshair
        self._status.showMessage(
            f"Crosshair  x={cx}  y={cy}  z={cz}"
        )

    def _update_all(self):
        if self._volume is None:
            return
        shape = self._volume.shape

        for plane in PLANES:
            index = self._crosshair[plane.crosshair_axis]
            column, row = plane.display_point(self._crosshair, shape)
            level, width = self._wl[plane.index]
            self._vp[plane.index].display(
                self._get_slice(plane.index, index),
                column,
                row,
                pixel_spacing=plane.pixel_spacing(self._spacing),
                window_center=level,
                window_width=width,
                colormap=self._colormaps[plane.index],
            )

    def _schedule_update(self) -> None:
        """Coalesce rapid changes into one repaint.

        ``start()`` on a running timer restarts it, which is what a burst of
        slider events needs.
        """
        self._update_timer.start()

    def _get_slice(self, plane: int, index: int) -> np.ndarray:
        key = (plane, index)
        if key in self._slice_cache:
            self._slice_cache.move_to_end(key)
            return self._slice_cache[key]

        data = PLANES[plane].take_slice(self._volume, index)

        self._slice_cache[key] = data
        if len(self._slice_cache) > self._cache_max:
            self._slice_cache.popitem(last=False)
        return data

    # =========================================================================
    # Controls
    # =========================================================================

    def _on_colormap_changed(self, plane: int, name: str):
        self._colormaps[plane] = name
        self._schedule_update()

    def _on_wl_changed(self, plane: int, center: float, width: float):
        self._wl[plane] = (center, width)
        self._schedule_update()

    def _setup_presets(self) -> None:
        """Offer HU presets only where they mean something — on CT."""
        volume = self._volume_data
        usable = volume is not None and looks_like_ct(volume)
        names = [p.name for p in PRESETS] if usable else []
        for vp in self._vp:
            vp.set_presets(names)

    def _on_preset_selected(self, plane: int, name: str):
        volume = self._volume_data
        if volume is None:
            return
        try:
            preset = get_preset(name)
            center, width = to_normalised_window(
                volume, preset.level, preset.width
            )
        except (KeyError, ValueError) as exc:
            self._status.showMessage(str(exc))
            return
        self._vp[plane].apply_window(center, width)
        self._status.showMessage(
            f"{preset.name} window — level {preset.level:g} HU, "
            f"width {preset.width:g} HU"
        )

    def _on_play_toggled(self, plane: int, playing: bool):
        timer = self._cine_timers[plane]
        if playing:
            timer.start()
        else:
            timer.stop()

    def _on_global_play_toggled(self, playing: bool) -> None:
        for timer in self._cine_timers:
            if playing:
                timer.start()
            else:
                timer.stop()
        for vp in self._vp:
            vp.set_playing(playing)

    def _start_tour(self) -> None:
        self._hide_start_screen()
        targets = self._top_bar.tour_targets()
        steps = [
            TourStep(
                targets.get("load_nifti"),
                "Load NIfTI",
                "Open a .nii or .nii.gz file to view a 3D volume.",
            ),
            TourStep(
                targets.get("load_dicom"),
                "Load DICOM",
                "Open a single .dcm file for quick inspection.",
            ),
            TourStep(
                targets.get("play_all"),
                "Play All",
                "Play or pause cine on all three planes at once.",
            ),
            TourStep(
                targets.get("vr_toggle"),
                "3D Volume",
                "Toggle the embedded VTK volume rendering panel.",
            ),
            TourStep(
                targets.get("vr_preset"),
                "3D Preset",
                "Choose a transfer function preset for 3D rendering.",
            ),
            TourStep(
                self._vp[AXIAL],
                "Slice Viewports",
                "Each plane has its own slider, colormap, and W/L controls.",
            ),
            TourStep(
                targets.get("reset"),
                "Reset",
                "Restore crosshair, W/L, and zoom to defaults.",
            ),
            TourStep(
                targets.get("theme"),
                "Theme",
                "Switch between light and dark modes.",
            ),
        ]
        self._tour_overlay.setGeometry(self.centralWidget().rect())
        self._tour_overlay.start(steps)

    def _cine_step(self, plane: int) -> None:
        if self._volume is None:
            return
        spec = PLANES[plane]
        size = self._volume.shape[spec.slice_axis]
        next_idx = (self._crosshair[spec.crosshair_axis] + 1) % size
        self._crosshair[spec.crosshair_axis] = next_idx
        self._vp[plane].set_slice_index(next_idx)

        self._prefetch_neighbors()
        self._schedule_update()

    def _on_vr_visibility(self, visible: bool):
        self._set_vtk_visible(visible)
        if visible and self._vtk_widget is not None:
            self._vtk_widget.GetRenderWindow().Render()
            self._renderer.reset_camera()

    def _on_vr_preset(self, name: str):
        try:
            self._renderer.set_preset(name)
            if self._vtk_widget is not None:
                self._vtk_widget.GetRenderWindow().Render()
        except KeyError:
            pass

    def _reset(self):
        if self._volume is None:
            return
        z, y, x = self._volume.shape
        self._crosshair = [x // 2, y // 2, z // 2]
        self._slice_cache.clear()

        self._on_global_play_toggled(False)
        self._top_bar.set_play_all(False)

        self._vp[AXIAL].set_slice_index(self._crosshair[2])
        self._vp[CORONAL].set_slice_index(self._crosshair[1])
        self._vp[SAGITTAL].set_slice_index(self._crosshair[0])
        for vp in self._vp:
            vp.reset_zoom()
            vp.reset_wl()
            vp.set_colormap("gray")
            vp.reset_annotations()

        self._wl = [(0.5, 1.0), (0.5, 1.0), (0.5, 1.0)]
        self._colormaps = ["gray", "gray", "gray"]

        self._top_bar.set_vr_preset("mri_default")
        self._renderer.set_preset("mri_default")
        self._renderer.reset_camera()
        if self._vtk_widget is not None:
            self._vtk_widget.GetRenderWindow().Render()

        self._prefetch_neighbors()
        self._update_all()
        self._status.showMessage("View reset to default")

    def _prefetch_neighbors(self) -> None:
        if self._volume is None:
            return
        z, y, x = self._volume.shape
        cx, cy, cz = self._crosshair
        radius = self._prefetch_radius

        for dz in range(-radius, radius + 1):
            zi = cz + dz
            if 0 <= zi < z:
                self._get_slice(AXIAL, zi)

        for dy in range(-radius, radius + 1):
            yi = cy + dy
            if 0 <= yi < y:
                self._get_slice(CORONAL, yi)

        for dx in range(-radius, radius + 1):
            xi = cx + dx
            if 0 <= xi < x:
                self._get_slice(SAGITTAL, xi)

    # =========================================================================
    # Keyboard panning
    # =========================================================================

    def keyPressEvent(self, event):
        """Arrow keys pan the active plane; everything else keeps working.

        The previous version never forwarded unhandled keys, so arrow keys
        stopped reaching sliders and combo boxes.
        """
        step = 10
        moves = {
            Qt.Key_Left: (-step, 0),
            Qt.Key_Right: (step, 0),
            Qt.Key_Up: (0, -step),
            Qt.Key_Down: (0, step),
        }
        if self._volume is not None and event.key() in moves:
            self._vp[self._active_plane].pan(*moves[event.key()])
            event.accept()
            return
        super().keyPressEvent(event)

    # =========================================================================
    # Theme
    # =========================================================================

    def _toggle_theme(self):
        theme.toggle()
        self._apply_theme()

    def _apply_theme(self):
        T = theme.palette()
        self.setStyleSheet(f"QMainWindow {{ background:{T['bg']}; }}")
        self.centralWidget().setStyleSheet(
            f"QWidget#root {{ background:{T['bg']}; }}"
        )
        self._status.setStyleSheet(
            f"background:{T['status_bg']}; color:{T['text_sec']}; "
            f"font-size:11px; border-top:1px solid {T['border']};"
        )
        self._loading_overlay.setStyleSheet(f"background:{T['overlay_bg']};")
        self._loading_label.setStyleSheet(
            f"color:{T['text']}; font-size:14px; font-weight:600;"
        )
        self._vtk_bar.setStyleSheet(
            f"QWidget#vtkBar {{"
            f" background:{T['panel']};"
            f" border-bottom:1px solid {T['border']};"
            " }"
        )
        self._vtk_lbl.setStyleSheet(
            f"color:{T['accent']}; font-size:11px; font-weight:700; "
            "background:transparent;"
        )
        self._vtk_container.setStyleSheet("background:#000000;")
        self._top_bar.apply_theme()
        self._tour_overlay.apply_theme()
        self._start_screen.apply_theme()
        for vp in self._vp:
            vp.apply_theme()


    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._loading_overlay is not None:
            self._loading_overlay.setGeometry(self._vp_area.rect())
        if self._start_screen is not None:
            self._start_screen.setGeometry(self.centralWidget().rect())
        if self._tour_overlay is not None:
            self._tour_overlay.setGeometry(self.centralWidget().rect())

    # =========================================================================
    # Close
    # =========================================================================

    def closeEvent(self, event):
        for timer in self._cine_timers:
            timer.stop()
        if self._load_thread is not None:
            try:
                if self._load_thread.isRunning():
                    self._load_thread.quit()
                    self._load_thread.wait(2000)
            except RuntimeError:
                pass
        if self._vtk_widget is not None:
            self._vtk_widget.GetRenderWindow().Finalize()
        event.accept()


class LoadWorker(QObject):
    finished = Signal(object, str)
    failed = Signal(str)

    def __init__(self, loader_fn, source_name: str):
        super().__init__()
        self._loader_fn = loader_fn
        self._source_name = source_name

    def run(self) -> None:
        try:
            volume = self._loader_fn()
            self.finished.emit(volume, self._source_name)
        except Exception as exc:
            # Boundary of a worker thread: an exception escaping here would
            # take down the event loop, so it is logged and reported instead.
            log.exception("could not load %s", self._source_name)
            self.failed.emit(str(exc))
