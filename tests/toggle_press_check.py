# -*- coding: utf-8 -*-
"""「切换按下」专项（2026-12-31）。

用户原话：「在按钮设置里面添加一个切换按下功能，触发一次按下，再触发松开，
再把全键盘的control shift alt默认打开切换按下功能」
追加：「在这个选项里面加入按其他然后以后松开的选项，比如说control+v就会在松开v的
时候一起松开control，注意设置页面要让人注意到这两个选项是连贯的，要简单易懂」

  · 每个动作（悬浮 / 左键 / 右键 / 中键）多一种方式：切换按下
    —— 触发一次按下并保持，再触发一次松开；鼠标离开 / 松开按键都不放手
  · 和「按住」「连点」互斥，设置窗口里两个开关不能同时开
  · 默认键盘（全键盘布局）里 Ctrl / Shift / Alt 六个键默认就是切换按下
  · 切模式 / 重绘 / 退出运行态时必须把还按着的键放掉（否则卡键）
  · 配套选项「按其他键后一起松开」：别的按钮真的松开时，这个还按着的键跟着松
    （Ctrl+V：松开 V 时 Ctrl 一起松开）；设置窗口里两个开关关在同一个框里

跑法：py -3.14 tests/toggle_press_check.py
"""
import os
import sys
import json

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _harness as H

mod = H.load_module()
H.patch_messagebox(mod)
ck = H.Checker("切换按下")


def btn_toggle(**kw):
    b = {'x': 100, 'y': 100, 'w': 140, 'h': 80, 'name': 'Ctrl',
         'hover': '', 'lclick': 'lctrl', 'rclick': '', 'mclick': '',
         'wheelup': '', 'wheeldown': '', 'shape': 'rect',
         'lclick_mode': 'toggle'}
    b.update(kw)
    return b


def btn_hold(**kw):
    """一个普通的「按住」按钮（默认悬浮触发 v）。"""
    b = {'x': 300, 'y': 100, 'w': 140, 'h': 80, 'name': 'V',
         'hover': 'v', 'lclick': '', 'rclick': '', 'mclick': '',
         'wheelup': '', 'wheeldown': '', 'shape': 'rect'}
    b.update(kw)
    return b


def frame(app):
    """让「整帧被跳过」的自愈逻辑别掺和进来。"""
    app._frame_id = app._last_buttons_frame + 1


def pressed(app):
    """当前还按着的扫描码集合。"""
    return {scan for scan, n in app._key_hold.items() if n > 0}


def sent_kinds():
    return [x[0] for x in mod._sent]


# ---------------------------------------------------------------- T1 字段与清洗
def t1_fields():
    ck.group("T1 字段清洗")
    b = mod.sanitize_button(btn_toggle())
    ck("mode=toggle 保留", b['lclick_mode'] == 'toggle', b['lclick_mode'])
    ck("切换状态默认是「松开」", b['lclick_toggled'] is False, b['lclick_toggled'])

    b2 = mod.sanitize_button(btn_toggle(lclick_mode='乱七八糟'))
    ck("非法 mode 回 hold", b2['lclick_mode'] == 'hold', b2['lclick_mode'])
    b3 = mod.sanitize_button(btn_toggle(lclick_mode='click'))
    ck("click 照旧保留", b3['lclick_mode'] == 'click', b3['lclick_mode'])
    b4 = mod.sanitize_button(btn_toggle(hover_mode='toggle', rclick_mode='toggle',
                                        mclick_mode='toggle'))
    ck("四个动作都能设成切换按下",
       all(b4[f'{a}_mode'] == 'toggle' for a in ('hover', 'lclick', 'rclick', 'mclick')),
       {a: b4[f'{a}_mode'] for a in ('hover', 'lclick', 'rclick', 'mclick')})

    ck("「一起松开」默认是关的", b['lclick_release_with_others'] is False,
       b['lclick_release_with_others'])
    b5 = mod.sanitize_button(btn_toggle(lclick_mode='hold',
                                        lclick_release_with_others=True))
    ck("开了「一起松开」却没开切换按下 → 自动补成切换按下",
       b5['lclick_mode'] == 'toggle' and b5['lclick_release_with_others'] is True,
       (b5['lclick_mode'], b5['lclick_release_with_others']))
    b6 = mod.sanitize_button(btn_toggle(lclick_release_with_others='乱七八糟'))
    ck("「一起松开」写了非法值 → 规整成 False",
       b6['lclick_release_with_others'] is False, b6['lclick_release_with_others'])
    b7 = mod.sanitize_button(btn_toggle(hover_release_with_others=True,
                                        rclick_release_with_others=True))
    ck("每个动作各存各的「一起松开」",
       b7['hover_release_with_others'] is True
       and b7['rclick_release_with_others'] is True
       and b7['lclick_release_with_others'] is False,
       {a: b7[f'{a}_release_with_others']
        for a in ('hover', 'lclick', 'rclick', 'mclick')})

    snap_keys = set()
    sb = H.Sandbox()
    app = None
    try:
        app = H.make_app(mod, H.base_config(buttons=[
            btn_toggle(lclick_release_with_others=True)]))
        app.buttons_config[0]['lclick_toggled'] = True
        snap = app._config_snapshot()
        snap_keys = set(snap['buttons'][0].keys())
        ck("落盘不带 *_toggled（运行时字段）",
           not any(k.endswith('_toggled') for k in snap_keys),
           sorted(k for k in snap_keys if k.endswith('_toggled')))
        ck("落盘保留 mode=toggle", snap['buttons'][0]['lclick_mode'] == 'toggle',
           snap['buttons'][0]['lclick_mode'])
        ck("落盘保留「一起松开」",
           snap['buttons'][0]['lclick_release_with_others'] is True,
           snap['buttons'][0].get('lclick_release_with_others'))
    finally:
        if app:
            H.close_app(app)
        sb.close()


# ---------------------------------------------------------------- T2 默认键盘
def t2_default_keyboard():
    ck.group("T2 默认键盘：Ctrl / Shift / Alt 默认切换按下")
    sb = H.Sandbox()
    app = None
    try:
        app = H.make_app(mod)          # 不给配置 → 默认模式
        by_name = {b['name']: b for b in app.buttons_config}
        for name in ('LCtrl', 'RCtrl', 'LShift', 'RShift', 'LAlt', 'RAlt'):
            ck(f"{name} 默认切换按下", by_name[name]['lclick_mode'] == 'toggle',
               by_name[name]['lclick_mode'])
            ck(f"{name} 默认「一起松开」", by_name[name]['lclick_release_with_others'] is True,
               by_name[name].get('lclick_release_with_others'))
        others = [b for b in app.buttons_config
                  if b['name'] not in ('LCtrl', 'RCtrl', 'LShift', 'RShift', 'LAlt', 'RAlt')]
        ck("其余键仍是按住", all(b['lclick_mode'] == 'hold' for b in others),
           sorted({b['lclick_mode'] for b in others}))
        ck("其余键没开「一起松开」",
           all(not b['lclick_release_with_others'] for b in others),
           sorted({b['name'] for b in others if b['lclick_release_with_others']}))
        ck("切换按下的键正好 6 个",
           sum(1 for b in app.buttons_config if b['lclick_mode'] == 'toggle') == 6)
        ck("Win / Menu 不在切换按下之列",
           by_name['Win']['lclick_mode'] == 'hold'
           and by_name['Menu']['lclick_mode'] == 'hold',
           (by_name['Win']['lclick_mode'], by_name['Menu']['lclick_mode']))
    finally:
        if app:
            H.close_app(app)
        sb.close()


# ---------------------------------------------------------------- T3 左键切换
def t3_left_click():
    ck.group("T3 左键：点一下按下，再点一下松开（中间松鼠标不放手）")
    sb = H.Sandbox()
    app = None
    try:
        app = H.make_app(mod, H.base_config(buttons=[btn_toggle()]))
        mod._sent.clear()
        app.left_was_down = False

        frame(app)
        app._process_run_buttons(150, 140, True, False, False)
        app.left_was_down = True
        ck("第一次触发 → 按下", 'press' in sent_kinds() and len(pressed(app)) == 1,
           (sent_kinds(), pressed(app)))
        ck("状态记成「按着」", app.buttons_config[0]['lclick_toggled'] is True)

        n_before = len(mod._sent)
        frame(app)
        app._process_run_buttons(150, 140, False, False, False)   # 松开鼠标
        app.left_was_down = False
        ck("松开鼠标 → 一个键都不放", len(mod._sent) == n_before and len(pressed(app)) == 1,
           (sent_kinds()[n_before:], pressed(app)))
        ck("状态仍是「按着」", app.buttons_config[0]['lclick_toggled'] is True)

        frame(app)
        app._process_run_buttons(150, 140, True, False, False)    # 第二次点
        app.left_was_down = True
        ck("第二次触发 → 松开", 'release' in sent_kinds() and not pressed(app),
           (sent_kinds(), pressed(app)))
        ck("状态回到「松开」", app.buttons_config[0]['lclick_toggled'] is False)

        n_before = len(mod._sent)
        frame(app)
        app._process_run_buttons(150, 140, False, False, False)
        ck("之后再松鼠标也不发键", len(mod._sent) == n_before, sent_kinds()[n_before:])
    finally:
        if app:
            H.close_app(app)
        sb.close()


# ---------------------------------------------------------------- T4 悬浮切换
def t4_hover():
    ck.group("T4 悬浮：划进来按下，划走不松，再划进来松开")
    sb = H.Sandbox()
    app = None
    try:
        app = H.make_app(mod, H.base_config(buttons=[
            btn_toggle(lclick='', hover='lshift', hover_mode='toggle')]))
        mod._sent.clear()

        frame(app)
        app._process_run_buttons(150, 140, False, False, False)   # 划进来
        ck("划进来 → 按下", len(pressed(app)) == 1, pressed(app))
        ck("状态「按着」", app.buttons_config[0]['hover_toggled'] is True)

        frame(app)
        app._process_run_buttons(600, 400, False, False, False)   # 划走
        ck("划走 → 不松手", len(pressed(app)) == 1, pressed(app))
        ck("状态仍是「按着」", app.buttons_config[0]['hover_toggled'] is True)

        frame(app)
        app._process_run_buttons(150, 140, False, False, False)   # 再划进来
        ck("再划进来 → 松开", not pressed(app), pressed(app))
        ck("状态回到「松开」", app.buttons_config[0]['hover_toggled'] is False)

        # 鼠标一直停在上面不动：不能反复触发
        n_before = len(mod._sent)
        for _ in range(5):
            frame(app)
            app._process_run_buttons(150, 140, False, False, False)
        ck("停在上面不动不会重复触发", len(mod._sent) == n_before,
           sent_kinds()[n_before:])
    finally:
        if app:
            H.close_app(app)
        sb.close()


# ---------------------------------------------------------------- T5 退出/重绘必须松键
def t5_release_on_exit():
    ck.group("T5 切模式 / 重绘 / 退出运行态：还按着的键必须放掉")
    sb = H.Sandbox()
    app = None
    try:
        app = H.make_app(mod, H.base_config(buttons=[btn_toggle()]))
        mod._sent.clear()
        app.left_was_down = False
        frame(app)
        app._process_run_buttons(150, 140, True, False, False)
        app.left_was_down = True
        ck("先按下去", len(pressed(app)) == 1, pressed(app))

        app._release_all_holds()
        ck("整体释放后键已松开", not pressed(app), pressed(app))
        ck("切换状态清零", app.buttons_config[0]['lclick_toggled'] is False)

        # 再按一次，然后重绘
        app.left_was_down = False
        frame(app)
        app._process_run_buttons(150, 140, True, False, False)
        app.left_was_down = True
        ck("再次按下", len(pressed(app)) == 1, pressed(app))
        app.redraw_all_buttons()
        ck("重绘后键已松开", not pressed(app), pressed(app))
        ck("重绘后切换状态清零",
           all(not app.buttons_config[0].get(f'{a}_toggled')
               for a in ('hover', 'lclick', 'rclick', 'mclick')))
    finally:
        if app:
            H.close_app(app)
        sb.close()


# ---------------------------------------------------------------- T6 和「按住」对照
def t6_vs_hold():
    ck.group("T6 和「按住」对照：按住是离开就松，切换按下不是")
    sb = H.Sandbox()
    app = None
    try:
        app = H.make_app(mod, H.base_config(buttons=[
            btn_toggle(name='按住', lclick='', hover='lctrl', hover_mode='hold'),
            btn_toggle(name='切换', x=300, lclick='', hover='lctrl',
                       hover_mode='toggle')]))
        mod._sent.clear()

        # 按住模式：划进去按住，划出来立刻松
        frame(app)
        app._process_run_buttons(150, 140, False, False, False)
        ck("按住：划进来按下", len(pressed(app)) == 1, pressed(app))
        frame(app)
        app._process_run_buttons(600, 400, False, False, False)
        ck("按住：划走立刻松开", not pressed(app), pressed(app))

        # 切换模式：划进去按下，划出来还按着
        frame(app)
        app._process_run_buttons(350, 140, False, False, False)
        ck("切换：划进来按下", len(pressed(app)) == 1, pressed(app))
        frame(app)
        app._process_run_buttons(600, 400, False, False, False)
        ck("切换：划走仍然按着", len(pressed(app)) == 1, pressed(app))
    finally:
        if app:
            H.close_app(app)
        sb.close()


# ---------------------------------------------------------------- T7 视觉
def t7_visual():
    ck.group("T7 视觉：切换按下期间按钮一直亮着")
    sb = H.Sandbox()
    app = None
    try:
        app = H.make_app(mod, H.base_config(buttons=[btn_toggle()]))
        mod._sent.clear()
        app.left_was_down = False
        frame(app)
        app._process_run_buttons(150, 140, True, False, False)
        app.left_was_down = True
        ck("按下后按钮是「按下」的样子",
           app.buttons_config[0]['last_visual_state'] == 'active_left',
           app.buttons_config[0]['last_visual_state'])

        frame(app)
        app._process_run_buttons(600, 400, False, False, False)   # 鼠标不在上面
        ck("鼠标移开也保持亮着（不然看不出还按着）",
           app.buttons_config[0]['last_visual_state'] == 'active_left',
           app.buttons_config[0]['last_visual_state'])

        app.left_was_down = False                                  # 上一帧已经松开了
        frame(app)
        app._process_run_buttons(150, 140, True, False, False)    # 第二次点 → 松开
        app.left_was_down = True
        ck("第二次触发后切换状态回到「松开」",
           app.buttons_config[0]['lclick_toggled'] is False,
           app.buttons_config[0]['lclick_toggled'])
        frame(app)
        app._process_run_buttons(600, 400, False, False, False)
        ck("松开后恢复普通样子",
           app.buttons_config[0]['last_visual_state'] == 'normal',
           app.buttons_config[0]['last_visual_state'])
    finally:
        if app:
            H.close_app(app)
        sb.close()


# ---------------------------------------------------------------- T8 设置窗口
def walk(w):
    yield w
    for c in w.winfo_children():
        yield from walk(c)


def t8_settings_ui():
    ck.group("T8 按钮设置里的「切换按下」开关")
    sb = H.Sandbox()
    app = None
    try:
        app = H.make_app(mod, H.base_config(buttons=[btn_toggle(lclick_mode='hold')]))
        btn = app.buttons_config[0]
        app.edit_btn(0)
        top = [w for w in app.root.winfo_children()
               if w.winfo_class() == 'Toplevel'][-1]
        top.update_idletasks()

        labels = [w.cget('text') for w in walk(top)
                  if w.winfo_class() == 'Label' and w.cget('text')]
        ck("设置里有「切换按下」", '切换按下' in labels, labels[:12])
        ck("设置里有「按其他键后一起松开」", '按其他键后一起松开' in labels, labels[:12])
        ck("有一句看得懂的例子", any('Ctrl+V' in t for t in labels),
           [t for t in labels if 'Ctrl' in t])

        switches = [w for w in walk(top) if isinstance(w, mod.ToggleSwitch)]
        ck("四个动作各 4 个开关（连点+提前松开+切换按下+一起松开 = 16 个）",
           len(switches) == 16, len(switches))
        # 每张卡片的创建顺序：连点、提前松开、切换按下、一起松开
        click_sw, toggle_sw, together_sw = switches[0], switches[2], switches[3]
        ck("默认都没开", not click_sw.get() and not toggle_sw.get()
           and not together_sw.get(),
           (click_sw.get(), toggle_sw.get(), together_sw.get()))

        toggle_sw._toggle()
        ck("打开切换按下", toggle_sw.get())
        ck("不会顺手把连点也打开", not click_sw.get(), click_sw.get())

        click_sw._toggle()
        ck("再开连点 → 切换按下自动关掉（互斥）",
           click_sw.get() and not toggle_sw.get(), (click_sw.get(), toggle_sw.get()))

        toggle_sw._toggle()
        ck("再开切换按下 → 连点自动关掉",
           toggle_sw.get() and not click_sw.get(), (click_sw.get(), toggle_sw.get()))

        # ---- 「一起松开」和「切换按下」是连在一起的一套 ----
        click_sw._toggle()          # 先把连点打开
        together_sw._toggle()
        ck("开「一起松开」→ 切换按下自动打开、连点自动关掉",
           together_sw.get() and toggle_sw.get() and not click_sw.get(),
           (together_sw.get(), toggle_sw.get(), click_sw.get()))
        toggle_sw._toggle()
        ck("关掉「切换按下」→「一起松开」跟着关",
           not toggle_sw.get() and not together_sw.get(),
           (toggle_sw.get(), together_sw.get()))

        together_sw._toggle()
        save_btn = [w for w in walk(top)
                    if isinstance(w, mod.PillButton) and w._text == '保存'][0]
        save_btn._command()
        ck("保存后 mode=toggle", btn['lclick_mode'] == 'toggle', btn['lclick_mode'])
        ck("保存后「一起松开」落盘", btn['lclick_release_with_others'] is True,
           btn.get('lclick_release_with_others'))
    finally:
        if app:
            H.close_app(app)
        sb.close()


# ---------------------------------------------------------------- T9 一起松开
def t9_release_with_others():
    ck.group("T9 按其他键后一起松开：松开 V 时 Ctrl 一起松开")
    sb = H.Sandbox()
    app = None
    try:
        app = H.make_app(mod, H.base_config(buttons=[
            btn_toggle(lclick='', hover='lctrl', hover_mode='toggle',
                       hover_release_with_others=True),
            btn_hold()]))
        mod._sent.clear()
        ctrl, v = app.buttons_config[0], app.buttons_config[1]

        frame(app)
        app._process_run_buttons(150, 140, False, False, False)      # 划到 Ctrl
        ck("Ctrl 被锁住", len(pressed(app)) == 1 and ctrl['hover_toggled'] is True,
           (pressed(app), ctrl['hover_toggled']))

        frame(app)
        app._process_run_buttons(350, 140, False, False, False)      # 划到 V
        ck("V 按下时 Ctrl 还压着（两个键同时按着）", len(pressed(app)) == 2,
           pressed(app))
        ck("Ctrl 仍是「按着」", ctrl['hover_toggled'] is True)

        frame(app)
        app._process_run_buttons(600, 400, False, False, False)      # 离开 V
        ck("松开 V → Ctrl 一起松开", not pressed(app), pressed(app))
        ck("Ctrl 状态回到「松开」", ctrl['hover_toggled'] is False,
           ctrl['hover_toggled'])

        # 再锁一次，这回直接划走（没按过别的键）：不该松
        frame(app)
        app._process_run_buttons(150, 140, False, False, False)
        ck("再次锁住 Ctrl", len(pressed(app)) == 1, pressed(app))
        frame(app)
        app._process_run_buttons(600, 400, False, False, False)
        ck("没按过别的键 → Ctrl 不会自己松", len(pressed(app)) == 1, pressed(app))
    finally:
        if app:
            H.close_app(app)
        sb.close()


# ---------------------------------------------------------------- T10 对照
def t10_control():
    ck.group("T10 对照：没开「一起松开」时不受影响")
    sb = H.Sandbox()
    app = None
    try:
        app = H.make_app(mod, H.base_config(buttons=[
            btn_toggle(lclick='', hover='lctrl', hover_mode='toggle'),   # 没开一起松开
            btn_hold()]))
        mod._sent.clear()
        ctrl = app.buttons_config[0]

        frame(app)
        app._process_run_buttons(150, 140, False, False, False)
        frame(app)
        app._process_run_buttons(350, 140, False, False, False)
        frame(app)
        app._process_run_buttons(600, 400, False, False, False)      # 离开 V
        ck("V 松开了，Ctrl 依旧按着", len(pressed(app)) == 1, pressed(app))
        ck("Ctrl 状态仍是「按着」", ctrl['hover_toggled'] is True)
    finally:
        if app:
            H.close_app(app)
        sb.close()


# ---------------------------------------------------------------- T11 只认真松开
def t11_only_real_release():
    ck.group("T11 只在「别的按钮真的松开」时触发")
    sb = H.Sandbox()
    app = None
    try:
        app = H.make_app(mod, H.base_config(buttons=[
            btn_toggle(lclick='', hover='lctrl', hover_mode='toggle',
                       hover_release_with_others=True),
            btn_hold(name='空按钮', hover=''),                        # 什么都没绑
            btn_hold(name='也锁着', x=500, hover='lshift', hover_mode='toggle')]))
        mod._sent.clear()
        ctrl = app.buttons_config[0]

        frame(app)
        app._process_run_buttons(150, 140, False, False, False)      # 锁住 Ctrl
        ck("Ctrl 锁住", len(pressed(app)) == 1, pressed(app))

        frame(app)
        app._process_run_buttons(350, 140, False, False, False)      # 划到空按钮
        frame(app)
        app._process_run_buttons(600, 400, False, False, False)      # 离开空按钮
        ck("空按钮划过又离开 → 不算松开，Ctrl 不动",
           len(pressed(app)) == 1 and ctrl['hover_toggled'] is True,
           (pressed(app), ctrl['hover_toggled']))

        frame(app)
        app._process_run_buttons(550, 140, False, False, False)      # 划到「也锁着」
        ck("另一个切换按下的按钮被锁住", len(pressed(app)) == 2, pressed(app))
        frame(app)
        app._process_run_buttons(600, 400, False, False, False)      # 离开它
        ck("切换按下的按钮离开不松手 → 不触发，Ctrl 不动",
           len(pressed(app)) == 2 and ctrl['hover_toggled'] is True,
           (pressed(app), ctrl['hover_toggled']))

        # 自己第二次触发 = 真的松开了：别的开了「一起松开」的跟着松
        app.buttons_config[2]['hover_release_with_others'] = True
        frame(app)
        app._process_run_buttons(550, 140, False, False, False)      # 再划进来 → 松开
        ck("它自己解锁 → 别的「一起松开」跟着松",
           not pressed(app) and ctrl['hover_toggled'] is False,
           (pressed(app), ctrl['hover_toggled']))
    finally:
        if app:
            H.close_app(app)
        sb.close()


# ---------------------------------------------------------------- T12 不连环
def t12_no_chain():
    ck.group("T12 一次松开把开了「一起松开」的都带走，且不会连环误伤")
    sb = H.Sandbox()
    app = None
    try:
        app = H.make_app(mod, H.base_config(buttons=[
            btn_toggle(lclick='', hover='lctrl', hover_mode='toggle',
                       hover_release_with_others=True),
            btn_toggle(name='Shift', x=300, lclick='', hover='lshift',
                       hover_mode='toggle', hover_release_with_others=True),
            btn_hold(x=500),
            btn_toggle(name='无关', x=700, lclick='', hover='lalt',
                       hover_mode='toggle')]))        # 没开「一起松开」
        mod._sent.clear()

        frame(app)
        app._process_run_buttons(150, 140, False, False, False)
        frame(app)
        app._process_run_buttons(350, 140, False, False, False)
        frame(app)
        app._process_run_buttons(750, 140, False, False, False)
        frame(app)
        app._process_run_buttons(550, 140, False, False, False)      # 按住 V
        ck("三个切换按下 + V 都按着", len(pressed(app)) == 4, pressed(app))

        frame(app)
        app._process_run_buttons(900, 400, False, False, False)      # 松开 V
        ck("松开 V → 两个开了「一起松开」的都松了",
           app.buttons_config[0]['hover_toggled'] is False
           and app.buttons_config[1]['hover_toggled'] is False,
           (app.buttons_config[0]['hover_toggled'],
            app.buttons_config[1]['hover_toggled']))
        ck("没开「一起松开」的那个不受影响",
           app.buttons_config[3]['hover_toggled'] is True,
           app.buttons_config[3]['hover_toggled'])
        ck("只剩它一个键还按着", len(pressed(app)) == 1, pressed(app))
    finally:
        if app:
            H.close_app(app)
        sb.close()


def main():
    print(f"源码: {H.src_path()}")
    t1_fields()
    t2_default_keyboard()
    t3_left_click()
    t4_hover()
    t5_release_on_exit()
    t6_vs_hold()
    t7_visual()
    t8_settings_ui()
    t9_release_with_others()
    t10_control()
    t11_only_real_release()
    t12_no_chain()
    return ck.summary()


if __name__ == '__main__':
    sys.exit(main())
