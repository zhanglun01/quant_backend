"""下单确认弹窗"""
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QFrame,
)
from PySide6.QtCore import Qt

from app.core.real_trader import OrderRequest, ValidationResult


class TradeConfirmDialog(QDialog):
    """
    展示待下单详情，用户点「确认，去下单」后 accept()，点「取消」则 reject()。
    """

    def __init__(
        self,
        req: OrderRequest,
        result: ValidationResult,
        parent=None,
    ):
        super().__init__(parent)
        self._req = req
        self._result = result
        self.setWindowTitle("确认下单")
        self.setMinimumWidth(420)
        self.setModal(True)
        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        layout.setContentsMargins(20, 20, 20, 20)

        # 警告标题
        warn_lbl = QLabel("⚠️  以下操作将使用真实账户执行")
        warn_lbl.setStyleSheet("color: #f9e2af; font-size: 13px; font-weight: bold;")
        layout.addWidget(warn_lbl)

        layout.addWidget(self._separator())

        # 交易详情
        direction_text = "买入" if self._req.direction == "buy" else "卖出"
        market_text = "港股" if self._req.market == "HK" else "A股"
        currency = "HKD" if self._req.market == "HK" else "CNY"

        lot_text = ""
        if self._req.market == "HK":
            from app.core.real_trader import get_hk_lot_size
            lot = get_hk_lot_size(self._req.code)
            if lot > 0 and self._result.shares > 0:
                hands = self._result.shares // lot
                lot_text = f"（{hands}手，每手{lot}股）"

        rows = [
            ("股票", f"{self._req.code}  {market_text}"),
            ("方向", direction_text),
            ("建议数量", f"{self._result.shares} 股{lot_text}"),
            ("参考价", f"{self._req.last_price:.2f} {currency}"),
            ("预估金额", f"≈ {self._result.est_amount:,.0f} {currency}"),
            ("信号原因", self._req.signal_reason),
            ("策略", self._req.strategy),
        ]

        for label, value in rows:
            row_layout = QHBoxLayout()
            lbl = QLabel(f"{label}：")
            lbl.setStyleSheet("color: #6c7086; min-width: 80px;")
            val = QLabel(value)
            val.setStyleSheet("color: #cdd6f4; font-weight: bold;")
            val.setWordWrap(True)
            row_layout.addWidget(lbl)
            row_layout.addWidget(val, 1)
            layout.addLayout(row_layout)

        if self._result.warning:
            layout.addWidget(self._separator())
            w_lbl = QLabel(self._result.warning)
            w_lbl.setStyleSheet("color: #f9e2af; font-size: 11px;")
            w_lbl.setWordWrap(True)
            layout.addWidget(w_lbl)

        layout.addWidget(self._separator())

        # 说明
        note = QLabel("点击确认后将：\n• 发送系统通知\n• 自动复制股票代码到剪贴板\n• 打开广发证券官网")
        note.setStyleSheet("color: #6c7086; font-size: 11px;")
        layout.addWidget(note)

        layout.addWidget(self._separator())

        # 按钮
        btn_layout = QHBoxLayout()
        btn_cancel = QPushButton("取消")
        btn_cancel.setStyleSheet(
            "QPushButton { background: #313244; color: #cdd6f4; border-radius: 4px; padding: 6px 20px; }"
            "QPushButton:hover { background: #45475a; }"
        )
        btn_cancel.clicked.connect(self.reject)

        btn_confirm = QPushButton("确认，去下单")
        btn_confirm.setStyleSheet(
            "QPushButton { background: #a6e3a1; color: #1e1e2e; font-weight: bold; border-radius: 4px; padding: 6px 20px; }"
            "QPushButton:hover { background: #94d3a0; }"
        )
        btn_confirm.clicked.connect(self.accept)

        btn_layout.addWidget(btn_cancel)
        btn_layout.addStretch()
        btn_layout.addWidget(btn_confirm)
        layout.addLayout(btn_layout)

    @staticmethod
    def _separator() -> QFrame:
        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setStyleSheet("color: #313244;")
        return line
