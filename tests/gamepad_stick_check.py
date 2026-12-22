# -*- coding: utf-8 -*-
"""手柄设置（图形界面 + 独立左右摇杆方向/按下）专项。

覆盖 2026-12-22 需求：
  · 手柄选择器改成 Xbox 精英手柄风格图形界面，点部件插入 gp: 指令
  · 新增独立的左右摇杆 上/下/左/右 与 按下（L3/R3）：
      - 左右摇杆方向是模拟量指令（gp:LSUP…），两侧互不影响，斜向自动归一
      - 同一方向多个按钮按住用计数，松开一个不会把另一个的方向也放掉
      - 摇杆按下走按键位（LS/RS，别名 L3/R3），十字键是另一组独立按键位（DUP…）
      - 与屏幕模拟摇杆并存：模拟摇杆只覆盖自己那一侧，另一侧照旧听方向键的

跑法：py -3.14 tests/gamepad_stick_check.py
"""
import os
import sys
import tkinter as tk

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _harness as H

mod = H.load_module()
ck = H.Checker("手柄设置")


class FakeGP:
    """假的手柄对象：只记录调用，验证按下的按键位和摇杆模拟量。"""

    def __init__(self):
        self.calls = []
        self.buttons = set()
        self.l_js = (0.0, 0.0)
        self.r_js = (0.0, 0.0)

    def press_button(self, button=0):
        self.calls.append(('press', button))
        self.buttons.add(button)

    def release_button(self, button=0):
        self.calls.append(('release', button))
        self.buttons.discard(button)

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
        self.buttons.clear()
        self.l_js = (0.0, 0.0)
        self.r_js = (0.0, 0.0)


def with_app(fn):
    app = None
    sb = H.Sandbox()
    try:
        app = H.make_app(mod, config=H.base_config(
            geo='640x480+100+100',
            buttons=[H.norm_btn(name='A', x=50, y=50, lclick='f')]))
        fn(app)
    finally:
        if app:
            H.close_app(app)
        sb.close()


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


def restore_gp(app, gp, old):
    app.gamepad = None
    mod.VGAMEPAD_AVAILABLE = old


def t1_mapping():
    ck.group("指令字典")
    ck("十字键 DUP/DDOWN/DLEFT/DRIGHT = 方向位",
       (mod.GP_BUTTONS['DUP'], mod.GP_BUTTONS['DDOWN'],
        mod.GP_BUTTONS['DLEFT'], mod.GP_BUTTONS['DRIGHT']) == (1, 2, 4, 8),
       mod.GP_BUTTONS.get('DUP'))
    ck("左摇杆按下 LS=0x40，别名 L3 同值",
       mod.GP_BUTTONS['LS'] == 0x40 and mod.GP_BUTTONS['L3'] == 0x40)
    ck("右摇杆按下 RS=0x80，别名 R3 同值",
       mod.GP_BUTTONS['RS'] == 0x80 and mod.GP_BUTTONS['R3'] == 0x80)
    ck("左摇杆四向独立存在",
       mod.GP_STICK_DIRS['LSUP'] == ('left', 'up')
       and mod.GP_STICK_DIRS['LSDOWN'] == ('left', 'down')
       and mod.GP_STICK_DIRS['LSLEFT'] == ('left', 'left')
       and mod.GP_STICK_DIRS['LSRIGHT'] == ('left', 'right'))
    ck("右摇杆四向独立存在",
       mod.GP_STICK_DIRS['RSUP'] == ('right', 'up')
       and mod.GP_STICK_DIRS['RSDOWN'] == ('right', 'down')
       and mod.GP_STICK_DIRS['RSLEFT'] == ('right', 'left')
       and mod.GP_STICK_DIRS['RSRIGHT'] == ('right', 'right'))
    ck("摇杆方向不在按键位表里（不会走 press_button）",
       all(k not in mod.GP_BUTTONS for k in mod.GP_STICK_DIRS))
    ck("旧配置 LUP/RUP 仍映射到十字键（兼容）",
       mod.GP_BUTTONS['LUP'] == 1 and mod.GP_BUTTONS['RUP'] == 1)
    ck("is_gamepad_code 认新指令", mod.is_gamepad_code('LSUP')
       and mod.is_gamepad_code('RSRIGHT') and mod.is_gamepad_code('DUP')
       and mod.is_gamepad_code('L3'))
    ck("is_gamepad_code 拒绝未知指令", not mod.is_gamepad_code('LSUP+')
       and not mod.is_gamepad_code('FOO'))
    ck("GP_LABELS 覆盖界面所有指令",
       all(k in mod.GP_LABELS for k in list(mod.GP_STICK_DIRS)
           + ['DUP', 'DDOWN', 'DLEFT', 'DRIGHT', 'LS', 'RS',
              'A', 'B', 'X', 'Y', 'LB', 'RB', 'LT', 'RT', 'START', 'SELECT']),
       [k for k in list(mod.GP_STICK_DIRS) + ['DUP', 'LS'] if k not in mod.GP_LABELS])


def t2_parse():
    ck.group("序列解析")
    app = None
    sb = H.Sandbox()
    try:
        app = H.make_app(mod, config=H.base_config(buttons=[H.norm_btn()]))
        seq = app._parse_sequence('gp:LSUP+gp:RSRIGHT+w')
        ck("解析出两条手柄方向 + 一个键盘键",
           seq == [('gamepad', 'LSUP'), ('gamepad', 'RSRIGHT'), ('key', 'w')], seq)
        seq = app._parse_sequence('gp:l3+gp:dup+gp:ridiculous')
        ck("小写归一化，未知 gp 指令丢弃",
           seq == [('gamepad', 'L3'), ('gamepad', 'DUP')], seq)
        seq = app._parse_sequence('gp:A+delay:20+gp:RSDOWN')
        ck("与原有按键/延迟混排正常",
           seq == [('gamepad', 'A'), ('delay', 20), ('gamepad', 'RSDOWN')], seq)
    finally:
        if app:
            H.close_app(app)
        sb.close()


def t3_left_stick_dirs():
    ck.group("左摇杆方向（模拟量）")

    def run(app):
        gp, old = enable_fake_gp(app)
        try:
            app._press_gamepad('LSUP')
            ck("按住左上：左摇杆 y=+1", app._last_js_left == (0.0, 1.0),
               app._last_js_left)
            ck("右摇杆保持中位", app._last_js_right == (0.0, 0.0),
               app._last_js_right)
            ck("方向指令不按任何按键位", gp.buttons == set(), gp.buttons)
            app._press_gamepad('LSRIGHT')
            lx, ly = app._last_js_left
            ck("左摇杆斜向合成并归一到 0.707",
               abs(lx - 0.7071067811865476) < 1e-9
               and abs(ly - 0.7071067811865476) < 1e-9, (lx, ly))
            app._release_gamepad('LSUP')
            ck("松开上只保留右：左摇杆 (1,0)", app._last_js_left == (1.0, 0.0),
               app._last_js_left)
            app._release_gamepad('LSRIGHT')
            ck("全部松开回中", app._last_js_left == (0.0, 0.0), app._last_js_left)
            ck("回中后才发 update",
               gp.l_js == (0.0, 0.0) and gp.calls[-1] == ('update',), gp.calls[-2:])
        finally:
            restore_gp(app, gp, old)

    with_app(run)


def t4_right_independent():
    ck.group("左右摇杆互相独立")

    def run(app):
        gp, old = enable_fake_gp(app)
        try:
            app._press_gamepad('LSUP')
            app._press_gamepad('RSUP')
            ck("左右同时朝上互不影响",
               app._last_js_left == (0.0, 1.0) and app._last_js_right == (0.0, 1.0),
               (app._last_js_left, app._last_js_right))
            app._release_gamepad('RSUP')
            ck("松右摇杆不影响左摇杆",
               app._last_js_left == (0.0, 1.0) and app._last_js_right == (0.0, 0.0),
               (app._last_js_left, app._last_js_right))
            app._press_gamepad('RSLEFT')
            app._press_gamepad('RSDOWN')
            ck("右摇杆斜向（左下）",
               abs(app._last_js_right[0] + 0.7071067811865476) < 1e-9
               and abs(app._last_js_right[1] + 0.7071067811865476) < 1e-9,
               app._last_js_right)
            ck("左摇杆不受右摇杆影响", app._last_js_left == (0.0, 1.0),
               app._last_js_left)
        finally:
            restore_gp(app, gp, old)

    with_app(run)


def t5_hold_count():
    ck.group("同一方向多按钮按住计数")

    def run(app):
        gp, old = enable_fake_gp(app)
        try:
            # 两个按钮都绑 LSUP：各自按下一次
            app._press_gamepad('LSUP')
            app._press_gamepad('LSUP')
            ck("两个按钮按住同一方向仍为 (0,1)",
               app._last_js_left == (0.0, 1.0), app._last_js_left)
            app._release_gamepad('LSUP')
            ck("松开一个按钮不放手", app._last_js_left == (0.0, 1.0),
               app._last_js_left)
            app._release_gamepad('LSUP')
            ck("两个都松开才回中", app._last_js_left == (0.0, 0.0),
               app._last_js_left)
            app._release_gamepad('LSUP')
            ck("多余松开不会变负数", app._stick_dir_hold['left']['up'] == 0,
               app._stick_dir_hold['left']['up'])
        finally:
            restore_gp(app, gp, old)

    with_app(run)


def t6_buttons_and_dpad():
    ck.group("摇杆按下 / 十字键")

    def run(app):
        gp, old = enable_fake_gp(app)
        try:
            app._press_gamepad('LS')
            ck("LS 按下 = 左摇杆键位 0x40", gp.buttons == {0x40}, gp.buttons)
            app._release_gamepad('LS')
            ck("LS 松开", 0x40 not in gp.buttons, gp.buttons)
            app._press_gamepad('R3')
            ck("R3 别名 = 右摇杆键位 0x80", gp.buttons == {0x80}, gp.buttons)
            app._release_gamepad('R3')
            app._press_gamepad('DUP')
            app._press_gamepad('DRIGHT')
            ck("十字键上+右同时按下 = 0x01|0x08",
               gp.buttons == {0x01, 0x08}, gp.buttons)
            ck("十字键不影响摇杆模拟量",
               app._last_js_left == (0.0, 0.0) and app._last_js_right == (0.0, 0.0))
            app._release_gamepad('DUP')
            app._release_gamepad('DRIGHT')
            ck("十字键松开后按键位清空", gp.buttons == set(), gp.buttons)
            app._press_gamepad('LT')
            ck("LT 同时拉满扳机模拟量", gp.buttons == {0x0800}
               and 'lt' in [c[0] for c in gp.calls], gp.buttons)
            app._release_gamepad('LT')
        finally:
            restore_gp(app, gp, old)

    with_app(run)


def t7_reset_paths():
    ck.group("清理路径（切模式 / 进悬浮球 / 收尾）")

    def run(app):
        gp, old = enable_fake_gp(app)
        try:
            app._press_gamepad('LSUP')
            app._press_gamepad('RSDOWN')
            app._release_all_holds()
            ck("_release_all_holds 后方向计数归零",
               all(app._stick_dir_hold[s][d] == 0
                   for s in ('left', 'right')
                   for d in ('up', 'down', 'left', 'right')),
               app._stick_dir_hold)
            ck("_release_all_holds 后摇杆回中",
               app._last_js_left == (0.0, 0.0) and app._last_js_right == (0.0, 0.0),
               (app._last_js_left, app._last_js_right))
            ck("_release_all_holds 真的下发回中",
               gp.l_js == (0.0, 0.0) and gp.r_js == (0.0, 0.0), (gp.l_js, gp.r_js))

            app._press_gamepad('RSUP')
            app._full_reset_glory_joystick()
            ck("荣耀摇杆重置保留方向键按住的右摇杆",
               app._last_js_right == (0.0, 1.0), app._last_js_right)

            app._press_gamepad('LSLEFT')
            app.release_gamepad()
            ck("release_gamepad 清零方向计数",
               all(app._stick_dir_hold[s][d] == 0
                   for s in ('left', 'right')
                   for d in ('up', 'down', 'left', 'right')))
            ck("release_gamepad 把上次下发值归零",
               app._last_js_left == (0.0, 0.0) and app._last_js_right == (0.0, 0.0))
            ck("release_gamepad 销毁手柄引用", app.gamepad is None)
        finally:
            mod.VGAMEPAD_AVAILABLE = old
            app.gamepad = None

    with_app(run)


def t8_mix_analog():
    ck.group("方向键与屏幕模拟摇杆共存")

    def run(app):
        gp, old = enable_fake_gp(app)
        try:
            app._press_gamepad('RSUP')
            app._apply_sticks(left=(0.5, -0.5))
            ck("模拟摇杆覆盖左侧，右侧方向键保持",
               app._last_js_left == (0.5, -0.5) and app._last_js_right == (0.0, 1.0),
               (app._last_js_left, app._last_js_right))
            app._apply_sticks(left=(0.0, 0.0))
            ck("模拟摇杆松开后右侧不受影响",
               app._last_js_left == (0.0, 0.0) and app._last_js_right == (0.0, 1.0),
               (app._last_js_left, app._last_js_right))

            # 屏幕模拟摇杆不活动时，_update_gamepad 不能把方向键按住的方向清零
            app._update_gamepad()
            ck("_update_gamepad 保留方向键值",
               app._last_js_right == (0.0, 1.0), app._last_js_right)
            app._release_gamepad('RSUP')
            app._update_gamepad()
            ck("松开方向键后 _update_gamepad 回中",
               app._last_js_right == (0.0, 0.0), app._last_js_right)
        finally:
            restore_gp(app, gp, old)

    with_app(run)


class FakeEntry:
    def __init__(self):
        self.v = ''

    def get(self):
        return self.v

    def delete(self, a, b):
        self.v = ''

    def insert(self, i, s):
        self.v = s


def find_big_canvas(w):
    for c in w.winfo_children():
        if isinstance(c, tk.Canvas) and c.winfo_width() > 500:
            return c
        r = find_big_canvas(c)
        if r is not None:
            return r
    return None


def _status_text(w):
    """找带 textvariable 的 Label（状态栏），返回它当前的文字。"""
    for c in w.winfo_children():
        if isinstance(c, tk.Label):
            try:
                var = c.cget('textvariable')
            except tk.TclError:
                var = ''
            if var:
                try:
                    return str(c.tk.globalgetvar(var))
                except tk.TclError:
                    return str(c.cget('text'))
        r = _status_text(c)
        if r:
            return r
    return ''


def t9_gui():
    ck.group("图形界面（Xbox 精英手柄）")
    app = None
    sb = H.Sandbox()
    try:
        app = H.make_app(mod, config=H.base_config(
            geo='640x480+100+100',
            buttons=[H.norm_btn(name='A', x=50, y=50, lclick='f')]))
        ent = FakeEntry()
        app.open_gamepad_selector(ent)
        top = [w for w in app.root.winfo_children()
               if w.winfo_class() == 'Toplevel'][-1]
        top.update_idletasks()
        top.update()
        cv = find_big_canvas(top)
        ck("对话框里有手柄画布", cv is not None)
        ck("对话框标题是「手柄设置 …」", '手柄设置' in top.title(), top.title())

        def click(x, y):
            cv.event_generate('<Motion>', x=x, y=y)
            cv.update()
            cv.event_generate('<Button-1>', x=x, y=y)
            cv.update()

        def code_center(code):
            """按 gpclick_XXX 标签取这组部件的包围盒中心，不写死坐标（界面改版不用改测试）。"""
            xs, ys = [], []
            for item in cv.find_withtag(f'gpclick_{code}'):
                x0, y0, x1, y1 = cv.bbox(item)
                xs += [x0, x1]
                ys += [y0, y1]
            if not xs:
                return None
            return ((min(xs) + max(xs)) // 2, (min(ys) + max(ys)) // 2)

        def click_code(code):
            p = code_center(code)
            if p is None:
                return False
            click(*p)
            return True

        def last_code():
            return ent.v.split('+')[-1] if ent.v else ''

        ck("界面上有 24 个可点部件",
           len({t[8:] for it in cv.find_all() for t in cv.gettags(it)
                if t.startswith('gpclick_')}) == 24)

        click_code('A')
        ck("点 A 插入 gp:A", ent.v == 'gp:A', ent.v)
        click_code('X')
        ck("再点 X 组成组合键 gp:A+gp:X", ent.v == 'gp:A+gp:X', ent.v)
        click_code('LSUP')
        ck("点左摇杆向上箭头插入 gp:LSUP", last_code() == 'gp:LSUP', ent.v)
        click_code('LS')
        ck("点左摇杆帽（L3）插入 gp:LS", last_code() == 'gp:LS', ent.v)
        click_code('RSDOWN')
        ck("点右摇杆向下箭头插入 gp:RSDOWN", last_code() == 'gp:RSDOWN', ent.v)
        click_code('RSRIGHT')
        ck("点右摇杆向右箭头插入 gp:RSRIGHT", last_code() == 'gp:RSRIGHT', ent.v)
        click_code('RS')
        ck("点右摇杆帽（R3）插入 gp:RS", last_code() == 'gp:RS', ent.v)
        click_code('DUP')
        ck("点十字键上插入 gp:DUP", last_code() == 'gp:DUP', ent.v)
        click_code('DLEFT')
        ck("点十字键左插入 gp:DLEFT", last_code() == 'gp:DLEFT', ent.v)
        click_code('LB')
        ck("点左肩键插入 gp:LB", last_code() == 'gp:LB', ent.v)
        click_code('RB')
        ck("点右肩键插入 gp:RB", last_code() == 'gp:RB', ent.v)
        click_code('LT')
        ck("点左扳机插入 gp:LT", last_code() == 'gp:LT', ent.v)
        click_code('RT')
        ck("点右扳机插入 gp:RT", last_code() == 'gp:RT', ent.v)
        click_code('SELECT')
        ck("点视图键插入 gp:SELECT", last_code() == 'gp:SELECT', ent.v)
        click_code('START')
        ck("点菜单键插入 gp:START", last_code() == 'gp:START', ent.v)

        # 装饰区（中央 Xbox 键）不绑定任何指令
        before = ent.v
        hit = [t for it in cv.find_overlapping(445, 133, 445, 133)
               for t in cv.gettags(it) if t.startswith('gpclick_')]
        click(445, 133)
        ck("中央 Xbox 键是装饰，不绑定指令", not hit and ent.v == before, (hit, ent.v))

        # 悬停显示名称
        p = code_center('Y')
        cv.event_generate('<Motion>', x=p[0], y=p[1])
        cv.update()
        ck("悬停部件时状态栏显示名称", 'Y' in _status_text(top), _status_text(top))

        # 所有指令插入后都能被解析
        codes = [p[3:].upper() for p in ent.v.split('+')]
        ck("界面上点出的指令全部合法",
           all(mod.is_gamepad_code(c) for c in codes), codes)
    finally:
        if app:
            H.close_app(app)
        sb.close()


def main():
    print(f"源码: {H.src_path()}")
    t1_mapping()
    t2_parse()
    t3_left_stick_dirs()
    t4_right_independent()
    t5_hold_count()
    t6_buttons_and_dpad()
    t7_reset_paths()
    t8_mix_analog()
    t9_gui()
    return ck.summary()


if __name__ == '__main__':
    sys.exit(main())
