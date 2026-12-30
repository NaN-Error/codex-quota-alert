"""Shared typography, controls, and the live allowance gauge."""

from math import cos, radians, sin

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QCheckBox, QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget,
)


INK = "#19283C"
BLUE = "#3759D5"
MUTED = "#607089"
MINT = "#74E8BD"
STYLE = """
QWidget { font-family: 'Segoe UI'; color: #19283C; font-size: 14px; }
QWidget#canvas, QScrollArea, QDialog { background: #F4F6FA; border: none; }
QFrame#card { background: white; border: 1px solid #DDE3ED; border-radius: 16px; }
QFrame#hero { background: #16263F; border-radius: 18px; }
QFrame#footer { background: white; border-top: 1px solid #DDE3ED; }
QFrame#line { background: #E6EAF1; max-height: 1px; }
QLabel { background: transparent; border: none; }
QPushButton {
    background: white; border: 1px solid #D6DEEA; border-radius: 9px;
    padding: 8px 13px; font-weight: 600; font-size: 13px;
}
QPushButton:hover { background: #F1F5FF; border-color: #B7C7F4; }
QPushButton:pressed { background: #E5EBFF; }
QPushButton:focus, QLineEdit:focus, QSpinBox:focus { border-color: #4663DF; }
QPushButton#primary { background: #3759D5; border-color: #3759D5; color: white; padding: 10px 20px; font-size: 14px; }
QPushButton#primary:hover { background: #2B48BE; }
QPushButton#primary:pressed { background: #213E9A; }
QPushButton#flat { background: transparent; color: #3759D5; padding: 6px 8px; border-color: transparent; }
QPushButton#flat:hover { background: #EDF2FF; }
QPushButton#flat:focus { border-color: #B1BFF2; }
QPushButton#disclosure { background: transparent; color: #3759D5; text-align: left;
    padding: 4px 6px; border-color: transparent; }
QPushButton#disclosure:hover { background: #F1F5FF; }
QPushButton#disclosure:focus { border-color: #B1BFF2; }
QCheckBox { font-size: 14px; font-weight: 600; spacing: 9px; }
QCheckBox::indicator { width: 16px; height: 16px; background: white; border: 1px solid #9EABC2; border-radius: 5px; }
QCheckBox::indicator:checked { background: #3759D5; border-color: #3759D5; }
QCheckBox::indicator:hover, QCheckBox::indicator:focus { border-color: #3759D5; }
QPushButton#step { padding: 0px; border: none; background: transparent; }
QPushButton#step:hover { background: #EBF0FB; }
QPushButton:disabled, QPushButton#flat:disabled { color: #8C98AB; }
QPushButton#primary:disabled { color: #F8F9FF; background: #8499DE; border-color: #8499DE; }
QLineEdit, QSpinBox { background: white; border: 1px solid #CFD9E9; border-radius: 8px; padding: 9px 11px; }
QFrame#stepper { background: #F6F8FD; border: 1px solid #D9E1ED; border-radius: 10px; }
QSpinBox { background: transparent; padding: 0; border: 1px solid transparent; font-weight: 600; font-size: 16px; }
QSpinBox QLineEdit { padding: 0; margin: 0; border: none; background: transparent;
    color: #284BC3; font-size: 16px; font-weight: 700; }
QSlider::groove:horizontal { height: 6px; background: #E3E9F3; border-radius: 3px; }
QSlider::sub-page:horizontal { background: #496AE0; border-radius: 3px; }
QSlider::handle:horizontal { background: white; border: 4px solid #3759D5;
    width: 11px; height: 11px; margin: -7px 0px; border-radius: 9px; }
QSlider::handle:horizontal:hover, QSlider::handle:horizontal:focus { border-color: #213E9A; }
QRadioButton { border: 1px solid #DDE3ED; border-radius: 10px; background: white;
    font-size: 14px; font-weight: 600; padding: 12px; spacing: 9px; }
QRadioButton:hover { border-color: #A4B4E9; background: #F7F9FF; }
QRadioButton:checked { background: #EFF3FF; border: 1px solid #5976DF; color: #2C4CC5; }
QRadioButton:disabled { color: #8893A7; background: #F4F6FA; }
QRadioButton::indicator { width: 14px; height: 14px; border-radius: 8px; background: white; border: 1px solid #A4B1C8; }
QRadioButton::indicator:checked { width: 6px; height: 6px; border: 5px solid #3759D5; border-radius: 8px; }
QRadioButton::indicator:disabled { border: 1px solid #C4CCDA; }
QScrollBar:vertical { width: 9px; background: transparent; }
QScrollBar::handle:vertical { background: #CED7E5; border-radius: 4px; min-height: 45px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QToolTip { padding: 6px; background: #16263F; color: white; border: none; }
"""


# Small line icons drawn on a common 24-unit grid.
PATHS = {
    "pulse": "M2 12H7L10 4L14 20L17 12H22",
    "refresh": "M20 10A8 8 0 1 0 19 16M20 4V10H14",
    "bell": "M5 11C5 6 8 4 12 4S19 6 19 11V14L21 17H3L5 14ZM10 20Q12 22 14 20M12 2V4",
    "plane": "M2 11L22 3L17 21L10 15L7 18L7 13ZM7 13L17 7L10 15",
    "power": "M12 2V11M6.3 5.6A9 9 0 1 0 17.7 5.6",
    "down": "M6 9L12 15L18 9",
    "up": "M6 15L12 9L18 15",
    "minus": "M5 12H19",
    "plus": "M5 12H19M12 5V19",
    "check": "M4 12L9 17L20 6",
    "clock": "M21 12A9 9 0 1 1 3 12A9 9 0 1 1 21 12M12 7V12L16 14",
    "help": "M21 12A9 9 0 1 1 3 12A9 9 0 1 1 21 12M9 9A3 3 0 1 1 14 11.2Q12 12 12 14M12 17V17.1",
}


def artwork(name, color=INK, size=20, background=None):
    tile = f'<rect width="36" height="36" rx="11" fill="{background}"/>' if background else ""
    transform = "translate(6 6)" if background else "translate(0 0)"
    units = 36 if background else 24
    source = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {units} {units}">{tile}'
        f'<path transform="{transform}" d="{PATHS[name]}" fill="none" stroke="{color}" '
        'stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>'
    )
    pixmap = QPixmap(size * 2, size * 2)
    pixmap.fill(Qt.transparent)
    pixmap.setDevicePixelRatio(2)
    painter = QPainter(pixmap)
    QSvgRenderer(source.encode()).render(painter, QRectF(0, 0, size, size))
    painter.end()
    return pixmap


def text(value, size=14, color=INK, weight=400, wrap=False):
    label = QLabel(value)
    label.setTextFormat(Qt.PlainText)
    label.setWordWrap(wrap)
    label.setStyleSheet(f"font-size: {size}px; color: {color}; font-weight: {weight};")
    return label


def symbol(name, color, background=None, size=36):
    label = QLabel()
    label.setFixedSize(size, size)
    label.setPixmap(artwork(name, color, size, background))
    return label


def button(caption, callback, style="", icon=None):
    control = QPushButton(caption)
    control.setObjectName(style)
    control.setAutoDefault(False)
    control.setCursor(Qt.PointingHandCursor)
    if icon:
        control.setIcon(QIcon(artwork(icon, "white" if style == "primary" else BLUE, 17)))
        control.setIconSize(QSize(17, 17))
    control.clicked.connect(callback)
    return control


def row(spacing=10):
    layout = QHBoxLayout()
    layout.setSpacing(spacing)
    return layout


def card(name="card", margin=19, spacing=10):
    panel = QFrame()
    panel.setObjectName(name)
    layout = QVBoxLayout(panel)
    layout.setContentsMargins(margin, margin, margin, margin)
    layout.setSpacing(spacing)
    return panel, layout


def divider():
    line = QFrame()
    line.setObjectName("line")
    line.setFixedHeight(1)
    return line


class AlertOption(QCheckBox):
    def __init__(self, label):
        super().__init__(label)
        self.mark = artwork("check", "white", 16)
        self.setCursor(Qt.PointingHandCursor)

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.isChecked():
            painter = QPainter(self)
            painter.drawPixmap(1, (self.height() - 16) // 2, self.mark)
            painter.end()


class AlertBadge(QFrame):
    """A text label and a color cue with one shared hover target."""

    COLORS = {
        "ready": ("#119460", "#126348", "#E6F7EF"),
        "sent": ("#EDB900", "#785400", "#FFF6D6"),
        "inactive": ("#8996A9", "#51627A", "#EFF2F7"),
    }

    def __init__(self):
        super().__init__()
        self.setObjectName("alertBadge")
        self.setFixedHeight(24)
        self.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        self.setCursor(Qt.WhatsThisCursor)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 0, 10, 0)
        layout.setSpacing(6)
        self.dot = QLabel()
        self.dot.setFixedSize(8, 8)
        self.caption = QLabel()
        self.caption.setTextFormat(Qt.PlainText)
        for child in (self.dot, self.caption):
            child.setAttribute(Qt.WA_TransparentForMouseEvents)
            layout.addWidget(child)
        self.mode = None

    def display(self, mode, caption, tooltip):
        if self.mode != mode:
            self.mode = mode
            dot, ink, fill = self.COLORS[mode]
            self.setStyleSheet(f"QFrame#alertBadge {{ background: {fill}; border-radius: 12px; }}")
            self.dot.setStyleSheet(f"background: {dot}; border-radius: 4px;")
            self.caption.setStyleSheet(f"color: {ink}; font-size: 12px; font-weight: 600;")
        if self.caption.text() != caption or self.toolTip() != tooltip:
            self.caption.setText(caption)
            self.setToolTip(tooltip)
            self.setAccessibleName(caption)
            self.setAccessibleDescription(tooltip)
        self.show()


class Gauge(QWidget):
    """An arc and 50 ticks mirror the remaining allowance in the text label."""

    def __init__(self, remaining):
        super().__init__()
        self.remaining = remaining
        self.setFixedSize(116, 116)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.translate(58, 58)
        fraction = self.remaining / 100
        accent = QColor(MINT if self.remaining >= 10 else "#FFBC7A")
        for index in range(50):
            angle = radians(index * 7.2 - 90)
            direction = QPointF(cos(angle), sin(angle))
            color = accent if index < fraction * 50 else QColor("#49617E")
            painter.setPen(QPen(color, 1.8, Qt.SolidLine, Qt.RoundCap))
            painter.drawLine(direction * 51, direction * 55)
        ring = QRectF(-42, -42, 84, 84)
        painter.setPen(QPen(QColor("#304661"), 9))
        painter.drawEllipse(ring)
        if fraction:
            painter.setPen(QPen(accent, 9, Qt.SolidLine, Qt.RoundCap))
            painter.drawArc(ring, 90 * 16, round(-fraction * 360 * 16))
        painter.setPen(QPen(accent, 2.7, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        painter.drawPolyline([QPointF(x, y) for x, y in [(-19, 1), (-10, 1), (-5, -12), (3, 13), (9, 1), (19, 1)]])
        painter.end()
