"""截手柄设置图形界面，人工验收用。

跑法：py -3.14 tests/shot_gp.py
输出：tests/shots/gp_selector.png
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


class FakeEntry:
    def __init__(self):
        self.v = ''

    def get(self):
        return self.v

    def delete(self, a, b):
        self.v = ''

    def insert(self, i, s):
        self.v = s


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
            geo='640x480+100+100',
            buttons=[H.norm_btn(name='A', x=50, y=50, lclick='f')]))
        ent = FakeEntry()
        app.open_gamepad_selector(ent)
        top = [w for w in app.root.winfo_children()
               if w.winfo_class() == 'Toplevel'][-1]
        # 桌面上可能有别的置顶窗口挡住，先挪到左上角再抓
        top.geometry('+30+30')
        app.root.geometry('200x120+0+0')
        grab(top, 'gp_selector.png')

        # 列出所有可点区域的包围盒，方便核对有没有重叠 / 跑出画布
        cv = None
        for w in top.winfo_children():
            if isinstance(w, tk.Canvas):
                cv = w
        if cv is None:
            print('没找到画布')
            return 1
        cv.update_idletasks()
        print('canvas', cv.winfo_width(), cv.winfo_height())
        tags = sorted({t for t in cv.find_all() and []})
        codes = []
        for item in cv.find_all():
            for t in cv.gettags(item):
                if t.startswith('gpclick_'):
                    codes.append(t[8:])
        codes = sorted(set(codes))
        print('可点部件:', len(codes), codes)
        for code in codes:
            xs = []
            ys = []
            for item in cv.find_withtag(f'gpclick_{code}'):
                x0, y0, x1, y1 = cv.bbox(item)
                xs += [x0, x1]
                ys += [y0, y1]
            print(f'  {code:8s} bbox=({min(xs)},{min(ys)})-({max(xs)},{max(ys)})')
        return 0
    finally:
        if app:
            H.close_app(app)
        sb.close()


if __name__ == '__main__':
    sys.exit(main())
