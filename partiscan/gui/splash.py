"""Splash screen shown while loading, with the version number."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QSplashScreen

W, H = 760, 430
ACC = "#4f8cff"     # bleu PartiScan
ACC2 = "#22d3ee"    # cyan of the reading beam
BASELINE = "Reconnaissance de partitions et de conducteurs d'orchestre"
POWERED = "Powered by HOMR"


def _powered(p, x, y, h):
    """ "Powered by HOMR", small, beside the version."""
    p.setFont(_font(12, QFont.Medium))
    p.setPen(QColor(255, 255, 255, 165))
    p.drawText(QRectF(x, y, 200, h), Qt.AlignLeft | Qt.AlignVCenter, POWERED)


def _tr(s):
    from ..i18n import tr
    return tr(s)


def _font(px, weight=QFont.Normal, family="Segoe UI"):
    f = QFont(family, 1)
    f.setPixelSize(px)
    f.setWeight(weight)
    f.setStyleStrategy(QFont.PreferAntialias)
    return f


def _glow(p, cx, cy, r, color, alpha):
    from PySide6.QtGui import QRadialGradient
    g = QRadialGradient(QPointF(cx, cy), r)
    c0 = QColor(color)
    c0.setAlpha(alpha)
    c1 = QColor(color)
    c1.setAlpha(0)
    g.setColorAt(0, c0)
    g.setColorAt(1, c1)
    p.setPen(Qt.NoPen)
    p.setBrush(g)
    p.drawEllipse(QPointF(cx, cy), r, r)


def _logo(p, x, y, s):
    """The application icon (same drawing as icon.svg, 256 units with a margin of 8)."""
    p.save()
    p.translate(x, y)
    p.scale(s / 240, s / 240)
    p.translate(-8, -8)
    p.setPen(Qt.NoPen)
    g = QLinearGradient(8, 8, 248, 248)
    g.setColorAt(0, QColor("#3f82ff"))
    g.setColorAt(1, QColor("#7440f5"))
    p.setBrush(g)
    p.drawRoundedRect(QRectF(8, 8, 240, 240), 58, 58)
    p.setBrush(QColor(255, 255, 255, 153))
    for yy in (80, 104, 128, 152, 176):
        p.drawRoundedRect(QRectF(36, yy - 3.5, 184, 7), 3.5, 3.5)
    p.setBrush(QColor("#ffffff"))
    for cx, cy in ((74, 170), (144, 156)):      # two beamed quavers
        p.save()
        p.translate(cx, cy)
        p.rotate(-20)
        p.drawEllipse(QRectF(-25, -18, 50, 36))
        p.restore()
    p.drawRect(QRectF(88, 74, 11, 92))
    p.drawRect(QRectF(158, 60, 11, 92))
    p.drawPolygon([QPointF(88, 74), QPointF(169, 58), QPointF(169, 84), QPointF(88, 100)])
    p.setBrush(QColor("#3df0ff"))               # reading beam
    p.drawRoundedRect(QRectF(191, 36, 14, 184), 7, 7)
    p.restore()


def _score_sheet(p, x0, y0, w, h, scan_x):
    """Stylised full-score sheet: systems of grouped staves; notes already "recognised" (before
    the beam) in colour, the others in grey."""
    import random
    rnd = random.Random(7)
    sheet = QPainterPath()
    sheet.addRoundedRect(QRectF(x0, y0, w, h), 10, 10)
    p.save()
    p.translate(0, 0)
    p.fillPath(sheet, QColor(255, 255, 255, 14))
    p.setPen(QPen(QColor(255, 255, 255, 40), 1))
    p.drawPath(sheet)
    p.setClipPath(sheet)
    d = 4.6
    staves = 6
    sys_gap = 20
    top = y0 + 26
    lx0, lx1 = x0 + 34, x0 + w - 18
    for sysno in range(2):
        st_top = top
        for k in range(staves):
            yb = top
            for i in range(5):
                p.setPen(QPen(QColor(255, 255, 255, 55), 0.9))
                p.drawLine(QPointF(lx0, yb + i * d), QPointF(lx1, yb + i * d))
            # measures
            for bx in (lx0 + (lx1 - lx0) * t for t in (0.0, 0.34, 0.67, 1.0)):
                p.drawLine(QPointF(bx, yb), QPointF(bx, yb + 4 * d))
            # notes
            x = lx0 + 14
            while x < lx1 - 10:
                pos = rnd.choice([0.5, 1, 1.5, 2, 2.5, 3, 3.5])
                yy = yb + pos * d
                done = x < scan_x
                col = QColor(ACC2 if done else "#ffffff")
                col.setAlpha(235 if done else 95)
                p.save()
                p.translate(x, yy)
                p.rotate(-20)
                p.setPen(Qt.NoPen)
                p.setBrush(col)
                p.drawEllipse(QRectF(-3.0, -2.1, 6.0, 4.2))
                p.restore()
                p.setPen(QPen(col, 0.9))
                p.drawLine(QPointF(x + 2.7, yy), QPointF(x + 2.7, yy - 3.2 * d))
                if done and rnd.random() < 0.07:
                    p.setPen(QPen(QColor(ACC2), 0.8))
                    p.setBrush(Qt.NoBrush)
                    p.drawRoundedRect(QRectF(x - 5, yy - 3.4 * d, 11, 3.4 * d + 5), 2, 2)
                x += rnd.choice([11, 13, 16, 20])
            top += 4 * d + 10
        # system brace
        p.setPen(QPen(QColor(255, 255, 255, 110), 2.2))
        p.drawLine(QPointF(lx0 - 7, st_top), QPointF(lx0 - 7, top - 10))
        p.drawLine(QPointF(lx0 - 7, st_top), QPointF(lx0 - 2, st_top - 3))
        p.drawLine(QPointF(lx0 - 7, top - 10), QPointF(lx0 - 2, top - 7))
        top += sys_gap
    # reading beam
    beam = QLinearGradient(scan_x - 60, 0, scan_x + 2, 0)
    beam.setColorAt(0, QColor(34, 211, 238, 0))
    beam.setColorAt(1, QColor(34, 211, 238, 70))
    p.fillRect(QRectF(scan_x - 60, y0, 62, h), beam)
    p.setPen(QPen(QColor(ACC2), 2))
    p.drawLine(QPointF(scan_x, y0), QPointF(scan_x, y0 + h))
    p.restore()


def paint_banner(p, w: float, h: float, version: str) -> None:
    """Visual of the splash screen in a wide band (Home tab): same background, logo, name,
    baseline, version and full-score sheet, laid out on one row."""
    p.save()
    g = QLinearGradient(0, 0, w, h)
    g.setColorAt(0, QColor("#0b1020"))
    g.setColorAt(1, QColor("#111a33"))
    p.fillRect(QRectF(0, 0, w, h), g)
    p.setClipRect(QRectF(0, 0, w, h))
    _glow(p, 90, 20, 260, "#4f8cff", 70)
    _glow(p, w - 60, h + 60, 360, "#7c5cff", 75)
    _glow(p, w * 0.62, h * 0.5, 200, "#22d3ee", 24)
    p.setPen(QPen(QColor(255, 255, 255, 10), 1))
    for gx in range(0, int(w), 28):
        p.drawLine(gx, 0, gx, int(h))
    for gy in range(0, int(h), 28):
        p.drawLine(0, gy, int(w), gy)
    # full-score sheet on the right, cut by the band
    if w > 760:
        p.save()
        p.translate(w - 330, 18)
        p.rotate(4)
        _score_sheet(p, 0, 0, 260, 320, 168)
        p.restore()
    # logo + name
    s = min(64.0, h * 0.38)
    base = h * 0.42
    _logo(p, 36, base - 52, s)
    x = 36 + s + 18
    p.setFont(_font(44, QFont.Bold))
    fm = p.fontMetrics()
    p.setPen(QColor("#ffffff"))
    p.drawText(QPointF(x, base), "Parti")
    p.setPen(QColor(ACC2))
    p.drawText(QPointF(x + fm.horizontalAdvance("Parti"), base), "Scan")
    p.setFont(_font(15, QFont.Medium))
    p.setPen(QColor(255, 255, 255, 215))
    p.drawText(QRectF(x + 2, base + 8, max(200.0, w - x - 380), 24), Qt.AlignLeft | Qt.AlignVCenter, _tr(BASELINE))
    # version
    p.setFont(_font(12, QFont.DemiBold))
    txt = f"{_tr('Version')} {version}"
    tw = p.fontMetrics().horizontalAdvance(txt) + 22
    pill = QRectF(x + 2, base + 38, tw, 24)
    grad = QLinearGradient(pill.topLeft(), pill.topRight())
    grad.setColorAt(0, QColor(ACC))
    grad.setColorAt(1, QColor("#7c5cff"))
    p.setPen(Qt.NoPen)
    p.setBrush(grad)
    p.drawRoundedRect(pill, 12, 12)
    p.setPen(QColor("#ffffff"))
    p.drawText(pill, Qt.AlignCenter, txt)
    _powered(p, pill.right() + 14, pill.top(), pill.height())
    p.restore()


def splash_pixmap(version: str, dpr: float = 1.0) -> QPixmap:
    pm = QPixmap(int(W * dpr), int(H * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.TextAntialiasing)
    path = QPainterPath()
    path.addRoundedRect(QRectF(0, 0, W, H), 18, 18)
    g = QLinearGradient(0, 0, W, H)
    g.setColorAt(0, QColor("#0b1020"))
    g.setColorAt(1, QColor("#111a33"))
    p.fillPath(path, g)
    p.setClipPath(path)
    _glow(p, 90, 40, 320, "#4f8cff", 70)
    _glow(p, W - 40, H + 30, 360, "#7c5cff", 75)
    _glow(p, W * 0.62, H * 0.45, 200, "#22d3ee", 28)
    # grille fine
    p.setPen(QPen(QColor(255, 255, 255, 10), 1))
    for gx in range(0, W, 28):
        p.drawLine(gx, 0, gx, H)
    for gy in range(0, H, 28):
        p.drawLine(0, gy, W, gy)
    # full-score sheet, slightly tilted, on the right
    p.save()
    p.translate(W - 300, 46)
    p.rotate(4)
    _score_sheet(p, 0, 0, 260, 320, 168)
    p.restore()
    # logo + titre
    _logo(p, 44, 54, 58)
    p.setFont(_font(54, QFont.Bold))
    fm = p.fontMetrics()
    p.setPen(QColor("#ffffff"))
    p.drawText(QPointF(44, 172), "Parti")
    p.setPen(QColor(ACC2))
    p.drawText(QPointF(44 + fm.horizontalAdvance("Parti"), 172), "Scan")
    # baseline
    p.setFont(_font(17, QFont.Medium))
    p.setPen(QColor(255, 255, 255, 215))
    p.drawText(QRectF(46, 192, 380, 60), Qt.AlignLeft | Qt.AlignTop | Qt.TextWordWrap, _tr(BASELINE))
    # steps
    p.setFont(_font(12, QFont.DemiBold))
    x = 46
    for k, step in enumerate((_tr("PDF"), _tr("Reconnaissance"), _tr("Corrections"), "MusicXML")):
        tw = p.fontMetrics().horizontalAdvance(step) + 20
        r = QRectF(x, 270, tw, 24)
        p.setPen(QPen(QColor(255, 255, 255, 50), 1))
        p.setBrush(QColor(255, 255, 255, 12))
        p.drawRoundedRect(r, 12, 12)
        p.setPen(QColor(255, 255, 255, 190))
        p.drawText(r, Qt.AlignCenter, step)
        x += tw + 4
        if k < 3:
            p.setPen(QColor(255, 255, 255, 110))
            p.drawText(QRectF(x, 270, 12, 24), Qt.AlignCenter, "›")
            x += 16
    # version
    p.setFont(_font(12, QFont.DemiBold))
    txt = f"{_tr('Version')} {version}"
    tw = p.fontMetrics().horizontalAdvance(txt) + 22
    pill = QRectF(46, H - 58, tw, 26)
    grad = QLinearGradient(pill.topLeft(), pill.topRight())
    grad.setColorAt(0, QColor(ACC))
    grad.setColorAt(1, QColor("#7c5cff"))
    p.setPen(Qt.NoPen)
    p.setBrush(grad)
    p.drawRoundedRect(pill, 13, 13)
    p.setPen(QColor("#ffffff"))
    p.drawText(pill, Qt.AlignCenter, txt)
    _powered(p, pill.right() + 14, pill.top(), pill.height())
    # bordure
    p.setClipping(False)
    p.setPen(QPen(QColor(255, 255, 255, 35), 1))
    p.setBrush(Qt.NoBrush)
    p.drawRoundedRect(QRectF(0.5, 0.5, W - 1, H - 1), 18, 18)
    p.end()
    return pm


class Splash(QSplashScreen):
    def __init__(self, version: str, dpr: float = 1.0):
        super().__init__(splash_pixmap(version, dpr), Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        f = QFont("Segoe UI", 1)
        f.setPixelSize(12)
        self.setFont(f)

    def status(self, msg: str):
        try:
            from .. import debug_mode
            debug_mode.detect()   # Ctrl pressed during loading: debug mode
        except Exception:  # noqa: BLE001
            pass
        self.showMessage(_tr(msg.strip()) + "     ", Qt.AlignRight | Qt.AlignBottom, QColor(255, 255, 255, 150))
