"""左侧 Agent 控制面板：模式切换 + 筛选条件 + 进度流 + 操作按钮"""
from __future__ import annotations
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QTabWidget,
    QTextEdit, QLineEdit, QPushButton, QGroupBox, QFormLayout,
    QDoubleSpinBox, QCheckBox, QListWidget, QListWidgetItem, QLabel,
    QRadioButton, QButtonGroup,
)
from PySide6.QtCore import Signal, Qt, QThread
from PySide6.QtGui import QFont


class _StockListPreloader(QThread):
    """应用启动时在后台预加载股票列表，让首次搜索即时响应"""
    def run(self):
        try:
            from app.data.fetcher import get_stock_list
            get_stock_list()
        except Exception:
            pass


class _StockSearchThread(QThread):
    """后台搜索股票（按名称或代码），避免阻塞 UI"""
    finished = Signal(list)

    def __init__(self, keyword: str, parent=None):
        super().__init__(parent)
        self.keyword = keyword

    def run(self):
        try:
            from app.data.fetcher import get_stock_list
            df = get_stock_list()
            kw = self.keyword
            mask = (
                df["name"].str.contains(kw, case=False, na=False) |
                df["code"].str.contains(kw, na=False)
            )
            rows = [(r.code, r.name, r.market) for r in df[mask].head(20).itertuples()]
            self.finished.emit(rows)
        except Exception:
            self.finished.emit([])

from app.agent.screener import ScreenCriteria


class AgentPanel(QWidget):
    """左侧面板，宽度固定 350px。"""

    run_requested  = Signal(str, dict, list)
    stop_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedWidth(350)
        self._searcher: _StockSearchThread | None = None
        self._preloader = _StockListPreloader(parent=self)
        self._preloader.start()
        self._is_running = False
        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)

        self._mode_tabs = QTabWidget()
        self._mode_tabs.setTabPosition(QTabWidget.North)
        self._mode_tabs.setFixedHeight(40)
        self._mode_tabs.addTab(QWidget(), "⚡ 全自动")
        self._mode_tabs.addTab(QWidget(), "📋 股票池")
        self._mode_tabs.addTab(QWidget(), "💬 对话")
        layout.addWidget(self._mode_tabs)

        # ── 市场选择（全自动模式专用）────────────────────────────
        self._market_group = QGroupBox("扫描市场")
        market_layout = QHBoxLayout(self._market_group)
        self._market_btn_group = QButtonGroup(self)
        for label, val in [("A 股", "A"), ("港股", "HK"), ("A+港", "all")]:
            rb = QRadioButton(label)
            rb.setProperty("market_val", val)
            self._market_btn_group.addButton(rb)
            market_layout.addWidget(rb)
            if val == "A":
                rb.setChecked(True)
        layout.addWidget(self._market_group)

        self._pool_group = QGroupBox("股票池")
        pool_layout = QVBoxLayout(self._pool_group)

        # 搜索行
        search_row = QHBoxLayout()
        self._search_input = QLineEdit()
        self._search_input.setPlaceholderText("输入名称/代码搜索（如：澜起科技）")
        self._search_input.returnPressed.connect(self._search_stocks)
        self._search_btn = QPushButton("搜索")
        self._search_btn.setFixedWidth(52)
        self._search_btn.clicked.connect(self._search_stocks)
        search_row.addWidget(self._search_input)
        search_row.addWidget(self._search_btn)
        pool_layout.addLayout(search_row)

        # 搜索结果列表（双击 = 追加；配合下方按钮可新增或追加）
        self._search_results = QListWidget()
        self._search_results.setMaximumHeight(110)
        self._search_results.setVisible(False)
        self._search_results.setToolTip("双击追加到股票池，或选中后使用下方按钮")
        self._search_results.itemDoubleClicked.connect(self._append_from_search)
        pool_layout.addWidget(self._search_results)

        # 新增 / 追加 操作按钮（仅有搜索结果时显示）
        action_row = QHBoxLayout()
        self._btn_new_pool = QPushButton("新增")
        self._btn_new_pool.setFixedWidth(66)
        self._btn_new_pool.setToolTip("清空股票池，将选中股票设为新池")
        self._btn_append_pool = QPushButton("追加")
        self._btn_append_pool.setFixedWidth(66)
        self._btn_append_pool.setToolTip("将选中股票追加到现有股票池")
        self._btn_new_pool.clicked.connect(self._new_from_search)
        self._btn_append_pool.clicked.connect(self._append_from_search)
        action_row.addWidget(self._btn_new_pool)
        action_row.addWidget(self._btn_append_pool)
        action_row.addStretch()
        from PySide6.QtWidgets import QFrame
        self._search_action_frame = QFrame()
        self._search_action_frame.setLayout(action_row)
        self._search_action_frame.setVisible(False)
        pool_layout.addWidget(self._search_action_frame)

        pool_layout.addWidget(QLabel("股票池（代码，逗号分隔）:"))
        self._pool_input = QLineEdit()
        self._pool_input.setPlaceholderText("600519, 000001, 02007 ...")
        pool_layout.addWidget(self._pool_input)
        self._pool_group.setVisible(False)
        layout.addWidget(self._pool_group)

        self._filter_group = QGroupBox("筛选条件")
        self._filter_group.setCheckable(False)
        filter_layout = QFormLayout(self._filter_group)

        self._cap_min = QDoubleSpinBox()
        self._cap_min.setRange(0, 100000)
        self._cap_min.setValue(500.0)
        self._cap_min.setSuffix(" 亿")

        self._cap_max = QDoubleSpinBox()
        self._cap_max.setRange(0, 100000)
        self._cap_max.setValue(10000.0)
        self._cap_max.setSuffix(" 亿")

        self._turnover_min = QDoubleSpinBox()
        self._turnover_min.setRange(0, 100)
        self._turnover_min.setValue(1.0)
        self._turnover_min.setSuffix(" %")

        self._turnover_max = QDoubleSpinBox()
        self._turnover_max.setRange(0, 100)
        self._turnover_max.setValue(20.0)
        self._turnover_max.setSuffix(" %")

        self._pe_max = QDoubleSpinBox()
        self._pe_max.setRange(0, 1000)
        self._pe_max.setValue(100.0)

        self._exclude_st = QCheckBox("排除 ST")
        self._exclude_st.setChecked(True)
        self._exclude_bse = QCheckBox("排除北交所")
        self._exclude_bse.setChecked(True)
        self._exclude_kechuang = QCheckBox("排除科创板")

        filter_layout.addRow("总市值（最小）:", self._cap_min)
        filter_layout.addRow("总市值（最大）:", self._cap_max)
        filter_layout.addRow("换手率（最小）:", self._turnover_min)
        filter_layout.addRow("换手率（最大）:", self._turnover_max)
        filter_layout.addRow("PE 最大值:", self._pe_max)
        filter_layout.addRow(self._exclude_st)
        filter_layout.addRow(self._exclude_bse)
        filter_layout.addRow(self._exclude_kechuang)
        layout.addWidget(self._filter_group)

        self._chat_input = QLineEdit()
        self._chat_input.setPlaceholderText("输入问题（对话模式）...")
        layout.addWidget(self._chat_input)

        self._progress_view = QTextEdit()
        self._progress_view.setReadOnly(True)
        self._progress_view.setFixedHeight(220)
        self._progress_view.setFont(QFont("Menlo", 10))
        layout.addWidget(self._progress_view)

        layout.addStretch()

        self._run_btn = QPushButton("▶  开始分析")
        self._run_btn.setFixedHeight(36)
        self._run_btn.clicked.connect(self._on_run_clicked)
        layout.addWidget(self._run_btn)

        self._mode_tabs.currentChanged.connect(self._on_mode_changed)

    def _on_mode_changed(self, idx: int):
        self._pool_group.setVisible(idx == 1)
        self._filter_group.setVisible(idx != 2)
        self._chat_input.setVisible(idx == 2)
        self._market_group.setVisible(idx == 0)  # 仅全自动模式显示市场选择

    def _on_run_clicked(self):
        if self._is_running:
            self.stop_requested.emit()
            return

        mode_map = {0: "auto", 1: "pool", 2: "chat"}
        mode = mode_map[self._mode_tabs.currentIndex()]

        criteria = {}
        if mode != "chat":
            sc = ScreenCriteria(
                market_cap_min=self._cap_min.value(),
                market_cap_max=self._cap_max.value(),
                turnover_min=self._turnover_min.value(),
                turnover_max=self._turnover_max.value(),
                pe_max=self._pe_max.value(),
                exclude_st=self._exclude_st.isChecked(),
                exclude_bse=self._exclude_bse.isChecked(),
                exclude_kechuang=self._exclude_kechuang.isChecked(),
            )
            criteria = sc.to_dict()

        # 市场选择（仅 auto 模式有效）
        if mode == "auto":
            checked = self._market_btn_group.checkedButton()
            criteria["market"] = checked.property("market_val") if checked else "A"

        pool_symbols = []
        if mode == "pool":
            raw = self._pool_input.text()
            pool_symbols = [s.strip() for s in raw.replace("，", ",").split(",") if s.strip()]

        if mode == "chat":
            task_text = self._chat_input.text().strip()
            if not task_text:
                return

        self._run_btn.setEnabled(False)
        self.run_requested.emit(mode, criteria, pool_symbols)

    def append_progress(self, msg: str):
        self._progress_view.append(f"• {msg}")
        self._progress_view.verticalScrollBar().setValue(
            self._progress_view.verticalScrollBar().maximum()
        )

    def set_running(self, running: bool):
        self._is_running = running
        self._run_btn.setEnabled(True)  # 始终可点：运行中点击=停止，空闲时点击=开始
        self._run_btn.setText("⏹ 停止" if running else "▶  开始分析")

    def get_chat_input(self) -> str:
        return self._chat_input.text().strip()

    def set_pool_symbols(self, codes: list):
        """接收外部传入的股票代码，填入股票池并切换到股票池 Tab。"""
        self._pool_input.setText(", ".join(codes))
        self._mode_tabs.setCurrentIndex(1)   # 切换到「股票池」Tab
        self._on_mode_changed(1)

    # ── 股票搜索 ───────────────────────────────────────────────────

    def _search_stocks(self):
        keyword = self._search_input.text().strip()
        if not keyword:
            return
        self._search_btn.setEnabled(False)
        self._search_btn.setText("…")
        self._search_results.clear()
        self._search_results.setVisible(False)
        self._searcher = _StockSearchThread(keyword, parent=self)
        self._searcher.finished.connect(self._on_search_done)
        self._searcher.start()

    def _on_search_done(self, results: list):
        self._search_btn.setEnabled(True)
        self._search_btn.setText("搜索")
        self._search_results.clear()
        if not results:
            item = QListWidgetItem("未找到匹配股票")
            item.setFlags(Qt.NoItemFlags)
            self._search_results.addItem(item)
            self._search_action_frame.setVisible(False)
        else:
            for code, name, market in results:
                item = QListWidgetItem(f"{code}  {name}  [{market}]")
                item.setData(Qt.UserRole, code)
                self._search_results.addItem(item)
            self._search_results.setCurrentRow(0)
            self._search_action_frame.setVisible(True)
        self._search_results.setVisible(True)

    def _new_from_search(self):
        """清空股票池，将选中股票设为新池"""
        item = self._search_results.currentItem()
        if not item:
            return
        code = item.data(Qt.UserRole)
        if not code:
            return
        self._pool_input.setText(code)
        self._search_results.setVisible(False)
        self._search_action_frame.setVisible(False)
        self._search_input.clear()

    def _append_from_search(self, item=None):
        """将选中股票追加到现有股票池（双击或点追加按钮均调用此方法）"""
        if item is None:
            item = self._search_results.currentItem()
        if not item:
            return
        code = item.data(Qt.UserRole)
        if not code:
            return
        current = self._pool_input.text().strip()
        codes = [c.strip() for c in current.replace("，", ",").split(",") if c.strip()]
        if code not in codes:
            codes.append(code)
        self._pool_input.setText(", ".join(codes))
        self._search_results.setVisible(False)
        self._search_action_frame.setVisible(False)
        self._search_input.clear()
