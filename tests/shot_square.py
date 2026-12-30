"""方形摇杆外观验收截图。

跑法：py -3.14 tests/shot_square.py
输出：tests/shots/square_stick_edit.png / square_stick_run.png
"""
import os
import sys
import time
import ctypes

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass

import tkinter as tk
import _harness as H

mod = H.load_module()
H.patch_messagebox(mod)

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'shots')
os.makedirs(OUT, exist_ok=True)
SQ = mod.SQUARE_STICK_SHAPE


def grab(win, name):
    from PIL import ImageGrab
    win.deiconify()
    win.lift()
    for _ in range(8):
        win.update_idletasks()
        win.update()
        time.sleep(0.12)
    x, y = win.winfo_rootx(), win.winfo_rooty()
    w, h = win.winfo_width(), win.winfo_height()
    img = ImageGrab.grab(bbox=(x, y, x + w, y + h), all_screens=True)
    p = os.path.join(OUT, name)
    img.save(p)
    print('saved', p, img.size)
    return p


def main():
    sb = H.Sandbox()
    app = None
    try:
        app = H.make_app(mod, config=H.base_config(
            geo='640x420+60+60',
            buttons=[
                {'x': 120, 'y': 180, 'r': 70, 'w': 140, 'h': 140, 'name': '左摇杆',
                 'hover': '', 'lclick': '', 'rclick': '', 'mclick': '',
                 'wheelup': '', 'wheeldown': '', 'shape': 'circle',
                 'joystick': 'left'},
                {'x': 260, 'y': 110, 'w': 140, 'h': 140, 'name': '方形左摇杆',
                 'hover': '', 'lclick': '', 'rclick': '', 'mclick': '',
                 'wheelup': '', 'wheeldown': '', 'shape': SQ, 'joystick': 'left'},
                {'x': 430, 'y': 110, 'w': 140, 'h': 140, 'name': '方形右摇杆',
                 'hover': '', 'lclick': '', 'rclick': '', 'mclick': '',
                 'wheelup': '', 'wheeldown': '', 'shape': SQ, 'joystick': 'right'},
            ]))
        app.root.geometry('640x420+60+60')
        grab(app.root, 'square_stick_edit.png')

        # 运行态：把指针推到方形左摇杆的右上角，看摇杆帽和镂空效果
        app.to_run()
        for _ in range(6):
            app.root.update_idletasks()
            app.root.update()
            time.sleep(0.1)
        btn = app.buttons_config[1]
        cx, cy = btn['x'] + btn['w'] / 2.0, btn['y'] + btn['h'] / 2.0
        full = min(btn['w'], btn['h']) / 2.0 * mod.STICK_FULL_RATIO
        px, py = cx + full, cy - full
        app.root.winfo_rootx = lambda: 0
        app.root.winfo_rooty = lambda: 0
        app.root.winfo_pointerx = lambda: px
        app.root.winfo_pointery = lambda: py
        app._process_run_buttons(px, py, False, False, False)
        mod.VGAMEPAD_AVAILABLE = True
        app._update_gamepad()
        print('左摇杆输出:', app._last_js_left)
        grab(app.root, 'square_stick_run.png')
        return 0
    finally:
        if app:
            H.close_app(app)
        sb.close()


if __name__ == '__main__':
    sys.exit(main())
