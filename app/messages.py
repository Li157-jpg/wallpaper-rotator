"""Shared Qt dialogs for application messages and confirmations."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QFrame, QLabel, QPlainTextEdit, QVBoxLayout,
)


def show_message(parent, title, message, *, details="", confirm_delete=False):
    dialog = QDialog(parent, objectName="appMessage")
    dialog.setWindowTitle(title)
    dialog.setMinimumWidth(390)
    dialog.resize(450, 1)
    outer = QVBoxLayout(dialog)
    outer.setContentsMargins(12, 12, 12, 12)
    panel = QFrame(objectName="panel")
    outer.addWidget(panel)
    layout = QVBoxLayout(panel)
    layout.setContentsMargins(18, 16, 18, 16)
    layout.setSpacing(12)

    heading = QLabel(title, objectName="section")
    heading.setWordWrap(True)
    layout.addWidget(heading)
    body = QLabel(message)
    body.setTextFormat(Qt.TextFormat.PlainText)
    body.setWordWrap(True)
    body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    layout.addWidget(body)

    buttons = QDialogButtonBox()
    role = QDialogButtonBox.ButtonRole
    accept = buttons.addButton("删除" if confirm_delete else "确定", role.AcceptRole)
    if confirm_delete:
        accept.setObjectName("bulkDelete")
        default = buttons.addButton("取消", role.RejectRole)
    else:
        accept.setProperty("accent", True)
        default = accept

    if details:
        detail_text = QPlainTextEdit()
        detail_text.setReadOnly(True)
        detail_text.setPlainText(details)
        detail_text.setMaximumHeight(145)
        detail_text.hide()
        layout.addWidget(detail_text)
        toggle = buttons.addButton("查看详情", role.ActionRole)

        def toggle_details():
            expanded = detail_text.isHidden()
            detail_text.setVisible(expanded)
            toggle.setText("收起详情" if expanded else "查看详情")
            dialog.adjustSize()

        toggle.clicked.connect(toggle_details)

    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    accept.setAutoDefault(not confirm_delete)
    default.setDefault(True)
    default.setFocus()
    return dialog.exec() == QDialog.DialogCode.Accepted
