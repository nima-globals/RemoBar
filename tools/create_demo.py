"""Create silent landscape and portrait demos from RemoBar's actual UI.

Requires PyQt6 and imageio-ffmpeg. The demo uses synthetic index entries.
"""
import math
import os
from pathlib import Path
import subprocess
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QFontDatabase, QImage, QLinearGradient, QPainter
from PyQt6.QtWidgets import QApplication
import imageio_ffmpeg

from src.spotlight_search import IndexItem, ItemType, SearchEngine
from src.ui.universal_spotlight import UniversalSpotlightWindow

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "media"
OUT.mkdir(parents=True, exist_ok=True)
app = QApplication([])
for font_file in ("segoeui.ttf", "segoeuib.ttf", "seguibl.ttf"):
    QFontDatabase.addApplicationFont(str(Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts" / font_file))
app.setFont(QFont("Segoe UI", 10))
temp = tempfile.TemporaryDirectory()
engine = SearchEngine(data_dir=Path(temp.name), start_background=False)
engine.storage.upsert_items([
    IndexItem("app:code", ItemType.APP, "Visual Studio Code", "Application", "code.exe"),
    IndexItem("file:report", ItemType.FILE, "Annual report.pdf", r"C:\Documents", r"C:\Documents\Annual report.pdf", extra="pdf", last_accessed=1700000000),
    IndexItem("file:notes", ItemType.FILE, "Project notes.md", r"C:\Documents", r"C:\Documents\Project notes.md", extra="md", last_accessed=1700000000),
    IndexItem("web:code", ItemType.WEB, "Code documentation", "code.visualstudio.com", "https://code.visualstudio.com", domain="code.visualstudio.com"),
])
window = UniversalSpotlightWindow(engine)
window.show()
app.processEvents()
scenes = [
    ("ONE SHORTCUT.", "Everything within reach.", "code"),
    ("FIND THE FILE.", "Filter by extension and folder.", r'ext:pdf path:"C:\Documents"'),
    ("SEARCH THE WEB.", "Jump straight to GitHub.", "gh: python search"),
    ("KEEP EXPLORING.", "Search YouTube in a keystroke.", "yt: design inspiration"),
]
captures = []
for _, _, query in scenes:
    window.input_box.setText(query)
    window._debounce.stop()
    window._render_results(engine.search(query))
    app.processEvents()
    captures.append(window.grab().toImage())
captures[1].save(str(OUT / "filter-example.png"))

def make_video(width, height, name):
    fps, scene_seconds = 24, 3.25
    args = [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-f", "rawvideo", "-pixel_format", "bgra",
            "-video_size", f"{width}x{height}", "-framerate", str(fps), "-i", "-",
            "-an", "-c:v", "libx264", "-preset", "fast", "-crf", "22", "-pix_fmt", "yuv420p",
            "-movflags", "+faststart", str(OUT / name)]
    proc = subprocess.Popen(args, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
    portrait = height > width
    for frame in range(int(len(scenes) * scene_seconds * fps)):
        t = frame / fps
        index = min(int(t / scene_seconds), len(scenes) - 1)
        local = t - index * scene_seconds
        fade = min(1.0, local / 0.45, (scene_seconds - local) / 0.4)
        image = QImage(width, height, QImage.Format.Format_RGB32)
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        grad = QLinearGradient(0, 0, width, height)
        grad.setColorAt(0, QColor("#07111f"))
        grad.setColorAt(1, QColor("#17213c"))
        painter.fillRect(image.rect(), grad)
        for i in range(16):
            x = (i * 137 + t * (8 + i % 4)) % width
            y = (i * 241 + 70) % height
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(56, 189, 248, 24 + i % 4 * 8))
            painter.drawEllipse(QRectF(x, y, 4 + i % 3 * 2, 4 + i % 3 * 2))
        pad = 50 if portrait else 76
        painter.setPen(QColor("#38bdf8"))
        painter.setFont(QFont("Segoe UI", 16, QFont.Weight.Bold))
        painter.drawText(QRectF(pad, 30, width - 2 * pad, 45), "REMO / BAR    •    ALT + SPACE")
        painter.setOpacity(max(0, fade))
        title, subtitle, _ = scenes[index]
        painter.setPen(QColor("#f8fafc"))
        painter.setFont(QFont("Segoe UI", 32 if portrait else 38, QFont.Weight.Black))
        painter.drawText(QRectF(pad, 115 if portrait else 100, width - 2 * pad, 70), title)
        painter.setPen(QColor("#a5b4c8"))
        painter.setFont(QFont("Segoe UI", 18))
        painter.drawText(QRectF(pad, 183 if portrait else 170, width - 2 * pad, 45), subtitle)
        capture = captures[index]
        display_w = width - 2 * pad if portrait else min(width - 2 * pad, 950)
        display_h = display_w * capture.height() / capture.width()
        x = (width - display_w) / 2
        y = (height - display_h) / 2 + 30 + (1 - fade) * 25
        painter.drawImage(QRectF(x, y, display_w, display_h), capture)
        painter.setOpacity(1.0)
        painter.setPen(QColor("#73849e"))
        painter.setFont(QFont("Segoe UI", 12))
        painter.drawText(QRectF(pad, height - 60, width - 2 * pad, 30), "SYNTHETIC DEMO DATA  •  github.com/nima-globals/RemoBar")
        painter.end()
        bits = image.bits()
        bits.setsize(image.sizeInBytes())
        proc.stdin.write(bits.asstring())
    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError("ffmpeg failed")

make_video(1280, 720, "remobar-demo.mp4")
make_video(720, 1280, "remobar-instagram.mp4")
window.close()
engine.stop()
temp.cleanup()
