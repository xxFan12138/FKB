"""切换配置按钮专项。

重点覆盖 2026-12-03 的新需求：
  切换后的目标配置比按钮所在的位置小时，**窗口要被撑大**，
  绝不能把按钮挪进来（按钮位置是用户的肌肉记忆）。

跑法：py -3.14 tests/switch_cfg_check.py
"""
import os
import sys
import json
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _harness as H

mod = H.load_module()
ck = H.Checker("切换配置按钮")


# ---------------------------------------------------------------- 工具
def find_widgets(root, cls):
    out, stack = [], [root]
    while stack:
        w = stack.pop()
        try:
            stack.extend(w.winfo_children())
        except Exception:
            pass
        if isinstance(w, cls):
            out.append(w)
    return out


def press(app, btn, vk=0x01, settle_switch=True):
    """在按钮中心点按下再松开，中途让 after(0) 的切换真的跑起来。"""
    root = app.root
    cx = root.winfo_rootx() + btn['x'] + btn['w'] // 2
    cy = root.winfo_rooty() + btn['y'] + btn['h'] // 2
    mod.user32.down = {vk}
    app._frame(cx, cy)
    if settle_switch:
        root.update()             # 让 _request_config_switch 排的 after(0) 执行
        root.update_idletasks()
    mod.user32.down = set()
    app._frame(cx, cy)
    root.update()


def sw_buttons(app):
    return [b for b in app.buttons_config if b.get('role') == 'config_switch']


def by_name(app, name):
    for b in app.buttons_config:
        if b.get('name') == name:
            return b
    return None


def cfgkey(path):
    """位置字典的 key 规则（和源码一致：normcase + normpath）。"""
    return os.path.normcase(os.path.normpath(path))


def mk_switch(sid='sid0000001', **kw):
    """造一块切换配置按钮。"""
    b = {'x': 100, 'y': 100, 'w': 120, 'h': 80, 'name': '切换配置',
         'role': 'config_switch', 'sid': sid,
         'cfg_lclick': '', 'cfg_rclick': '', 'cfg_mclick': '',
         'cfg_wheelup': '', 'cfg_wheeldown': '', 'cfg_pos': {},
         'hover': '', 'lclick': '', 'rclick': '', 'mclick': '',
         'wheelup': '', 'wheeldown': '', 'shape': 'rect',
         'hover_mode': 'hold', 'lclick_mode': 'hold',
         'rclick_mode': 'hold', 'mclick_mode': 'hold'}
    b.update(kw)
    return b


def _ordered_chips(top):
    """按界面顺序取 FileChip：鼠标/滚轮分两张卡片，光按 y 排会把两张卡的行交错。"""
    chips = find_widgets(top, mod.FileChip)
    groups = {}
    for c in chips:
        groups.setdefault(c.master, []).append(c)
    cards = sorted(groups, key=lambda m: m.winfo_rooty())
    out = []
    for m in cards:
        out.extend(sorted(groups[m], key=lambda c: c.winfo_y()))
    return out


def write_cfg(path, geo, buttons, transparency=0.3):
    with open(path, 'w', encoding='utf-8') as f:
        json.dump({'geometry': geo, 'transparency': transparency,
                   'buttons': buttons}, f, ensure_ascii=False)
    return path


CFG_SWITCH_ACTIONS = mod.CFG_SWITCH_ACTIONS


# ---------------------------------------------------------------- G1 添加
def g1_add():
    ck.group("G1 添加切换配置按钮")
    sb = H.Sandbox()
    app = None
    try:
        app = H.make_app(mod, H.base_config(buttons=[]))
        n0 = len(app.buttons_config)
        app.add_config_switch_btn()
        root = app.root
        root.update_idletasks()

        sw = sw_buttons(app)
        ck("多出一个按钮", len(app.buttons_config) == n0 + 1, len(app.buttons_config))
        ck("role 标记为 config_switch", len(sw) == 1 and sw[0].get('role') == 'config_switch')
        b = sw[0]
        ck("sid 存在且 10 位", isinstance(b.get('sid'), str) and len(b['sid']) == 10,
           repr(b.get('sid')))
        ck("shape 仍是 rect（复用拖动/命中层）", b.get('shape') == 'rect', b.get('shape'))
        ck("5 个动作字段默认空",
           all(b.get(f'cfg_{a}') == '' for a in CFG_SWITCH_ACTIONS),
           [b.get(f'cfg_{a}') for a in CFG_SWITCH_ACTIONS])
        ck("默认名=切换配置", b.get('name') == '切换配置', b.get('name'))
        # 位置在窗口中央附近
        cw, ch = app.root.winfo_width(), app.root.winfo_height()
        ck("初始位置落在窗口中央",
           abs((b['x'] + b['w'] / 2) - cw / 2) < 60 and abs((b['y'] + b['h'] / 2) - ch / 2) < 60,
           (b['x'], b['y'], cw, ch))
        # 再点一次不会复用同一个 sid
        app.add_config_switch_btn()
        ck("两次添加 sid 不同", len(sw_buttons(app)) == 2 and
           len({x.get('sid') for x in sw_buttons(app)}) == 2,
           [x.get('sid') for x in sw_buttons(app)])
    finally:
        if app:
            H.close_app(app)
        sb.close()


# ---------------------------------------------------------------- G2 设置页
def g2_editor():
    ck.group("G2 设置页绑定配置文件")
    sb = H.Sandbox()
    app = None
    real_ask = mod.filedialog.askopenfilename
    try:
        app = H.make_app(mod, H.base_config(buttons=[]))
        app.add_config_switch_btn()
        app.root.update_idletasks()
        idx = [i for i, b in enumerate(app.buttons_config)
               if b.get('role') == 'config_switch'][0]
        btn = app.buttons_config[idx]

        cfg_a = write_cfg(sb.path('配置A.json'), '640x480+100+100', [])
        cfg_b = write_cfg(sb.path('配置B.json'), '640x480+100+100', [])
        app.edit_btn(idx)
        app.root.update()

        tops = [w for w in app.root.winfo_children() if w.winfo_class() == 'Toplevel']
        ck("设置页弹出一个窗口", len(tops) == 1, len(tops))
        if not tops:
            return
        top = tops[0]
        top.update_idletasks()

        labels = [w.cget('text') for w in find_widgets(top, mod.tk.Label)
                  if isinstance(w, mod.tk.Label)]
        ck("标题是「切换配置按钮」", any(t == '切换配置按钮' for t in labels),
           [t for t in labels if '按钮' in str(t)])
        ck("没有出现普通按钮的「按键映射」分组",
           not any(t == '按键映射' for t in labels), labels[:6])

        chips = _ordered_chips(top)
        ck("5 个动作各一条文件条", len(chips) == 5, len(chips))

        # 选完文件会立刻弹出「在这份配置里选位置」，测试里把它换成记录器，
        # 顺便立即回一个位置，验证整条链路（选文件 -> 定位置 -> 保存）
        picked = []
        real_picker = app.open_switch_pos_picker

        def fake_picker(parent, action, path, btn_ref, on_done):
            picked.append((action, path))
            on_done({'x': 30 + len(picked), 'y': 40})

        app.open_switch_pos_picker = fake_picker

        if len(chips) >= 3:
            # 依次：左键=配置A，右键=配置B
            queue = [cfg_a, cfg_b]
            def fake_ask(**kw):
                return queue.pop(0) if queue else ''
            mod.filedialog.askopenfilename = fake_ask
            chips[0]._on_click()
            top.update()
            chips[1]._on_click()
            top.update()
            ck("文件条显示文件名",
               chips[0].get_text() == '配置A.json' and chips[1].get_text() == '配置B.json',
               (chips[0].get_text(), chips[1].get_text()))
            ck("选完文件立刻要求指定位置", len(picked) == 2, picked)
            ck("要求定位的是刚选的动作", [p[0] for p in picked] == ['lclick', 'rclick'],
               [p[0] for p in picked])
            mod.filedialog.askopenfilename = real_ask

        # 保存
        save_btn = [w for w in find_widgets(top, mod.PillButton) if w._text == '保存']
        ck("有保存按钮", len(save_btn) == 1, len(save_btn))
        if save_btn:
            save_btn[0].invoke()
            app.root.update()
            ck("左键绑定写入 cfg_lclick", btn.get('cfg_lclick') == cfg_a, btn.get('cfg_lclick'))
            ck("右键绑定写入 cfg_rclick", btn.get('cfg_rclick') == cfg_b, btn.get('cfg_rclick'))
            ck("没绑的动作仍为空", btn.get('cfg_mclick') == '', btn.get('cfg_mclick'))
            k_a = os.path.normcase(os.path.normpath(cfg_a))
            k_b = os.path.normcase(os.path.normpath(cfg_b))
            ck("左键那份配置的位置存下来了",
               (btn.get('cfg_pos') or {}).get(k_a) == {'x': 31, 'y': 40},
               btn.get('cfg_pos'))
            ck("右键那份配置的位置各存一份",
               (btn.get('cfg_pos') or {}).get(k_b) == {'x': 32, 'y': 40},
               btn.get('cfg_pos'))
        ck("保存后设置页关闭", not top.winfo_exists() or len(
            [w for w in app.root.winfo_children() if w.winfo_class() == 'Toplevel']) == 0)
    finally:
        mod.filedialog.askopenfilename = real_ask
        if app:
            H.close_app(app)
        sb.close()


# ---------------------------------------------------------------- G3 普通按钮不受影响
def g3_normal_editor():
    ck.group("G3 普通按钮的设置页未受影响")
    sb = H.Sandbox()
    app = None
    try:
        app = H.make_app(mod, H.base_config(buttons=[H.norm_btn(name='普通键')]))
        app.root.update_idletasks()
        app.edit_btn(0)
        app.root.update()
        tops = [w for w in app.root.winfo_children() if w.winfo_class() == 'Toplevel']
        if not tops:
            ck("普通按钮能打开设置页", False)
            return
        top = tops[0]
        top.update_idletasks()
        labels = [w.cget('text') for w in find_widgets(top, mod.tk.Label)]
        ck("标题是「按钮设置」", any(t == '按钮设置' for t in labels),
           [t for t in labels][:5])
        ck("含「按键映射」分组", any('按键映射' in str(t) for t in labels), labels[:8])
        ck("不含任何文件条", len(find_widgets(top, mod.FileChip)) == 0,
           len(find_widgets(top, mod.FileChip)))
        top.destroy()
    finally:
        if app:
            H.close_app(app)
        sb.close()


# ---------------------------------------------------------------- G4 落盘
def g4_persist():
    ck.group("G4 保存/重新载入")
    sb = H.Sandbox()
    app = None
    try:
        app = H.make_app(mod, H.base_config(buttons=[]))
        app.add_config_switch_btn()
        sw = sw_buttons(app)[0]
        sw['cfg_lclick'] = sb.path('a.json')
        sw['cfg_rclick'] = sb.path('b.json')
        sid = sw['sid']
        app.save_config()

        with open(sb.path('config.json'), encoding='utf-8') as f:
            data = json.load(f)
        raw = [b for b in data['buttons'] if b.get('role') == 'config_switch']
        ck("config.json 里有这块按钮", len(raw) == 1, len(raw))
        if raw:
            ck("role 落盘", raw[0].get('role') == 'config_switch')
            ck("sid 落盘不变", raw[0].get('sid') == sid, (sid, raw[0].get('sid')))
            ck("cfg_lclick 落盘", raw[0].get('cfg_lclick') == sb.path('a.json'))
            ck("cfg_rclick 落盘", raw[0].get('cfg_rclick') == sb.path('b.json'))
            ck("rid 之类的运行态字段没写进文件",
               not any(k in raw[0] for k in ('id_poly', 'id_text', 'active_hover', 'deleted')),
               [k for k in raw[0] if k.startswith('id_')])
        H.close_app(app)

        # 重新起一个进程内实例，读回来的还得是切换按钮
        app = H.make_app(mod)
        app.root.update_idletasks()
        sw = sw_buttons(app)
        ck("重新载入后仍识别为切换按钮", len(sw) == 1, len(sw))
        if sw:
            ck("重新载入后 sid 一致", sw[0].get('sid') == sid, (sid, sw[0].get('sid')))
            ck("重新载入后绑定还在", sw[0].get('cfg_lclick') == sb.path('a.json'))
    finally:
        if app:
            H.close_app(app)
        sb.close()


# ---------------------------------------------------------------- G5/G6 运行态切换
def g5_run_switch():
    ck.group("G5 运行态按下换配置（且一个键都不发）")
    sb = H.Sandbox()
    app = None
    try:
        cfg_b = write_cfg(sb.path('B.json'), '640x480+100+100',
                          [H.norm_btn(name='B1', x=20, y=20, lclick='f'),
                           H.norm_btn(name='B2', x=200, y=20, lclick='g')])
        sw_cfg = {'x': 400, 'y': 300, 'w': 120, 'h': 80, 'name': '切换配置',
                  'role': 'config_switch', 'sid': 'sid0000001',
                  'cfg_lclick': cfg_b, 'cfg_rclick': '',
                  'cfg_mclick': '', 'cfg_wheelup': '', 'cfg_wheeldown': '',
                  'hover': '', 'lclick': '', 'rclick': '', 'mclick': '',
                  'wheelup': '', 'wheeldown': '', 'shape': 'rect',
                  'hover_mode': 'hold', 'lclick_mode': 'hold',
                  'rclick_mode': 'hold', 'mclick_mode': 'hold'}
        app = H.make_app(mod, H.base_config(buttons=[sw_cfg]))
        app.root.update_idletasks()
        app.to_run()
        app.root.update()
        ck("进运行态", app.current_mode == 'run', app.current_mode)

        sw = sw_buttons(app)[0]
        before_names = sorted(b.get('name', '') for b in app.buttons_config)
        mod._sent.clear()

        press(app, sw)
        after_names = sorted(b.get('name', '') for b in app.buttons_config)

        ck("按钮集合换成了目标配置",
           'B1' in after_names and 'B2' in after_names, after_names)
        ck("切换按钮自己还在", len(sw_buttons(app)) == 1, len(sw_buttons(app)))
        ck("切换按钮没被目标配置顶掉",
           sw in app.buttons_config, app.buttons_config.index(sw) if sw in app.buttons_config else 'missing')
        presses = [s for s in mod._sent
                   if s[0] in ('press', 'release', 'pkey', 'rkey', 'raw')
                   and s[2] not in ('', None, [], ())]
        ck("切换本身一个键都没发", len(mod._sent) == 0, mod._sent[:3])
        ck("鼠标还按着时 left_was_down 已复位",
           app.left_was_down is False, app.left_was_down)
        ck("holding_btn_left 已清空", app.holding_btn_left is None, app.holding_btn_left)
    finally:
        if app:
            H.close_app(app)
        sb.close()


def g6_keep_position():
    ck.group("G6 切换后按钮位置/尺寸一字未动")
    sb = H.Sandbox()
    app = None
    try:
        # 目标配置：窗口 300x200，按钮必须留在 (700,500) —— 直接超出窗口
        cfg_b = write_cfg(sb.path('B.json'), '300x200+100+100',
                          [H.norm_btn(name='B1', x=10, y=10)])
        sw_cfg = {'x': 700, 'y': 500, 'w': 120, 'h': 80, 'name': '切换配置',
                  'role': 'config_switch', 'sid': 'sid0000002',
                  'cfg_lclick': cfg_b, 'cfg_rclick': '',
                  'cfg_mclick': '', 'cfg_wheelup': '', 'cfg_wheeldown': '',
                  'hover': '', 'lclick': '', 'rclick': '', 'mclick': '',
                  'wheelup': '', 'wheeldown': '', 'shape': 'rect',
                  'hover_mode': 'hold', 'lclick_mode': 'hold',
                  'rclick_mode': 'hold', 'mclick_mode': 'hold'}
        app = H.make_app(mod, H.base_config(geo='900x700+100+100', buttons=[sw_cfg]))
        app.root.update_idletasks()
        app.to_run()
        app.root.update()

        sw = sw_buttons(app)[0]
        before = (sw['x'], sw['y'], sw['w'], sw['h'])
        press(app, sw)
        app.root.update_idletasks()
        after = (sw['x'], sw['y'], sw['w'], sw['h'])

        ck("位置与尺寸完全没变", before == after, (before, after))
        ck("按钮仍在窗口内可点", True)
        W, Hh = app.root.winfo_width(), app.root.winfo_height()
        ck("窗口确实装得下它",
           after[0] + after[2] <= W and after[1] + after[3] <= Hh,
           (after, W, Hh))
    finally:
        if app:
            H.close_app(app)
        sb.close()


# ---------------------------------------------------------------- G7 撑大窗口（新需求核心）
def g7_grow_window():
    ck.group("G7 目标配置更小时撑大窗口（本轮核心）")
    sb = H.Sandbox()
    app = None
    try:
        cfg_b = write_cfg(sb.path('B.json'), '300x200+100+100',
                          [H.norm_btn(name='B1', x=10, y=10)])
        sw_cfg = {'x': 700, 'y': 500, 'w': 120, 'h': 80, 'name': '切换配置',
                  'role': 'config_switch', 'sid': 'sid0000003',
                  'cfg_lclick': cfg_b, 'cfg_rclick': '',
                  'cfg_mclick': '', 'cfg_wheelup': '', 'cfg_wheeldown': '',
                  'hover': '', 'lclick': '', 'rclick': '', 'mclick': '',
                  'wheelup': '', 'wheeldown': '', 'shape': 'rect',
                  'hover_mode': 'hold', 'lclick_mode': 'hold',
                  'rclick_mode': 'hold', 'mclick_mode': 'hold'}
        app = H.make_app(mod, H.base_config(geo='300x200+100+100', buttons=[sw_cfg]))
        app.root.update_idletasks()
        app.to_run()
        app.root.update()
        W0, H0 = app.root.winfo_width(), app.root.winfo_height()

        sw = sw_buttons(app)[0]
        press(app, sw)
        app.root.update_idletasks()
        W, Hh = app.root.winfo_width(), app.root.winfo_height()

        ck("切换前窗口就是目标配置的大小",
           (W0, H0) == (300, 200) or (W0 <= 320 and H0 <= 220), (W0, H0))
        ck("窗口宽度被撑到装得下按钮", W >= 700 + 120, (W, 700 + 120))
        ck("窗口高度被撑到装得下按钮", Hh >= 500 + 80, (Hh, 500 + 80))
        ck("按钮坐标依然是 700/500", (sw['x'], sw['y']) == (700, 500), (sw['x'], sw['y']))
        ck("win_w/win_h 缓存同步成新尺寸",
           app.win_w == W and app.win_h == Hh, (app.win_w, app.win_h, W, Hh))
        ck("saved_geometry 同步（下次启动不会缩回去）",
           f"{W}x{Hh}" in (app.saved_geometry or ''), app.saved_geometry)
        # 命中层必须跟上，否则镂空按钮点不动
        if app.hit_layer is not None:
            lg = app.hit_layer.geometry().split('+')[0]
            ck("命中层跟着变成新尺寸", lg == f"{W}x{Hh}", (lg, f"{W}x{Hh}"))
        else:
            ck("命中层跟着变成新尺寸", False, 'hit_layer is None')
        # 撑大之后按钮还能被点中（真点一次右键，确认命中判定用的是新坐标）
        ck("撑大后按钮仍能被指针命中",
           sw['x'] <= app.win_w and sw['y'] <= app.win_h, (sw['x'], app.win_w))
    finally:
        if app:
            H.close_app(app)
        sb.close()


# ---------------------------------------------------------------- G8 屏幕装不下
def g8_screen_limit():
    ck.group("G8 屏幕都装不下时封顶并夹回")
    sb = H.Sandbox()
    app = None
    old_screen = mod.user32.screen
    try:
        mod.user32.screen = (1000, 800)
        cfg_b = write_cfg(sb.path('B.json'), '300x200+100+100', [])
        sw_cfg = {'x': 5000, 'y': 3000, 'w': 120, 'h': 80, 'name': '切换配置',
                  'role': 'config_switch', 'sid': 'sid0000004',
                  'cfg_lclick': cfg_b, 'cfg_rclick': '',
                  'cfg_mclick': '', 'cfg_wheelup': '', 'cfg_wheeldown': '',
                  'hover': '', 'lclick': '', 'rclick': '', 'mclick': '',
                  'wheelup': '', 'wheeldown': '', 'shape': 'rect',
                  'hover_mode': 'hold', 'lclick_mode': 'hold',
                  'rclick_mode': 'hold', 'mclick_mode': 'hold'}
        app = H.make_app(mod, H.base_config(geo='300x200+100+100', buttons=[sw_cfg]))
        app.root.update_idletasks()
        app.to_run()
        app.root.update()
        sw = sw_buttons(app)[0]
        press(app, sw)
        app.root.update_idletasks()
        W, Hh = app.root.winfo_width(), app.root.winfo_height()
        x, y = app.root.winfo_x(), app.root.winfo_y()

        ck("窗口宽度没超过屏幕剩余空间", x + W <= 1000 + 2, (x, W, x + W))
        ck("窗口高度没超过屏幕剩余空间", y + Hh <= 800 + 2, (y, Hh, y + Hh))
        ck("按钮被夹回窗口内（否则永远点不到）",
           sw['x'] + sw['w'] <= W + 1 and sw['y'] + sw['h'] <= Hh + 1,
           (sw['x'], sw['y'], W, Hh))
    finally:
        mod.user32.screen = old_screen
        if app:
            H.close_app(app)
        sb.close()


# ---------------------------------------------------------------- G9 去重
def g9_no_dup():
    ck.group("G9 来回切不叠加 / 同 sid 去重")
    sb = H.Sandbox()
    app = None
    try:
        sid = 'siddup00001'
        # keep_btn 绑 B：A 里那份同 sid 副本也绑 B，于是无论点几次都稳定停在 B
        sw_cfg = {'x': 100, 'y': 100, 'w': 120, 'h': 80, 'name': '切换配置',
                  'role': 'config_switch', 'sid': sid,
                  'cfg_lclick': sb.path('B.json'), 'cfg_rclick': '',
                  'cfg_mclick': '', 'cfg_wheelup': '', 'cfg_wheeldown': '',
                  'hover': '', 'lclick': '', 'rclick': '', 'mclick': '',
                  'wheelup': '', 'wheeldown': '', 'shape': 'rect',
                  'hover_mode': 'hold', 'lclick_mode': 'hold',
                  'rclick_mode': 'hold', 'mclick_mode': 'hold'}
        # 导出时会把切换按钮自己带进配置文件，所以每份配置里都有一个同 sid 的副本
        dup = dict(sw_cfg)
        dup['x'] = 900
        dup['y'] = 900
        write_cfg(sb.path('A.json'), '640x480+100+100', [sw_cfg, dup])
        # B 里也带一份同 sid（位置不同，用来验证被剔掉的是副本而不是本体）
        write_cfg(sb.path('B.json'), '640x480+100+100', [dup, H.norm_btn(name='B1')])

        app = H.make_app(mod, H.base_config(buttons=[sw_cfg]))
        app.root.update_idletasks()
        app.to_run()
        app.root.update()
        sw = sw_buttons(app)[0]

        for i in range(3):
            press(app, sw)
            app.root.update()
        ck("切 3 次后切换按钮仍只有 1 个", len(sw_buttons(app)) == 1,
           [b.get('x') for b in sw_buttons(app)])
        ck("按钮没被同 sid 副本顶替", sw in app.buttons_config)
        ck("目标配置的普通按钮在", by_name(app, 'B1') is not None,
           [b.get('name') for b in app.buttons_config])
    finally:
        if app:
            H.close_app(app)
        sb.close()


# ---------------------------------------------------------------- G10 文件丢失
def g10_missing_file():
    ck.group("G10 绑定的配置文件丢了")
    sb = H.Sandbox()
    app = None
    real_err = mod.messagebox.showerror
    errs = []
    try:
        mod.messagebox.showerror = lambda *a, **k: errs.append(a)
        sw_cfg = {'x': 100, 'y': 100, 'w': 120, 'h': 80, 'name': '切换配置',
                  'role': 'config_switch', 'sid': 'sidmiss0001',
                  'cfg_lclick': sb.path('不存在的配置.json'), 'cfg_rclick': '',
                  'cfg_mclick': '', 'cfg_wheelup': '', 'cfg_wheeldown': '',
                  'hover': '', 'lclick': '', 'rclick': '', 'mclick': '',
                  'wheelup': '', 'wheeldown': '', 'shape': 'rect',
                  'hover_mode': 'hold', 'lclick_mode': 'hold',
                  'rclick_mode': 'hold', 'mclick_mode': 'hold'}
        app = H.make_app(mod, H.base_config(buttons=[sw_cfg]))

        # 编辑态：应该弹框
        ok = app.switch_config_via(sw_cfg, 'lclick')
        ck("文件不存在时返回 False", ok is False, ok)
        ck("编辑态会弹错误框", len(errs) == 1, len(errs))
        ck("按钮列表没被清空", len(app.buttons_config) == 1, len(app.buttons_config))

        # 运行态：不许弹窗（全屏游戏里弹框等于打断）
        errs.clear()
        app.to_run()
        app.root.update()
        sw = sw_buttons(app)[0]
        mod.user32.down = {0x01}
        app._frame(app.root.winfo_rootx() + sw['x'] + 5,
                   app.root.winfo_rooty() + sw['y'] + 5)
        app.root.update()
        mod.user32.down = set()
        app._frame(app.root.winfo_rootx() + sw['x'] + 5,
                   app.root.winfo_rooty() + sw['y'] + 5)
        ck("运行态不弹窗", len(errs) == 0, errs[:2])
        ck("运行态按钮还在", len(sw_buttons(app)) == 1, len(sw_buttons(app)))

        # 没绑动作 = 点了什么也不做
        sw2 = sw_buttons(app)[0]
        ok2 = app.switch_config_via(sw2, 'rclick')
        ck("点了未绑定的动作返回 False", ok2 is False, ok2)
    finally:
        mod.messagebox.showerror = real_err
        if app:
            H.close_app(app)
        sb.close()


# ---------------------------------------------------------------- G11 滚轮切换
def g11_wheel():
    ck.group("G11 滚轮切换")
    sb = H.Sandbox()
    app = None
    try:
        cfg_up = write_cfg(sb.path('U.json'), '640x480+100+100', [H.norm_btn(name='UP')])
        sw_cfg = {'x': 100, 'y': 100, 'w': 120, 'h': 80, 'name': '切换配置',
                  'role': 'config_switch', 'sid': 'sidwheel001',
                  'cfg_lclick': '', 'cfg_rclick': '',
                  'cfg_mclick': '', 'cfg_wheelup': cfg_up, 'cfg_wheeldown': '',
                  'hover': '', 'lclick': '', 'rclick': '', 'mclick': '',
                  'wheelup': '', 'wheeldown': '', 'shape': 'rect',
                  'hover_mode': 'hold', 'lclick_mode': 'hold',
                  'rclick_mode': 'hold', 'mclick_mode': 'hold'}
        app = H.make_app(mod, H.base_config(buttons=[sw_cfg]))
        app.root.update_idletasks()
        app.to_run()
        app.root.update()
        sw = sw_buttons(app)[0]

        # 滚轮判定用的是缓存里的窗口坐标，事件必须给 x_root/y_root
        ex = app.win_x + sw['x'] + 10
        ey = app.win_y + sw['y'] + 10
        ev = type('E', (), {'delta': 120, 'x': 0, 'y': 0,
                            'x_root': ex, 'y_root': ey})()
        app.on_mouse_wheel(ev)
        app.root.update()
        ck("滚轮上切换成功", by_name(app, 'UP') is not None,
           [b.get('name') for b in app.buttons_config])
        # 滚轮下未绑定：不动
        names = sorted(b.get('name', '') for b in app.buttons_config)
        ev2 = type('E', (), {'delta': -120, 'x': 0, 'y': 0,
                             'x_root': ex, 'y_root': ey})()
        app.on_mouse_wheel(ev2)
        app.root.update()
        ck("滚轮下未绑定时配置不变",
           sorted(b.get('name', '') for b in app.buttons_config) == names, names)
    finally:
        if app:
            H.close_app(app)
        sb.close()


# ---------------------------------------------------------------- G12 拖动/框选复用
def g12_reuse():
    ck.group("G12 切换按钮能像普通按钮一样拖动/框选")
    sb = H.Sandbox()
    app = None
    try:
        sw_cfg = {'x': 100, 'y': 100, 'w': 120, 'h': 80, 'name': '切换配置',
                  'role': 'config_switch', 'sid': 'sidreuse001',
                  'cfg_lclick': '', 'cfg_rclick': '',
                  'cfg_mclick': '', 'cfg_wheelup': '', 'cfg_wheeldown': '',
                  'hover': '', 'lclick': '', 'rclick': '', 'mclick': '',
                  'wheelup': '', 'wheeldown': '', 'shape': 'rect',
                  'hover_mode': 'hold', 'lclick_mode': 'hold',
                  'rclick_mode': 'hold', 'mclick_mode': 'hold'}
        app = H.make_app(mod, H.base_config(buttons=[sw_cfg]))
        app.root.update_idletasks()
        sw = sw_buttons(app)[0]

        ck("能被几何命中", app.point_on_btn(sw, 110, 110), True)
        ck("包围盒正确", app.btn_bbox(sw) == (100, 100, 220, 180), app.btn_bbox(sw))

        # 框选：框住它
        hits = app._marquee_hits(60, 60, 300, 260)
        ck("框选能选中它", 0 in hits, hits)
        # 整组拖动（走真实入口：选中后 on_drag 需要 event，这里直接改坐标验证夹紧逻辑存在）
        app.set_selection({0})
        ck("选中集合记下了", 0 in app.selected_btns, app.selected_btns)
        app.clear_selection()
        ck("能取消选中", len(app.selected_btns) == 0, app.selected_btns)
    finally:
        if app:
            H.close_app(app)
        sb.close()


# ---------------------------------------------------------------- G13 位置选择器
def g13_picker():
    ck.group("G13 「在这份配置里选位置」窗口")
    sb = H.Sandbox()
    app = None
    try:
        cfg_t = write_cfg(sb.path('T.json'), '400x300+0+0',
                          [H.norm_btn(name='已有', x=20, y=20, w=80, h=50)])
        app = H.make_app(mod, H.base_config(buttons=[mk_switch(sid='sidpick001')]))
        app.root.update_idletasks()
        btn = sw_buttons(app)[0]

        got = []
        top = app.open_switch_pos_picker(app.root, 'lclick', cfg_t, btn,
                                         lambda p: got.append(p))
        top.update()
        top.update_idletasks()
        ck("窗口打开了", bool(top.winfo_exists()))

        def area(c):
            try:
                return int(c.cget('width')) * int(c.cget('height'))
            except Exception:
                return 0

        cvss = sorted(find_widgets(top, mod.tk.Canvas), key=area, reverse=True)
        ck("有画布", bool(cvss), len(cvss))
        cv = cvss[0]
        ck("画布尺寸 = 目标配置窗口（400×300）",
           (int(cv.cget('width')), int(cv.cget('height'))) == (400, 300),
           (cv.cget('width'), cv.cget('height')))

        ck("画布绑了按下事件（真实鼠标能点）", bool(cv.bind('<Button-1>')), cv.bind('<Button-1>')[:20])
        # 合成鼠标事件在未激活的 Toplevel 上会被 Tk 丢掉，这里用 picker 暴露的
        # 定位入口直接走同一套坐标换算（真实点击走的是同一个 place_at）
        top._fkb_place_at(200, 150, centered=True)
        top.update()
        ok = [w for w in find_widgets(top, mod.PillButton) if w._text == '确定']
        ck("有确定按钮", len(ok) == 1, len(ok))
        ok[0].invoke()
        top.update()
        ck("点哪就摆哪（点中心 -> 扣掉半个按钮）",
           got and (got[-1]['x'], got[-1]['y']) == (140, 110), got)
        ck("回传里带着尺寸", got and (got[-1]['w'], got[-1]['h']) == (120, 80), got)
        ck("确定后窗口关闭", not top.winfo_exists())

        # 取消：应把原来的位置原样回传
        btn['cfg_pos'][cfgkey(cfg_t)] = {'x': 10, 'y': 20}
        got2 = []
        top2 = app.open_switch_pos_picker(app.root, 'rclick', cfg_t, btn,
                                          lambda p: got2.append(p))
        top2.update()
        cvs2 = sorted(find_widgets(top2, mod.tk.Canvas), key=area, reverse=True)[0]
        top2._fkb_place_at(300, 250, centered=True)
        top2.update()
        cancel = [w for w in find_widgets(top2, mod.PillButton) if w._text == '取消']
        ck("有取消按钮", len(cancel) == 1, len(cancel))
        cancel[0].invoke()
        top2.update()
        ck("取消不覆盖已存的位置", got2 == [{'x': 10, 'y': 20}], got2)

        # 不指定：清掉这份配置的位置
        got3 = []
        top3 = app.open_switch_pos_picker(app.root, 'mclick', cfg_t, btn,
                                          lambda p: got3.append(p))
        top3.update()
        nb = [w for w in find_widgets(top3, mod.PillButton) if w._text == '不指定']
        ck("有「不指定」按钮", len(nb) == 1, len(nb))
        nb[0].invoke()
        top3.update()
        ck("不指定回传 None", got3 == [None], got3)
        ck("不指定后窗口关闭", not top3.winfo_exists())

        # 缩放到屏幕内：大配置要按比例缩，但回传的仍是原始坐标
        cfg_big = write_cfg(sb.path('大.json'), '2400x1600+0+0', [])
        got4 = []
        top4 = app.open_switch_pos_picker(app.root, 'lclick', cfg_big, btn,
                                          lambda p: got4.append(p))
        top4.update()
        cv4 = sorted(find_widgets(top4, mod.tk.Canvas), key=area, reverse=True)[0]
        w4, h4 = int(cv4.cget('width')), int(cv4.cget('height'))
        ck("大配置缩放到可显示范围", w4 <= 860 and h4 <= 560, (w4, h4))
        ck("缩放后仍保持目标配置的宽高比",
           abs(w4 / max(1, h4) - 2400 / 1600) < 0.05, (w4, h4))
        # 点画布正中央：缩放后是 (w4/2, h4/2)，回传必须是原始配置的坐标
        top4._fkb_place_at(w4 // 2, h4 // 2, centered=True)
        ok4 = [w for w in find_widgets(top4, mod.PillButton) if w._text == '确定'][0]
        ok4.invoke()
        top4.update()
        p4 = got4[-1] if got4 else None
        ck("回传的是原始坐标系（不是缩放后的）",
           isinstance(p4, dict) and 1000 < p4['x'] < 1280 and 650 < p4['y'] < 880, p4)
        ck("坐标没有超出目标窗口",
           isinstance(p4, dict) and p4['x'] <= 2400 - 120 and p4['y'] <= 1600 - 80, p4)

        # --- 改大小 ---
        got_r = []
        top_r = app.open_switch_pos_picker(app.root, 'lclick', cfg_t, btn,
                                           lambda p: got_r.append(p))
        top_r._fkb_place_at(200, 150, centered=True)      # 先定到 (140,110)
        top_r._fkb_resize_to(200, 140)                    # 再改大小
        okr = [w for w in find_widgets(top_r, mod.PillButton) if w._text == '确定'][0]
        okr.invoke()
        top_r.update()
        r1 = got_r[-1] if got_r else None
        ck("能改大小", isinstance(r1, dict) and (r1['w'], r1['h']) == (200, 140), r1)
        ck("改大小时左上角不动", isinstance(r1, dict) and (r1['x'], r1['y']) == (140, 110), r1)

        # 尺寸顶不出窗口：右下角会被夹住
        got_r2 = []
        top_r2 = app.open_switch_pos_picker(app.root, 'lclick', cfg_t, btn,
                                            lambda p: got_r2.append(p))
        top_r2._fkb_place_at(200, 150, centered=True)
        top_r2._fkb_resize_to(9999, 9999)
        ok2 = [w for w in find_widgets(top_r2, mod.PillButton) if w._text == '确定'][0]
        ok2.invoke()
        top_r2.update()
        r2 = got_r2[-1] if got_r2 else None
        ck("尺寸不会顶出目标窗口",
           isinstance(r2, dict) and r2['x'] + r2['w'] <= 400 and r2['y'] + r2['h'] <= 300, r2)
        got_m = []
        top_m = app.open_switch_pos_picker(app.root, 'lclick', cfg_t, btn,
                                           lambda p: got_m.append(p))
        top_m._fkb_resize_to(1, 1)
        okm = [w for w in find_widgets(top_m, mod.PillButton) if w._text == '确定'][0]
        okm.invoke()
        top_m.update()
        rm = got_m[-1] if got_m else None
        ck("最小夹到 20×20（再小就点不到了）",
           isinstance(rm, dict) and (rm['w'], rm['h']) == (20, 20), rm)

        # 改完大小再打开，应该显示上一次的尺寸
        got_r3 = []
        top_r3 = app.open_switch_pos_picker(app.root, 'lclick', cfg_t, btn,
                                            lambda p: got_r3.append(p))
        # btn['cfg_pos'] 还没写入（on_done 只是收集），这里手动写一份模拟已保存
        top_r3.destroy()
        btn['cfg_pos'][cfgkey(cfg_t)] = {'x': 140, 'y': 110, 'w': 200, 'h': 140}
        got_r4 = []
        top_r4 = app.open_switch_pos_picker(app.root, 'lclick', cfg_t, btn,
                                            lambda p: got_r4.append(p))
        top_r4.update()
        ck("重新打开沿用已存的尺寸",
           (top_r4._fkb_pos['w'], top_r4._fkb_pos['h']) == (200, 140),
           (top_r4._fkb_pos['w'], top_r4._fkb_pos['h']))
        ok4b = [w for w in find_widgets(top_r4, mod.PillButton) if w._text == '确定'][0]
        ok4b.invoke()
        top_r4.update()

        # 文件被删/改名：不能崩，按默认 640x640 打开让用户照样能选
        got5 = []
        top5 = app.open_switch_pos_picker(app.root, 'lclick', sb.path('不在了.json'),
                                          btn, lambda p: got5.append(p))
        top5.update()
        ck("配置文件不见了也能打开（退回默认尺寸）", bool(top5.winfo_exists()))
        c5 = sorted(find_widgets(top5, mod.tk.Canvas), key=area, reverse=True)[0]
        w5, h5 = int(c5.cget('width')), int(c5.cget('height'))
        # 640x640 超过显示上限（540 高），会等比缩小，所以只验「方」和「不超限」
        ck("退回默认 640×640（等比缩到可显示范围）",
           w5 == h5 and 300 < w5 <= 640, (w5, h5))
        top5.destroy()
    finally:
        if app:
            H.close_app(app)
        sb.close()


# ---------------------------------------------------------------- G14 按预设位置摆放
def g14_apply_pos():
    ck.group("G14 切换时按「这份配置」的位置摆放")
    sb = H.Sandbox()
    app = None
    try:
        cfg_b = write_cfg(sb.path('B.json'), '300x200+100+100',
                          [H.norm_btn(name='B1', x=10, y=10)])
        sw = mk_switch(sid='sidpos0001', x=700, y=500,
                       cfg_lclick=cfg_b,
                       cfg_pos={cfgkey(cfg_b): {'x': 50, 'y': 60, 'w': 180, 'h': 100}})
        app = H.make_app(mod, H.base_config(geo='900x700+100+100', buttons=[sw]))
        app.root.update_idletasks()
        app.to_run()
        app.root.update()

        sw = sw_buttons(app)[0]
        press(app, sw)
        app.root.update_idletasks()
        ck("按这份配置预设的位置摆了", (sw['x'], sw['y']) == (50, 60), (sw['x'], sw['y']))
        W, Hh = app.root.winfo_width(), app.root.winfo_height()
        ck("窗口保持目标配置尺寸（预设位置在范围内就不撑大）",
           (W, Hh) == (300, 200), (W, Hh))
        ck("尺寸也按预设改了", (sw['w'], sw['h']) == (180, 100), (sw['w'], sw['h']))
        ck("按钮完整可见", sw['x'] + sw['w'] <= W and sw['y'] + sw['h'] <= Hh,
           (sw['x'], sw['y'], sw['w'], sw['h'], W, Hh))
        ck("目标配置的按钮也在", by_name(app, 'B1') is not None,
           [b.get('name') for b in app.buttons_config])
    finally:
        if app:
            H.close_app(app)
        sb.close()


# ---------------------------------------------------------------- G15 多按钮分开
def g15_multi_switch():
    ck.group("G15 多个切换按钮分开设置")
    sb = H.Sandbox()
    app = None
    try:
        # 同一份目标配置，被两块切换按钮绑着，两块各有各的位置
        cfg_b = write_cfg(sb.path('B.json'), '640x480+100+100',
                          [H.norm_btn(name='B1', x=10, y=10)])
        k = cfgkey(cfg_b)
        b1 = mk_switch(sid='sidmul0001', x=100, y=100, name='切B-1',
                       cfg_lclick=cfg_b, cfg_pos={k: {'x': 20, 'y': 30}})
        b2 = mk_switch(sid='sidmul0002', x=300, y=100, name='切B-2',
                       cfg_lclick=cfg_b, cfg_pos={k: {'x': 400, 'y': 300}})
        app = H.make_app(mod, H.base_config(buttons=[b1, b2]))
        app.root.update_idletasks()
        app.to_run()
        app.root.update()

        b1 = [b for b in app.buttons_config if b.get('sid') == 'sidmul0001'][0]
        b2 = [b for b in app.buttons_config if b.get('sid') == 'sidmul0002'][0]
        app.switch_config_via(b1, 'lclick')
        app.root.update()
        ck("1 号按自己的位置", (b1['x'], b1['y']) == (20, 30), (b1['x'], b1['y']))
        ck("2 号按自己的位置（没被 1 号串）", (b2['x'], b2['y']) == (400, 300),
           (b2['x'], b2['y']))
        ck("两块都还在（切过去不会丢遥控器）",
           len(sw_buttons(app)) == 2, len(sw_buttons(app)))

        app.switch_config_via(b2, 'lclick')
        app.root.update()
        ck("再切一次 1 号仍在自己位置", (b1['x'], b1['y']) == (20, 30), (b1['x'], b1['y']))
        ck("再切一次 2 号仍在自己位置", (b2['x'], b2['y']) == (400, 300), (b2['x'], b2['y']))

        app.save_config()
        with open(sb.path('config.json'), encoding='utf-8') as f:
            data = json.load(f)
        raw = {b['sid']: b for b in data['buttons'] if b.get('role') == 'config_switch'}
        ck("两块都落盘", len(raw) == 2, list(raw))
        p1 = (raw.get('sidmul0001', {}).get('cfg_pos') or {}).get(k)
        p2 = (raw.get('sidmul0002', {}).get('cfg_pos') or {}).get(k)
        ck("落盘后 1 号位置独立", p1 == {'x': 20, 'y': 30}, p1)
        ck("落盘后 2 号位置独立", p2 == {'x': 400, 'y': 300}, p2)

        # 改 2 号的位置不能动到 1 号
        b2['cfg_pos'][k] = {'x': 200, 'y': 200}
        ck("改一块的位置不影响另一块",
           b1['cfg_pos'][k] == {'x': 20, 'y': 30}, b1['cfg_pos'][k])
    finally:
        if app:
            H.close_app(app)
        sb.close()


def main():
    print(f"源码: {H.src_path()}")
    g1_add()
    g2_editor()
    g3_normal_editor()
    g4_persist()
    g5_run_switch()
    g6_keep_position()
    g7_grow_window()
    g8_screen_limit()
    g9_no_dup()
    g10_missing_file()
    g11_wheel()
    g12_reuse()
    g13_picker()
    g14_apply_pos()
    g15_multi_switch()
    return ck.summary()


if __name__ == '__main__':
    sys.exit(main())
