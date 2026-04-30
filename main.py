"""
量化策略模拟分析工具 - 主入口
本工具仅供个人学习和策略验证，不构成投资建议，不含任何自动交易功能。
"""
import sys
import os

# 确保 app 包可被导入
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# macOS：在创建 QApplication 之前设置进程名，使菜单栏显示 "quant" 而非 "python"
def _set_macos_process_name(name: str):
    try:
        import ctypes
        import ctypes.util
        objc = ctypes.cdll.LoadLibrary(ctypes.util.find_library("objc"))
        objc.objc_getClass.restype = ctypes.c_void_p
        objc.sel_registerName.restype = ctypes.c_void_p
        send = objc.objc_msgSend
        send.restype = ctypes.c_void_p

        # NSString *nameStr = [NSString stringWithUTF8String:name]
        send.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_char_p]
        NSString = objc.objc_getClass(b"NSString")
        name_str = send(NSString, objc.sel_registerName(b"stringWithUTF8String:"), name.encode())

        # [[NSProcessInfo processInfo] setProcessName:nameStr]
        send.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        NSProcessInfo = objc.objc_getClass(b"NSProcessInfo")
        info = send(NSProcessInfo, objc.sel_registerName(b"processInfo"))

        send.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
        send(info, objc.sel_registerName(b"setProcessName:"), name_str)
    except Exception:
        pass  # 非 macOS 或调用失败时静默忽略

if sys.platform == "darwin":
    _set_macos_process_name("quant")

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from app.ui.main_window import MainWindow


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("数据分析")
    app.setOrganizationName("Personal")
    app.setStyle("Fusion")

    font = QFont("PingFang SC", 10)
    app.setFont(font)

    # 深色主题样式
    app.setStyleSheet("""
        QMainWindow { background-color: #1e1e2e; }
        QWidget { background-color: #1e1e2e; color: #cdd6f4; font-size: 13px; }
        QTabWidget::pane { border: 1px solid #313244; background-color: #1e1e2e; }
        QTabBar::tab {
            background: #313244; color: #cdd6f4;
            padding: 8px 20px; border-radius: 4px 4px 0 0;
            margin-right: 2px;
        }
        QTabBar::tab:selected { background: #89b4fa; color: #1e1e2e; font-weight: bold; }
        QTabBar::tab:hover:!selected { background: #45475a; }
        QPushButton {
            background-color: #89b4fa; color: #1e1e2e;
            border: none; padding: 6px 16px;
            border-radius: 6px; font-weight: bold;
        }
        QPushButton:hover { background-color: #b4befe; }
        QPushButton:pressed { background-color: #74c7ec; }
        QPushButton:disabled { background-color: #45475a; color: #6c7086; }
        QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QDateEdit {
            background-color: #313244; color: #cdd6f4;
            border: 1px solid #45475a; border-radius: 4px;
            padding: 4px 8px;
        }
        QLineEdit:focus, QComboBox:focus, QSpinBox:focus,
        QDoubleSpinBox:focus, QDateEdit:focus {
            border: 1px solid #89b4fa;
        }
        QComboBox QAbstractItemView {
            background-color: #313244; color: #cdd6f4;
            border: 1px solid #45475a;
            selection-background-color: #89b4fa;
            selection-color: #1e1e2e;
        }
        QTableWidget {
            background-color: #181825; color: #cdd6f4;
            gridline-color: #313244;
            border: 1px solid #313244;
        }
        QTableWidget::item:selected { background-color: #89b4fa; color: #1e1e2e; }
        QHeaderView::section {
            background-color: #313244; color: #89b4fa;
            border: none; padding: 6px;
            font-weight: bold;
        }
        QGroupBox {
            border: 1px solid #45475a; border-radius: 6px;
            margin-top: 12px; padding-top: 8px;
            color: #89b4fa; font-weight: bold;
        }
        QGroupBox::title {
            subcontrol-origin: margin; subcontrol-position: top left;
            padding: 0 6px; left: 10px;
        }
        QLabel { color: #cdd6f4; }
        QScrollBar:vertical {
            background: #181825; width: 8px; border-radius: 4px;
        }
        QScrollBar::handle:vertical {
            background: #45475a; border-radius: 4px; min-height: 20px;
        }
        QScrollBar::handle:vertical:hover { background: #89b4fa; }
        QScrollBar:horizontal {
            background: #181825; height: 8px; border-radius: 4px;
        }
        QScrollBar::handle:horizontal {
            background: #45475a; border-radius: 4px; min-width: 20px;
        }
        QStatusBar { background-color: #181825; color: #a6e3a1; }
        QProgressBar {
            background-color: #313244; border-radius: 4px;
            text-align: center; color: #cdd6f4;
        }
        QProgressBar::chunk { background-color: #89b4fa; border-radius: 4px; }
        QSplitter::handle { background-color: #45475a; }
        QTextEdit {
            background-color: #181825; color: #cdd6f4;
            border: 1px solid #313244; border-radius: 4px;
        }
        QCheckBox { color: #cdd6f4; spacing: 6px; }
        QCheckBox::indicator {
            width: 16px; height: 16px;
            border: 1px solid #45475a; border-radius: 3px;
            background: #313244;
        }
        QCheckBox::indicator:checked {
            background-color: #89b4fa;
            border-color: #89b4fa;
        }
        QSlider::groove:horizontal {
            height: 4px; background: #45475a; border-radius: 2px;
        }
        QSlider::handle:horizontal {
            background: #89b4fa; width: 14px; height: 14px;
            border-radius: 7px; margin: -5px 0;
        }
    """)

    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
