"""Desktop interface for the local wallpaper rotator."""
import ctypes
import logging
import sys
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from logging.handlers import RotatingFileHandler
from pathlib import Path
from tempfile import TemporaryDirectory

from instance import SingleInstance

vendor = Path(__file__).parent / "vendor"
bundled_runtime = vendor.parent.parent / "runtime"
if vendor.is_dir() and Path(sys.executable).resolve().parent != bundled_runtime.resolve():
    sys.path.insert(0, str(vendor))

from PIL import Image, ImageOps
from PySide6.QtCore import (QAbstractListModel, QByteArray, QEasingCurve, QEvent,
                            QItemSelectionModel, QModelIndex, QPointF, QPropertyAnimation,
                            QRect, QRectF, QSize, Qt, QTimer, QUrl, QVariantAnimation, Signal)
from PySide6.QtGui import (QAction, QColor, QDesktopServices, QIcon, QImage, QPainter, QPainterPath,
                           QPen, QPixmap, QPolygonF)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel, QListView, QListWidget,
    QMainWindow, QMenu, QPushButton, QSizePolicy, QSpinBox,
    QScrollArea, QStackedWidget, QStyle, QStyledItemDelegate, QStyleOptionSpinBox,
    QRubberBand, QSystemTrayIcon, QToolButton, QVBoxLayout, QWidget,
)

from rotation import (DATA, DEFAULTS, DISPLAYS, FORMATS, MODES, SETTINGS, STATE, VARIANTS, VERSION,
                      PreviewChangedError, cached_bitmap, change_imports, configure_dpi,
                      delete_variant, install_bundled_sample, library_origin, load_json, locate_current_bitmap,
                      marked_sources,
                      normalize_display, open_frame, prepare_bitmap, regenerate_variant,
                      remove_selection, rotate_once, save_json,
                      scan_import_folder, scan_library, screen_size)
from messages import show_message
from workbench import Workbench, export_crop, load_crop_source

STYLESHEET = """
QWidget { color: #15253a; font-family: 'Microsoft YaHei UI','Segoe UI'; font-size: 13px; }
QMainWindow, #workspace, QDialog#appMessage { background: #f4f6fa; }
#header, #sidebar, #panel { background: #ffffff; }
#header { border-bottom: 1px solid #e1e7f0; }
#sidebar { border-right: 1px solid #e1e7f0; }
#panel { border: 1px solid #e1e7f0; border-radius: 14px; }
QScrollArea#variantPicker { background: #ffffff; border: 1px solid #cbd7e6; border-radius: 10px; }
QToolButton#variantChoice { background: #f4f6fa; border: 1px solid #d8e1ee; border-radius: 8px; padding: 3px; }
QToolButton#variantChoice:hover, QToolButton#variantChoice:checked { background: #e7effd; border-color: #2764c5; }
QToolButton#variantChoice[empty="true"] { border-style: dashed; color: #51657c; }
QToolButton#trashButton { background: #ffffff; border: 1px solid #d8e1ee; border-radius: 13px; }
QToolButton#trashButton:hover { background: #fdeced; border-color: #e0a3a6; }
#brand { font-size: 17px; font-weight: 700; }
#title { font-size: 29px; font-weight: 700; }
#section { font-size: 15px; font-weight: 600; }
#muted { color: #51657c; }
#status { color: #51657c; padding: 4px 0; }
#preview { background: #e8edf5; border-radius: 9px; color: #51657c; }
QPushButton { padding: 8px 13px; background: #ffffff; border: 1px solid #d8e1ee;
              border-radius: 8px; min-height: 17px; }
QPushButton:hover { background: #edf4fc; border-color: #bdd1ea; }
QPushButton#cropRatio:checked { background: #e7effd; border-color: #2764c5; color: #174da4; }
QPushButton#bulkDelete { background: #f05b5b; border-color: #d84b4b; color: #000000; font-weight: 700; }
QPushButton#bulkDelete:hover { background: #ff7575; }
QPushButton#bulkDelete:disabled { background: #f4b7b7; border-color: #e6a3a3; }
QPushButton:focus, QSpinBox:focus { border-color: #2764c5; }
QPushButton:disabled { background: #eef2f6; color: #65758b; }
QPushButton[accent="true"] { background: #1d5dc2; border-color: #1d5dc2; color: white; }
QPushButton[accent="true"]:hover { background: #174eab; }
QPushButton[accent="true"]:disabled { background: #627d9f; border-color: #627d9f; }
QPushButton[nav="true"] { border-color: transparent; text-align: left; }
QPushButton[nav="true"]:checked { background: #e7effd; color: #174da4; font-weight: 600; }
QPushButton[nav="true"][compact="true"] { text-align: center; padding: 8px 1px; }
QPushButton#settingDropdown { text-align: left; padding: 8px 36px 8px 12px;
                              border-radius: 11px; border-color: #cbd7e6; }
QPushButton#settingDropdown:checked, QPushButton#settingDropdown:focus {
    border-color: #2764c5; background: #f5f8ff;
}
QListWidget#settingChoices { background: white; border: 1px solid #d8e1ee;
                             border-radius: 10px; outline: 0; }
QListWidget#settingChoices::item { padding: 0 12px; border-radius: 7px; }
QListWidget#settingChoices::item:hover { background: #f1f5ff; }
QListWidget#settingChoices::item:selected { background: #e7effd; color: #174da4; }
QSpinBox { min-height: 36px; padding: 1px 36px 1px 12px; background: white;
           border: 1px solid #cbd7e6; border-radius: 11px; }
QSpinBox::up-button, QSpinBox::down-button {
    subcontrol-origin: border; width: 29px; height: 18px;
    margin-right: 1px; background: #eff4fc; border-left: 1px solid #d8e1ee;
}
QSpinBox::up-button { subcontrol-position: top right; margin-top: 1px; border-top-right-radius: 10px; }
QSpinBox::down-button { subcontrol-position: bottom right; margin-bottom: 1px;
                       border-bottom-right-radius: 10px; border-top: 1px solid #d8e1ee; }
QSpinBox::up-button:hover, QSpinBox::down-button:hover { background: #dce9fd; }
QSpinBox::up-button:pressed, QSpinBox::down-button:pressed { background: #c9dcfa; }
QSpinBox::up-arrow, QSpinBox::down-arrow { image: none; width: 0; height: 0; }
QListView { background: transparent; border: 0; outline: 0; }
QScrollBar:vertical { width: 8px; background: transparent; }
QScrollBar::handle:vertical { background: #bccbdd; min-height: 22px; border-radius: 4px; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; }
"""


def label(text, role=None):
    widget = QLabel(text)
    if role:
        widget.setObjectName(role)
    return widget


def button(text, callback, accent=False):
    widget = QPushButton(text)
    widget.setProperty("accent", accent)
    widget.clicked.connect(callback)
    return widget


def layout_for(widget, layout_type, margins=(0, 0, 0, 0), spacing=12):
    layout = layout_type(widget)
    layout.setContentsMargins(*margins)
    layout.setSpacing(spacing)
    return layout


ASSETS = Path(__file__).resolve().parents[1] / "assets"
APP_ICON = ASSETS / "wallpaper-rotator.ico"
WORKBENCH_PAGE = 3
ONLINE_PAGE = 4


class SettingsSwitch(QCheckBox):
    def __init__(self, accessible_name):
        super().__init__()
        self.setFixedSize(54, 32)
        self.setAccessibleName(accessible_name)

    def hitButton(self, position):
        return self.rect().contains(position)

    def paintEvent(self, event):
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#34C759" if self.isChecked() else "#D1D1D6"))
            painter.drawRoundedRect(QRectF(2, 2, 50, 28), 14, 14)
            x = 27 if self.isChecked() else 5
            painter.setBrush(QColor(0, 0, 0, 30))
            painter.drawEllipse(QRectF(x, 6, 22, 22))
            painter.setBrush(QColor("#ffffff"))
            painter.drawEllipse(QRectF(x, 5, 22, 22))
            if self.hasFocus():
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(QColor("#2764c5"), 1))
                painter.drawRoundedRect(QRectF(0.5, 0.5, 53, 31), 15, 15)


class DropPanel(QFrame):
    images_dropped = Signal(object, object)

    def __init__(self):
        super().__init__()
        self.setAcceptDrops(True)
        self.setMinimumHeight(96)
        self.setMaximumHeight(170)
        self.setAccessibleName("拖入图片以加入我的壁纸")
        self.setToolTip("拖入图片以加入我的壁纸")
        self.dragging = False
        svg = (ASSETS / "lucide-sticky-note-plus.svg").read_bytes()
        self.gray = QSvgRenderer(QByteArray(svg.replace(b"currentColor", b"#666666")), self)
        self.black = QSvgRenderer(QByteArray(svg.replace(b"currentColor", b"#000000")), self)

    def enterEvent(self, event):
        super().enterEvent(event)
        self.update()

    def leaveEvent(self, event):
        super().leaveEvent(event)
        self.update()

    def paintEvent(self, event):
        active = self.underMouse() or self.dragging
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(QPen(QColor("#93acd3" if active else "#cbd7e6"), 1,
                                Qt.PenStyle.DashLine))
            painter.setBrush(QColor("#edf4fc" if active else "#ffffff"))
            painter.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 13, 13)
            painter.setOpacity(1.0 if active else 0.4)
            bounds = QRectF((self.width() - 34) / 2, (self.height() - 34) / 2, 34, 34)
            (self.black if active else self.gray).render(painter, bounds)

    @staticmethod
    def local_images(mime):
        return [Path(url.toLocalFile()) for url in mime.urls()
                if url.isLocalFile() and Path(url.toLocalFile()).suffix.lower() in FORMATS]

    def dragEnterEvent(self, event):
        mime = event.mimeData()
        if self.isEnabled() and (self.local_images(mime) or mime.hasImage()) and (
                event.possibleActions() & Qt.DropAction.CopyAction):
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()
            self.dragging = True
            self.update()

    def dragLeaveEvent(self, event):
        self.dragging = False
        self.update()

    def dropEvent(self, event):
        self.dragging = False
        self.update()
        mime = event.mimeData()
        paths = self.local_images(mime)
        data = mime.imageData() if not paths and mime.hasImage() else None
        if isinstance(data, QPixmap):
            data = data.toImage()
        if paths or (isinstance(data, QImage) and not data.isNull()):
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()
            self.images_dropped.emit(paths, data)


def import_drop(paths, image, visible_paths):
    grouped = {}
    for path in paths:
        grouped.setdefault(path.parent, []).append(path)
    changed, skipped, unprepared = 0, [], []
    with TemporaryDirectory(prefix="Wallpaper-") as staging:
        if image is not None and not grouped:
            path = Path(staging) / f"{Path(staging).name}.png"
            if not image.save(str(path), "PNG"):
                raise OSError("无法读取拖入的图片")
            grouped[path.parent] = [path]
        for folder, selected in grouped.items():
            count, errors, _, pending = change_imports(folder, selected, ())
            changed += count
            skipped.extend(errors)
            unprepared.extend(pending)
    return changed, skipped, marked_sources(visible_paths), unprepared


def delete_library_selection(originals, variants, visible_paths):
    removed, errors = remove_selection(originals, variants)
    return removed, errors, marked_sources(visible_paths)


def to_image(frame):
    rgb = frame.convert("RGB")
    return QImage(rgb.tobytes(), rgb.width, rgb.height, rgb.width * 3,
                  QImage.Format.Format_RGB888).copy()


def make_thumbnail(path):
    frame = open_frame(path, (640, 420))
    return to_image(ImageOps.fit(frame, (336, 204), Image.Resampling.LANCZOS))


def make_preview(path, applied):
    if not applied:
        return to_image(open_frame(path, (840, 620)))
    with Image.open(path) as image:
        return to_image(ImageOps.contain(image, (840, 620), Image.Resampling.LANCZOS))


def make_wallpaper_preview(path, display, size):
    bitmap = prepare_bitmap(path, display, size)
    return make_preview(bitmap, True), bitmap


def make_variant_choices(path, size):
    choices = []
    for display, suffix in VARIANTS.items():
        bitmap = cached_bitmap(path, display, size)
        if bitmap is None:
            choices.append((display, f"{path.stem}-{suffix}.bmp", None))
            continue
        with Image.open(bitmap) as image:
            thumbnail = ImageOps.contain(image, (340, 140), Image.Resampling.LANCZOS)
            choices.append((display, bitmap.name, to_image(thumbnail)))
    return choices


def paint_triangle(painter, center, upwards=False, color="#3e5d87"):
    x, y = center.x(), center.y()
    direction = -1 if upwards else 1
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(color))
    painter.drawPolygon(QPolygonF([
        QPointF(x - 4.5, y - 2.5 * direction),
        QPointF(x + 4.5, y - 2.5 * direction),
        QPointF(x, y + 3.5 * direction),
    ]))


class DropdownButton(QPushButton):
    def paintEvent(self, event):
        super().paintEvent(event)
        with QPainter(self) as painter:
            paint_triangle(painter, QPointF(self.width() - 18, self.height() / 2), self.isChecked())


class SettingsDropdown(QWidget):
    value_changed = Signal(str)

    def __init__(self, title, choices, value):
        super().__init__()
        self.value = value if value in choices else choices[0]
        layout = layout_for(self, QVBoxLayout, spacing=4)
        self.trigger = DropdownButton(self.value, objectName="settingDropdown")
        self.trigger.setCheckable(True)
        self.trigger.setAccessibleName(title)
        layout.addWidget(self.trigger)
        self.choices = QListWidget(objectName="settingChoices")
        self.choices.setAccessibleName(f"{title}选项")
        self.choices.addItems(choices)
        for row in range(self.choices.count()):
            self.choices.item(row).setSizeHint(QSize(0, 36))
        self.choices.setMaximumHeight(0)
        self.choices.hide()
        layout.addWidget(self.choices)
        self.animation = QPropertyAnimation(self.choices, b"maximumHeight", self)
        self.animation.setDuration(300)
        self.animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.animation.finished.connect(self.finish_animation)
        self.trigger.toggled.connect(self.expand)
        self.choices.itemClicked.connect(self.select)
        self.choices.itemActivated.connect(self.select)
        self.choices.installEventFilter(self)

    def expand(self, expanded):
        self.animation.stop()
        if expanded:
            self.choices.setCurrentRow(next(
                row for row in range(self.choices.count()) if self.choices.item(row).text() == self.value))
            self.choices.show()
            self.choices.setFocus()
        self.animation.setStartValue(self.choices.maximumHeight())
        self.animation.setEndValue(self.choices.count() * 36 + 2 if expanded else 0)
        self.animation.start()

    def finish_animation(self):
        if not self.trigger.isChecked():
            self.choices.hide()

    def select(self, item):
        value = item.text()
        if value != self.value:
            self.value = value
            self.trigger.setText(value)
            self.value_changed.emit(value)
        self.trigger.setChecked(False)
        self.trigger.setFocus()

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Escape:
            self.trigger.setChecked(False)
            self.trigger.setFocus()
            return True
        return super().eventFilter(watched, event)


class IntervalSpinBox(QSpinBox):
    def paintEvent(self, event):
        super().paintEvent(event)
        option = QStyleOptionSpinBox()
        self.initStyleOption(option)
        bounds = QStyle.ComplexControl.CC_SpinBox
        with QPainter(self) as painter:
            for subcontrol, upwards, available in (
                (QStyle.SubControl.SC_SpinBoxUp, True, self.value() < self.maximum()),
                (QStyle.SubControl.SC_SpinBoxDown, False, self.value() > self.minimum()),
            ):
                rect = self.style().subControlRect(bounds, option, subcontrol, self)
                color = "#3e5d87" if self.isEnabled() and available else "#a5b2c3"
                paint_triangle(painter, QRectF(rect).center(), upwards, color)


class GalleryModel(QAbstractListModel):
    PathRole = Qt.ItemDataRole.UserRole + 1
    ActiveRole = Qt.ItemDataRole.UserRole + 2

    def __init__(self, window, is_source=False):
        super().__init__(window)
        self.window = window
        self.is_source = is_source
        self.paths = []
        self.rows = {}

    def replace(self, paths):
        self.beginResetModel()
        self.paths = paths
        self.rows = {path: row for row, path in enumerate(paths)}
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.paths)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        path = self.paths[index.row()]
        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.ToolTipRole):
            return path.name
        if role == self.PathRole:
            return path
        if role == self.ActiveRole:
            if self.is_source:
                return path in self.window.starred_sources
            return path == self.window.current_path()
        return None

    def refresh_path(self, path):
        if path in self.rows:
            index = self.index(self.rows[path])
            self.dataChanged.emit(index, index, [])


def star_rect(rect):
    return QRectF(rect.right() - 43, rect.top() + 14, 28, 28)


def trash_rect(rect):
    return QRectF(rect.left() + 15, rect.bottom() - 70, 28, 28)


class CardDelegate(QStyledItemDelegate):
    def __init__(self, window, view):
        super().__init__(view)
        self.window = window
        self.view = view

    def sizeHint(self, option, index):
        return self.view.gridSize()

    def paint(self, painter, option, index):
        path = index.data(GalleryModel.PathRole)
        active = index.data(GalleryModel.ActiveRole)
        selected = bool(option.state & QStyle.StateFlag.State_Selected) or (
            not self.view.stars and self.window.picker_open and path == self.window.picker_source
        )
        rect = QRectF(option.rect.adjusted(4, 4, -4, -4))
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor("#2866ce" if selected else "#dae3ef"), 2 if selected else 1))
        painter.setBrush(QColor("#ffffff"))
        painter.drawRoundedRect(rect, 10, 10)

        cover = rect.adjusted(6, 6, -6, -34)
        mask = QPainterPath()
        mask.addRoundedRect(cover, 6, 6)
        painter.save()
        painter.setClipPath(mask)
        painter.fillRect(cover, QColor("#e8edf5"))
        pixmap = self.window.thumbnail(path)
        if pixmap:
            painter.drawPixmap(cover.toRect(), pixmap, pixmap.rect())
        painter.restore()

        caption = rect.adjusted(9, rect.height() - 30, -9, -3)
        painter.setPen(QColor("#15253a"))
        alignment = (Qt.AlignmentFlag.AlignVCenter if self.view.stars
                     else Qt.AlignmentFlag.AlignCenter)
        painter.drawText(caption, alignment,
                         option.fontMetrics.elidedText(path.name, Qt.TextElideMode.ElideMiddle,
                                                       int(caption.width())))
        if self.view.stars:
            circle = star_rect(option.rect)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#fff0f0" if active else "#ffffff"))
            painter.drawEllipse(circle)
            painter.setPen(QColor("#E53935" if active else "#52657f"))
            font = painter.font()
            font.setPixelSize(18)
            painter.setFont(font)
            painter.drawText(circle, Qt.AlignmentFlag.AlignCenter, "♥" if active else "♡")
        if not self.view.stars and path != self.window.bundled_sample:
            circle = trash_rect(option.rect)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#ffffff"))
            painter.drawEllipse(circle)
            self.window.trash_icon.paint(painter, circle.adjusted(6, 6, -6, -6).toRect())
        if active and not self.view.stars:
            pill = QRectF(cover.left() + 5, cover.top() + 5, 66, 23)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#174da4"))
            painter.drawRoundedRect(pill, 6, 6)
            painter.setPen(QColor("#ffffff"))
            painter.drawText(pill, Qt.AlignmentFlag.AlignCenter, "正在使用")
        painter.restore()


class GalleryView(QListView):
    star_clicked = Signal(object)
    trash_clicked = Signal(object)
    box_changed = Signal(QRect)
    box_finished = Signal()

    def __init__(self, stars=False):
        super().__init__()
        self.stars = stars
        self.press_origin = None
        self.action_path = None
        self.box = QRubberBand(QRubberBand.Shape.Rectangle, self.viewport())
        self.setSelectionMode(QListView.SelectionMode.ExtendedSelection)
        self.setDragEnabled(False)

    def action_index(self, event):
        index = self.indexAt(event.position().toPoint())
        bounds = star_rect if self.stars else trash_rect
        if (event.button() == Qt.MouseButton.LeftButton and index.isValid()
                and bounds(self.visualRect(index)).contains(event.position())):
            if not self.stars and index.data(GalleryModel.PathRole) == self.model().window.bundled_sample:
                return QModelIndex()
            return index
        return QModelIndex()

    def mousePressEvent(self, event):
        index = self.action_index(event)
        if index.isValid():
            self.action_path = index.data(GalleryModel.PathRole)
            event.accept()
            return
        if event.button() == Qt.MouseButton.LeftButton:
            self.press_origin = event.position().toPoint()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.press_origin is not None and event.buttons() & Qt.MouseButton.LeftButton:
            point = event.position().toPoint()
            if self.box.isVisible() or (point - self.press_origin).manhattanLength() >= QApplication.startDragDistance():
                rect = QRect(self.press_origin, point).normalized()
                self.box.setGeometry(rect)
                self.box.show()
                self.setSelection(rect, QItemSelectionModel.SelectionFlag.ClearAndSelect)
                self.box_changed.emit(rect)
                event.accept()
                return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self.press_origin = None
        if self.box.isVisible():
            self.box.hide()
            self.box_finished.emit()
            event.accept()
            return
        if self.action_path is not None:
            index = self.action_index(event)
            path = self.action_path
            self.action_path = None
            if index.isValid() and index.data(GalleryModel.PathRole) == path:
                (self.star_clicked if self.stars else self.trash_clicked).emit(path)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event):
        if self.action_index(event).isValid():
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        width = self.viewport().width()
        columns = max(1, width // 165) if self.stars else 3
        card_width = max(1, (width - 12) // columns)
        self.setGridSize(QSize(card_width, round(card_width * .61) + 38))


class VariantCard(QToolButton):
    def __init__(self, trash_icon, name):
        super().__init__(objectName="variantChoice")
        self.setCheckable(True)
        self.trash = QToolButton(self, objectName="trashButton")
        self.trash.setFixedSize(26, 26)
        self.trash.setIcon(trash_icon)
        self.trash.setIconSize(QSize(15, 15))
        self.trash.setToolTip(f"删除 {name}")
        self.trash.setAccessibleName(f"删除 {name}")

    def position_trash(self):
        icon = self.iconSize()
        self.trash.move(max(5, (self.width() - icon.width()) // 2 + 5),
                        max(5, icon.height() - self.trash.height() + 1))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.position_trash()


class Window(QMainWindow):
    completed = Signal(str, object, object)

    def __init__(self):
        super().__init__()
        stored = load_json(SETTINGS, {})
        if "display" in stored and stored["display"] not in DISPLAYS:
            del stored["display"]
            try:
                save_json(SETTINGS, stored)
            except OSError:
                logging.exception("无法删除旧显示设置")
        self.settings = DEFAULTS | stored
        self.settings.pop("folder", None)
        self.settings["display"] = normalize_display(self.settings["display"])
        self.current = load_json(STATE, {}).get("current")
        self.selected = None
        self.selected_display = None
        self.selected_variants = set()
        self.deleting = False
        self.generating_variant = None
        self.workbench_token = 0
        self.workbench_saving = False
        self.workbench_target = None
        self.bundled_sample = None
        self.picker_source = None
        self.picker_token = 0
        self.picker_open = False
        self.picker_progress = 0.0
        self.pending = False
        self.importing = False
        self.source_loading = False
        self.source_scan = 0
        self.source_preview = 0
        self.starred_sources = set()
        self.closing = False
        self.deadline = None
        self.preview_token = 0
        self.preview_pixmap = None
        self.preview_request = None
        self.preview_bitmap = None
        self.cache = OrderedDict()
        self.inflight = set()
        self.rotation_worker = ThreadPoolExecutor(max_workers=1)
        self.image_worker = ThreadPoolExecutor(max_workers=2)
        self.completed.connect(self.on_completed, Qt.ConnectionType.QueuedConnection)
        self.setWindowTitle(f"壁纸轮换器 {VERSION}")
        self.setWindowIcon(QIcon(str(APP_ICON)))
        self.trash_icon = QIcon(str(ASSETS / "lucide-trash.svg"))
        self.resize(1120, 750)
        self.setMinimumSize(760, 535)
        self.build()
        QApplication.instance().installEventFilter(self)
        self.init_tray()
        self.thumbnail_retry = QTimer(self, interval=40, singleShot=True)
        self.thumbnail_retry.timeout.connect(self.gallery.viewport().update)
        self.thumbnail_retry.timeout.connect(self.source_gallery.viewport().update)
        self.clock = QTimer(self, interval=250)
        self.clock.timeout.connect(self.tick)
        try:
            self.bundled_sample = install_bundled_sample()
        except (OSError, ValueError) as error:
            self.report(f"无法加入内置示例壁纸：{error}")
        self.refresh_library()
        self.show_current()
        self.reset_deadline()
        self.clock.start()
        self.tick()
        if self.settings["import_folder"]:
            self.load_sources()

    def build(self):
        central = QWidget()
        self.setCentralWidget(central)
        shell = layout_for(central, QVBoxLayout, spacing=0)

        header = QFrame(objectName="header")
        tools = layout_for(header, QHBoxLayout, (16, 9, 20, 9), 9)
        collapse = button("☰", self.toggle_sidebar)
        collapse.setAccessibleName("展开或收起侧栏")
        collapse.setToolTip("展开或收起侧栏")
        tools.addWidget(collapse)
        tools.addWidget(label("壁纸轮换器", "brand"))
        tools.addStretch()
        self.status = label("", "status")
        tools.addWidget(self.status)
        self.play_button = button("开始", self.toggle_running)
        self.next_button = button("下一张", self.change, accent=True)
        tools.addWidget(self.play_button)
        tools.addWidget(self.next_button)
        shell.addWidget(header)

        body = QWidget(objectName="workspace")
        row = layout_for(body, QHBoxLayout, spacing=0)
        self.sidebar = QFrame(objectName="sidebar")
        self.sidebar_animation = QVariantAnimation(self, duration=300)
        self.sidebar_animation.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self.sidebar_animation.valueChanged.connect(self.sidebar.setFixedWidth)
        nav_layout = layout_for(self.sidebar, QVBoxLayout, (10, 20, 10, 10), 8)
        self.nav = []
        for index, (mark, name) in enumerate(
            (("▦", "我的壁纸"), ("↓", "导入"), ("⚙", "设置"), ("▣", "工作台"), ("◎", "在线壁纸"))
        ):
            if index == 2:
                nav_layout.addStretch()
            item = button(name, lambda checked=False, page=index: self.show_page(page))
            item.setCheckable(True)
            item.setProperty("nav", True)
            item.setAccessibleName(name)
            item.setToolTip(name)
            self.nav.append((item, mark, name))
            if index == WORKBENCH_PAGE:
                nav_layout.insertWidget(1, item)
            elif index == ONLINE_PAGE:
                nav_layout.insertWidget(3, item)
                item.hide()
            else:
                nav_layout.addWidget(item)
        row.addWidget(self.sidebar)
        self.pages = QStackedWidget()
        self.pages.addWidget(self.build_library())
        self.pages.addWidget(self.build_import())
        self.pages.addWidget(self.build_settings())
        self.workbench = Workbench(screen_size, IntervalSpinBox)
        self.workbench.finish_requested.connect(self.finish_workbench)
        self.pages.addWidget(self.workbench)
        self.sync_online_page()
        row.addWidget(self.pages, 1)
        shell.addWidget(body, 1)
        self.notice = label("", "muted")
        self.notice.setContentsMargins(20, 6, 20, 8)
        self.notice.hide()
        shell.addWidget(self.notice)
        self.show_page(0)
        self.update_sidebar()

    def build_library(self):
        page = QWidget()
        outer = layout_for(page, QVBoxLayout, (23, 20, 23, 19), 12)
        heading = QHBoxLayout()
        heading.addWidget(label("我的壁纸", "title"))
        self.count = label("", "muted")
        heading.addWidget(self.count)
        heading.addStretch()
        self.delete_button = button("删除", self.delete_selected)
        self.delete_button.setObjectName("bulkDelete")
        self.delete_button.setEnabled(False)
        heading.addWidget(self.delete_button)
        heading.addWidget(button("刷新", self.refresh_library))
        heading.addWidget(button("导入图片", lambda: self.show_page(1), accent=True))
        outer.addLayout(heading)

        self.library_content = QHBoxLayout()
        self.library_content.setSpacing(14)
        self.model = GalleryModel(self)
        self.gallery = self.make_gallery(self.model)
        self.gallery.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.gallery.customContextMenuRequested.connect(self.show_gallery_menu)
        self.gallery.clicked.connect(self.open_picker)
        self.gallery.activated.connect(self.open_picker)
        self.gallery.trash_clicked.connect(lambda path: self.submit_delete([path], []))
        self.gallery.selectionModel().selectionChanged.connect(self.update_delete_button)
        self.gallery.box_changed.connect(self.select_pickers_in_box)
        self.gallery.verticalScrollBar().valueChanged.connect(self.position_picker)
        self.empty = label("壁纸库为空。点击「导入图片」选择要加入的图片。", "muted")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.gallery_stack = QStackedWidget()
        self.gallery_stack.addWidget(self.gallery)
        self.gallery_stack.addWidget(self.empty)
        self.gallery_stack.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
        self.library_content.addWidget(self.gallery_stack, 2)

        right = QWidget()
        right.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
        right_layout = layout_for(right, QVBoxLayout, spacing=12)
        self.panel = QFrame(objectName="panel")
        self.panel.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        detail = layout_for(self.panel, QVBoxLayout, (14, 14, 14, 14), 10)
        self.detail_title = label("当前壁纸", "section")
        detail.addWidget(self.detail_title)
        self.preview = label("尚未应用壁纸", "preview")
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setMinimumHeight(146)
        self.preview.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        detail.addWidget(self.preview)
        self.filename = label("", "section")
        self.filename.setWordWrap(True)
        detail.addWidget(self.filename)
        self.current_label = label("", "muted")
        self.current_label.setWordWrap(True)
        detail.addWidget(self.current_label)
        self.apply_button = button("设为壁纸", self.apply_selection, accent=True)
        detail.addWidget(self.apply_button)
        detail.addWidget(button("查看当前壁纸", self.show_current))
        self.workbench_button = button("加入到工作台", self.add_to_workbench)
        self.workbench_button.setEnabled(False)
        detail.addWidget(self.workbench_button)
        right_layout.addWidget(self.panel)
        self.drop_panel = DropPanel()
        self.drop_panel.images_dropped.connect(self.drop_import)
        right_layout.addWidget(self.drop_panel, 1)
        right_layout.addStretch()
        self.library_content.addWidget(right, 1)
        outer.addLayout(self.library_content, 1)
        self.picker = QScrollArea(self.centralWidget())
        self.picker.setObjectName("variantPicker")
        self.picker.setWidgetResizable(True)
        self.picker.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.picker.hide()
        self.picker_motion = QVariantAnimation(self, duration=300)
        self.picker_motion.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.picker_motion.valueChanged.connect(self.animate_picker)
        self.picker_motion.finished.connect(self.finish_picker_motion)
        return page

    def make_gallery(self, model):
        view = GalleryView(stars=model.is_source)
        view.setModel(model)
        view.setItemDelegate(CardDelegate(self, view))
        view.setViewMode(QListView.ViewMode.IconMode)
        view.setMovement(QListView.Movement.Static)
        view.setResizeMode(QListView.ResizeMode.Adjust)
        view.setLayoutMode(QListView.LayoutMode.Batched)
        view.setGridSize(QSize(178, 143))
        view.setUniformItemSizes(True)
        view.setVerticalScrollMode(QListView.ScrollMode.ScrollPerPixel)
        return view

    def build_import(self):
        page = QWidget()
        outer = layout_for(page, QVBoxLayout, (23, 20, 23, 19))
        outer.addWidget(label("导入图片", "title"))
        panel = QFrame(objectName="panel")
        fields = layout_for(panel, QVBoxLayout, (20, 18, 20, 18), 12)
        fields.addWidget(label("来源文件夹", "section"))
        folder_row = QHBoxLayout()
        self.import_folder_label = label(self.settings["import_folder"] or "尚未选择文件夹", "muted")
        self.import_folder_label.setWordWrap(True)
        folder_row.addWidget(self.import_folder_label, 1)
        self.import_folder_button = button("选择文件夹", self.choose_import_folder)
        folder_row.addWidget(self.import_folder_button)
        fields.addLayout(folder_row)
        self.import_button = button("加入壁纸库", self.add_selection, accent=True)
        self.import_button.setEnabled(False)
        actions = QHBoxLayout()
        actions.setSpacing(12)
        actions.addWidget(self.import_button, alignment=Qt.AlignmentFlag.AlignVCenter)
        hint = label("Ctrl 可多选，双击查看大图，点击爱心可加入或移出壁纸库。", "muted")
        hint.setWordWrap(True)
        actions.addWidget(hint, 1, Qt.AlignmentFlag.AlignVCenter)
        fields.addLayout(actions)
        outer.addWidget(panel)
        self.source_model = GalleryModel(self, is_source=True)
        self.source_gallery = self.make_gallery(self.source_model)
        self.source_gallery.setSelectionMode(QListView.SelectionMode.ExtendedSelection)
        self.source_gallery.selectionModel().selectionChanged.connect(self.update_import_button)
        self.source_gallery.star_clicked.connect(self.toggle_source)
        self.source_gallery.doubleClicked.connect(self.show_source_preview)
        self.source_empty = label("选择文件夹后，图片会显示在这里。", "muted")
        self.source_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.source_stack = QStackedWidget()
        self.source_stack.addWidget(self.source_empty)
        self.source_stack.addWidget(self.source_gallery)
        outer.addWidget(self.source_stack, 1)
        self.source_dialog = QDialog(self)
        dialog_layout = layout_for(self.source_dialog, QVBoxLayout, (12, 12, 12, 12))
        self.source_picture = label("")
        self.source_picture.setAlignment(Qt.AlignmentFlag.AlignCenter)
        dialog_layout.addWidget(self.source_picture)
        return page

    def build_settings(self):
        page = QWidget()
        outer = layout_for(page, QVBoxLayout, (23, 20, 23, 19))
        outer.addWidget(label("设置", "title"))
        scroll = QScrollArea()
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.viewport().setObjectName("workspace")
        form = QWidget(objectName="workspace")
        form_layout = layout_for(form, QVBoxLayout)
        panel = QFrame(objectName="panel")
        panel.setMaximumWidth(560)
        fields = layout_for(panel, QVBoxLayout, (20, 18, 20, 18), 9)
        for title, key, choices in (("轮换方式", "mode", MODES),
                                    ("默认显示方式", "display", DISPLAYS)):
            fields.addSpacing(7)
            fields.addWidget(label(title, "section"))
            dropdown = SettingsDropdown(title, choices, self.settings[key])
            dropdown.value_changed.connect(lambda value, option=key: self.set_option(option, value))
            fields.addWidget(dropdown)
        fields.addSpacing(7)
        fields.addWidget(label("轮换间隔", "section"))
        interval = IntervalSpinBox()
        interval.setAccessibleName("轮换间隔")
        interval.setRange(1, 1440)
        interval.setSuffix(" 分钟")
        interval.setValue(self.settings["minutes"])
        interval.setKeyboardTracking(False)
        interval.valueChanged.connect(lambda value: self.set_option("minutes", value))
        fields.addWidget(interval)
        hint = label("默认显示方式用于轮换。手动应用时可在壁纸库选择 A 或 B。", "muted")
        hint.setWordWrap(True)
        fields.addWidget(hint)
        online_row = QHBoxLayout()
        online_row.addWidget(label("在线壁纸", "section"))
        online_row.addStretch()
        self.online_switch = SettingsSwitch("启用在线壁纸")
        self.online_switch.setChecked(bool(self.settings["online_enabled"]))
        self.online_switch.toggled.connect(self.set_online_enabled)
        online_row.addWidget(self.online_switch)
        fields.addLayout(online_row)
        fields.addSpacing(7)
        fields.addWidget(label("点击关闭按钮时", "section"))
        close_choices = ("收进系统托盘", "直接退出")
        close_behavior = SettingsDropdown("关闭按钮行为", close_choices,
                                          close_choices[not self.settings["close_to_tray"]])
        close_behavior.value_changed.connect(
            lambda value: self.set_option("close_to_tray", value == close_choices[0]))
        fields.addWidget(close_behavior)
        form_layout.addWidget(panel)
        form_layout.addStretch()
        scroll.setWidget(form)
        outer.addWidget(scroll)
        return page

    def init_tray(self):
        self.tray = QSystemTrayIcon(self.windowIcon(), self)
        self.tray.setToolTip(f"壁纸轮换器 {VERSION}")
        self.tray_menu = QMenu(self)
        for title, callback in (("打开窗口", self.restore_window), ("下一张", self.change),
                                ("暂停 / 恢复", self.toggle_running), ("退出", self.request_exit)):
            action = QAction(title, self.tray_menu)
            action.triggered.connect(callback)
            self.tray_menu.addAction(action)
        self.tray.setContextMenu(self.tray_menu)
        self.tray.activated.connect(self.tray_activated)
        if self.tray.isSystemTrayAvailable():
            self.tray.show()
        else:
            self.report("系统托盘当前不可用，关闭窗口会最小化到任务栏。")

    def tray_activated(self, reason):
        if reason in (QSystemTrayIcon.ActivationReason.Trigger,
                      QSystemTrayIcon.ActivationReason.DoubleClick):
            self.restore_window()

    def restore_window(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def closeEvent(self, event):
        if self.closing:
            event.accept()
            return
        event.ignore()
        self.source_dialog.hide()
        if not self.settings["close_to_tray"]:
            QTimer.singleShot(0, self.request_exit)
        elif self.tray.isVisible():
            self.hide()
        else:
            self.showMinimized()

    def request_exit(self):
        self.closing = True
        if not self.pending and not self.importing and not self.deleting:
            self.finish_exit()

    def finish_exit(self):
        if self.workbench_saving:
            return
        self.clock.stop()
        self.tray.hide()
        self.rotation_worker.shutdown(wait=False, cancel_futures=True)
        self.image_worker.shutdown(wait=False, cancel_futures=True)
        QApplication.instance().quit()

    def show_page(self, page):
        if page != 0:
            self.close_picker(immediate=True)
        self.pages.setCurrentIndex(page)
        for index, (item, _, _) in enumerate(self.nav):
            item.setChecked(index == page)

    def sync_online_page(self):
        enabled = self.settings["online_enabled"]
        if enabled and self.pages.count() == ONLINE_PAGE:
            from online_wallpapers import build_page

            self.pages.addWidget(build_page())
        if not enabled and self.pages.count() > ONLINE_PAGE:
            if self.pages.currentIndex() == ONLINE_PAGE:
                self.show_page(0)
            page = self.pages.widget(ONLINE_PAGE)
            self.pages.removeWidget(page)
            page.deleteLater()
        self.nav[ONLINE_PAGE][0].setVisible(enabled)

    def set_online_enabled(self, enabled):
        self.set_option("online_enabled", enabled)
        self.sync_online_page()

    def update_sidebar(self, animated=False):
        collapsed = self.settings["collapsed"]
        width = 62 if collapsed else 158
        self.sidebar_animation.stop()
        if animated:
            self.sidebar_animation.setStartValue(self.sidebar.width())
            self.sidebar_animation.setEndValue(width)
            self.sidebar_animation.start()
        else:
            self.sidebar.setFixedWidth(width)
        for item, mark, name in self.nav:
            item.setProperty("compact", collapsed)
            item.setText(mark if collapsed else f"{mark}   {name}")
            item.style().unpolish(item)
            item.style().polish(item)

    def toggle_sidebar(self):
        self.set_option("collapsed", not self.settings["collapsed"])
        self.update_sidebar(animated=True)

    def report(self, message):
        self.notice.setText(message.splitlines()[0])
        self.notice.setToolTip(message)
        self.notice.setVisible(bool(message))
        logging.info("%s", message)

    def set_option(self, key, value):
        self.settings[key] = value
        try:
            save_json(SETTINGS, self.settings)
        except OSError as error:
            self.report(f"设置未保存：{error}")
        if key in ("running", "minutes"):
            self.reset_deadline()
        if key == "display":
            self.request_selected_preview()

    def choose_import_folder(self):
        if self.importing or self.closing:
            return
        folder = QFileDialog.getExistingDirectory(
            self, "选择图片来源文件夹", self.settings["import_folder"])
        if folder:
            self.set_option("import_folder", folder)
            self.import_folder_label.setText(folder)
            self.load_sources()

    def load_sources(self):
        self.source_scan += 1
        self.source_loading = True
        self.starred_sources.clear()
        self.source_model.replace([])
        self.source_empty.setText("正在读取图片…")
        self.source_stack.setCurrentIndex(0)
        self.update_import_button()
        self.submit(self.image_worker, "source_scan", self.source_scan,
                    scan_import_folder, self.settings["import_folder"])

    def update_import_button(self, *_):
        selected = self.source_gallery.selectedIndexes()
        self.import_button.setEnabled(
            not self.importing and not self.source_loading
            and any(index.data(GalleryModel.PathRole) not in self.starred_sources
                    for index in selected))

    def add_selection(self):
        paths = [index.data(GalleryModel.PathRole) for index in self.source_gallery.selectedIndexes()]
        self.submit_import([path for path in paths if path not in self.starred_sources])

    def toggle_source(self, path):
        self.submit_import([path], remove=path in self.starred_sources)

    def submit_import(self, paths, remove=False):
        if self.importing or self.source_loading or self.closing or not paths:
            return
        self.importing = True
        self.drop_panel.setEnabled(False)
        self.import_folder_button.setEnabled(False)
        self.update_import_button()
        self.report("正在移出壁纸库…" if remove else "正在导入并生成壁纸成品…")
        self.submit(self.rotation_worker, "import", remove, change_imports,
                    self.settings["import_folder"], paths, self.source_model.paths, remove)

    def drop_import(self, paths, image):
        if self.importing or self.closing or self.deleting:
            return
        self.importing = True
        self.drop_panel.setEnabled(False)
        self.import_folder_button.setEnabled(False)
        self.update_import_button()
        self.report("正在导入并生成壁纸成品…")
        self.submit(self.rotation_worker, "import", False, import_drop,
                    paths, image, self.source_model.paths)

    def show_source_preview(self, index):
        if not index.isValid() or self.closing:
            return
        path = index.data(GalleryModel.PathRole)
        self.source_preview += 1
        self.source_dialog.setWindowTitle(path.name)
        self.source_picture.setText("正在读取图片…")
        self.source_dialog.resize(400, 280)
        self.source_dialog.show()
        self.submit(self.image_worker, "source_preview", self.source_preview, make_preview, path, False)

    def refresh_library(self):
        self.close_picker()
        self.selected_variants.clear()
        try:
            paths = scan_library()
        except OSError as error:
            self.report(f"无法读取目录：{error}")
            paths = []
        self.cache.clear()
        self.model.replace(paths)
        self.gallery_stack.setCurrentIndex(0 if paths else 1)
        self.count.setText(f"{len(paths)} 张")
        self.show_current()
        self.update_delete_button()
        if not self.pending and (self.deadline is None or not paths):
            self.reset_deadline()

    def current_path(self):
        return Path(self.current["original"]) if self.current else None

    def show_current(self):
        if not self.picker_open:
            self.gallery.setCurrentIndex(QModelIndex())
        self.selected = None
        self.selected_display = None
        self.preview_request = None
        self.preview_bitmap = None
        path = self.current_path()
        self.workbench_target = path
        self.workbench_button.setEnabled(path in self.model.rows)
        self.detail_title.setText("当前壁纸")
        self.filename.setText(path.name if path else "")
        self.current_label.setText("已应用到桌面" if path else "选择一张图片进行预览。")
        self.apply_button.setEnabled(False)
        bitmap = Path(self.current["bitmap"]) if path else None
        if bitmap:
            bitmap = locate_current_bitmap(path, bitmap)
        if bitmap and bitmap.is_file():
            self.begin_preview("preview", self.image_worker, make_preview, bitmap, True)
        else:
            self.preview_token += 1
            self.preview_pixmap = None
            self.preview.clear()
            self.preview.setText("尚未应用壁纸" if not path else "预览缓存不可用")

    def show_gallery_menu(self, pos):
        index = self.gallery.indexAt(pos)
        if index.isValid():
            self.show_source_menu(index.data(GalleryModel.PathRole),
                                  self.gallery.viewport().mapToGlobal(pos))

    def show_source_menu(self, library_path, position):
        source = library_origin(library_path)
        menu = QMenu(self)
        label = "打开源文件所在的文件夹"
        action = menu.addAction(label if source else f"{label}（来源不可用）")
        action.setEnabled(source is not None)
        chosen = menu.exec(position)
        menu.deleteLater()
        if source is None or chosen != action:
            return
        directory = source.parent
        if not directory.is_dir() or not QDesktopServices.openUrl(QUrl.fromLocalFile(str(directory))):
            show_message(self, "无法打开源文件夹", "源文件夹已移动或无法访问。",
                         details=str(directory))

    def open_picker(self, index):
        if not index.isValid() or self.closing:
            return
        source = index.data(GalleryModel.PathRole)
        self.workbench_target = source
        self.workbench_button.setEnabled(True)
        if not QApplication.keyboardModifiers() & Qt.KeyboardModifier.ControlModifier:
            self.selected_variants.clear()
            self.update_delete_button()
        if self.picker_open and self.picker_source == source:
            self.close_picker()
            return
        if self.selected != source:
            self.selected = None
            self.selected_display = None
            self.preview_request = None
            self.preview_bitmap = None
            self.preview_pixmap = None
            self.preview_token += 1
            self.detail_title.setText("壁纸效果预览")
            self.filename.setText(source.name)
            self.current_label.clear()
            self.preview.clear()
            self.preview.setText("选择 A 或 B 查看效果")
            self.apply_button.setEnabled(False)
        self.picker_source = source
        self.gallery.setCurrentIndex(index)
        self.picker_open = True
        rect = self.gallery.visualRect(index)
        anchor = self.gallery.viewport().mapTo(self.centralWidget(), rect.bottomLeft())
        if self.centralWidget().height() - anchor.y() < 165:
            self.gallery.setViewportMargins(0, 0, 0, 170)
            self.gallery.scrollTo(index, QListView.ScrollHint.PositionAtTop)
        self.load_picker()
        self.picker.show()
        self.picker.raise_()
        self.move_picker_to(1.0)

    def load_picker(self):
        self.picker_token += 1
        self.build_picker([])
        self.submit(self.rotation_worker, "picker", self.picker_token,
                    make_variant_choices, self.picker_source, screen_size())

    def build_picker(self, choices):
        content = QWidget()
        layout = layout_for(content, QVBoxLayout, (5, 5, 5, 5), 5)
        if not choices:
            choices = [(display, f"{self.picker_source.stem}-{suffix}.bmp", None)
                       for display, suffix in VARIANTS.items()]
        for display, name, image in choices:
            choice = VariantCard(self.trash_icon, name)
            choice.setProperty("wallpaperDisplay", display)
            choice.setProperty("empty", image is None)
            choice.setChecked((self.picker_source, display) in self.selected_variants)
            choice.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            choice.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            width = max(35, self.picker.width() - 34)
            choice.setIconSize(QSize(width, max(28, min(120, width * 9 // 16))))
            title = f"{VARIANTS[display]} · {display.split(' + ')[-1]}"
            choice.setToolTip(name)
            source = self.picker_source
            if image is None:
                choice.setCheckable(False)
                choice.setText(f"{title}\n点击生成")
                choice.trash.hide()
                choice.clicked.connect(lambda checked=False, path=source, value=display:
                                       self.generate_variant(path, value))
            else:
                choice.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
                choice.customContextMenuRequested.connect(
                    lambda pos, card=choice, path=source:
                        self.show_source_menu(path, card.mapToGlobal(pos)))
                choice.setIcon(QIcon(QPixmap.fromImage(image)))
                choice.setText(title)
                choice.clicked.connect(lambda checked, value=display, caption=name:
                                       self.select_variant(value, caption, checked))
            layout.addWidget(choice)
            choice.trash.clicked.connect(lambda checked=False, path=source, value=display:
                                         self.remove_variant(path, value))
        self.picker.setWidget(content)
        self.position_picker()

    def select_variant(self, display, name, checked=True):
        if not QApplication.keyboardModifiers() & Qt.KeyboardModifier.ControlModifier:
            self.gallery.clearSelection()
        selection = (self.picker_source, display)
        if checked:
            self.selected_variants.add(selection)
        else:
            self.selected_variants.discard(selection)
        self.update_delete_button()
        self.selected = self.picker_source
        self.selected_display = display
        self.detail_title.setText("壁纸效果预览")
        self.filename.setText(name)
        self.current_label.setText("正在使用" if self.selected == self.current_path() and
                                   self.current["display"] == display
                                   else "预览不会更改桌面壁纸。")
        self.request_selected_preview()

    def add_to_workbench(self):
        source = self.workbench_target
        if source not in self.model.rows or self.workbench_saving:
            return
        self.workbench_token += 1
        self.workbench.start_loading(source, library_origin(source))
        self.show_page(WORKBENCH_PAGE)
        self.submit(self.image_worker, "workbench_load", self.workbench_token,
                    load_crop_source, source)

    def finish_workbench(self):
        source = self.workbench.source
        if source is None or self.workbench_saving or not source.is_file():
            return
        origin = self.workbench.origin
        if origin and origin.parent.is_dir():
            directory = origin.parent
        else:
            folder = QFileDialog.getExistingDirectory(self, "选择裁剪结果保存目录")
            if not folder:
                return
            directory = Path(folder)
        self.workbench_saving = True
        self.workbench.set_controls(False)
        self.workbench.message.setText("正在保存…")
        self.submit(self.rotation_worker, "workbench_export", self.workbench_token,
                    export_crop, source, self.workbench.canvas.box,
                    origin.name if origin else source.name, directory)

    def remove_variant(self, source, display):
        if self.deleting or self.closing:
            return
        variant = VARIANTS[display]
        if not show_message(self, "删除成品壁纸", f"删除「{source.name}」的成品 {variant}？",
                            confirm_delete=True):
            return
        self.deleting = True
        self.update_delete_button()
        self.apply_button.setEnabled(False)
        self.submit(self.rotation_worker, "variant_delete", (source, display),
                    delete_variant, source, display)

    def generate_variant(self, source, display):
        if self.generating_variant is not None or self.deleting or self.closing:
            return
        self.generating_variant = (source, display)
        self.report(f"正在生成成品 {VARIANTS[display]}…")
        self.submit(self.rotation_worker, "variant_generate", self.generating_variant,
                    regenerate_variant, source, display, screen_size())

    def update_delete_button(self, *_):
        self.delete_button.setEnabled(
            not self.deleting and not self.importing
            and (any(index.data(GalleryModel.PathRole) != self.bundled_sample
                     for index in self.gallery.selectedIndexes()) or bool(self.selected_variants))
        )

    def select_pickers_in_box(self, rect):
        if self.picker_open:
            corner = self.gallery.viewport().mapToGlobal(rect.topLeft())
            bounds = QRect(corner, rect.size()).normalized()
            visible = QRect(self.picker.viewport().mapToGlobal(self.picker.viewport().rect().topLeft()),
                            self.picker.viewport().size())
            modes = set()
            for card in self.picker.widget().findChildren(VariantCard):
                if card.property("empty"):
                    continue
                target = QRect(card.mapToGlobal(card.rect().topLeft()), card.size()).intersected(visible)
                selected = bounds.intersects(target)
                card.setChecked(selected)
                if selected:
                    modes.add((self.picker_source, card.property("wallpaperDisplay")))
            self.selected_variants = modes
        else:
            self.selected_variants.clear()
        self.update_delete_button()

    def delete_selected(self):
        originals = [index.data(GalleryModel.PathRole) for index in self.gallery.selectedIndexes()]
        self.submit_delete(originals, list(self.selected_variants))

    def submit_delete(self, originals, variants):
        originals = [path for path in originals if path != self.bundled_sample]
        if self.deleting or self.closing or self.importing or not (originals or variants):
            return
        original_set = set(originals)
        variant_set = {(source, display) for source, display in variants if source not in original_set}
        if not show_message(self, "删除所选壁纸",
                            f"将移出 {len(original_set)} 张库内原图及其成品，"
                            f"另删除 {len(variant_set)} 张单独选中的成品。源文件会保留。",
                            confirm_delete=True):
            return
        self.deleting = True
        self.update_delete_button()
        self.apply_button.setEnabled(False)
        self.submit(self.rotation_worker, "bulk_delete", None, delete_library_selection,
                    originals, variants, self.source_model.paths)

    def position_picker(self, *_):
        if not self.picker_source:
            return
        row = self.model.rows.get(self.picker_source)
        if row is None:
            return
        rect = self.gallery.visualRect(self.model.index(row))
        anchor = self.gallery.viewport().mapTo(self.centralWidget(), rect.bottomLeft())
        width = max(1, rect.width() - 8)
        icon_width = max(35, width - 34)
        icon_size = QSize(icon_width, max(28, min(120, icon_width * 9 // 16)))
        for choice in self.picker.widget().findChildren(VariantCard):
            if choice.iconSize() != icon_size:
                choice.setIconSize(icon_size)
                choice.position_trash()
            choice.setMinimumHeight(icon_size.height() + 32)
        height = min(self.picker.widget().sizeHint().height() + 4,
                     max(0, self.centralWidget().height() - anchor.y() - 4))
        self.picker.setGeometry(anchor.x() + 4, anchor.y() + 1,
                                width, round(height * self.picker_progress))

    def animate_picker(self, progress):
        self.picker_progress = progress
        self.position_picker()

    def move_picker_to(self, target):
        self.picker_motion.stop()
        self.picker_motion.setStartValue(self.picker_progress)
        self.picker_motion.setEndValue(target)
        self.picker_motion.start()

    def close_picker(self, immediate=False):
        if immediate:
            self.picker_open = False
            self.picker_motion.stop()
            self.picker_progress = 0.0
            self.picker_token += 1
            self.finish_picker_motion()
            return
        if self.picker_open:
            self.picker_open = False
            self.move_picker_to(0.0)

    def finish_picker_motion(self):
        if not self.picker_open:
            self.picker.hide()
            self.picker_source = None
            self.gallery.setViewportMargins(0, 0, 0, 0)

    def eventFilter(self, watched, event):
        if not getattr(self, "picker_open", False) or not isinstance(watched, QWidget):
            return super().eventFilter(watched, event)
        if watched is self.gallery.viewport() and event.type() == QEvent.Type.MouseButtonRelease:
            if not self.gallery.box.isVisible() and not self.gallery.indexAt(event.position().toPoint()).isValid():
                self.close_picker()
        elif event.type() == QEvent.Type.MouseButtonPress and watched is not self.gallery.viewport():
            inside = any(watched is area or area.isAncestorOf(watched)
                         for area in (self.picker, self.panel))
            if not inside:
                self.close_picker()
        return super().eventFilter(watched, event)

    def request_selected_preview(self, force=False):
        if self.selected is None or self.selected_display is None or self.closing:
            return False
        request = (self.selected, self.selected_display, screen_size())
        if not force and request == self.preview_request:
            return False
        self.preview_request = request
        self.preview_bitmap = None
        self.apply_button.setEnabled(False)
        self.begin_preview("wallpaper_preview", self.rotation_worker,
                           make_wallpaper_preview, *request)
        return True

    def begin_preview(self, kind, worker, function, *args):
        self.preview_token += 1
        self.preview_pixmap = None
        self.preview.clear()
        self.preview.setText("正在读取…")
        self.submit(worker, kind, self.preview_token, function, *args)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "preview"):
            self.paint_preview()
            QTimer.singleShot(0, self.position_picker)

    def paint_preview(self):
        if self.preview_pixmap:
            self.preview.setPixmap(self.preview_pixmap.scaled(
                self.preview.size(), Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation))

    def thumbnail(self, path):
        if path in self.cache:
            self.cache.move_to_end(path)
            return self.cache[path]
        if (not self.deleting and path not in self.inflight
                and self.isVisible() and not self.isMinimized()):
            if len(self.inflight) < 16:
                self.inflight.add(path)
                self.submit(self.image_worker, "thumbnail", path, make_thumbnail, path)
        return None

    def submit(self, executor, kind, key, function, *args):
        future = executor.submit(function, *args)
        future.add_done_callback(lambda completed: self.completed.emit(kind, key, completed))

    def on_completed(self, kind, key, future):
        if kind == "workbench_load":
            if key == self.workbench_token:
                try:
                    self.workbench.load_preview(*future.result())
                except Exception as error:
                    self.workbench.message.setText(str(error))
            return
        if kind == "workbench_export":
            self.workbench_saving = False
            self.workbench.set_controls(True)
            try:
                output = future.result()
                self.workbench.message.setText(f"已保存 {output.name}")
                self.set_option("import_folder", str(output.parent))
                self.import_folder_label.setText(str(output.parent))
                if not self.closing:
                    self.load_sources()
            except PermissionError:
                self.workbench.origin = None
                if not self.closing:
                    show_message(self, "来源目录不可写", "再点「完成」可选择其他目录。")
            except Exception as error:
                self.workbench.message.setText(str(error))
                if not self.closing:
                    show_message(self, "无法保存裁剪结果", str(error) if len(str(error)) <= 120 else
                                 "保存时出错。可以展开详情查看原因。",
                                 details=str(error) if len(str(error)) > 120 else "")
            if self.closing and not self.pending and not self.importing and not self.deleting:
                self.finish_exit()
            return
        if kind == "variant_generate":
            self.generating_variant = None
            try:
                future.result()
                if self.picker_open and self.picker_source == key[0]:
                    self.load_picker()
                self.report(f"已生成成品 {VARIANTS[key[1]]}")
            except Exception as error:
                self.report(f"生成成品失败：{error}")
            return
        if kind == "bulk_delete":
            self.deleting = False
            try:
                removed, errors, self.starred_sources = future.result()
                self.refresh_library()
                self.source_gallery.viewport().update()
                self.update_import_button()
                message = f"已删除 {removed} 项"
                if errors:
                    message += f"，{len(errors)} 项失败\n" + "\n".join(errors)
                self.report(message)
            except Exception as error:
                self.report(str(error))
            self.update_delete_button()
            if self.closing and not self.pending and not self.importing:
                self.finish_exit()
            return
        if kind == "picker":
            if key == self.picker_token and self.picker_open:
                try:
                    self.build_picker(future.result())
                except Exception as error:
                    self.build_picker([])
                    self.report(str(error))
            return
        if kind == "variant_delete":
            self.deleting = False
            try:
                future.result()
                self.selected_variants.discard(key)
                if (self.selected, self.selected_display) == key:
                    self.show_current()
                if self.picker_open and self.picker_source == key[0]:
                    self.load_picker()
                self.report(f"已删除成品 {VARIANTS[key[1]]}")
            except Exception as error:
                self.report(str(error))
            self.apply_button.setEnabled(self.preview_bitmap is not None and not self.pending)
            self.update_delete_button()
            if self.closing and not self.pending and not self.importing:
                self.finish_exit()
            return
        if kind == "source_scan":
            if key != self.source_scan:
                return
            self.source_loading = False
            try:
                paths, self.starred_sources = future.result()
                self.source_model.replace(paths)
                self.source_empty.setText("此文件夹没有支持的图片。")
                self.source_stack.setCurrentIndex(int(bool(paths)))
            except Exception as error:
                self.source_empty.setText("无法读取来源文件夹。")
                self.report(str(error))
            self.update_import_button()
            return
        if kind == "source_preview":
            if key == self.source_preview and self.source_dialog.isVisible():
                try:
                    self.source_picture.setPixmap(QPixmap.fromImage(future.result()))
                    self.source_dialog.adjustSize()
                except Exception as error:
                    self.source_picture.setText(f"无法预览：{error}")
            return
        if kind == "import":
            self.importing = False
            self.drop_panel.setEnabled(True)
            self.import_folder_button.setEnabled(True)
            try:
                changed, skipped, self.starred_sources, unprepared = future.result()
                self.refresh_library()
                self.source_gallery.viewport().update()
                summary = f"已移出 {changed} 张图片" if key else f"已导入 {changed} 张图片"
                if skipped:
                    summary += f"，跳过 {len(skipped)} 张"
                if unprepared:
                    summary += f"，{len(unprepared)} 张成品待生成"
                if skipped or unprepared:
                    summary += "\n" + "\n".join(skipped + unprepared)
                self.report(summary)
            except Exception as error:
                self.report(f"更新壁纸库失败：{error}")
            self.update_import_button()
            self.update_delete_button()
            if self.closing and not self.pending and not self.deleting:
                self.finish_exit()
            return
        if kind == "thumbnail":
            self.inflight.discard(key)
            try:
                self.cache[key] = QPixmap.fromImage(future.result())
            except Exception:
                self.cache[key] = None
            while len(self.cache) > 96:
                self.cache.popitem(last=False)
            self.model.refresh_path(key)
            self.source_model.refresh_path(key)
            if self.isVisible() and not self.isMinimized():
                self.thumbnail_retry.start()
            return
        if kind in ("preview", "wallpaper_preview"):
            if key == self.preview_token:
                try:
                    image = future.result()
                    if kind == "wallpaper_preview":
                        image, self.preview_bitmap = image
                    self.preview_pixmap = QPixmap.fromImage(image)
                    self.paint_preview()
                    self.apply_button.setEnabled(
                        self.preview_bitmap is not None and not self.pending and not self.deleting)
                except Exception as error:
                    self.preview.setText("无法预览此图片")
                    self.report(str(error))
            return
        self.pending = False
        self.next_button.setEnabled(True)
        self.apply_button.setEnabled(self.preview_bitmap is not None)
        try:
            old = self.current_path()
            self.current, skipped, warning = future.result()
            self.model.refresh_path(old)
            self.model.refresh_path(self.current_path())
            for skip in skipped:
                logging.info("跳过 %s", skip)
            self.show_current()
            self.report(warning or ("已更换壁纸" + (f"，跳过 {len(skipped)} 张" if skipped else "")))
        except PreviewChangedError as error:
            self.request_selected_preview(force=True)
            self.report(str(error))
        except Exception as error:
            self.report(str(error))
        if self.closing and not self.importing and not self.deleting:
            self.finish_exit()
        else:
            self.reset_deadline()

    def apply_selection(self):
        if self.selected and not self.deleting and not self.request_selected_preview() and self.preview_bitmap:
            self.change(selected=self.selected, preview_bitmap=self.preview_bitmap)

    def change(self, checked=False, selected=None, preview_bitmap=None):
        if self.pending or self.closing:
            return
        if not self.model.paths:
            self.restore_window()
            self.show_page(0)
            self.report("壁纸库为空，请先导入图片。")
            return
        self.pending = True
        self.deadline = None
        self.next_button.setEnabled(False)
        self.apply_button.setEnabled(False)
        settings = self.settings.copy()
        if selected and self.selected_display:
            settings["display"] = self.selected_display
        self.submit(self.rotation_worker, "rotation", None, rotate_once, settings,
                    selected, preview_bitmap)
        self.tick()

    def reset_deadline(self):
        self.deadline = (time.monotonic() + self.settings["minutes"] * 60
                         if self.settings["running"] and self.model.paths else None)

    def toggle_running(self):
        if not self.settings["running"] and not self.model.paths:
            self.restore_window()
            self.show_page(0)
            self.report("壁纸库为空，请先导入图片。")
            return
        self.set_option("running", not self.settings["running"])
        self.tick()

    def tick(self):
        if self.selected and self.isVisible() and self.pages.currentIndex() == 0:
            self.request_selected_preview()
        if not self.pending and self.deadline is not None and self.deadline <= time.monotonic():
            self.change()
        self.play_button.setText("暂停" if self.settings["running"] else "开始")
        if self.pending:
            self.status.setText("正在更换")
        elif self.deadline is not None:
            remaining = max(0, int(self.deadline - time.monotonic()))
            self.status.setText(f"下次切换 {remaining // 60:02d}:{remaining % 60:02d}")
        else:
            self.status.setText("已暂停")


def run_window(instance):
    DATA.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.INFO, handlers=[
        RotatingFileHandler(DATA / "app.log", maxBytes=512_000, backupCount=1, encoding="utf-8")
    ])
    configure_dpi()
    set_app_id = ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID
    set_app_id.argtypes = [ctypes.c_wchar_p]
    set_app_id("WallpaperRotator.Desktop")
    app = QApplication(sys.argv)
    app.setWindowIcon(QIcon(str(APP_ICON)))
    app.setApplicationName("WallpaperRotator")
    app.setApplicationVersion(VERSION)
    app.setQuitOnLastWindowClosed(False)
    app.setStyle("Fusion")
    app.setStyleSheet(STYLESHEET)
    try:
        window = Window()
        activation_timer = QTimer(window, interval=150)

        def restore_if_requested():
            if instance.activation_requested() and not window.closing:
                window.restore_window()

        activation_timer.timeout.connect(restore_if_requested)
        activation_timer.start()
        window.show()
        return app.exec()
    except Exception as error:
        logging.exception("应用启动失败")
        show_message(None, f"壁纸轮换器 {VERSION}", "应用启动失败。", details=str(error))
        return 1


def main():
    with SingleInstance() as instance:
        if not instance.primary:
            return 0
        return run_window(instance)


if __name__ == "__main__":
    sys.exit(main())
