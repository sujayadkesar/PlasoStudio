"""Generate build assets: the .ico (from the app's SVG logo) and Windows version info."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(HERE, "build")
sys.path.insert(0, ROOT)
os.makedirs(OUT, exist_ok=True)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QByteArray, QRectF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPainterPath  # noqa: E402
from PySide6.QtSvg import QSvgRenderer  # noqa: E402

from studio import APP_VERSION  # noqa: E402
from studio.ui import icons  # noqa: E402

app = QGuiApplication([])


def render(size: int) -> QImage:
    img = QImage(size, size, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    path = QPainterPath()
    path.addRoundedRect(QRectF(0, 0, size, size), size * 0.22, size * 0.22)
    p.fillPath(path, QColor("#0e131d"))
    pad = size * 0.16
    svg = icons.svg("logo", "#4f8cff")
    QSvgRenderer(QByteArray(svg.encode())).render(p, QRectF(pad, pad, size - 2 * pad, size - 2 * pad))
    p.end()
    return img


# Multi-resolution .ico: write PNG-compressed entries by hand (Qt writes one size only).
import struct  # noqa: E402
from PySide6.QtCore import QBuffer, QIODevice  # noqa: E402

sizes = [16, 24, 32, 48, 64, 128, 256]
blobs = []
for s in sizes:
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    render(s).save(buf, "PNG")
    blobs.append(bytes(buf.data()))
header = struct.pack("<HHH", 0, 1, len(sizes))
offset = 6 + 16 * len(sizes)
entries = b""
for s, blob in zip(sizes, blobs):
    entries += struct.pack("<BBBBHHII", s % 256, s % 256, 0, 0, 1, 32, len(blob), offset)
    offset += len(blob)
with open(os.path.join(OUT, "PlasoStudio.ico"), "wb") as f:
    f.write(header + entries + b"".join(blobs))

nums = [int(x) for x in (APP_VERSION.split(".") + ["0", "0", "0"])[:4]]
vt = tuple(nums)
version_info = f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={vt}, prodvers={vt}, mask=0x3f, flags=0x0, OS=0x40004,
                    fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', 'Plaso Studio'),
      StringStruct('FileDescription', 'Plaso Studio - plaso timeline workbench'),
      StringStruct('FileVersion', '{APP_VERSION}'),
      StringStruct('ProductName', 'Plaso Studio'),
      StringStruct('ProductVersion', '{APP_VERSION}')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""
with open(os.path.join(OUT, "version_info.txt"), "w", encoding="utf-8") as f:
    f.write(version_info)
print("assets written to", OUT)
