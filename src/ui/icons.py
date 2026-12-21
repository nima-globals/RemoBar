"""Crisp DPI-aware geometric vector icon engine for LumaBar.

Replaces inconsistent OS emojis with sharp, theme-reactive QPainter vector
icons cached in memory for zero-lag rendering at 60+ FPS.
"""
from __future__ import annotations

from functools import lru_cache
from PyQt6.QtCore import Qt, QPointF, QRectF
from PyQt6.QtGui import (
    QColor, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
)


def _draw_logo(p: QPainter, s: float, c1: str, c2: str):
    """Draw the geometric LumaBar Prism/Orb logo."""
    grad = QLinearGradient(0, 0, s, s)
    grad.setColorAt(0.0, QColor(c1))
    grad.setColorAt(1.0, QColor(c2))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(grad)
    p.drawRoundedRect(QRectF(s * 0.06, s * 0.06, s * 0.88, s * 0.88), s * 0.28, s * 0.28)

    # Subtle top-left glass sheen
    sheen = QLinearGradient(0, 0, 0, s * 0.55)
    sheen.setColorAt(0.0, QColor(255, 255, 255, 70))
    sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
    p.setBrush(sheen)
    p.drawRoundedRect(QRectF(s * 0.10, s * 0.10, s * 0.80, s * 0.42), s * 0.22, s * 0.22)

    # Stylized bolt / N-prism mark
    path = QPainterPath()
    path.moveTo(s * 0.32, s * 0.72)
    path.lineTo(s * 0.32, s * 0.28)
    path.lineTo(s * 0.68, s * 0.72)
    path.lineTo(s * 0.68, s * 0.28)
    pen = QPen(QColor("#ffffff"), max(1.8, s * 0.105))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(path)


@lru_cache(maxsize=512)
def get_pixmap(name: str, size: int = 18, color: str = "#e2e8f0", accent: str = "#6366f1") -> QPixmap:
    """Render and cache a 2x supersampled crisp vector icon pixmap."""
    dpr = 2.0
    px_size = int(size * dpr)
    pm = QPixmap(px_size, px_size)
    pm.fill(Qt.GlobalColor.transparent)
    pm.setDevicePixelRatio(dpr)

    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

    s = float(size)
    if name == "logo":
        _draw_logo(p, s, color, accent)
        p.end()
        return pm

    stroke_w = max(1.45, s * 0.095)
    pen = QPen(QColor(color), stroke_w)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)

    if name == "dashboard":
        p.drawRoundedRect(QRectF(s * 0.14, s * 0.14, s * 0.30, s * 0.30), s * 0.07, s * 0.07)
        p.drawRoundedRect(QRectF(s * 0.56, s * 0.14, s * 0.30, s * 0.22), s * 0.07, s * 0.07)
        p.drawRoundedRect(QRectF(s * 0.56, s * 0.46, s * 0.30, s * 0.40), s * 0.07, s * 0.07)
        p.drawRoundedRect(QRectF(s * 0.14, s * 0.54, s * 0.30, s * 0.32), s * 0.07, s * 0.07)

    elif name == "cpu":
        p.drawRoundedRect(QRectF(s * 0.25, s * 0.25, s * 0.50, s * 0.50), s * 0.10, s * 0.10)
        p.drawRoundedRect(QRectF(s * 0.38, s * 0.38, s * 0.24, s * 0.24), s * 0.04, s * 0.04)
        for pos in (0.38, 0.62):
            p.drawLine(QPointF(s * pos, s * 0.12), QPointF(s * pos, s * 0.25))
            p.drawLine(QPointF(s * pos, s * 0.75), QPointF(s * pos, s * 0.88))
            p.drawLine(QPointF(s * 0.12, s * pos), QPointF(s * 0.25, s * pos))
            p.drawLine(QPointF(s * 0.75, s * pos), QPointF(s * 0.88, s * pos))

    elif name == "ram":
        p.drawRoundedRect(QRectF(s * 0.12, s * 0.28, s * 0.76, s * 0.40), s * 0.08, s * 0.08)
        for x in (0.26, 0.42, 0.58, 0.74):
            p.drawLine(QPointF(s * x, s * 0.68), QPointF(s * x, s * 0.82))
        p.drawRect(QRectF(s * 0.24, s * 0.38, s * 0.16, s * 0.18))
        p.drawRect(QRectF(s * 0.54, s * 0.38, s * 0.20, s * 0.18))

    elif name == "gpu":
        p.drawRoundedRect(QRectF(s * 0.12, s * 0.26, s * 0.76, s * 0.46), s * 0.10, s * 0.10)
        p.drawEllipse(QPointF(s * 0.38, s * 0.49), s * 0.13, s * 0.13)
        p.drawEllipse(QPointF(s * 0.68, s * 0.49), s * 0.09, s * 0.09)
        p.drawLine(QPointF(s * 0.22, s * 0.72), QPointF(s * 0.22, s * 0.84))
        p.drawLine(QPointF(s * 0.46, s * 0.72), QPointF(s * 0.46, s * 0.84))

    elif name == "disk":
        p.drawRoundedRect(QRectF(s * 0.16, s * 0.16, s * 0.68, s * 0.68), s * 0.14, s * 0.14)
        p.drawLine(QPointF(s * 0.16, s * 0.62), QPointF(s * 0.84, s * 0.62))
        p.drawEllipse(QPointF(s * 0.68, s * 0.73), s * 0.035, s * 0.035)
        p.drawEllipse(QPointF(s * 0.50, s * 0.39), s * 0.14, s * 0.14)

    elif name == "network" or name == "globe":
        p.drawEllipse(QPointF(s * 0.50, s * 0.50), s * 0.36, s * 0.36)
        p.drawEllipse(QPointF(s * 0.50, s * 0.50), s * 0.16, s * 0.36)
        p.drawLine(QPointF(s * 0.15, s * 0.50), QPointF(s * 0.85, s * 0.50))
        p.drawLine(QPointF(s * 0.22, s * 0.30), QPointF(s * 0.78, s * 0.30))
        p.drawLine(QPointF(s * 0.22, s * 0.70), QPointF(s * 0.78, s * 0.70))

    elif name == "process" or name == "activity":
        path = QPainterPath()
        path.moveTo(s * 0.10, s * 0.52)
        path.lineTo(s * 0.28, s * 0.52)
        path.lineTo(s * 0.40, s * 0.22)
        path.lineTo(s * 0.56, s * 0.78)
        path.lineTo(s * 0.68, s * 0.44)
        path.lineTo(s * 0.76, s * 0.52)
        path.lineTo(s * 0.90, s * 0.52)
        p.drawPath(path)

    elif name == "projects" or name == "layers":
        for dy in (0.0, 0.18, 0.36):
            path = QPainterPath()
            path.moveTo(s * 0.50, s * (0.16 + dy))
            path.lineTo(s * 0.84, s * (0.31 + dy))
            path.lineTo(s * 0.50, s * (0.46 + dy))
            path.lineTo(s * 0.16, s * (0.31 + dy))
            path.closeSubpath()
            if dy == 0.0:
                p.drawPath(path)
            else:
                # bottom chevron lines only for clean stack feel
                p.drawLine(QPointF(s * 0.16, s * (0.31 + dy)), QPointF(s * 0.50, s * (0.46 + dy)))
                p.drawLine(QPointF(s * 0.50, s * (0.46 + dy)), QPointF(s * 0.84, s * (0.31 + dy)))

    elif name == "bot" or name == "sparkles":
        # Four-point crisp AI star + small orbit sparkle
        path = QPainterPath()
        path.moveTo(s * 0.50, s * 0.12)
        path.quadTo(s * 0.54, s * 0.46, s * 0.88, s * 0.50)
        path.quadTo(s * 0.54, s * 0.54, s * 0.50, s * 0.88)
        path.quadTo(s * 0.46, s * 0.54, s * 0.12, s * 0.50)
        path.quadTo(s * 0.46, s * 0.46, s * 0.50, s * 0.12)
        p.drawPath(path)
        p.drawPoint(QPointF(s * 0.80, s * 0.20))

    elif name == "settings":
        p.drawEllipse(QPointF(s * 0.50, s * 0.50), s * 0.14, s * 0.14)
        p.drawEllipse(QPointF(s * 0.50, s * 0.50), s * 0.31, s * 0.31)
        for angle_pt in [(0.50, 0.11), (0.50, 0.89), (0.11, 0.50), (0.89, 0.50),
                         (0.22, 0.22), (0.78, 0.78), (0.78, 0.22), (0.22, 0.78)]:
            p.drawPoint(QPointF(s * angle_pt[0], s * angle_pt[1]))

    elif name == "zap":
        path = QPainterPath()
        path.moveTo(s * 0.56, s * 0.12)
        path.lineTo(s * 0.22, s * 0.56)
        path.lineTo(s * 0.48, s * 0.56)
        path.lineTo(s * 0.44, s * 0.88)
        path.lineTo(s * 0.78, s * 0.44)
        path.lineTo(s * 0.52, s * 0.44)
        path.closeSubpath()
        p.drawPath(path)

    elif name == "shield":
        path = QPainterPath()
        path.moveTo(s * 0.50, s * 0.12)
        path.lineTo(s * 0.82, s * 0.24)
        path.lineTo(s * 0.82, s * 0.52)
        path.quadTo(s * 0.82, s * 0.76, s * 0.50, s * 0.88)
        path.quadTo(s * 0.18, s * 0.76, s * 0.18, s * 0.52)
        path.lineTo(s * 0.18, s * 0.24)
        path.closeSubpath()
        p.drawPath(path)

    elif name == "search":
        p.drawEllipse(QPointF(s * 0.44, s * 0.44), s * 0.26, s * 0.26)
        p.drawLine(QPointF(s * 0.64, s * 0.64), QPointF(s * 0.84, s * 0.84))

    elif name == "trash":
        p.drawLine(QPointF(s * 0.18, s * 0.28), QPointF(s * 0.82, s * 0.28))
        p.drawLine(QPointF(s * 0.38, s * 0.18), QPointF(s * 0.62, s * 0.18))
        p.drawRoundedRect(QRectF(s * 0.26, s * 0.28, s * 0.48, s * 0.56), s * 0.08, s * 0.08)
        p.drawLine(QPointF(s * 0.42, s * 0.42), QPointF(s * 0.42, s * 0.70))
        p.drawLine(QPointF(s * 0.58, s * 0.42), QPointF(s * 0.58, s * 0.70))

    elif name == "refresh":
        p.drawArc(QRectF(s * 0.18, s * 0.18, s * 0.64, s * 0.64), 35 * 16, 285 * 16)
        p.drawLine(QPointF(s * 0.72, s * 0.18), QPointF(s * 0.80, s * 0.34))
        p.drawLine(QPointF(s * 0.62, s * 0.34), QPointF(s * 0.80, s * 0.34))

    elif name == "send":
        path = QPainterPath()
        path.moveTo(s * 0.16, s * 0.48)
        path.lineTo(s * 0.84, s * 0.18)
        path.lineTo(s * 0.56, s * 0.84)
        path.lineTo(s * 0.44, s * 0.56)
        path.closeSubpath()
        p.drawPath(path)

    elif name == "mic":
        p.drawRoundedRect(QRectF(s * 0.37, s * 0.14, s * 0.26, s * 0.44), s * 0.13, s * 0.13)
        p.drawArc(QRectF(s * 0.25, s * 0.32, s * 0.50, s * 0.38), 180 * 16, 180 * 16)
        p.drawLine(QPointF(s * 0.50, s * 0.70), QPointF(s * 0.50, s * 0.86))
        p.drawLine(QPointF(s * 0.34, s * 0.86), QPointF(s * 0.66, s * 0.86))

    elif name == "volume":
        path = QPainterPath()
        path.moveTo(s * 0.18, s * 0.40)
        path.lineTo(s * 0.34, s * 0.40)
        path.lineTo(s * 0.54, s * 0.22)
        path.lineTo(s * 0.54, s * 0.78)
        path.lineTo(s * 0.34, s * 0.60)
        path.lineTo(s * 0.18, s * 0.60)
        path.closeSubpath()
        p.drawPath(path)
        p.drawArc(QRectF(s * 0.56, s * 0.34, s * 0.22, s * 0.32), -50 * 16, 100 * 16)

    elif name == "stop":
        p.drawRoundedRect(QRectF(s * 0.24, s * 0.24, s * 0.52, s * 0.52), s * 0.10, s * 0.10)

    elif name == "copy":
        p.drawRoundedRect(QRectF(s * 0.34, s * 0.34, s * 0.48, s * 0.48), s * 0.08, s * 0.08)
        p.drawLine(QPointF(s * 0.22, s * 0.62), QPointF(s * 0.22, s * 0.22))
        p.drawLine(QPointF(s * 0.22, s * 0.22), QPointF(s * 0.62, s * 0.22))

    elif name == "plus":
        p.drawLine(QPointF(s * 0.50, s * 0.20), QPointF(s * 0.50, s * 0.80))
        p.drawLine(QPointF(s * 0.20, s * 0.50), QPointF(s * 0.80, s * 0.50))

    elif name == "check":
        path = QPainterPath()
        path.moveTo(s * 0.20, s * 0.52)
        path.lineTo(s * 0.42, s * 0.74)
        path.lineTo(s * 0.82, s * 0.28)
        p.drawPath(path)

    elif name == "close":
        p.drawLine(QPointF(s * 0.24, s * 0.24), QPointF(s * 0.76, s * 0.76))
        p.drawLine(QPointF(s * 0.76, s * 0.24), QPointF(s * 0.24, s * 0.76))

    elif name == "minimize":
        p.drawLine(QPointF(s * 0.22, s * 0.54), QPointF(s * 0.78, s * 0.54))

    elif name == "maximize":
        p.drawRoundedRect(QRectF(s * 0.22, s * 0.22, s * 0.56, s * 0.56), s * 0.10, s * 0.10)

    elif name == "hud":
        p.drawRoundedRect(QRectF(s * 0.14, s * 0.20, s * 0.72, s * 0.60), s * 0.12, s * 0.12)
        p.drawRoundedRect(QRectF(s * 0.46, s * 0.30, s * 0.30, s * 0.22), s * 0.05, s * 0.05)

    elif name == "sun":
        p.drawEllipse(QPointF(s * 0.50, s * 0.50), s * 0.18, s * 0.18)
        for pt1, pt2 in [
            ((0.50, 0.12), (0.50, 0.22)), ((0.50, 0.78), (0.50, 0.88)),
            ((0.12, 0.50), (0.22, 0.50)), ((0.78, 0.50), (0.88, 0.50)),
            ((0.23, 0.23), (0.30, 0.30)), ((0.70, 0.70), (0.77, 0.77)),
            ((0.77, 0.23), (0.70, 0.30)), ((0.30, 0.70), (0.23, 0.77)),
        ]:
            p.drawLine(QPointF(s * pt1[0], s * pt1[1]), QPointF(s * pt2[0], s * pt2[1]))

    elif name == "moon":
        path = QPainterPath()
        path.moveTo(s * 0.64, s * 0.18)
        path.arcTo(QRectF(s * 0.18, s * 0.18, s * 0.64, s * 0.64), 70, 220)
        path.quadTo(s * 0.48, s * 0.52, s * 0.64, s * 0.18)
        p.drawPath(path)

    elif name == "terminal":
        p.drawRoundedRect(QRectF(s * 0.14, s * 0.20, s * 0.72, s * 0.60), s * 0.12, s * 0.12)
        p.drawLine(QPointF(s * 0.28, s * 0.38), QPointF(s * 0.42, s * 0.50))
        p.drawLine(QPointF(s * 0.42, s * 0.50), QPointF(s * 0.28, s * 0.62))
        p.drawLine(QPointF(s * 0.50, s * 0.62), QPointF(s * 0.70, s * 0.62))

    elif name == "key":
        p.drawEllipse(QPointF(s * 0.34, s * 0.50), s * 0.16, s * 0.16)
        p.drawLine(QPointF(s * 0.50, s * 0.50), QPointF(s * 0.84, s * 0.50))
        p.drawLine(QPointF(s * 0.72, s * 0.50), QPointF(s * 0.72, s * 0.64))
        p.drawLine(QPointF(s * 0.84, s * 0.50), QPointF(s * 0.84, s * 0.62))

    elif name == "clock":
        p.drawEllipse(QPointF(s * 0.50, s * 0.50), s * 0.34, s * 0.34)
        p.drawLine(QPointF(s * 0.50, s * 0.30), QPointF(s * 0.50, s * 0.52))
        p.drawLine(QPointF(s * 0.50, s * 0.52), QPointF(s * 0.66, s * 0.60))

    elif name == "download":
        p.drawLine(QPointF(s * 0.50, s * 0.18), QPointF(s * 0.50, s * 0.66))
        p.drawLine(QPointF(s * 0.32, s * 0.48), QPointF(s * 0.50, s * 0.66))
        p.drawLine(QPointF(s * 0.68, s * 0.48), QPointF(s * 0.50, s * 0.66))
        p.drawLine(QPointF(s * 0.20, s * 0.82), QPointF(s * 0.80, s * 0.82))

    elif name == "upload":
        p.drawLine(QPointF(s * 0.50, s * 0.66), QPointF(s * 0.50, s * 0.18))
        p.drawLine(QPointF(s * 0.32, s * 0.36), QPointF(s * 0.50, s * 0.18))
        p.drawLine(QPointF(s * 0.68, s * 0.36), QPointF(s * 0.50, s * 0.18))
        p.drawLine(QPointF(s * 0.20, s * 0.82), QPointF(s * 0.80, s * 0.82))

    elif name == "warning":
        path = QPainterPath()
        path.moveTo(s * 0.50, s * 0.16)
        path.lineTo(s * 0.86, s * 0.80)
        path.lineTo(s * 0.14, s * 0.80)
        path.closeSubpath()
        p.drawPath(path)
        p.drawLine(QPointF(s * 0.50, s * 0.40), QPointF(s * 0.50, s * 0.58))
        p.drawPoint(QPointF(s * 0.50, s * 0.69))

    elif name == "rocket":
        path = QPainterPath()
        path.moveTo(s * 0.50, s * 0.14)
        path.quadTo(s * 0.74, s * 0.32, s * 0.66, s * 0.66)
        path.lineTo(s * 0.34, s * 0.66)
        path.quadTo(s * 0.26, s * 0.32, s * 0.50, s * 0.14)
        p.drawPath(path)
        p.drawLine(QPointF(s * 0.42, s * 0.76), QPointF(s * 0.58, s * 0.76))
        p.drawLine(QPointF(s * 0.50, s * 0.76), QPointF(s * 0.50, s * 0.88))

    elif name == "user":
        p.drawEllipse(QPointF(s * 0.50, s * 0.34), s * 0.16, s * 0.16)
        p.drawArc(QRectF(s * 0.20, s * 0.56, s * 0.60, s * 0.42), 0, 180 * 16)

    elif name == "eye":
        path = QPainterPath()
        path.moveTo(s * 0.12, s * 0.50)
        path.quadTo(s * 0.50, s * 0.18, s * 0.88, s * 0.50)
        path.quadTo(s * 0.50, s * 0.82, s * 0.12, s * 0.50)
        p.drawPath(path)
        p.drawEllipse(QPointF(s * 0.50, s * 0.50), s * 0.11, s * 0.11)

    elif name == "play":
        path = QPainterPath()
        path.moveTo(s * 0.30, s * 0.20)
        path.lineTo(s * 0.80, s * 0.50)
        path.lineTo(s * 0.30, s * 0.80)
        path.closeSubpath()
        p.drawPath(path)

    else:
        p.drawEllipse(QPointF(s * 0.50, s * 0.50), s * 0.28, s * 0.28)

    p.end()
    return pm


def get_icon(name: str, size: int = 18, color: str = "#e2e8f0", accent: str = "#6366f1") -> QIcon:
    """Return a cached QIcon for buttons, tabs, and actions."""
    return QIcon(get_pixmap(name, size, color, accent))
