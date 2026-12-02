"""Qt crop workspace. File processing lives in image_tools."""

from PySide6.QtCore import QPointF, QRectF, Qt, Signal, QSignalBlocker
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QSpinBox, QVBoxLayout, QWidget,
)

from image_tools.crop import CropBox, constrain_box, crop_image, open_image
from image_tools.export import save_versioned


def load_crop_source(path):
    image = open_image(path)
    size = image.size
    image.thumbnail((1600, 1600))
    preview = QImage(image.tobytes(), image.width, image.height, image.width * 4,
                     QImage.Format.Format_RGBA8888).copy()
    return preview, size


def export_crop(source, box, original_name, directory):
    return save_versioned(crop_image(source, box), original_name, directory)


class CropCanvas(QWidget):
    changed = Signal(object, bool)

    def __init__(self):
        super().__init__()
        self.setMinimumSize(230, 240)
        self.pixmap = None
        self.image_size = (1, 1)
        self.box = CropBox(0, 0, 1, 1)
        self.ratio = None
        self.drag = None
        self.setAccessibleName("裁剪画布")

    def transform(self):
        width, height = self.image_size
        box = self.box
        left, top = min(0, box.x), min(0, box.y)
        right, bottom = max(width, box.x + box.width), max(height, box.y + box.height)
        scale = max(.001, min((self.width() - 36) / (right - left),
                              (self.height() - 36) / (bottom - top)))
        origin = QPointF((self.width() - (right + left) * scale) / 2,
                         (self.height() - (top + bottom) * scale) / 2)
        return origin, scale

    @staticmethod
    def zone(box, origin, scale):
        return QRectF(origin.x() + box.x * scale, origin.y() + box.y * scale,
                      box.width * scale, box.height * scale)

    def paintEvent(self, event):
        with QPainter(self) as painter:
            painter.fillRect(self.rect(), QColor("#edf1f7"))
            if self.pixmap is None:
                painter.setPen(QColor("#51657c"))
                painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "从「我的壁纸」加入图片")
                return
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            origin, scale = self.transform()
            crop = self.zone(self.box, origin, scale)
            image = self.zone(CropBox(0, 0, *self.image_size), origin, scale)
            painter.fillRect(crop, QColor("white"))
            painter.drawPixmap(image, self.pixmap, QRectF(self.pixmap.rect()))
            kept = QPainterPath()
            kept.addRect(crop)
            whole = QPainterPath()
            whole.addRect(image)
            painter.fillPath(whole.subtracted(kept), QColor(15, 22, 35, 110))
            painter.setPen(QPen(QColor("#2764c5"), 2))
            painter.drawRect(crop)
            for corner in (crop.topLeft(), crop.topRight(), crop.bottomLeft(), crop.bottomRight()):
                painter.fillRect(QRectF(corner.x() - 4, corner.y() - 4, 8, 8), QColor("#2764c5"))

    def mousePressEvent(self, event):
        if self.pixmap is None or event.button() != Qt.MouseButton.LeftButton:
            return
        position = event.position()
        origin, scale = self.transform()
        rect = self.zone(self.box, origin, scale)
        corners = ((rect.topLeft(), -1, -1), (rect.topRight(), 1, -1),
                   (rect.bottomLeft(), -1, 1), (rect.bottomRight(), 1, 1))
        for corner, horizontal, vertical in corners:
            if (position - corner).manhattanLength() <= 14:
                self.drag = (position, self.box, scale, horizontal, vertical)
                return
        if rect.contains(position):
            self.drag = (position, self.box, scale, 0, 0)

    def mouseMoveEvent(self, event):
        if not self.drag:
            return
        point, box, scale, horizontal, vertical = self.drag
        offset = (event.position() - point) / scale
        dx, dy = round(offset.x()), round(offset.y())
        if not horizontal:
            self.changed.emit(CropBox(box.x + dx, box.y + dy, box.width, box.height), False)
            return
        width = max(1, min(self.image_size[0], box.width + horizontal * dx))
        height = max(1, min(self.image_size[0], box.height + vertical * dy))
        resized = constrain_box(CropBox(box.x, box.y, width, height), self.image_size,
                                self.ratio, abs(dy) > abs(dx))
        x = box.x + box.width - resized.width if horizontal < 0 else box.x
        y = box.y + box.height - resized.height if vertical < 0 else box.y
        self.changed.emit(CropBox(x, y, resized.width, resized.height), False)

    def mouseReleaseEvent(self, event):
        self.drag = None


class Workbench(QWidget):
    finish_requested = Signal()

    def __init__(self, screen_size):
        super().__init__()
        self.screen_size = screen_size
        self.source = None
        self.origin = None
        self.ratio = None
        outer = QVBoxLayout(self)
        outer.setContentsMargins(23, 20, 23, 19)
        heading = QLabel("工作台", objectName="title")
        outer.addWidget(heading)
        body = QHBoxLayout()
        body.setSpacing(14)
        self.canvas = CropCanvas()
        self.canvas.changed.connect(self.update_box)
        body.addWidget(self.canvas, 3)
        panel = QFrame(objectName="panel")
        side = QVBoxLayout(panel)
        side.setContentsMargins(14, 14, 14, 14)
        side.addWidget(QLabel("裁剪选项", objectName="section"))
        grid = QGridLayout()
        self.inputs = {}
        for row, (key, caption) in enumerate((("width", "宽度 (px)"), ("height", "高度 (px)"),
                                             ("x", "位置 X (px)"), ("y", "位置 Y (px)"))):
            field = QSpinBox()
            field.setAccessibleName(caption)
            field.setKeyboardTracking(False)
            field.valueChanged.connect(lambda value, name=key: self.read_inputs(name))
            self.inputs[key] = field
            grid.addWidget(QLabel(caption), row, 0)
            grid.addWidget(field, row, 1)
        side.addLayout(grid)
        ratios = QGridLayout()
        self.presets = {}
        for index, (name, ratio) in enumerate((("手机 9:16", 9/16), ("16:9", 16/9),
                ("16:10", 16/10), ("21:9", 21/9), ("当前屏幕", None))):
            button = QPushButton(name, objectName="cropRatio")
            button.setCheckable(True)
            button.clicked.connect(lambda checked, item=name, value=ratio:
                                   self.choose_ratio(item, value, checked))
            self.presets[name] = button
            ratios.addWidget(button, index // 2, index % 2)
        side.addLayout(ratios)
        self.message = QLabel()
        self.message.setWordWrap(True)
        side.addWidget(self.message)
        side.addStretch()
        self.finish = QPushButton("完成")
        self.finish.setProperty("accent", True)
        self.finish.clicked.connect(self.finish_requested)
        side.addWidget(self.finish)
        body.addWidget(panel, 1)
        outer.addLayout(body, 1)
        self.set_controls(False)

    def set_controls(self, enabled):
        self.canvas.setEnabled(enabled)
        for control in (*self.inputs.values(), *self.presets.values(), self.finish):
            control.setEnabled(enabled)

    def start_loading(self, source, origin):
        self.source, self.origin = source, origin
        self.canvas.pixmap = None
        self.canvas.update()
        self.message.setText("正在读取图片…")
        self.set_controls(False)

    def load_preview(self, preview, size):
        self.canvas.pixmap = QPixmap.fromImage(preview)
        self.canvas.image_size = size
        self.canvas.ratio = self.ratio = None
        for button in self.presets.values():
            button.setChecked(False)
        width, height = size
        for key, field in self.inputs.items():
            with QSignalBlocker(field):
                field.setRange(1, width) if key in ("width", "height") else field.setRange(
                    1 - width, (width if key == "x" else height) - 1)
        self.update_box(CropBox(0, 0, width, min(width, height)))
        self.message.clear()
        self.set_controls(True)

    def choose_ratio(self, name, value, checked):
        for key, button in self.presets.items():
            button.setChecked(key == name and checked)
        if checked and value is None:
            width, height = self.screen_size()
            value = width / height if height else None
        self.canvas.ratio = self.ratio = value if checked else None
        self.update_box(self.canvas.box)

    def read_inputs(self, changed):
        self.update_box(CropBox(**{key: field.value() for key, field in self.inputs.items()}),
                        changed == "height")

    def update_box(self, box, by_height=False):
        self.canvas.box = constrain_box(box, self.canvas.image_size, self.ratio, by_height)
        for key, field in self.inputs.items():
            with QSignalBlocker(field):
                field.setValue(getattr(self.canvas.box, key))
        self.canvas.update()
