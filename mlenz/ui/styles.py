"""Widget styles built from a palette.

Every stylesheet in the application is produced here, from the same palette
dictionary, so a widget cannot be styled at build time and forgotten when the
theme changes. The rule is: a widget is created with one of the factories
below, and ``apply_*`` is what a theme switch calls.

Nothing here holds state; ``T`` is the palette dict from
:mod:`mlenz.ui.theme`.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QLabel,
    QPushButton,
    QSlider,
)

# ---------------------------------------------------------------------------
# Buttons
# ---------------------------------------------------------------------------


def primary_button(text: str, T: dict) -> QPushButton:
    """Filled button for the main action on a screen."""
    button = QPushButton(text)
    button.setFixedHeight(30)
    apply_primary_button(button, T)
    return button


def apply_primary_button(button: QPushButton, T: dict) -> None:
    button.setStyleSheet(f"""
        QPushButton {{
            background:{T['accent']}; color:#000;
            border:none; border-radius:6px;
            font-size:12px; font-weight:700; padding:0 12px;
        }}
        QPushButton:hover  {{ background:{T['accent_h']}; }}
        QPushButton:pressed{{ background:{T['accent_l']}; color:{T['text']}; }}
        QPushButton:disabled{{ background:{T['border']}; color:{T['text_ter']}; }}
    """)


def secondary_button(text: str, T: dict) -> QPushButton:
    """Outlined button for everything that is not the primary action."""
    button = QPushButton(text)
    button.setFixedHeight(30)
    apply_secondary_button(button, T)
    return button


def apply_secondary_button(button: QPushButton, T: dict) -> None:
    button.setStyleSheet(f"""
        QPushButton {{
            background:{T['surface']}; color:{T['text']};
            border:1px solid {T['border_med']}; border-radius:6px;
            font-size:12px; padding:0 12px;
        }}
        QPushButton:hover  {{ border-color:{T['accent']}; color:{T['accent']}; }}
        QPushButton:pressed{{ background:{T['border']}; }}
        QPushButton:disabled{{ color:{T['text_ter']}; }}
    """)


def small_button(text: str, T: dict) -> QPushButton:
    """Compact button used inside a viewport control bar."""
    button = QPushButton(text)
    button.setFixedHeight(22)
    button.setStyleSheet(small_button_style(T))
    return button


def small_button_style(T: dict) -> str:
    return f"""
        QPushButton {{
            background:{T['surface']}; color:{T['text']};
            border:1px solid {T['border_med']}; border-radius:4px;
            font-size:10px; padding:1px 6px;
        }}
        QPushButton:hover {{ border-color:{T['accent']}; color:{T['accent']}; }}
        QPushButton:checked {{
            background:{T['accent_l']}; color:{T['accent']};
            border-color:{T['accent']};
        }}
    """


# ---------------------------------------------------------------------------
# Inputs
# ---------------------------------------------------------------------------


def combo(items: list[str], T: dict, font_size: int = 12) -> QComboBox:
    box = QComboBox()
    box.addItems(items)
    box.setFixedHeight(28 if font_size >= 12 else 22)
    apply_combo(box, T, font_size)
    return box


def apply_combo(box: QComboBox, T: dict, font_size: int = 12) -> None:
    box.setStyleSheet(combo_style(T, font_size))


def combo_style(T: dict, font_size: int = 12) -> str:
    return f"""
        QComboBox {{
            background:{T['surface']}; color:{T['text']};
            border:1px solid {T['border_med']}; border-radius:5px;
            padding:0 8px; font-size:{font_size}px;
        }}
        QComboBox:hover {{ border-color:{T['accent']}; }}
        QComboBox::drop-down {{ border:none; width:16px; }}
        QComboBox QAbstractItemView {{
            background:{T['surface']}; color:{T['text']};
            selection-background-color:{T['accent_l']};
            selection-color:{T['accent']};
        }}
    """


def apply_checkbox(box: QCheckBox, T: dict) -> None:
    box.setStyleSheet(f"""
        QCheckBox {{ color:{T['text']}; font-size:11px; }}
        QCheckBox::indicator {{
            width:14px; height:14px;
            border:1.5px solid {T['border_med']};
            border-radius:3px; background:{T['surface']};
        }}
        QCheckBox::indicator:checked {{
            background:{T['accent']}; border-color:{T['accent']};
        }}
    """)


def slider_style(T: dict) -> str:
    return f"""
        QSlider::groove:horizontal {{
            height:3px; background:{T['border_med']}; border-radius:2px;
        }}
        QSlider::sub-page:horizontal {{
            background:{T['accent']}; border-radius:2px;
        }}
        QSlider::handle:horizontal {{
            width:12px; height:12px; margin:-5px 0;
            background:{T['surface']}; border-radius:6px;
            border:1.5px solid {T['accent']};
        }}
    """


def mini_slider(low: int, high: int, value: int, T: dict) -> QSlider:
    slider = QSlider(Qt.Horizontal)
    slider.setRange(low, high)
    slider.setValue(value)
    slider.setFixedHeight(16)
    slider.setStyleSheet(slider_style(T))
    return slider


# ---------------------------------------------------------------------------
# Text and separators
# ---------------------------------------------------------------------------


def tiny_label(text: str, T: dict) -> QLabel:
    label = QLabel(text)
    label.setStyleSheet(
        f"color:{T['text_ter']}; font-size:9px; background:transparent;"
    )
    return label


def vertical_separator(T: dict) -> QFrame:
    line = QFrame()
    line.setFrameShape(QFrame.VLine)
    line.setFixedWidth(1)
    line.setStyleSheet(f"background:{T['border']}; border:none;")
    return line
