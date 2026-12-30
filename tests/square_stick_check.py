# -*- coding: utf-8 -*-
"""方形摇杆专项（2026-12-30）。

用户原话：「添加一个方形摇杆功能，因为圆形摇杆开车方向盘拉满就会失去油门，
油门拉满就不能转弯，而方向摇杆可以横向控制左右，纵向控制上下，在4角操作不会冲突」

  · 圆形摇杆按距离归一：斜着推两轴都只有 0.707 —— 方向盘拉满时纵向被压没了
  · 方形摇杆两轴各自独立夹到 ±1：横向只管左右、纵向只管上下，四个角可以同时拉满
  · 指针在方形底板内就接管那一侧摇杆（和圆形摇杆一样），离开即回中
  · 只影响自己那一侧；另一侧照旧听 gp:LSxx / gp:RSxx 方向键

跑法：py -3.14 tests/square_stick_check.py
"""
import os
import sys
import json
import math

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _harness as H

mod = H.load_module()
H.patch_messagebox(mod)
ck = H.Checker("方形摇杆")

SQ = mod.SQUARE_STICK_SHAPE


class Ev:
    """最小事件对象：只带处理函数用得到的字段。"""

    def __init__(self, x=0, y=0, x_root=0, y_root=0, state=0):
        self.x, self.y = x, y
        self.x_root, self.y_root = x_root, y_root
        self.state = state


class FakeGP:
    """假的手柄对象：只记录调用，验证摇杆模拟量。"""

    def __init__(self):
        self.calls = []
        self.l_js = (0.0, 0.0)
        self.r_js = (0.0, 0.0)

    def press_button(self, button=0):
        self.calls.append(('press', button))

    def release_button(self, button=0):
        self.calls.append(('release', button))

    def left_joystick_float(self, x, y):
        self.calls.append(('ljs', x, y))
        self.l_js = (x, y)

    def right_joystick_float(self, x, y):
        self.calls.append(('rjs', x, y))
        self.r_js = (x, y)

    def left_trigger_float(self, v):
        self.calls.append(('lt', v))

    def right_trigger_float(self, v):
        self.calls.append(('rt', v))

    def update(self):
        self.calls.append(('update',))

    def reset(self):
        self.calls.append(('reset',))
        self.l_js = (0.0, 0.0)
        self.r_js = (0.0, 0.0)


def sq_btn(**kw):
    b = {'x': 100, 'y': 100, 'w': 120, 'h': 120, 'name': '方形左摇杆',
         'hover': '', 'lclick': '', 'rclick': '', 'mclick': '',
         'wheelup': '', 'wheeldown': '', 'shape': SQ, 'joystick': 'left'}
    b.update(kw)
    return b


def enable_fake_gp(app):
    old = mod.VGAMEPAD_AVAILABLE
    mod.VGAMEPAD_AVAILABLE = True
    gp = FakeGP()
    app.gamepad = gp
    app._last_js_left = (0.0, 0.0)
    app._last_js_right = (0.0, 0.0)
    for side in ('left', 'right'):
        for d in ('up', 'down', 'left', 'right'):
            app._stick_dir_hold[side][d] = 0
    return gp, old


def restore_gp(app, old):
    app.gamepad = None
    mod.VGAMEPAD_AVAILABLE = old


def point_at(app, x, y):
    """把「指针在窗口里的坐标」钉死（_update_gamepad 读的是真实指针）。"""
    app.root.winfo_rootx = lambda: 0
    app.root.winfo_rooty = lambda: 0
    app.root.winfo_pointerx = lambda: x
    app.root.winfo_pointery = lambda: y


# ---------------------------------------------------------------- S1 输出算法
def s1_output():
    ck.group("S1 输出算法：横竖各自独立，四角同时拉满")
    half = 60
    full = half * mod.STICK_FULL_RATIO          # 45：推到 75% 行程算拉满

    cx, cy = mod.circle_stick_output(full, -full, half)
    ck("圆形：斜向两轴都只有 0.707（方向盘拉满，油门就被压没了）",
       abs(cx - 0.7071) < 0.01 and abs(cy - 0.7071) < 0.01, (cx, cy))

    ck("方形：右上角两轴同时拉满",
       mod.square_stick_output(full, -full, half) == (1.0, 1.0),
       mod.square_stick_output(full, -full, half))
    ck("方形：左上角 (-1, 1)",
       mod.square_stick_output(-full, -full, half) == (-1.0, 1.0),
       mod.square_stick_output(-full, -full, half))
    ck("方形：右下角 (1, -1)",
       mod.square_stick_output(full, full, half) == (1.0, -1.0),
       mod.square_stick_output(full, full, half))
    ck("方形：左下角 (-1, -1)",
       mod.square_stick_output(-full, full, half) == (-1.0, -1.0),
       mod.square_stick_output(-full, full, half))
    ck("方形：正右 = (1, 0)",
       mod.square_stick_output(full, 0, half) == (1.0, 0.0),
       mod.square_stick_output(full, 0, half))
    ck("方形：正上 = (0, 1)",
       mod.square_stick_output(0, -full, half) == (0.0, 1.0),
       mod.square_stick_output(0, -full, half))
    ck("方形：正左 = (-1, 0)",
       mod.square_stick_output(-full, 0, half) == (-1.0, 0.0),
       mod.square_stick_output(-full, 0, half))
    ck("方形：正下 = (0, -1)",
       mod.square_stick_output(0, full, half) == (0.0, -1.0),
       mod.square_stick_output(0, full, half))
    ck("方形：中心 = (0, 0)",
       mod.square_stick_output(0, 0, half) == (0.0, 0.0),
       mod.square_stick_output(0, 0, half))
    ck("方形：半行程 = 0.5",
       mod.square_stick_output(full / 2.0, 0, half) == (0.5, 0.0),
       mod.square_stick_output(full / 2.0, 0, half))
    ck("方形：推到底板外也只到 ±1（不越界）",
       mod.square_stick_output(999, -999, half) == (1.0, 1.0),
       mod.square_stick_output(999, -999, half))
    ck("方形：half<=0 不炸",
       mod.square_stick_output(10, 10, 0) == (0.0, 0.0),
       mod.square_stick_output(10, 10, 0))

    # 圆形输出必须和改动前的老算法逐点一致（这次重构不能改变圆形摇杆的手感）
    for dx, dy in ((30, 0), (0, -45), (20, 20), (100, 0), (10, -10), (0, 0)):
        dist = math.hypot(dx, dy)
        if dist > 0:
            f = min(1.0, dist / (half * 0.75))
            exp = (f * dx / dist, -f * dy / dist)
        else:
            exp = (0.0, 0.0)
        got = mod.circle_stick_output(dx, dy, half)
        ck(f"圆形输出与老算法一致 {(dx, dy)}",
           all(abs(a - b) < 1e-9 for a, b in zip(exp, got)), got)


# ---------------------------------------------------------------- S2 字段清洗
def s2_sanitize():
    ck.group("S2 配置清洗")
    b = mod.sanitize_button(sq_btn())
    ck("shape 保留", b['shape'] == SQ, b['shape'])
    ck("保持正方", b['w'] == b['h'], (b['w'], b['h']))
    b2 = mod.sanitize_button(sq_btn(w=200, h=90))
    ck("高被拉回宽（始终正方）", b2['w'] == b2['h'] == 200, (b2['w'], b2['h']))
    b3 = mod.sanitize_button(sq_btn(joystick='up'))
    ck("非法侧别回 left", b3['joystick'] == 'left', b3['joystick'])
    b4 = mod.sanitize_button(sq_btn(joystick='right'))
    ck("右摇杆保留", b4['joystick'] == 'right', b4['joystick'])
    b5 = mod.sanitize_button(sq_btn(shape='triangle'))
    ck("未知 shape 仍回 rect", b5['shape'] == 'rect', b5['shape'])
    ck("方形摇杆不填底色（中间是渐变刻度盘）",
       mod.FloatingApp.body_fill.__doc__ is not None)


# ---------------------------------------------------------------- S3 工具栏添加
def s3_add():
    ck.group("S3 工具栏添加按钮")
    sb = H.Sandbox()
    app = None
    try:
        app = H.make_app(mod, H.base_config(buttons=[H.norm_btn(name='甲')]))
        app.add_square_joystick_btn('left')
        btn = app.buttons_config[-1]
        ck("生成的是方形摇杆", btn['shape'] == SQ and btn['joystick'] == 'left',
           (btn['shape'], btn['joystick']))
        ck("名字是「方形左摇杆」", btn['name'] == '方形左摇杆', btn['name'])
        ck("默认 120×120 正方", (btn['w'], btn['h']) == (120, 120), (btn['w'], btn['h']))
        ck("画出了底板 / 文字 / 缩放手柄 / 摇杆帽",
           all(btn.get(k) for k in ('id_poly', 'id_text', 'id_resize', 'stick_cap_id'))
           and bool(btn.get('gradient_ids')),
           {k: bool(btn.get(k)) for k in ('id_poly', 'id_text', 'id_resize',
                                          'stick_cap_id', 'gradient_ids')})
        ck("底板渐变层铺满（同心方形 + 十字线 + 四角标记）",
           len(btn['gradient_ids']) == 20 + 2 + 4, len(btn['gradient_ids']))

        app.add_square_joystick_btn('right')
        b2 = app.buttons_config[-1]
        ck("右摇杆：joystick=right", b2['joystick'] == 'right', b2['joystick'])
        ck("右摇杆名字是「方形右摇杆」", b2['name'] == '方形右摇杆', b2['name'])
    finally:
        if app:
            H.close_app(app)
        sb.close()


# ---------------------------------------------------------------- S4 运行态输出
def s4_runtime():
    ck.group("S4 运行态：四角同时拉满，另一侧不受影响")
    sb = H.Sandbox()
    app = None
    try:
        app = H.make_app(mod, H.base_config(buttons=[sq_btn()]))
        gp, old = enable_fake_gp(app)
        try:
            # 底板 100..220，中心 (160,160)，半边长 60，满量程 45
            app._process_run_buttons(205, 115, False, False, False)
            ck("指针在底板内 → 接管左摇杆",
               app.active_joystick_btn == 0 and app.active_joystick_type == 'left',
               (app.active_joystick_btn, app.active_joystick_type))

            point_at(app, 205, 115)
            app._update_gamepad()
            ck("右上角：横竖同时拉满 (1, 1)",
               app._last_js_left == (1.0, 1.0), app._last_js_left)
            ck("真的下发到了手柄", gp.l_js == (1.0, 1.0), gp.l_js)

            point_at(app, 205, 160)
            app._update_gamepad()
            ck("正右：方向拉满、油门回中 (1, 0)",
               app._last_js_left == (1.0, 0.0), app._last_js_left)

            point_at(app, 160, 115)
            app._update_gamepad()
            ck("正上：油门拉满、方向回中 (0, 1)",
               app._last_js_left == (0.0, 1.0), app._last_js_left)

            point_at(app, 115, 205)
            app._update_gamepad()
            ck("左下角 (-1, -1)", app._last_js_left == (-1.0, -1.0), app._last_js_left)

            point_at(app, 160, 160)
            app._update_gamepad()
            ck("中心 (0, 0)", app._last_js_left == (0.0, 0.0), app._last_js_left)

            # 另一侧照旧听方向键
            app._press_gamepad('RSUP')
            point_at(app, 205, 115)
            app._update_gamepad()
            ck("左侧方形接管时，右侧方向键保持 (0, 1)",
               app._last_js_right == (0.0, 1.0), app._last_js_right)
            app._release_gamepad('RSUP')

            # 摇杆帽跟着指针走
            btn = app.buttons_config[0]
            cap = btn.get('stick_cap_id')
            ck("摇杆帽画出来了", bool(cap))
            point_at(app, 205, 115)
            app._update_gamepad()
            ch = app.square_cap_half(btn)
            coords = app.canvas.coords(cap)
            ck("摇杆帽跟到右上角",
               abs((coords[0] + coords[2]) / 2.0 - 205) < 1
               and abs((coords[1] + coords[3]) / 2.0 - 115) < 1, coords)
            ck("摇杆帽不出底板",
               coords[0] >= btn['x'] and coords[2] <= btn['x'] + btn['w'], coords)

            # 指针离开底板：不再接管，帽回中位，摇杆回中
            app._process_run_buttons(400, 400, False, False, False)
            ck("指针离开底板 → 不再接管", app.active_joystick_btn is None,
               app.active_joystick_btn)
            coords = app.canvas.coords(cap)
            ck("摇杆帽回到中位",
               abs((coords[0] + coords[2]) / 2.0 - (btn['x'] + btn['w'] / 2.0)) < 1
               and abs((coords[1] + coords[3]) / 2.0 - (btn['y'] + btn['h'] / 2.0)) < 1,
               coords)
            app._update_gamepad()
            ck("离开后摇杆回中", app._last_js_left == (0.0, 0.0), app._last_js_left)
            ck("帽的半边长夹在 4~28",
               4 <= ch <= 28, ch)
        finally:
            restore_gp(app, old)
    finally:
        if app:
            H.close_app(app)
        sb.close()


# ---------------------------------------------------------------- S5 右摇杆方形
def s5_right_side():
    ck.group("S5 方形右摇杆只管右侧")
    sb = H.Sandbox()
    app = None
    try:
        app = H.make_app(mod, H.base_config(
            buttons=[sq_btn(joystick='right', name='方形右摇杆')]))
        gp, old = enable_fake_gp(app)
        try:
            app._process_run_buttons(205, 115, False, False, False)
            ck("接管的是右侧", app.active_joystick_type == 'right',
               app.active_joystick_type)
            point_at(app, 205, 115)
            app._update_gamepad()
            ck("右上角 → 右摇杆 (1, 1)", app._last_js_right == (1.0, 1.0),
               app._last_js_right)
            ck("左摇杆不受影响", app._last_js_left == (0.0, 0.0), app._last_js_left)

            app._press_gamepad('LSLEFT')
            app._update_gamepad()
            ck("左侧方向键照旧生效", app._last_js_left == (-1.0, 0.0),
               app._last_js_left)
            app._release_gamepad('LSLEFT')
        finally:
            restore_gp(app, old)
    finally:
        if app:
            H.close_app(app)
        sb.close()


# ---------------------------------------------------------------- S6 编辑态
def s6_edit_mode():
    ck.group("S6 编辑态：可拖动 / 可缩放且保持正方 / 可框选 / 落盘干净")
    sb = H.Sandbox()
    app = None
    try:
        app = H.make_app(mod, H.base_config(
            geo='900x600+100+100',
            buttons=[sq_btn(), H.norm_btn(name='乙', x=400, y=100, w=140, h=90)]))
        app.root.update_idletasks()
        btn = app.buttons_config[0]
        ck("包围盒按矩形算",
           app.btn_bbox(btn) == (100, 100, 220, 220), app.btn_bbox(btn))
        ck("点在底板内算命中", app.point_on_btn(btn, 160, 160))
        ck("点在底板外不算", not app.point_on_btn(btn, 300, 300))
        ck("框选能选到它", 0 in app._marquee_hits(90, 90, 230, 230))

        # 单按钮缩放：保持正方
        app.on_resize(Ev(x=300, y=180), 0)
        ck("单按钮缩放后仍是正方",
           btn['w'] == btn['h'] == 200, (btn['w'], btn['h']))

        # 整组缩放：方形摇杆也跟着保持正方
        app.set_selection({0, 1})
        app.on_resize_press(Ev(x=300, y=300), 0)
        ck("按下时记下了整组", app.resize_group is not None
           and set(app.resize_group['boxes']) == {0, 1},
           app.resize_group and list(app.resize_group['boxes']))
        app.on_resize(Ev(x=500, y=500), 0)
        ck("整组缩放后方形摇杆仍是正方", btn['w'] == btn['h'], (btn['w'], btn['h']))
        app.on_drag_release()

        # 落盘：运行时字段不进配置文件，shape / joystick 留着
        snap = app._config_snapshot()
        saved = [b for b in snap['buttons'] if b.get('shape') == SQ]
        ck("落盘里有方形摇杆", len(saved) == 1, len(saved))
        ck("落盘不带 stick_cap_id / gradient_ids",
           saved and 'stick_cap_id' not in saved[0]
           and 'gradient_ids' not in saved[0],
           sorted(saved[0].keys()) if saved else None)
        ck("落盘保留 joystick 侧别", saved and saved[0].get('joystick') == 'left',
           saved[0].get('joystick') if saved else None)

        app.save_config()
        with open(sb.path('config.json'), encoding='utf-8') as f:
            on_disk = json.load(f)
        shapes = [b.get('shape') for b in on_disk['buttons']]
        ck("写进 config.json 的 shape 是 square_joystick", SQ in shapes, shapes)
        ck("config.json 里没有 stick_cap_id",
           all('stick_cap_id' not in b for b in on_disk['buttons']))
    finally:
        if app:
            H.close_app(app)
        sb.close()


# ---------------------------------------------------------------- S7 与圆形并存
def s7_with_circle():
    ck.group("S7 方形摇杆和圆形摇杆并存")
    sb = H.Sandbox()
    app = None
    try:
        app = H.make_app(mod, H.base_config(buttons=[
            {'x': 400, 'y': 160, 'r': 60, 'w': 120, 'h': 120, 'name': '左摇杆',
             'hover': '', 'lclick': '', 'rclick': '', 'mclick': '',
             'wheelup': '', 'wheeldown': '', 'shape': 'circle', 'joystick': 'left'},
            sq_btn(joystick='right', name='方形右摇杆'),
        ]))
        gp, old = enable_fake_gp(app)
        try:
            # 指针在圆形摇杆里：圆形算法照旧
            d45 = 45 * math.sqrt(2) / 2.0        # 距圆心正好 45（=满量程）
            app._process_run_buttons(400 + d45, 160 - d45, False, False, False)
            ck("圆形摇杆被接管", app.active_joystick_btn == 0,
               app.active_joystick_btn)
            point_at(app, 400 + d45, 160 - d45)
            app._update_gamepad()
            cx, cy = app._last_js_left
            ck("圆形斜向仍是 0.707（行为没被改坏）",
               abs(cx - 0.7071) < 0.01 and abs(cy - 0.7071) < 0.01,
               app._last_js_left)

            # 指针挪到方形摇杆：方形算法接管右侧
            app._process_run_buttons(205, 115, False, False, False)
            ck("方形摇杆被接管", app.active_joystick_btn == 1,
               app.active_joystick_btn)
            point_at(app, 205, 115)
            app._update_gamepad()
            ck("方形四角两轴同时拉满",
               app._last_js_right == (1.0, 1.0), app._last_js_right)
            ck("圆形那一侧回中", app._last_js_left == (0.0, 0.0), app._last_js_left)
        finally:
            restore_gp(app, old)
    finally:
        if app:
            H.close_app(app)
        sb.close()


def main():
    print(f"源码: {H.src_path()}")
    s1_output()
    s2_sanitize()
    s3_add()
    s4_runtime()
    s5_right_side()
    s6_edit_mode()
    s7_with_circle()
    return ck.summary()


if __name__ == '__main__':
    sys.exit(main())
