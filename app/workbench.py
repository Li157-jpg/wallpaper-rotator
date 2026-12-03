"""Qt crop workspace. File processing lives in image_tools."""

from PIL import Image
from PySide6.QtCore import QEvent, QRectF, Qt, Signal, QSignalBlocker
from PySide6.QtGui import QColor, QImage, QPainterPath, QPen, QPixmap, QTransform
from PySide6.QtWidgets import (
    QFrame, QGraphicsPathItem, QGraphicsPixmapItem, QGridLayout,
    QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget,
)

import pyqtgraph as pg

from image_tools.crop import CropBox, constrain_box, crop_image, open_image
from image_tools.export import save_versioned


def load_crop_source(path):
    image = open_image(path)
    size = image.size
    image.thumbnail((1600, 1600))
    background = Image.new("RGBA", image.size, "white")
    background.alpha_composite(image)
    preview = QImage(background.tobytes(), image.width, image.height, image.width * 4,
                     QImage.Format.Format_RGBA8888).copy()
    return preview, size


def export_crop(source, box, original_name, directory):
    return save_versioned(crop_image(source, box), original_name, directory)


class BoundedCropROI(pg.RectROI):
    """Keep a dragged corner moving along the image boundary."""

    def movePoint(self, handle, pos, modifiers=None, finish=True, coords="parent"):
        corner = self.handles[self.indexOfHandle(handle)]
        bounds = self.maxBounds
        if corner["type"] != "s" or bounds is None:
            return super().movePoint(handle, pos, modifiers, finish, coords)

        cursor = self.mapSceneToParent(pos) if coords == "scene" else pos
        size = self.size()
        anchor = self.mapToParent(corner["center"] * size)
        right, bottom = (coordinate == 1 for coordinate in corner["pos"])
        width = cursor.x() - anchor.x() if right else anchor.x() - cursor.x()
        height = cursor.y() - anchor.y() if bottom else anchor.y() - cursor.y()
        max_width = bounds.right() - anchor.x() if right else anchor.x() - bounds.left()
        max_height = bounds.bottom() - anchor.y() if bottom else anchor.y() - bounds.top()

        modifiers = modifiers or Qt.KeyboardModifier.NoModifier
        if modifiers & Qt.KeyboardModifier.ControlModifier:
            width, height = round(width), round(height)

        if corner["lockAspect"] or modifiers & Qt.KeyboardModifier.AltModifier:
            # Project onto the corner's resize direction, then limit one shared scale.
            original_width, original_height = size.x(), size.y()
            scale = ((width * original_width + height * original_height)
                     / (original_width ** 2 + original_height ** 2))
            maximum = min(max_width / original_width, max_height / original_height)
            minimum = min(maximum, 1 / min(original_width, original_height))
            scale = max(minimum, min(maximum, scale))
            width, height = original_width * scale, original_height * scale
        else:
            width = min(max_width, max(1, width))
            height = min(max_height, max(1, height))

        x = anchor.x() if right else anchor.x() - width
        y = anchor.y() if bottom else anchor.y() - height
        self.setPos((x, y), update=False)
        self.setSize((width, height), finish=finish)


class CropCanvas(pg.GraphicsView):
    changed = Signal(object)

    def __init__(self):
        super().__init__(background="#edf1f7", useOpenGL=False)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setMinimumSize(230, 240)
        self.setAccessibleName("裁剪画布")
        self.image_size = (1, 1)
        self.box = CropBox(0, 0, 1, 1)

        self.view = pg.ViewBox(enableMouse=False, enableMenu=False, lockAspect=True,
                               invertY=True)
        self.setCentralItem(self.view)
        self.view.disableAutoRange()
        self.image = QGraphicsPixmapItem()
        self.image.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
        self.mask = QGraphicsPathItem()
        self.mask.setPen(QPen(Qt.PenStyle.NoPen))
        self.mask.setBrush(QColor(15, 22, 35, 110))
        self.roi = BoundedCropROI((0, 0), (1, 1), rotatable=False,
                              pen=pg.mkPen("#2764c5", width=2),
                              hoverPen=pg.mkPen("#2764c5", width=2),
                              handlePen=pg.mkPen("#2764c5"),
                              handleHoverPen=pg.mkPen("#174da4"))
        for layer, item in enumerate((self.image, self.mask, self.roi)):
            self.view.addItem(item)
            item.setZValue(layer)
        self.ratio_locked = False
        self.configure_handles(False)
        self.roi.sigRegionChanged.connect(self.roi_changed)
        self.roi.sigRegionChangeFinished.connect(self.snap_box)
        self.empty = QLabel("从「我的壁纸」加入图片", self.viewport())
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setStyleSheet("color: #51657c; background: transparent;")
        self.clear_image()

    def configure_handles(self, locked):
        for handle in self.roi.getHandles():
            self.roi.removeHandle(handle)
        for x, y in ((0, 0), (1, 0), (0, 1), (1, 1)):
            self.roi.addScaleHandle((x, y), (1 - x, 1 - y), lockAspect=locked)
        self.ratio_locked = locked

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "empty"):
            self.empty.setGeometry(self.viewport().rect())

    def clear_image(self):
        self.view.hide()
        self.empty.setGeometry(self.viewport().rect())
        self.empty.show()

    def set_image(self, preview, size):
        self.image_size = size
        bounds = QRectF(0, 0, *size)
        self.image.setPixmap(QPixmap.fromImage(preview))
        self.image.setTransform(QTransform.fromScale(size[0] / preview.width(),
                                                      size[1] / preview.height()))
        self.roi.maxBounds = bounds
        self.view.setRange(rect=bounds, padding=0.045)
        self.empty.hide()
        self.view.show()

    def set_box(self, box, ratio):
        self.box = box
        width, height = box.width, box.height
        if ratio:
            # Keep Qt's live geometry proportional between integer pixel updates.
            width = min(width, height * ratio)
            height = width / ratio
        with QSignalBlocker(self.roi):
            if self.ratio_locked != (ratio is not None):
                self.configure_handles(ratio is not None)
            self.roi.setPos((box.x, box.y), update=False)
            self.roi.setSize((width, height), update=False)
            self.roi.stateChanged(finish=False)
        self.draw_mask()

    def draw_mask(self):
        path = QPainterPath()
        path.addRect(QRectF(0, 0, *self.image_size))
        box = self.box
        crop = QRectF(box.x, box.y, box.width, box.height)
        keep = QPainterPath()
        keep.addRect(crop)
        self.mask.setPath(path.subtracted(keep))

    def roi_changed(self):
        pos, size = self.roi.pos(), self.roi.size()
        box = CropBox(round(pos.x()), round(pos.y()), round(size.x()), round(size.y()))
        self.box = constrain_box(box, self.image_size)
        self.draw_mask()
        self.changed.emit(self.box)

    def snap_box(self):
        if not self.ratio_locked:
            self.set_box(self.box, None)


class Workbench(QWidget):
    finish_requested = Signal()

    def __init__(self, screen_size, spinbox_type):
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
        self.canvas.changed.connect(self.sync_fields)
        body.addWidget(self.canvas, 3)
        panel = QFrame(objectName="panel")
        side = QVBoxLayout(panel)
        side.setContentsMargins(14, 14, 14, 14)
        side.addWidget(QLabel("裁剪选项", objectName="section"))
        grid = QGridLayout()
        self.inputs = {}
        for row, (key, caption) in enumerate((("width", "宽度 (px)"), ("height", "高度 (px)"),
                                             ("x", "位置 X (px)"), ("y", "位置 Y (px)"))):
            field = spinbox_type()
            field.installEventFilter(self)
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
        self.canvas.clear_image()
        self.message.setText("正在读取图片…")
        self.set_controls(False)

    def load_preview(self, preview, size):
        self.canvas.set_image(preview, size)
        self.ratio = None
        for button in self.presets.values():
            button.setChecked(False)
        self.update_box(CropBox(0, 0, *size))
        self.message.clear()
        self.set_controls(True)

    def choose_ratio(self, name, value, checked):
        for key, button in self.presets.items():
            button.setChecked(key == name and checked)
        if checked and value is None:
            width, height = self.screen_size()
            value = width / height if height else None
        self.ratio = value if checked else None
        self.update_box(self.canvas.box)

    def read_inputs(self, changed):
        self.update_box(CropBox(**{key: field.value() for key, field in self.inputs.items()}),
                        changed == "height")

    def eventFilter(self, watched, event):
        if (watched in self.inputs.values() and event.type() == QEvent.Type.KeyPress
                and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)):
            watched.interpretText()
            return True
        return super().eventFilter(watched, event)

    def update_box(self, box, by_height=False):
        box = constrain_box(box, self.canvas.image_size, self.ratio, by_height)
        self.canvas.set_box(box, self.ratio)
        self.sync_fields(box)

    def sync_fields(self, box):
        width, height = self.canvas.image_size
        for key, field in self.inputs.items():
            with QSignalBlocker(field):
                low, high = {
                    "width": (1, width), "height": (1, height),
                    "x": (0, width - box.width), "y": (0, height - box.height),
                }[key]
                field.setRange(low, high)
                field.setValue(getattr(box, key))
