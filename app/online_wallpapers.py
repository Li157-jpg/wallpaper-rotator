"""The optional online wallpaper page, currently a local placeholder."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget


def build_page():
    page = QWidget()
    layout = QVBoxLayout(page)
    layout.setContentsMargins(23, 20, 23, 19)
    heading = QLabel("在线壁纸")
    heading.setObjectName("title")
    layout.addWidget(heading)
    message = QLabel("在线壁纸功能尚未开放。")
    message.setObjectName("muted")
    message.setAlignment(Qt.AlignmentFlag.AlignCenter)
    layout.addWidget(message, 1)
    return page
