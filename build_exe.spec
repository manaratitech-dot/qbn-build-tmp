# PyInstaller: ينتج QatarBusinessNavigator.exe على ويندوز. البيانات في Supabase وليست داخل الملف.
import sys
a = Analysis(['app/main.py'], pathex=['app'], datas=[('app/icon.ico', '.'), ('app/build.txt', '.')],
             hiddenimports=['openpyxl', 'requests'],
             excludes=['tkinter', 'matplotlib', 'pandas', 'numpy', 'PySide6.QtWebEngineCore', 'PySide6.Qt3DCore', 'PySide6.QtQuick', 'PySide6.QtQml', 'PySide6.QtMultimedia'])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, name='QatarBusinessNavigator', console=False, icon='app/icon.ico', upx=False)
