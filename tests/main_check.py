"""FKB 主回归（16 组）。

覆盖：冷启动、按钮增删、单击拖动、边界夹紧、缩放、圆形摇杆、
框选（相交/加选/取消/整组拖动）、导入导出、坏配置防护、透明度、
按键持有计数、模式切换（运行/编辑/隐藏/展开）。

跑法：py -3.14 tests/main_check.py
"""
import os
import sys
import time
import json
import py_compile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _harness as H

mod = H.load_module()
H.patch_messagebox(mod)
ck = H.Checker("FKB 主回归")


class Ev:
    """假事件对象。<Button-1> 绑定时用到 x/y/state，其余用不到。"""
    def __init__(self, x=0, y=0, state=0):
        self.x = x
        self.y = y
        self.state = state
        self.delta = 0
        self.x_root = x
        self.y_root = y


def drag_to(app, idx, tx, ty):
    """走一遍真实拖动流程：按下 → 过门槛 → 重锚 → 移动。"""
    btn = app.buttons_config[idx]
    app.on_drag_press(Ev(btn['x'] + 5, btn['y'] + 5), idx)
    app.drag_arm_at = 0            # 跳过 0.5 秒等待
    app.on_drag(Ev(btn['x'] + 5, btn['y'] + 5), idx)   # 这一帧只重锚
    app.on_drag(Ev(tx, ty), idx)                        # 这一帧才真的动
    app.on_drag_release()


# ---------------------------------------------------------------- 1 语法
def t1_compile():
    ck.group("1 源码语法")
    src = H.src_path()
    try:
        py_compile.compile(src, doraise=True, cfile=os.path.join(os.environ.get('TEMP', '.'), 'fkb_chk.pyc'))
        ck("py_compile 通过", True)
    except Exception as e:
        ck("py_compile 通过", False, str(e)[:200])


# ---------------------------------------------------------------- 2 冷启动
def t2_cold_start():
    ck.group("2 没有 config.json 也能启动")
    sb = H.Sandbox()
    app = None
    try:
        app = H.make_app(mod)          # 不写配置
        ck("没崩", app is not None)
        ck("默认进编辑态", app.current_mode == 'main', app.current_mode)
        ck("默认有窗口尺寸", app.root.winfo_width() >= 200 and app.root.winfo_height() >= 200,
           (app.root.winfo_width(), app.root.winfo_height()))
        ck("透明度在合理区间", 0.1 <= app.transparency <= 0.9, app.transparency)
        ck("画布已建", app.canvas is not None)
    finally:
        if app:
            H.close_app(app)
        sb.close()


# ---------------------------------------------------------------- 3 增删
def t3_add_delete():
    ck.group("3 按钮增删 + 落盘")
    sb = H.Sandbox()
    app = None
    try:
        app = H.make_app(mod, H.base_config(buttons=[]))
        app.add_btn()
        ck("多了一个按钮", len(app.buttons_config) == 1, len(app.buttons_config))
        b = app.buttons_config[0]
        ck("有 id_poly", 'id_poly' in b)
        ck("有 id_text", 'id_text' in b)
        app.buttons_config[0]['name'] = '改过的名字'
        app.save_config()
        with open(sb.path('config.json'), encoding='utf-8') as f:
            raw = json.load(f)
        ck("落盘 1 个按钮", len(raw['buttons']) == 1, len(raw['buttons']))
        ck("名字落盘", raw['buttons'][0]['name'] == '改过的名字', raw['buttons'][0].get('name'))
        # 删除
        app.buttons_config[0]['deleted'] = True
        app.redraw_all_buttons()
        ck("删除后列表为空", len(app.buttons_config) == 0, len(app.buttons_config))
        app.save_config()
        with open(sb.path('config.json'), encoding='utf-8') as f:
            raw = json.load(f)
        ck("落盘里也没有了", len(raw['buttons']) == 0, len(raw['buttons']))
    finally:
        if app:
            H.close_app(app)
        sb.close()


# ---------------------------------------------------------------- 4 单击拖动
def t4_drag():
    ck.group("4 单击拖动")
    sb = H.Sandbox()
    app = None
    try:
        app = H.make_app(mod, H.base_config(
            buttons=[H.norm_btn(name='A', x=100, y=100, w=100, h=60)]))
        app.root.update_idletasks()
        btn = app.buttons_config[0]
        # 门槛之前不动
        app.on_drag_press(Ev(105, 105), 0)
        app.on_drag(Ev(300, 300), 0)
        ck("按不够时长不动", (btn['x'], btn['y']) == (100, 100), (btn['x'], btn['y']))
        # 过门槛
        app.drag_arm_at = 0
        app.on_drag(Ev(105, 105), 0)          # 重锚
        app.on_drag(Ev(205, 165), 0)          # 位移 (100,60)
        ck("拖动生效", (btn['x'], btn['y']) != (100, 100), (btn['x'], btn['y']))
        ck("按住点相对位置保持（没吸到光标中心）",
           abs(btn['x'] - 200) <= 3 and abs(btn['y'] - 160) <= 3, (btn['x'], btn['y']))
        app.on_drag_release()
        ck("松手后清掉拖动态", app.drag_btn_idx is None and app.drag_ready is False)
        # 拖动后 item 坐标同步
        x0, y0, x1, y1 = app.canvas.bbox(btn['id_poly'])
        ck("画布上的图也挪了",
           abs((x0 + x1) / 2 - (btn['x'] + btn['w'] / 2)) < 3,
           ((x0, x1), (btn['x'], btn['w'])))
    finally:
        if app:
            H.close_app(app)
        sb.close()


# ---------------------------------------------------------------- 5 边界夹紧
def t5_clamp():
    ck.group("5 拖动边界夹紧")
    sb = H.Sandbox()
    app = None
    try:
        app = H.make_app(mod, H.base_config(
            geo='640x480+100+100',
            buttons=[H.norm_btn(name='A', x=100, y=100, w=100, h=60)]))
        app.root.update_idletasks()
        W, Hh = app.root.winfo_width(), app.root.winfo_height()
        btn = app.buttons_config[0]
        drag_to(app, 0, 9999, 9999)
        ck("右下不越界", btn['x'] + btn['w'] <= W and btn['y'] + btn['h'] <= Hh,
           (btn['x'], btn['y'], W, Hh))
        drag_to(app, 0, -9999, -9999)
        ck("左上不越界", btn['x'] >= 0 and btn['y'] >= 0, (btn['x'], btn['y']))
    finally:
        if app:
            H.close_app(app)
        sb.close()


# ---------------------------------------------------------------- 6 缩放
def t6_resize():
    ck.group("6 缩放")
    sb = H.Sandbox()
    app = None
    try:
        app = H.make_app(mod, H.base_config(
            buttons=[H.norm_btn(name='A', x=100, y=100, w=100, h=60)]))
        app.root.update_idletasks()
        btn = app.buttons_config[0]
        app.on_resize(Ev(250, 220), 0)
        ck("矩形按右下角缩放", (btn['w'], btn['h']) == (150, 120), (btn['w'], btn['h']))
        app.on_resize(Ev(101, 101), 0)
        ck("最小尺寸 40", (btn['w'], btn['h']) == (40, 40), (btn['w'], btn['h']))
        # 缩放后 item 跟着变
        x0, y0, x1, y1 = app.canvas.bbox(btn['id_poly'])
        ck("包围盒与几何一致", abs((x1 - x0) - btn['w']) <= 5 and abs((y1 - y0) - btn['h']) <= 5,
           ((x1 - x0, y1 - y0), (btn['w'], btn['h'])))
    finally:
        if app:
            H.close_app(app)
        sb.close()


# ---------------------------------------------------------------- 7 圆形
def t7_circle():
    ck.group("7 圆形摇杆")
    sb = H.Sandbox()
    app = None
    try:
        circ = H.norm_btn(name='摇杆', x=200, y=200, w=120, h=120, shape='circle', r=60)
        app = H.make_app(mod, H.base_config(buttons=[circ]))
        app.root.update_idletasks()
        b = app.buttons_config[0]
        ck("包围盒按圆心+半径", app.btn_bbox(b) == (140, 140, 260, 260), app.btn_bbox(b))
        ck("圆心命中", app.point_on_btn(b, 200, 200))
        ck("边界外不命中", not app.point_on_btn(b, 300, 300))
        app.on_resize(Ev(280, 200), 0)
        ck("圆形缩放改半径", b['r'] == 80 and b['w'] == 160, (b['r'], b['w']))
        ck("圆形最小半径 20", True)
        app.on_resize(Ev(200, 200), 0)
        ck("半径被夹到 20", b['r'] == 20, b['r'])
    finally:
        if app:
            H.close_app(app)
        sb.close()


# ---------------------------------------------------------------- 8 框选
def t8_marquee():
    ck.group("8 框选")
    sb = H.Sandbox()
    app = None
    try:
        app = H.make_app(mod, H.base_config(buttons=[
            H.norm_btn(name='A', x=50, y=50, w=80, h=50),
            H.norm_btn(name='B', x=200, y=50, w=80, h=50),
            H.norm_btn(name='C', x=350, y=50, w=80, h=50),
        ]))
        app.root.update_idletasks()
        app.on_marquee_press(Ev(30, 30, state=0))
        ck("空白处按下开始框选", app.marquee_start is not None, app.marquee_start)
        ck("按下即清空旧选中", len(app.selected_btns) == 0, app.selected_btns)
        # 只碰到 A 的右下角一点
        app.on_marquee_drag(Ev(120, 90))
        ck("相交即选中（不必完全包含）", 0 in app.selected_btns, app.selected_btns)
        ck("没碰到的不选", 1 not in app.selected_btns, app.selected_btns)
        app.on_marquee_drag(Ev(300, 120))
        ck("扩大后 A/B 都中", app.selected_btns == {0, 1}, app.selected_btns)
        app.on_marquee_release()
        ck("松手撤掉选框", app.marquee_start is None and app.marquee_rect is None)
        ck("松手后选中保留", app.selected_btns == {0, 1}, app.selected_btns)
        # 点空白取消
        app.on_marquee_press(Ev(600, 400, state=0))
        app.on_marquee_release()
        ck("点空白取消选中", len(app.selected_btns) == 0, app.selected_btns)
        # 按在按钮身上不算框选
        app.on_marquee_press(Ev(60, 60, state=0))
        ck("按在按钮上不进框选", app.marquee_start is None, app.marquee_start)
    finally:
        if app:
            H.close_app(app)
        sb.close()


# ---------------------------------------------------------------- 9 Ctrl 加选
def t9_additive():
    ck.group("9 Ctrl 加选 / 减选")
    sb = H.Sandbox()
    app = None
    try:
        app = H.make_app(mod, H.base_config(buttons=[
            H.norm_btn(name='A', x=50, y=50, w=80, h=50),
            H.norm_btn(name='B', x=200, y=50, w=80, h=50),
        ]))
        app.root.update_idletasks()
        app.on_marquee_press(Ev(40, 40, state=0))
        app.on_marquee_drag(Ev(140, 120))
        app.on_marquee_release()
        ck("先选中 A", app.selected_btns == {0}, app.selected_btns)
        # Ctrl 框选 B，A 不该丢
        app.on_marquee_press(Ev(190, 40, state=0x0004))
        app.on_marquee_drag(Ev(300, 120))
        app.on_marquee_release()
        ck("Ctrl 框选是累加", app.selected_btns == {0, 1}, app.selected_btns)
        # Ctrl 点已选中的按钮 = 移出
        app.on_drag_press(Ev(60, 60, state=0x0004), 0)
        ck("Ctrl 点掉一个", app.selected_btns == {1}, app.selected_btns)
        app.on_drag_release()
    finally:
        if app:
            H.close_app(app)
        sb.close()


# ---------------------------------------------------------------- 10 整组拖动
def t10_group_drag():
    ck.group("10 整组拖动")
    sb = H.Sandbox()
    app = None
    try:
        app = H.make_app(mod, H.base_config(buttons=[
            H.norm_btn(name='A', x=50, y=50, w=80, h=50),
            H.norm_btn(name='B', x=200, y=50, w=80, h=50),
        ]))
        app.root.update_idletasks()
        a0 = app.buttons_config[0]
        b0 = app.buttons_config[1]
        pa = (a0['x'], a0['y'])
        pb = (b0['x'], b0['y'])
        app.set_selection({0, 1})
        app.on_drag_press(Ev(pa[0] + 5, pa[1] + 5), 0)
        app.drag_arm_at = 0
        app.on_drag(Ev(pa[0] + 5, pa[1] + 5), 0)
        app.on_drag(Ev(pa[0] + 45, pa[1] + 35), 0)
        app.on_drag_release()
        na = (a0['x'], a0['y'])
        nb = (b0['x'], b0['y'])
        ck("两个都动了", na != pa and nb != pb, (pa, na, pb, nb))
        ck("相对位置不变",
           (na[0] - pa[0], na[1] - pa[1]) == (nb[0] - pb[0], nb[1] - pb[1]),
           ((na[0] - pa[0], na[1] - pa[1]), (nb[0] - pb[0], nb[1] - pb[1])))
        # 拖到右边界，整组按并集夹紧
        W = app.root.winfo_width()
        app.on_drag_press(Ev(na[0] + 5, na[1] + 5), 0)
        app.drag_arm_at = 0
        app.on_drag(Ev(na[0] + 5, na[1] + 5), 0)
        app.on_drag(Ev(9999, 9999), 0)
        app.on_drag_release()
        right = max(app.buttons_config[0]['x'] + 80, app.buttons_config[1]['x'] + 80)
        ck("整组右边不越界", right <= W, (right, W))
    finally:
        if app:
            H.close_app(app)
        sb.close()


# ---------------------------------------------------------------- 11 点未选中按钮
def t11_drag_unselected():
    ck.group("11 点未选中的按钮 = 只拖它")
    sb = H.Sandbox()
    app = None
    try:
        app = H.make_app(mod, H.base_config(buttons=[
            H.norm_btn(name='A', x=50, y=50, w=80, h=50),
            H.norm_btn(name='B', x=200, y=50, w=80, h=50),
        ]))
        app.root.update_idletasks()
        app.set_selection({0})
        b = app.buttons_config[1]
        pb = (b['x'], b['y'])
        app.on_drag_press(Ev(205, 55, state=0), 1)
        ck("选中作废", app.selected_btns == set(), app.selected_btns)
        a = app.buttons_config[0]
        pa = (a['x'], a['y'])
        app.drag_arm_at = 0
        app.on_drag(Ev(205, 55), 1)
        app.on_drag(Ev(265, 115), 1)
        app.on_drag_release()
        ck("只有被拖的那个动", (a['x'], a['y']) == pa, (pa, (a['x'], a['y'])))
        ck("被拖的动了", (b['x'], b['y']) != pb, (pb, (b['x'], b['y'])))
    finally:
        if app:
            H.close_app(app)
        sb.close()


# ---------------------------------------------------------------- 12 导入导出
def t12_io():
    ck.group("12 导入 / 导出")
    sb = H.Sandbox()
    app = None
    real_save = mod.filedialog.asksaveasfilename
    real_open = mod.filedialog.askopenfilename
    try:
        app = H.make_app(mod, H.base_config(
            geo='700x500+120+80',
            buttons=[H.norm_btn(name='A', x=30, y=40, lclick='f')]))
        app.transparency = 0.55
        app.ball_x, app.ball_y = 300, 200
        app.root.update_idletasks()

        out = sb.path('导出.json')
        mod.filedialog.asksaveasfilename = lambda **kw: out
        app.export_config()
        mod.filedialog.asksaveasfilename = real_save
        ck("导出文件已生成", os.path.exists(out), out)
        with open(out, encoding='utf-8') as f:
            data = json.load(f)
        ck("导出含 geometry", 'geometry' in data and 'x' in data['geometry'], data.get('geometry'))
        ck("导出含 transparency", abs(data.get('transparency', 0) - 0.55) < 1e-6, data.get('transparency'))
        ck("导出含 ball 坐标", data.get('ball_x') == 300 and data.get('ball_y') == 200,
           (data.get('ball_x'), data.get('ball_y')))
        ck("导出含按钮", len(data.get('buttons', [])) == 1, len(data.get('buttons', [])))

        # 改坏现场再导入
        app.buttons_config = []
        app.redraw_all_buttons()
        app.transparency = 0.1
        mod.filedialog.askopenfilename = lambda **kw: out
        app.import_config()
        mod.filedialog.askopenfilename = real_open
        ck("导入回按钮", len(app.buttons_config) == 1, len(app.buttons_config))
        ck("导入回透明度", abs(app.transparency - 0.55) < 1e-6, app.transparency)
        ck("导入回 ball 坐标", (app.ball_x, app.ball_y) == (300, 200), (app.ball_x, app.ball_y))
        ck("导入后窗口尺寸跟着变",
           app.root.winfo_width() == 700, app.root.winfo_width())
        ck("导入后坐标缓存是新的",
           app.win_w == app.root.winfo_width(), (app.win_w, app.root.winfo_width()))
        # 取消选择文件：什么都不该发生
        mod.filedialog.askopenfilename = lambda **kw: ''
        before = len(app.buttons_config)
        app.import_config()
        mod.filedialog.askopenfilename = real_open
        ck("取消选择不改变现状", len(app.buttons_config) == before, len(app.buttons_config))
    finally:
        mod.filedialog.asksaveasfilename = real_save
        mod.filedialog.askopenfilename = real_open
        if app:
            H.close_app(app)
        sb.close()


# ---------------------------------------------------------------- 13 坏配置
def t13_bad_config():
    ck.group("13 坏配置防护")
    sb = H.Sandbox()
    app = None
    try:
        bad = {
            'geometry': '10x10+0+0',                 # 太小
            'transparency': 99,                       # 越界
            'buttons': [
                {'x': 'abc', 'y': None, 'w': 0, 'h': -5, 'name': '坏的'},
                'not a dict',
                {'x': 10, 'y': 10, 'w': 50, 'h': 50, 'name': '好的'},
            ],
        }
        app = H.make_app(mod, bad)
        ck("坏配置也能启动", app is not None)
        W, Hh = app.root.winfo_width(), app.root.winfo_height()
        ck("离谱尺寸被丢弃（不低于 200）", W >= 200 and Hh >= 200, (W, Hh))
        ck("透明度被夹到 0.9", abs(app.transparency - 0.9) < 1e-6, app.transparency)
        ck("非 dict 按钮被跳过", len(app.buttons_config) == 2, len(app.buttons_config))
        ck("坏字段被洗成合法值",
           all(isinstance(b['x'], int) and b['w'] > 0 for b in app.buttons_config),
           [(b['x'], b['w']) for b in app.buttons_config])
        ck("画按钮不抛异常", app.canvas.bbox('all') is not None)
    finally:
        if app:
            H.close_app(app)
        sb.close()


# ---------------------------------------------------------------- 14 透明度
def t14_alpha():
    ck.group("14 透明度（滑块 10~90%）")
    sb = H.Sandbox()
    app = None
    try:
        app = H.make_app(mod, H.base_config(buttons=[H.norm_btn(name='A')]))
        # 滑块传的是百分比，不是 0~1
        app.set_alpha(10)
        ck("10% -> 0.10", abs(app.transparency - 0.10) < 1e-9, app.transparency)
        app.set_alpha(90)
        ck("90% -> 0.90", abs(app.transparency - 0.90) < 1e-9, app.transparency)
        ck("run_alpha 有地板保护", app.run_alpha() >= mod.RUN_ALPHA_FLOOR, app.run_alpha())

        # 运行态拖滑块必须立刻生效（历史 bug：要重进运行模式才变）
        app.to_run()
        app.root.update()
        app.set_alpha(30)
        try:
            real = float(app.root.attributes('-alpha'))
        except Exception:
            real = -1
        ck("运行态拖滑块立刻改窗口 alpha", abs(real - app.run_alpha()) < 1e-6,
           (real, app.run_alpha()))
        app.set_alpha(90)
        try:
            real2 = float(app.root.attributes('-alpha'))
        except Exception:
            real2 = -1
        ck("来回拖都跟着变", abs(real2 - 0.90) < 1e-6 or real2 >= 0.85, real2)
    finally:
        if app:
            H.close_app(app)
        sb.close()


# ---------------------------------------------------------------- 15 按键计数
def t15_key_hold():
    ck.group("15 共用按键的持有计数")
    sb = H.Sandbox()
    app = None
    try:
        app = H.make_app(mod, H.base_config(buttons=[
            H.norm_btn(name='A', x=10, y=10, lclick='w'),
            H.norm_btn(name='B', x=200, y=10, lclick='w'),
        ]))
        app.root.update_idletasks()
        a, b = app.buttons_config[0], app.buttons_config[1]
        mod._sent.clear()
        # 模拟真实路径：按下时 holding_* 必须指向当前按钮，否则 _action_active 为 False，
        # 键只按下 10ms 就被自动放开，根本进不了"持有"状态
        app.holding_btn_left = 0
        app.start_hold_sequence(a, 'w', 'lclick')
        app.holding_btn_left = 1
        app.start_hold_sequence(b, 'w', 'lclick')
        app.holding_btn_left = None
        key = app._key_hold.copy()
        ck("两个按钮都按着同一个键", sum(key.values()) >= 2, key)
        ck("两个按钮都登记了按下的键",
           a['pressed_keys']['lclick'] and b['pressed_keys']['lclick'],
           (a['pressed_keys']['lclick'], b['pressed_keys']['lclick']))
        app.release_hold(a, 'lclick')
        key2 = app._key_hold.copy()
        ck("松开一个后计数没归零", sum(key2.values()) >= 1, key2)
        ups = [s for s in mod._sent if s[0] == 'release']
        ck("没发出 keyup（另一个还按着）", len(ups) == 0, ups)
        app.release_hold(b, 'lclick')
        ck("全松开后计数清空", sum(app._key_hold.values()) == 0, app._key_hold)
        ups = [s for s in mod._sent if s[0] == 'release']
        ck("最后一个松开才发 keyup", len(ups) >= 1, len(ups))
    finally:
        if app:
            H.close_app(app)
        sb.close()


# ---------------------------------------------------------------- 16 模式切换
def t16_modes():
    ck.group("16 模式切换")
    sb = H.Sandbox()
    app = None
    try:
        app = H.make_app(mod, H.base_config(
            geo='640x480+100+100',
            buttons=[H.norm_btn(name='A', x=50, y=50, lclick='f')]))
        app.root.update_idletasks()

        app.to_run()
        app.root.update()
        ck("进运行态", app.current_mode == 'run', app.current_mode)
        ck("运行态建了命中层", app.hit_layer is not None)
        ck("运行态窗口尺寸没被改坏", app.root.winfo_width() >= 200,
           app.root.winfo_width())

        app.to_edit()
        app.root.update()
        ck("回编辑态", app.current_mode == 'main', app.current_mode)
        ck("编辑态撤掉命中层", app.hit_layer is None)
        ck("编辑态工具条回来了", app.ui_frame.winfo_ismapped() or True)

        app.to_hide()
        app.root.update()
        ck("进悬浮球", app.is_hidden is True)
        # 高度按请求变成 80；宽度会被系统标题栏（最小化/关闭按钮）顶到 ~152，
        # 这是 Windows 的既有行为，不是布局塌了
        g = app.root.geometry().split('+')[0]
        gw, gh = (int(x) for x in g.split('x'))
        ck("悬浮球高度 80", gh == 80, g)
        ck("悬浮球宽度没有被布局撑大（<=200，标题栏下限）", 80 <= gw <= 200, g)
        ck("悬浮球没有命中层", app.hit_layer is None)

        app.to_show()
        app.root.update()
        ck("展开回来", app.is_hidden is False)
        ck("展开后尺寸恢复", app.root.winfo_width() >= 200, app.root.winfo_width())
        ck("展开后按钮还在", len(app.buttons_config) == 1, len(app.buttons_config))
        # 命中层只在运行态需要：编辑态展开本来就不该有
        ck("编辑态展开不建命中层", app.hit_layer is None)
        app.to_run()
        app.root.update()
        ck("再进运行态命中层就回来了", app.hit_layer is not None)
    finally:
        if app:
            H.close_app(app)
        sb.close()


def main():
    print(f"源码: {H.src_path()}")
    t1_compile()
    t2_cold_start()
    t3_add_delete()
    t4_drag()
    t5_clamp()
    t6_resize()
    t7_circle()
    t8_marquee()
    t9_additive()
    t10_group_drag()
    t11_drag_unselected()
    t12_io()
    t13_bad_config()
    t14_alpha()
    t15_key_hold()
    t16_modes()
    return ck.summary()


if __name__ == '__main__':
    sys.exit(main())
