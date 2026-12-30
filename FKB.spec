# -*- mode: python ; coding: utf-8 -*-
"""FKB 打包配置（单文件 + 管理员清单 + 自定义图标）。

用法：
    py -3.14 -m PyInstaller --noconfirm --clean FKB.spec

产物：dist/FKB.exe（单文件，双击即用，配置读同目录的 config.json）

注意：入口脚本的文件名带中文和全角括号（FKB1.9（增加了批量拖动 删除功能 增加了默认全键盘布局 增加了方形摇杆（解决了油门和方向盘不能同时拉满的问题））.py），
PyInstaller 能处理，但产物名固定用 name='FKB'，不要跟着源码文件名走。
改源码名后必须同步改下面 Analysis(...) 里的这一行，否则打包直接找不到入口。

为什么不能只用一条命令行参数：
1) vgamepad 用 ctypes 在运行时按「相对自身的路径」加载 ViGEmClient.dll，
   PyInstaller 的静态分析看不到这次加载，必须显式塞进 binaries。
2) keyboard 是在 try 里延迟 import 的，静态分析不可靠，写进 hiddenimports 更稳。
"""

import os

# ---- 把 vgamepad 的原生 DLL 一起打进去 ----
binaries = []
try:
    import vgamepad

    _root = os.path.dirname(vgamepad.__file__)
    _dll = os.path.join(_root, 'win', 'vigem', 'client', 'x64', 'ViGEmClient.dll')
    if os.path.exists(_dll):
        binaries.append((_dll, 'vgamepad/win/vigem/client/x64'))
    else:
        print('WARNING: 没找到 ViGEmClient.dll，打包后虚拟手柄将不可用')
except ImportError:
    print('WARNING: 当前环境没装 vgamepad，打包后虚拟手柄将不可用')

# ---- 运行时动态 import 的模块 ----
hiddenimports = ['keyboard', 'vgamepad']

# ---- 砍掉确定用不到的大件 ----
# FKB 是纯 Tkinter 单文件程序，Qt 一律不要（这是和 HKB 那份 spec 最大的区别：
# 那边要保 PySide6、砍 tkinter，这边正好相反 —— 千万别整份照抄）。
excludes = [
    'PySide6', 'PyQt5', 'PyQt6', 'shiboken6',
    'numpy', 'matplotlib', 'pandas', 'scipy',
    'PIL', 'setuptools', 'pip', 'pytest',
    'IPython', 'notebook', 'jupyter',
]

# ---- 图标：嵌进 exe（运行时 FKB 不读 ico，所以不需要放 datas）----
icon = 'resources/icon.ico'
if not os.path.exists(icon):
    print('WARNING: 没找到 resources/icon.ico，将使用 PyInstaller 默认图标')
    icon = None

a = Analysis(
    ['FKB1.9（增加了批量拖动 删除功能 增加了默认全键盘布局 增加了方形摇杆（解决了油门和方向盘不能同时拉满的问题））.py'],
    pathex=[],
    binaries=binaries,
    datas=[],
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='FKB',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,               # UPX 压缩后更容易被杀软误报，这里关掉
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,           # 不弹控制台黑框
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=icon,
    uac_admin=True,          # 内置管理员清单：宏工具要吃进游戏，必须管理员，省掉二次确认
)
