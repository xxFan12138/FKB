# -*- coding: utf-8 -*-
"""切换配置按钮的「配置内容缓存」专项（2026-12-23）。

需求：把切换配置按钮绑定的那些配置文件**内容**缓存进主 config.json，
这样以后设置/导出功能怎么改，切换都不会失效；同时单独导出保存照常可用。

读取规则：**磁盘优先，缓存兜底** —— 磁盘读得到就用磁盘（外部改过立刻生效）
并顺手刷新缓存；读不到（挪走 / 删掉 / 写坏）就用按钮里存的那份。

跑法：py -3.14 tests/cfg_cache_check.py
"""
import os
import sys
import json

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _harness as H

mod = H.load_module()
H.patch_messagebox(mod)
ck = H.Checker("配置缓存")

CFG_SWITCH_ACTIONS = mod.CFG_SWITCH_ACTIONS


def cfgkey(path):
    return os.path.normcase(os.path.normpath(path))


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


def ordered_chips(top):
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


def mk_switch(**kw):
    b = {'x': 100, 'y': 100, 'w': 120, 'h': 80, 'name': '切换配置',
         'role': 'config_switch', 'sid': 'sidcache001',
         'cfg_lclick': '', 'cfg_rclick': '', 'cfg_mclick': '',
         'cfg_wheelup': '', 'cfg_wheeldown': '', 'cfg_pos': {},
         'hover': '', 'lclick': '', 'rclick': '', 'mclick': '',
         'wheelup': '', 'wheeldown': '', 'shape': 'rect'}
    b.update(kw)
    return b


def by_name(app, name):
    for b in app.buttons_config:
        if b.get('name') == name:
            return b
    return None


def names(app):
    return sorted(b.get('name', '') for b in app.buttons_config)


# ---------------------------------------------------------------- C1 清洗
def c1_sanitize():
    ck.group("C1 字段清洗")
    b = mod.sanitize_button(mk_switch())
    ck("切换按钮自动带上 cfg_data", isinstance(b.get('cfg_data'), dict), b.get('cfg_data'))

    b = mod.sanitize_button(mk_switch(cfg_data={'C:\\A\\x.json': {'geometry': '640x480+1+1',
                                                                  'buttons': []}}))
    ck("缓存 key 被归一化", list(b['cfg_data']) == [cfgkey('C:\\A\\x.json')],
       list(b['cfg_data']))

    b = mod.sanitize_button(mk_switch(cfg_data={'x.json': '不是对象'}))
    ck("坏缓存值被丢掉", b['cfg_data'] == {}, b['cfg_data'])

    b = mod.sanitize_button(mk_switch(cfg_data={'x.json': {'buttons': '不是列表'}}))
    ck("坏 buttons 也被洗成空列表", b['cfg_data'][cfgkey('x.json')]['buttons'] == [],
       b['cfg_data'])

    b = mod.sanitize_button(H.norm_btn(name='普通', cfg_data={'a': 1}, sid='zz'))
    ck("普通按钮不带缓存字段",
       'cfg_data' not in b and 'sid' not in b and 'cfg_pos' not in b,
       [k for k in b if k in ('cfg_data', 'sid', 'cfg_pos')])


# ---------------------------------------------------------------- C2 不套娃
def c2_slim():
    ck.group("C2 缓存里不再套缓存")
    inner = mk_switch(sid='inner', cfg_lclick='b.json',
                      cfg_data={'b.json': {'buttons': []}})
    data = {'geometry': '800x600+10+10', 'transparency': 0.4,
            'ball_x': 5, 'ball_y': 6,
            'buttons': [inner, dict(H.norm_btn(name='A1'), id_rect=1, deleted=True)]}
    slim = mod.slim_config_for_cache(data)
    ck("保留了窗口/透明度/悬浮球", slim['geometry'] == '800x600+10+10'
       and slim['transparency'] == 0.4 and slim['ball_x'] == 5, slim)
    ck("按钮数量不变", len(slim['buttons']) == 2, len(slim['buttons']))
    ck("嵌套缓存被剔掉（不会越存越大）",
       'cfg_data' not in slim['buttons'][0], slim['buttons'][0].keys())
    ck("运行时字段被剔掉", 'id_rect' not in slim['buttons'][1],
       slim['buttons'][1].keys())
    ck("原对象没被改动", 'cfg_data' in data['buttons'][0])
    ck("不是配置对象返回 None", mod.slim_config_for_cache([1, 2]) is None)


# ---------------------------------------------------------------- C3 选文件即缓存
def c3_pick_caches():
    ck.group("C3 设置页选完文件立刻缓存")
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

        cfg_a = write_cfg(sb.path('配置A.json'), '640x480+100+100',
                          [H.norm_btn(name='A1')])
        app.edit_btn(idx)
        app.root.update()
        top = [w for w in app.root.winfo_children()
               if w.winfo_class() == 'Toplevel'][-1]
        top.update_idletasks()
        chips = ordered_chips(top)
        app.open_switch_pos_picker = lambda *a, **k: a[-1]({'x': 20, 'y': 30})
        mod.filedialog.askopenfilename = lambda **kw: cfg_a
        chips[0]._on_click()
        top.update()

        cached = (btn.get('cfg_data') or {}).get(cfgkey(cfg_a))
        ck("选完文件内容就进了缓存", isinstance(cached, dict), btn.get('cfg_data'))
        ck("缓存里带着那份配置的按钮",
           cached and [b.get('name') for b in cached.get('buttons', [])] == ['A1'],
           cached)

        save_btn = [w for w in find_widgets(top, mod.PillButton) if w._text == '保存']
        save_btn[0].invoke()
        app.root.update()
        ck("保存后绑定和缓存都在",
           btn.get('cfg_lclick') == cfg_a and cfgkey(cfg_a) in btn.get('cfg_data', {}),
           (btn.get('cfg_lclick'), list(btn.get('cfg_data', {}))))
    finally:
        mod.filedialog.askopenfilename = real_ask
        if app:
            H.close_app(app)
        sb.close()


# ---------------------------------------------------------------- C4 落盘 / 重载
def c4_persist():
    ck.group("C4 缓存落盘并能重新载入")
    sb = H.Sandbox()
    app = None
    try:
        cfg_a = write_cfg(sb.path('A.json'), '640x480+100+100', [H.norm_btn(name='A1')])
        sw = mk_switch(cfg_lclick=cfg_a)
        app = H.make_app(mod, H.base_config(buttons=[sw]))
        app.root.update_idletasks()
        b = app.buttons_config[0]
        app._remember_cfg_data(b, cfg_a, mod.read_config_json(cfg_a))
        app.save_config()

        with open(sb.path('config.json'), encoding='utf-8') as f:
            data = json.load(f)
        raw = [x for x in data['buttons'] if x.get('role') == 'config_switch'][0]
        ck("cfg_data 写进了 config.json", cfgkey(cfg_a) in (raw.get('cfg_data') or {}),
           list((raw.get('cfg_data') or {}).keys()))
        H.close_app(app)

        app = H.make_app(mod)
        app.root.update_idletasks()
        b2 = [x for x in app.buttons_config if x.get('role') == 'config_switch'][0]
        ck("重新载入后缓存还在", cfgkey(cfg_a) in (b2.get('cfg_data') or {}),
           list((b2.get('cfg_data') or {}).keys()))
    finally:
        if app:
            H.close_app(app)
        sb.close()


# ---------------------------------------------------------------- C5 文件丢了照切
def c5_missing_file():
    ck.group("C5 绑定的文件没了也切得过去")
    sb = H.Sandbox()
    app = None
    try:
        cfg_b = write_cfg(sb.path('B.json'), '700x500+100+100',
                          [H.norm_btn(name='B1')])
        sw = mk_switch(cfg_lclick=cfg_b)
        app = H.make_app(mod, H.base_config(buttons=[sw]))
        app.root.update_idletasks()
        b = app.buttons_config[0]

        ok = app.switch_config_via(b, 'lclick')
        ck("文件在时正常切换", ok is True and by_name(app, 'B1') is not None, names(app))

        os.remove(cfg_b)
        ok2 = app.switch_config_via(b, 'lclick')
        ck("文件删掉后仍然切换成功", ok2 is True, ok2)
        ck("切过去的内容来自缓存", by_name(app, 'B1') is not None, names(app))

        # 运行态也不该弹任何窗
        infos = []
        real_info = mod.messagebox.showinfo
        mod.messagebox.showinfo = lambda *a, **k: infos.append(a)
        try:
            app.to_run()
            app.root.update()
            ok3 = app.switch_config_via(b, 'lclick')
            ck("运行态用缓存切换成功", ok3 is True, ok3)
            ck("运行态不弹提示框", len(infos) == 0, infos[:1])
        finally:
            mod.messagebox.showinfo = real_info
    finally:
        if app:
            H.close_app(app)
        sb.close()


# ---------------------------------------------------------------- C6 文件写坏
def c6_broken_file():
    ck.group("C6 文件被写坏时退回缓存")
    sb = H.Sandbox()
    app = None
    try:
        cfg_b = write_cfg(sb.path('B.json'), '640x480+100+100',
                          [H.norm_btn(name='B1')])
        sw = mk_switch(cfg_lclick=cfg_b)
        app = H.make_app(mod, H.base_config(buttons=[sw]))
        app.root.update_idletasks()
        b = app.buttons_config[0]
        app.switch_config_via(b, 'lclick')

        with open(cfg_b, 'w', encoding='utf-8') as f:
            f.write('{这不是 json')
        ok = app.switch_config_via(b, 'lclick')
        ck("文件写坏后仍能切换", ok is True and by_name(app, 'B1') is not None, names(app))

        # 既没文件也没缓存 → 还是老样子：失败、按钮不清空
        sw2 = mk_switch(sid='sidnone001', cfg_lclick=sb.path('从来没有.json'))
        app2 = H.make_app(mod, H.base_config(buttons=[sw2]))
        app2.root.update_idletasks()
        errs = []
        real_err = mod.messagebox.showerror
        mod.messagebox.showerror = lambda *a, **k: errs.append(a)
        try:
            ok2 = app2.switch_config_via(app2.buttons_config[0], 'lclick')
        finally:
            mod.messagebox.showerror = real_err
        ck("没文件也没缓存时仍然返回 False", ok2 is False, ok2)
        ck("编辑态照旧弹错误框", len(errs) == 1, errs[:1])
        ck("按钮列表没被清空", len(app2.buttons_config) == 1,
           len(app2.buttons_config))
        H.close_app(app2)
    finally:
        if app:
            H.close_app(app)
        sb.close()


# ---------------------------------------------------------------- C7 磁盘优先
def c7_disk_first():
    ck.group("C7 磁盘优先（外部改过文件立刻生效）")
    sb = H.Sandbox()
    app = None
    try:
        cfg_b = write_cfg(sb.path('B.json'), '640x480+100+100',
                          [H.norm_btn(name='旧内容')])
        cfg_c = write_cfg(sb.path('C.json'), '640x480+100+100',
                          [H.norm_btn(name='C1')])
        sw = mk_switch(cfg_lclick=cfg_b, cfg_rclick=cfg_c)
        app = H.make_app(mod, H.base_config(buttons=[sw]))
        app.root.update_idletasks()
        b = app.buttons_config[0]

        # 当前跑的是主配置，B.json 不是当前来源：外部改它，切换时要读到新的
        write_cfg(cfg_b, '640x480+100+100', [H.norm_btn(name='新内容')])
        app.switch_config_via(b, 'lclick')
        ck("目标不是当前来源时，外部改过立刻生效",
           by_name(app, '新内容') is not None, names(app))
        ck("缓存也跟着刷新成新的",
           [x.get('name') for x in b['cfg_data'][cfgkey(cfg_b)]['buttons']] == ['新内容'],
           b['cfg_data'][cfgkey(cfg_b)]['buttons'])

        # 现在 B 就是当前来源：外部再改 B，切走时会被"运行中的版本"写回覆盖
        write_cfg(cfg_b, '640x480+100+100', [H.norm_btn(name='外部改动')])
        app.switch_config_via(b, 'rclick')          # 切到 C（顺带把 B 写回）
        ck("切到 C 成功", by_name(app, 'C1') is not None, names(app))
        app.switch_config_via(b, 'lclick')          # 切回 B
        ck("正在运行的那份以内存为准（不会被外部改动顶掉）",
           by_name(app, '新内容') is not None and by_name(app, '外部改动') is None,
           names(app))
    finally:
        if app:
            H.close_app(app)
        sb.close()


# ---------------------------------------------------------------- C11 改完切走不丢
def c11_keep_edits():
    ck.group("C11 在 A 里改布局 → 切到 B → 切回 A，修改还在")
    sb = H.Sandbox()
    app = None
    try:
        cfg_a = write_cfg(sb.path('A.json'), '640x480+100+100',
                          [H.norm_btn(name='A1', x=20, y=20)])
        cfg_b = write_cfg(sb.path('B.json'), '640x480+100+100',
                          [H.norm_btn(name='B1')])
        sw = mk_switch(cfg_lclick=cfg_b, cfg_rclick=cfg_a)   # 左键切 B，右键切 A
        app = H.make_app(mod, H.base_config(buttons=[sw]))
        app.root.update_idletasks()
        b = app.buttons_config[0]

        app.switch_config_via(b, 'rclick')
        ck("先切到 A", by_name(app, 'A1') is not None, names(app))

        # 在 A 里改布局：挪动已有按钮 + 新增一个 + 改窗口大小
        a1 = by_name(app, 'A1')
        a1['x'], a1['y'] = 300, 200
        app.buttons_config.append(mod.sanitize_button(H.norm_btn(name='新增键')))
        app.root.geometry('700x520+100+100')
        app.root.update_idletasks()

        app.switch_config_via(b, 'lclick')
        ck("切到 B 成功", by_name(app, 'B1') is not None, names(app))

        app.switch_config_via(b, 'rclick')
        ck("切回 A 后被挪动的按钮还在原位",
           by_name(app, 'A1') is not None
           and (by_name(app, 'A1')['x'], by_name(app, 'A1')['y']) == (300, 200),
           (by_name(app, 'A1') or {}).get('x'))
        ck("切回 A 后新增的按钮还在", by_name(app, '新增键') is not None, names(app))

        # 不只是内存里对 —— A.json 本身也被更新了
        data = mod.read_config_json(cfg_a)
        on_disk = {x.get('name'): x for x in (data or {}).get('buttons', [])}
        ck("A.json 里挪动的位置写回去了",
           on_disk.get('A1', {}).get('x') == 300, on_disk.get('A1'))
        ck("A.json 里有新增的按钮", '新增键' in on_disk, list(on_disk))
    finally:
        if app:
            H.close_app(app)
        sb.close()


# ---------------------------------------------------------------- C8 位置选择器
def c8_layout_fallback():
    ck.group("C8 文件丢了也能重新指定位置")
    sb = H.Sandbox()
    app = None
    try:
        cfg_b = write_cfg(sb.path('B.json'), '900x700+100+100',
                          [H.norm_btn(name='B1', x=10, y=20)])
        sw = mk_switch(cfg_lclick=cfg_b)
        app = H.make_app(mod, H.base_config(buttons=[sw]))
        app.root.update_idletasks()
        b = app.buttons_config[0]
        app._remember_cfg_data(b, cfg_b, mod.read_config_json(cfg_b))
        os.remove(cfg_b)

        w, h, layout = app._read_config_layout(cfg_b, skip_sid=b.get('sid'), btn=b)
        ck("布局取自缓存", (w, h) == (900, 700), (w, h))
        ck("按钮清单取自缓存", [i['name'] for i in layout] == ['B1'], layout)
        w2, h2, layout2 = app._read_config_layout(cfg_b)
        ck("不给按钮时退回默认（老行为不变）", (w2, h2, layout2) == (640, 640, []),
           (w2, h2, layout2))
    finally:
        if app:
            H.close_app(app)
        sb.close()


# ---------------------------------------------------------------- C9 导出
def c9_export_import():
    ck.group("C9 单独导出 / 导入照常可用")
    sb = H.Sandbox()
    app = None
    real_ask = mod.filedialog.askopenfilename
    try:
        cfg_b = write_cfg(sb.path('B.json'), '640x480+100+100',
                          [H.norm_btn(name='B1')])
        sw = mk_switch(cfg_lclick=cfg_b)
        app = H.make_app(mod, H.base_config(buttons=[sw, H.norm_btn(name='主键')]))
        app.root.update_idletasks()
        b = [x for x in app.buttons_config if x.get('role') == 'config_switch'][0]
        app._remember_cfg_data(b, cfg_b, mod.read_config_json(cfg_b))

        out = sb.path('导出.json')
        ck("导出成功", app._save_to_file(out) is True)
        with open(out, encoding='utf-8') as f:
            data = json.load(f)
        ck("导出文件结构没变", set(data) >= {'geometry', 'transparency', 'buttons'},
           list(data))
        raw = [x for x in data['buttons'] if x.get('role') == 'config_switch'][0]
        ck("导出里带着缓存（导回来也不会失效）", cfgkey(cfg_b) in raw.get('cfg_data', {}),
           list(raw.get('cfg_data', {}).keys()))
        ck("导出里缓存没有套娃",
           all('cfg_data' not in x for x in raw['cfg_data'][cfgkey(cfg_b)]['buttons']),
           raw['cfg_data'][cfgkey(cfg_b)]['buttons'])
        ck("导出里没有运行时字段",
           not any(k in raw for k in ('id_text', 'pressed_keys', 'deleted')),
           [k for k in raw if k.startswith('id_')])

        # 再导一份给"别的配置"用，然后导入回来
        mod.filedialog.askopenfilename = lambda **kw: out
        app.import_config()
        app.root.update()
        b2 = [x for x in app.buttons_config if x.get('role') == 'config_switch']
        ck("导入后切换按钮还在", len(b2) == 1, len(b2))
        ck("导入后缓存还在", b2 and cfgkey(cfg_b) in (b2[0].get('cfg_data') or {}),
           list((b2[0].get('cfg_data') or {}).keys()) if b2 else None)
        ck("导入后普通按钮也在", by_name(app, '主键') is not None, names(app))
    finally:
        mod.filedialog.askopenfilename = real_ask
        if app:
            H.close_app(app)
        sb.close()


# ---------------------------------------------------------------- C10 缓存不无限涨
def c10_prune():
    ck.group("C10 换过文件后不堆旧缓存")
    sb = H.Sandbox()
    app = None
    real_ask = mod.filedialog.askopenfilename
    try:
        cfg_a = write_cfg(sb.path('A.json'), '640x480+100+100', [H.norm_btn(name='A1')])
        cfg_b = write_cfg(sb.path('B.json'), '640x480+100+100', [H.norm_btn(name='B1')])
        app = H.make_app(mod, H.base_config(buttons=[]))
        app.add_config_switch_btn()
        app.root.update_idletasks()
        idx = [i for i, x in enumerate(app.buttons_config)
               if x.get('role') == 'config_switch'][0]
        btn = app.buttons_config[idx]
        app.edit_btn(idx)
        app.root.update()
        top = [w for w in app.root.winfo_children()
               if w.winfo_class() == 'Toplevel'][-1]
        top.update_idletasks()
        chips = ordered_chips(top)
        app.open_switch_pos_picker = lambda *a, **k: a[-1](None)
        queue = [cfg_a, cfg_b]
        mod.filedialog.askopenfilename = lambda **kw: queue.pop(0)
        chips[0]._on_click()
        chips[0]._on_click()          # 同一动作换一份文件
        top.update()
        ck("两份都进了缓存", len(btn.get('cfg_data') or {}) == 2,
           list((btn.get('cfg_data') or {}).keys()))

        save_btn = [w for w in find_widgets(top, mod.PillButton) if w._text == '保存']
        save_btn[0].invoke()
        app.root.update()
        ck("保存后只留还绑着的那份", list((btn.get('cfg_data') or {}).keys())
           == [cfgkey(cfg_b)], list((btn.get('cfg_data') or {}).keys()))

        # 清除动作 → 缓存也一起清
        app.edit_btn(idx)
        app.root.update()
        top = [w for w in app.root.winfo_children()
               if w.winfo_class() == 'Toplevel'][-1]
        top.update_idletasks()
        chips = ordered_chips(top)
        clear_btn = [w for w in find_widgets(top, mod.PillButton) if w._text == '清除']
        ck("五个动作各有一个清除按钮", len(clear_btn) == 5, len(clear_btn))
        for c in clear_btn:
            c.invoke()
        top.update()
        ck("清除后缓存清空", btn.get('cfg_data') == {}, btn.get('cfg_data'))
    finally:
        mod.filedialog.askopenfilename = real_ask
        if app:
            H.close_app(app)
        sb.close()


def main():
    print(f"源码: {H.src_path()}")
    c1_sanitize()
    c2_slim()
    c3_pick_caches()
    c4_persist()
    c5_missing_file()
    c6_broken_file()
    c7_disk_first()
    c8_layout_fallback()
    c9_export_import()
    c10_prune()
    c11_keep_edits()
    return ck.summary()


if __name__ == '__main__':
    sys.exit(main())
