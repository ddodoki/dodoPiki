from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QIcon

from ui.main_window import MainWindow
import app_meta
from domain.debug import debug_print, info_print, warning_print, error_print


def main() -> int:
    app = QApplication(sys.argv)
    
    # 애플리케이션 이름 설정
    app.setApplicationName(app_meta.APP_NAME)
    app.setApplicationVersion(app_meta.APP_VERSION)
    
    # 아이콘 경로 찾기 (lib/app 고려)
    meipass = getattr(sys, '_MEIPASS', None)
    icon_path = None
    
    if getattr(sys, 'frozen', False):
        # PyInstaller로 패키징된 경우
        base_path = Path(sys.executable).parent
        
        # 1. _MEIPASS/app 확인
        if meipass:
            icon_path = Path(meipass) / "app" / "icon.ico"
            if not icon_path.exists():
                icon_path = Path(meipass) / "app" / "icon.png"
        
        # 2. lib/app 확인
        if not icon_path or not icon_path.exists():
            icon_path = base_path / "lib" / "app" / "icon.ico"
            if not icon_path.exists():
                icon_path = base_path / "lib" / "app" / "icon.png"
        
        # 3. 루트 확인
        if not icon_path or not icon_path.exists():
            icon_path = base_path / "icon.ico"
            if not icon_path.exists():
                icon_path = base_path / "icon.png"
    else:
        # 일반 Python 실행
        base_path = Path(__file__).parent
        icon_path = base_path / "icon.png"
        if not icon_path.exists():
            icon_path = base_path / "icon.ico"
    
    # 애플리케이션 아이콘 설정
    if icon_path and icon_path.exists():
        app.setWindowIcon(QIcon(str(icon_path)))
        if app_meta.DEBUG:
            info_print(f"App icon loaded: {icon_path}")
    else:
        if app_meta.DEBUG:
            warning_print(f"Icon not found")
    
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
