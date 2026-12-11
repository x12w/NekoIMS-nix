import json
import sqlite3
import socket
import sys
import uuid
from datetime import datetime
from paths import state, history, legacy_history

from PyQt6.QtCore import QTimer
from PyQt6.QtNetwork import QLocalServer, QLocalSocket
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QFormLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

states = {
    "pending": "提交中",
    "submitted": "已提交",
    "uncertain": "结果待确认",
    "too_long": "超出单条长度",
    "failed": "提交失败",
    "no_smsc": "缺少短信中心地址。请先接收一条短信，或在运营商配置中填写 sms.smsc。",
    "invalid": "请检查号码和正文",
    "offline": "短信客户端尚未连接",
}
app = QApplication(sys.argv)
window = QMainWindow()
window.setWindowTitle("NekoIMS 短信")
root = QWidget()
window.setCentralWidget(root)
layout = QVBoxLayout(root)
online = QLabel("正在检查运营商注册状态…")
layout.addWidget(online)
table = QTableWidget(0, 4)
table.setHorizontalHeaderLabels(["时间", "状态", "号码", "内容"])
table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
table.verticalHeader().hide()
table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
table.setColumnWidth(0, 130)
table.setColumnWidth(1, 130)
table.setColumnWidth(2, 145)
layout.addWidget(table, 1)
form = QFormLayout()
recipient = QLineEdit()
recipient.setPlaceholderText("例如 +44 7700 900123，或运营商短号")
text = QPlainTextEdit()
text.setFixedHeight(77)
text.setPlaceholderText("当前支持单条短信，中文通常最多 70 个字。")
form.addRow("收件人", recipient)
form.addRow("短信", text)
layout.addLayout(form)
send = QPushButton("发送短信")
layout.addWidget(send)
feedback = QLabel()
layout.addWidget(feedback)
db = None
db_path = None
last_rows = None


def refresh():
    global db, db_path, last_rows
    try:
        with socket.socket(socket.AF_UNIX) as conn:
            conn.settimeout(0.18)
            conn.connect(str(state / "sms.sock"))
            conn.sendall(b'{"action":"status"}\n')
            ready = json.loads(conn.makefile("rb").readline()).get("registered", False)
    except (OSError, ValueError):
        ready = False
    online.setText(
        "已注册到运营商，可以收发短信。" if ready else "正在等待运营商注册。"
    )
    path = history if history.is_file() else legacy_history()
    if not path.is_file():
        return
    if path != db_path:
        if db is not None:
            db.close()
        db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
        db_path = path
    # The service creates the table immediately after opening a new database.
    if not db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='messages'"
    ).fetchone():
        return
    rows = db.execute(
        "SELECT stamp,kind,peer,body,status FROM (SELECT * FROM messages ORDER BY id DESC LIMIT 200) ORDER BY id"
    ).fetchall()
    if rows == last_rows:
        return
    last_rows = rows
    table.setRowCount(len(rows))
    for idx, (stamp, kind, peer, body, status) in enumerate(rows):
        if kind == "receipt":
            label = "短信中心回执"
            body = (
                "已接受"
                if status == "accepted"
                else "拒绝，原因码 " + status.split()[-1]
            )
        else:
            label = "收到" if kind == "in" else states.get(status, status)
            if body.startswith("data:application/") and ";base64," in body:
                body = "二进制短信"
        for col, val in enumerate(
            (
                datetime.fromtimestamp(stamp).strftime("%m-%d %H:%M:%S"),
                label,
                peer,
                body,
            )
        ):
            table.setItem(idx, col, QTableWidgetItem(val))
    table.resizeRowsToContents()
    table.scrollToBottom()


def compose():
    if not recipient.text().strip() or not text.toPlainText().strip():
        feedback.setText("请填写收件人和正文。")
        return
    request = {
        "to": recipient.text().strip(),
        "text": text.toPlainText(),
        "id": uuid.uuid4().hex,
    }
    sock = QLocalSocket(window)
    send.setEnabled(False)
    feedback.setText("正在提交…")

    def connected():
        sock.write((json.dumps(request) + "\n").encode())

    def read():
        if not sock.canReadLine():
            return
        result = json.loads(bytes(sock.readLine())).get("status")
        if result == "submitted":
            if text.toPlainText() == request["text"]:
                text.clear()
            feedback.setText("已提交，运营商回执会显示在上方。")
        else:
            feedback.setText(states.get(result, "发送结果待确认"))
        send.setEnabled(True)
        sock.disconnectFromServer()
        refresh()

    def failed(_):
        if not send.isEnabled():
            feedback.setText("本地短信服务未能确认这次提交。")
        send.setEnabled(True)

    sock.connected.connect(connected)
    sock.readyRead.connect(read)
    sock.errorOccurred.connect(failed)
    sock.disconnected.connect(sock.deleteLater)
    sock.connectToServer(str(state / "sms.sock"))


send.clicked.connect(compose)
timer = QTimer(window)
timer.setInterval(1000)
timer.timeout.connect(refresh)
timer.start()
refresh()
activator = QLocalServer(window)
activation_path = str(state / "sms-window.sock")
QLocalServer.removeServer(activation_path)
if activator.listen(activation_path):

    def activate():
        while activator.hasPendingConnections():
            client = activator.nextPendingConnection()
            client.disconnectFromServer()
            client.deleteLater()
        window.showNormal()
        window.raise_()
        window.activateWindow()

    activator.newConnection.connect(activate)
window.resize(790, 515)
window.show()
sys.exit(app.exec())
