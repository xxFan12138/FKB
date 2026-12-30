# -*- coding: utf-8 -*-
"""批量缩放 / 批量删除 / 默认键盘模式 专项（2026-12-29）。

  · 框选多块按钮后，拖任意一块的右下角小三角 → 整组等比缩放（相对位置不变）
  · 选中后右键菜单删除、Delete 键删除（Windows 资源管理器那一套）
  · 目录里一份配置文件都没有 → 自动进「默认模式」：整只 Windows 键盘

跑法：py -3.14 tests/batch_edit_check.py
"""
import os
import sys
import json
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _harness as H

mod = H.load_module()
H.patch_messagebox(mod)
ck = H.Checker("批量编辑 / 默认模式")


class Ev:
    """最小事件对象：只带处理函数用得到的字段。"""

    def __init__(self, x=0, y=0, x_root=0, y_root=0, state=0):
        self.x, self.y = x, y
        self.x_root, self.y_root = x_root, y_root
        self.state = state


def by_name(app, name):
    for b in app.buttons_config:
        if b.get('name') == name:
            return b
    return None


# ---------------------------------------------------------------- B1 默认模式
def b1_default_keyboard():
    ck.group("B1 目录里没有配置文件 → 自动进默认模式（整只键盘）")
    sb = H.Sandbox()
    app = None
    try:
        ck("目录里确实没有 config.json", not os.path.exists(sb.path('config.json')))
        app = H.make_app(mod)          # 不写配置
        app.root.update_idletasks()

        n = len(app.buttons_config)
        ck("载入的是整只键盘（100 多个键）", n >= 100, n)
        ck("窗口换成能装下键盘的尺寸",
           (app.root.winfo_width(), app.root.winfo_height()) == (960, 420),
           (app.root.winfo_width(), app.root.winfo_height()))

        names = {b['name'] for b in app.buttons_config}
        for key in ('Esc', 'F1', 'F12', 'Tab', 'Caps', 'Enter', 'Space',
                    'LShift', 'RShift', 'LCtrl', 'RCtrl', 'Backspace',
                    'Ins', 'Home', 'PgUp', 'Del', 'End', 'PgDn',
                    '↑', '↓', '←', '→', 'Num'):
            ck(f"键盘上有 {key}", key in names, sorted(names)[:8])

        W, Hh = app.root.winfo_width(), app.root.winfo_height()
        inside = all(b['x'] >= 0 and b['y'] >= 0
                     and b['x'] + b['w'] <= W and b['y'] + b['h'] <= Hh
                     for b in app.buttons_config)
        ck("所有键都落在窗口里", inside,
           [(b['name'], b['x'], b['y']) for b in app.buttons_config
            if b['x'] + b['w'] > W or b['y'] + b['h'] > Hh][:3])

        # 键与键之间不许重叠
        boxes = [(b['x'], b['y'], b['x'] + b['w'], b['y'] + b['h'])
                 for b in app.buttons_config]
        overlap = []
        for i in range(len(boxes)):
            for j in range(i + 1, len(boxes)):
                a, b = boxes[i], boxes[j]
                if a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]:
                    overlap.append((app.buttons_config[i]['name'],
                                    app.buttons_config[j]['name']))
        ck("键位之间没有重叠", not overlap, overlap[:3])

        # 绑了键名的按钮，键名必须真的能被解析成扫描码（否则点了没反应）
        bad = [b['name'] for b in app.buttons_config
               if b['lclick'] and mod.get_key_spec(b['lclick'])[0] == 0]
        ck("绑了键的按钮都能解析出扫描码", not bad, bad)
        ck("发不出来的键留空而不是乱发",
           {b['name'] for b in app.buttons_config if not b['lclick']}
           == {'Prt', 'Pau', 'N+'},
           sorted(b['name'] for b in app.buttons_config if not b['lclick']))
        ck("键位用小一号字体（长标签不压到隔壁键）",
           all(b.get('font_size') == mod.KB_FONT_SIZE for b in app.buttons_config),
           {b.get('font_size') for b in app.buttons_config})

        # 主键区第一行：Esc 在最左，F12 在 15u 以内
        esc = by_name(app, 'Esc')
        f12 = by_name(app, 'F12')
        ck("Esc 在最左上", esc['x'] == mod.KB_PAD_X and esc['y'] == mod.KB_PAD_Y,
           (esc['x'], esc['y']))
        ck("F12 在主键区右端",
           mod.KB_PAD_X + 15 * mod.KB_UNIT >= f12['x'] + f12['w']
           > mod.KB_PAD_X + 14 * mod.KB_UNIT, f12['x'] + f12['w'])
        ck("小键盘在导航区右边",
           by_name(app, 'Num')['x'] > by_name(app, 'PgUp')['x'],
           (by_name(app, 'Num')['x'], by_name(app, 'PgUp')['x']))
    finally:
        if app:
            H.close_app(app)
        sb.close()


# ---------------------------------------------------------------- B2 有配置时不进默认模式
def b2_not_default_when_config():
    ck.group("B2 目录里有配置 → 用配置，不进默认模式")
    sb = H.Sandbox()
    app = None
    try:
        app = H.make_app(mod, H.base_config(
            geo='640x480+100+100',
            buttons=[H.norm_btn(name='只有我一个')]))
        app.root.update_idletasks()
        ck("只有配置里那一个按钮", len(app.buttons_config) == 1,
           len(app.buttons_config))
        ck("窗口尺寸用配置里的",
           (app.root.winfo_width(), app.root.winfo_height()) == (640, 480),
           (app.root.winfo_width(), app.root.winfo_height()))
    finally:
        if app:
            H.close_app(app)
        sb.close()


# ---------------------------------------------------------------- B3 批量缩放
def b3_group_resize():
    ck.group("B3 框选后拖小三角 → 整组等比缩放")
    sb = H.Sandbox()
    app = None
    try:
        app = H.make_app(mod, H.base_config(geo='900x600+100+100', buttons=[
            H.norm_btn(name='甲', x=60, y=60, w=140, h=90),
            H.norm_btn(name='乙', x=320, y=60, w=140, h=90),
            H.norm_btn(name='丙', x=60, y=300, w=140, h=90),
        ]))
        app.root.update_idletasks()
        app.set_selection({0, 1})

        # 按住「乙」的缩放手柄（右下角），记下整组
        app.on_resize_press(Ev(x=460, y=150), 1)
        ck("按下时记下了整组", app.resize_group is not None
           and set(app.resize_group['boxes']) == {0, 1},
           app.resize_group and list(app.resize_group['boxes']))

        # 拖到两倍大：乙的新宽 = 600-320 = 280（原来 140）
        app.on_resize(Ev(x=600, y=240), 1)
        a, b = app.buttons_config[0], app.buttons_config[1]
        ck("甲放大到两倍", (a['w'], a['h']) == (280, 180), (a['w'], a['h']))
        ck("乙放大到两倍", (b['w'], b['h']) == (280, 180), (b['w'], b['h']))
        ck("整组以左上角为锚点", (a['x'], a['y']) == (60, 60), (a['x'], a['y']))
        ck("相对位置跟着放大（间距也变两倍）", b['x'] - (a['x'] + a['w']) == 240,
           b['x'] - (a['x'] + a['w']))
        ck("没选中的按钮不动",
           (app.buttons_config[2]['x'], app.buttons_config[2]['y']) == (60, 300),
           (app.buttons_config[2]['x'], app.buttons_config[2]['y']))

        # 松手后状态清掉
        app.on_drag_release()
        ck("松手后清掉整组记录", app.resize_group is None, app.resize_group)
    finally:
        if app:
            H.close_app(app)
        sb.close()


def b4_group_resize_shrink_and_single():
    ck.group("B4 缩小 / 只选一个时不受影响")
    sb = H.Sandbox()
    app = None
    try:
        app = H.make_app(mod, H.base_config(geo='900x600+100+100', buttons=[
            H.norm_btn(name='甲', x=60, y=60, w=200, h=100),
            H.norm_btn(name='乙', x=400, y=60, w=200, h=100),
        ]))
        app.root.update_idletasks()

        # 只选一个 → 还是老样子（单按钮缩放）
        app.set_selection({1})
        app.on_resize_press(Ev(x=600, y=160), 1)
        ck("只选一个时不记整组", app.resize_group is None, app.resize_group)
        app.on_resize(Ev(x=500, y=160), 1)
        ck("单按钮缩放照旧", app.buttons_config[1]['w'] == 100,
           app.buttons_config[1]['w'])
        ck("另一个按钮不受影响", app.buttons_config[0]['w'] == 200,
           app.buttons_config[0]['w'])

        # 整组缩小：只把高度压到一半（乙当前 100×100，拖到 100×50）
        app.set_selection({0, 1})
        app.on_resize_press(Ev(x=500, y=160), 1)
        app.on_resize(Ev(x=500, y=110), 1)
        a, b = app.buttons_config[0], app.buttons_config[1]
        ck("整组高度一起减半", (a['h'], b['h']) == (50, 50), (a['h'], b['h']))
        ck("宽度没动", (a['w'], b['w']) == (200, 100), (a['w'], b['w']))
        ck("缩小后不出现负数/过小", b['w'] >= 20 and b['h'] >= 20, (b['w'], b['h']))
        ck("缩小后仍锚在左上角", (a['x'], a['y']) == (60, 60), (a['x'], a['y']))
    finally:
        if app:
            H.close_app(app)
        sb.close()


# ---------------------------------------------------------------- B5 批量删除
def b5_delete_selected():
    ck.group("B5 选中后删除")
    sb = H.Sandbox()
    app = None
    try:
        app = H.make_app(mod, H.base_config(geo='900x600+100+100', buttons=[
            H.norm_btn(name='甲'), H.norm_btn(name='乙'),
            H.norm_btn(name='丙'), H.norm_btn(name='丁'),
        ]))
        app.root.update_idletasks()
        app.set_selection({0, 2})
        n = app.delete_selected()
        ck("删掉 2 块", n == 2, n)
        ck("列表里只剩没选中的", [b['name'] for b in app.buttons_config] == ['乙', '丁'],
           [b['name'] for b in app.buttons_config])
        ck("选中集合已清空", app.selected_btns == set(), app.selected_btns)

        app.save_config()
        with open(sb.path('config.json'), encoding='utf-8') as f:
            raw = json.load(f)
        ck("落盘也只有 2 块", len(raw['buttons']) == 2, len(raw['buttons']))

        ck("没选中时删除返回 0", app.delete_selected() == 0)
    finally:
        if app:
            H.close_app(app)
        sb.close()


def b6_context_menu():
    ck.group("B6 右键菜单（Windows 资源管理器那一套）")
    sb = H.Sandbox()
    app = None
    try:
        app = H.make_app(mod, H.base_config(geo='900x600+100+100', buttons=[
            H.norm_btn(name='甲', x=60, y=60, w=140, h=90),
            H.norm_btn(name='乙', x=320, y=60, w=140, h=90),
            H.norm_btn(name='丙', x=580, y=60, w=140, h=90),
        ]))
        app.root.update_idletasks()

        labels = []

        class FakeMenu:
            def __init__(self, *a, **k):
                pass

            def add_command(self, label='', command=None):
                labels.append(label)

            def add_separator(self):
                pass

            def tk_popup(self, x, y):
                pass

            def grab_release(self):
                pass

        with mock.patch.object(mod.tk, 'Menu', FakeMenu):
            # 右键点在**没选中**的按钮上 → 只选它
            app.on_context_menu(Ev(x=100, y=100, x_root=100, y_root=100))
            ck("右键点未选中的按钮 → 只选它一个", app.selected_btns == {0},
               app.selected_btns)
            ck("菜单里有「删除选中的 1 个按钮」",
               any('删除选中的 1 个按钮' in x for x in labels), labels)
            ck("菜单里有「全选」", '全选' in labels, labels)

            # 框选一堆后右键点在**已选中**的按钮上 → 保持整组
            app.set_selection({0, 1, 2})
            labels.clear()
            app.on_context_menu(Ev(x=400, y=100, x_root=400, y_root=100))
            ck("右键点已选中的按钮 → 保持整组选中",
               app.selected_btns == {0, 1, 2}, app.selected_btns)
            ck("菜单里写的是 3 个",
               any('删除选中的 3 个按钮' in x for x in labels), labels)

            # 右键点空白 → 不改选中
            labels.clear()
            app.on_context_menu(Ev(x=800, y=500, x_root=800, y_root=500))
            ck("右键点空白不改变选中", app.selected_btns == {0, 1, 2},
               app.selected_btns)
    finally:
        if app:
            H.close_app(app)
        sb.close()


def b7_keys():
    ck.group("B7 Delete 键 / Ctrl+A")
    sb = H.Sandbox()
    app = None
    try:
        app = H.make_app(mod, H.base_config(geo='900x600+100+100', buttons=[
            H.norm_btn(name='甲'), H.norm_btn(name='乙'), H.norm_btn(name='丙'),
        ]))
        app.root.update_idletasks()

        app._on_select_all_key()
        ck("Ctrl+A 全选", app.selected_btns == {0, 1, 2}, app.selected_btns)
        app._on_delete_key()
        ck("Delete 删掉选中的", len(app.buttons_config) == 0,
           len(app.buttons_config))

        # 运行态不许删（游戏里按 Delete 是按键，不是删按钮）
        app = H.make_app(mod, H.base_config(buttons=[H.norm_btn(name='甲')]))
        app.root.update_idletasks()
        app.to_run()
        app.root.update()
        app.set_selection({0})
        app._on_delete_key()
        ck("运行态按 Delete 不删按钮", len(app.buttons_config) == 1,
           len(app.buttons_config))
    finally:
        if app:
            H.close_app(app)
        sb.close()


def main():
    print(f"源码: {H.src_path()}")
    b1_default_keyboard()
    b2_not_default_when_config()
    b3_group_resize()
    b4_group_resize_shrink_and_single()
    b5_delete_selected()
    b6_context_menu()
    b7_keys()
    return ck.summary()


if __name__ == '__main__':
    sys.exit(main())
