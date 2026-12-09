"""截设置页 + 位置选择器，人工验收用。

跑法：py -3.14 tests/shot_pos.py
输出：tests/shots/*.png
"""
import os
import sys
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
    import time
    # Windows 给新窗口做淡入动画，立刻抓会抓到半透明合成态（背后窗口透出来），
    # 必须等它彻底画稳
    win.deiconify()
    win.lift()
    for _ in range(6):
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
        cfg_a = os.path.join(sb.dir, '游戏A.json')
        cfg_b = os.path.join(sb.dir, '打怪配置B.json')
        for p, geo in ((cfg_a, '640x480+100+100'), (cfg_b, '900x600+100+100')):
            with open(p, 'w', encoding='utf-8') as f:
                f.write('{"geometry":"%s","buttons":[]}' % geo)

        sw = {'x': 200, 'y': 200, 'w': 120, 'h': 80, 'name': '切换配置',
              'role': 'config_switch', 'sid': 'sidshot0001',
              'cfg_lclick': cfg_a, 'cfg_rclick': cfg_b,
              'cfg_mclick': '', 'cfg_wheelup': '', 'cfg_wheeldown': '',
              'cfg_pos': {os.path.normcase(cfg_b): {'x': 300, 'y': 220, 'w': 180, 'h': 110}},
              'hover': '', 'lclick': '', 'rclick': '', 'mclick': '',
              'wheelup': '', 'wheeldown': '', 'shape': 'rect'}
        app = H.make_app(mod, H.base_config(buttons=[sw]))
        app.root.update_idletasks()

        app.edit_btn(0)
        app.root.update()
        tops = [w for w in app.root.winfo_children() if w.winfo_class() == 'Toplevel']
        if not tops:
            print('设置页没打开')
            return 1
        edit_top = tops[0]
        grab(edit_top, '01_edit_switch.png')

        # 位置选择器（目标 = 900x600，里面放几个示意按钮更像真的）
        with open(cfg_b, 'w', encoding='utf-8') as f:
            f.write('{"geometry":"900x600+100+100","buttons":['
                    '{"x":40,"y":40,"w":120,"h":80,"name":"攻击","shape":"rect"},'
                    '{"x":200,"y":40,"w":120,"h":80,"name":"技能","shape":"rect"},'
                    '{"x":360,"y":40,"w":120,"h":80,"name":"跳跃","shape":"rect"},'
                    '{"x":680,"y":300,"w":120,"h":120,"name":"摇杆","shape":"circle","r":60}'
                    ']}')
        pick = app.open_switch_pos_picker(edit_top, 'rclick', cfg_b, sw,
                                          lambda p: print('picker ->', p))
        pick.update()
        grab(pick, '02_pos_picker.png')

        # 小配置 + 未指定过位置的状态
        cfg_c = os.path.join(sb.dir, '小的.json')
        with open(cfg_c, 'w', encoding='utf-8') as f:
            f.write('{"geometry":"320x240+100+100","buttons":[]}')
        pick2 = app.open_switch_pos_picker(edit_top, 'mclick', cfg_c, sw,
                                           lambda p: print('picker2 ->', p))
        pick2.update()
        grab(pick2, '03_pos_picker_small.png')
        return 0
    finally:
        if app:
            H.close_app(app)
        sb.close()


if __name__ == '__main__':
    sys.exit(main())
