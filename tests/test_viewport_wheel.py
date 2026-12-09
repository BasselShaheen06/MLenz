"""The wheel path must read `QGraphicsSceneWheelEvent`, not `QWheelEvent`.

pyqtgraph delivers scene wheel events to the ViewBox, and those expose
``delta()`` (eighths of a degree) rather than ``angleDelta()``. Reading the
latter raised ``AttributeError`` on every notch, so the wheel did nothing and
the console filled with tracebacks.
"""

from mlenz.ui.viewport import wheel_step


class SceneWheel:
    """Stand-in for a scene wheel event: only ``delta()`` is available."""

    def __init__(self, delta: int) -> None:
        self._delta = delta

    def delta(self) -> int:
        return self._delta


def test_wheel_up_moves_forward() -> None:
    assert wheel_step(SceneWheel(120)) == 1


def test_wheel_down_moves_back() -> None:
    assert wheel_step(SceneWheel(-120)) == -1


def test_high_resolution_trackpad_uses_the_sign() -> None:
    assert wheel_step(SceneWheel(15)) == 1
    assert wheel_step(SceneWheel(-3)) == -1


def test_no_delta_is_no_step() -> None:
    assert wheel_step(SceneWheel(0)) == 0
