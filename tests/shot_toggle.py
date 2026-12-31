"""切换按下开关的设置窗口验收截图。

跑法：py -3.14 tests/shot_toggle.py
输出：tests/shots/toggle_settings.png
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

import _harness as H

mod = H.load_module()
H.patch_messagebox(mod)

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'shots')
os.makedirs(OUT, exist_ok=True)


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


def walk(w):
    yield w
    for c in w.winfo_children():
        yield from walk(c)


def main():
    sb = H.Sandbox()
    app = None
    try:
        app = H.make_app(mod, config=H.base_config(
            geo='640x480+100+100',
            buttons=[{'x': 100, 'y': 100, 'w': 140, 'h': 80, 'name': 'Ctrl',
                      'hover': '', 'lclick': 'lctrl', 'rclick': '', 'mclick': '',
                      'wheelup': '', 'wheeldown': '', 'shape': 'rect',
                      'lclick_mode': 'toggle'}]))
        app.edit_btn(0)
        top = [w for w in app.root.winfo_children()
               if w.winfo_class() == 'Toplevel'][-1]
        top.geometry('+30+30')
        app.root.geometry('200x120+0+0')
        grab(top, 'toggle_settings.png')

        # 再截一张「按其他键后一起松开」打开的：分组框会描成蓝色
        switches = [w for w in walk(top) if isinstance(w, mod.ToggleSwitch)]
        switches[3]._toggle()          # 第一张卡片第 4 个开关 = 一起松开
        top.geometry('+30+30')
        grab(top, 'together_settings.png')
        return 0
    finally:
        if app:
            H.close_app(app)
        sb.close()


if __name__ == '__main__':
    sys.exit(main())
