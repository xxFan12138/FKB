"""运行态镂空 / 视觉 / 透明度专项（35 项）。

分两层验：
  A) 逻辑层：按钮填充色、边框、文字、窗口色键属性。
  B) 真实像素层：在按钮后面放一块纯红窗口，直接 GetPixel 取屏幕像素 ——
     只有"按钮中心透出红色、边框仍是暗色"同时成立，才能证明
     ①真镂空（不是画了个深色底）②透明度只作用于边框和文字。

跑法：py -3.14 tests/hollow_check.py
"""
import os
import sys
import ctypes
import tkinter as tk

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _harness as H

# 必须在建任何窗口之前声明 DPI 感知，否则 winfo_rootx 是逻辑坐标、
# GetPixel 吃物理坐标，两者错位几十像素，取色会取到隔壁去。
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

mod = H.load_module()
H.patch_messagebox(mod)

ck = H.Checker("运行态镂空")
real_user32 = ctypes.windll.user32
real_gdi32 = ctypes.windll.gdi32

RED = (255, 0, 0)

# DPI 缩放自校准：Tk 的 winfo_rootx 在非 DPI 感知进程里是逻辑像素，
# 而 GetPixel 只认物理像素。125% 缩放时两者差 25%，取色会整块取偏
# （实测：编辑态按钮中心取到了桌面壁纸的橙色）。
# 用「物理屏宽 / Tk 认为的屏宽」当比例，进程本来感知时它正好是 1。
TF = 1.0


def screen_scale(root):
    try:
        pw = real_user32.GetSystemMetrics(0)
        lw = root.winfo_screenwidth()
        if pw > 0 and lw > 0:
            return max(1.0, pw / float(lw))
    except Exception:
        pass
    return 1.0


def phys(v):
    return int(round(v * TF))


def rgb_at(x, y):
    """取屏幕物理像素，返回 (r,g,b)。取不到返回 None。"""
    try:
        hdc = real_user32.GetDC(0)
        if not hdc:
            return None
        v = real_gdi32.GetPixel(hdc, int(x), int(y))
        real_user32.ReleaseDC(0, hdc)
        if v == 0xFFFFFFFF or v < 0:
            return None
        return (v & 0xFF, (v >> 8) & 0xFF, (v >> 16) & 0xFF)
    except Exception:
        return None


def hex2rgb(h):
    h = h.lstrip('#')
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def near(c, target, tol=14):
    return c is not None and all(abs(c[i] - target[i]) <= tol for i in range(3))


def diff(c1, c2):
    if c1 is None or c2 is None:
        return 999
    return max(abs(c1[i] - c2[i]) for i in range(3))


def item_fill(app, btn):
    return app.canvas.itemcget(btn['id_poly'], 'fill')


def item_outline(app, btn):
    return app.canvas.itemcget(btn['id_poly'], 'outline')


def btn_center(app, btn):
    return (phys(app.root.winfo_rootx() + btn['x'] + btn['w'] // 2),
            phys(app.root.winfo_rooty() + btn['y'] + btn['h'] // 2))


def btn_point(app, btn, rx, ry):
    """按钮内部相对坐标 -> 屏幕物理坐标。"""
    return (phys(app.root.winfo_rootx() + btn['x'] + rx),
            phys(app.root.winfo_rooty() + btn['y'] + ry))


def main():
    global TF
    print(f"源码: {H.src_path()}")
    sb = H.Sandbox()
    app = None
    bg = None
    try:
        cfg = H.base_config(geo='640x480+200+200', buttons=[
            H.norm_btn(name='A', x=60, y=60, w=140, h=90, lclick='f'),
            H.norm_btn(name='SW', x=320, y=60, w=140, h=90, role='config_switch',
                       sid='hollow0001'),
        ])
        app = H.make_app(mod, cfg)
        app.root.update_idletasks()
        TF = screen_scale(app.root)
        print(f"  (DPI 缩放系数 {TF:.2f}，取色坐标已按物理像素校准)")
        app.transparency = 0.3

        # ---------------- A 逻辑层 ----------------
        ck.group("A1 填充色")
        a = app.buttons_config[0]
        ck("编辑态填充是卡片色", app.body_fill(a) == mod.COLOR_BTN_BG, app.body_fill(a))

        app.to_run()
        app.root.update()
        a = app.buttons_config[0]
        ck("运行态填充是色键（真镂空）", app.body_fill(a) == mod.COLOR_KEY, app.body_fill(a))
        ck("画布上多边形 fill 也是色键", item_fill(app, a).lower() == mod.COLOR_KEY.lower(),
           item_fill(app, a))
        ck("窗口确实设了透明色键",
           str(app.root.attributes('-transparentcolor')).lower() == mod.COLOR_KEY.lower(),
           app.root.attributes('-transparentcolor'))

        ck.group("A2 边框与文字（吃 alpha 的真像素）")
        ck("运行态边框是系统红", item_outline(app, a).lower() == mod.COLOR_RUN_STROKE.lower(),
           item_outline(app, a))
        ck("运行态边框宽 2", int(float(app.canvas.itemcget(a['id_poly'], 'width'))) == 2,
           app.canvas.itemcget(a['id_poly'], 'width'))
        ck("运行态文字是亮色", app.canvas.itemcget(a['id_text'], 'fill').lower()
           == mod.COLOR_TEXT.lower(), app.canvas.itemcget(a['id_text'], 'fill'))
        ck("文字有 4 个方向的深色描边副本",
           len([i for i in app.canvas.find_all()
                if app.canvas.type(i) == 'text'
                and app.canvas.itemcget(i, 'fill').lower() == mod.COLOR_RUN_HALO.lower()
                ]) >= 4 * len(app.buttons_config),
           len([i for i in app.canvas.find_all()
                if app.canvas.type(i) == 'text'
                and app.canvas.itemcget(i, 'fill').lower() == mod.COLOR_RUN_HALO.lower()]))

        # 悬停 / 按下 的配色
        app._process_run_buttons(a['x'] + 5, a['y'] + 5, False, False, False)
        app.root.update()
        ck("悬停边框变强调色", item_outline(app, a).lower() == mod.COLOR_ACCENT.lower(),
           item_outline(app, a))
        ck("悬停边框宽 3", int(float(app.canvas.itemcget(a['id_poly'], 'width'))) == 3,
           app.canvas.itemcget(a['id_poly'], 'width'))
        app._process_run_buttons(a['x'] + 5, a['y'] + 5, True, False, False)
        app.root.update()
        ck("按下边框变高亮色", item_outline(app, a).lower() == mod.COLOR_ACTIVE.lower(),
           item_outline(app, a))
        app._process_run_buttons(1, 1, False, False, False)
        app.root.update()
        ck("移开后恢复常态", item_outline(app, a).lower() == mod.COLOR_RUN_STROKE.lower(),
           item_outline(app, a))

        ck.group("A3 按钮类型差异")
        ck("切换配置按钮运行态也镂空", app.body_fill(app.buttons_config[1]) == mod.COLOR_KEY,
           app.body_fill(app.buttons_config[1]))
        app.hit_layer_failed = True
        ck("命中层不可用时退实底（宁可实心也不能点不到）",
           app.body_fill(a) == mod.COLOR_RUN_FILL, app.body_fill(a))
        app.hit_layer_failed = False
        ck("恢复后仍是色键", app.body_fill(a) == mod.COLOR_KEY)

        # 圆形摇杆
        app.to_edit()
        app.root.update()
        circle = H.norm_btn(name='摇杆', x=200, y=300, w=120, h=120,
                            shape='circle', r=60, joystick='left')
        app.buttons_config.append(circle)
        app.redraw_all_buttons()
        app.root.update()
        app.to_run()
        app.root.update()
        cc = [b for b in app.buttons_config if b.get('shape') == 'circle'][0]
        ck("圆形摇杆中间不填色（渐变盘是刻度，不能抠）", app.body_fill(cc) == '',
           repr(app.body_fill(cc)))
        ck("圆形摇杆的渐变盘画出来了", len(cc.get('gradient_ids', [])) > 0,
           len(cc.get('gradient_ids', [])))
        ck("圆形摇杆文字用深色（盘是浅色）",
           app.canvas.itemcget(cc['id_text'], 'fill').lower() == mod.COLOR_KNOB_TEXT.lower(),
           app.canvas.itemcget(cc['id_text'], 'fill'))

        # 荣耀摇杆底色
        app.to_edit()
        app.root.update()
        glory = H.norm_btn(name='荣耀', x=400, y=300, w=140, h=140,
                           shape='glory_joystick', joystick='left')
        app.buttons_config.append(glory)
        app.redraw_all_buttons()
        app.root.update()
        gg = [b for b in app.buttons_config if b.get('shape') == 'glory_joystick'][0]
        ck("荣耀摇杆有专属底色", app.body_fill(gg) == mod.COLOR_GLORY_BG, app.body_fill(gg))

        ck.group("A4 系统按钮与层级")
        # 退出/隐藏只在运行态画，前面刚回编辑态加了荣耀摇杆，这里先切回去
        app.to_run()
        app.root.update()
        ck("运行态有退出按钮", len(app.canvas.find_withtag('exit_btn_ui')) > 0)
        ck("运行态有隐藏按钮", len(app.canvas.find_withtag('hide_btn_ui')) > 0)
        ck("退出按钮文字用危险红",
           any(app.canvas.itemcget(i, 'fill').lower() == mod.COLOR_DANGER.lower()
               for i in app.canvas.find_withtag('exit_btn_ui')
               if app.canvas.type(i) == 'text'))
        # 选中虚线框不能盖住按钮（fill="" 的多边形照样吃命中）
        app.to_edit()
        app.root.update()
        app.set_selection({0})
        app.root.update()
        bb = app.canvas.bbox('sel_ring')
        ck("选中框画出来了", bb is not None, bb)
        # fill="" 的多边形照样吃命中：虚线框若压在上面，点按钮会打空
        order = list(app.canvas.find_all())
        sel_idx = [order.index(i) for i in app.canvas.find_withtag('sel_ring')]
        poly_idx = [order.index(b['id_poly']) for b in app.buttons_config
                    if b.get('id_poly') in order]
        ck("选中框在所有按钮下面（不抢点击）",
           bool(sel_idx) and bool(poly_idx) and max(sel_idx) < min(poly_idx),
           (sel_idx, poly_idx[:3]))

        # ---------------- B 真实像素 ----------------
        ck.group("B1 真镂空（屏幕取色）")
        # A4 末尾为了测选中框回了编辑态，取色必须在运行态做
        app.to_run()
        app.root.update()
        # 背后铺一块纯红，按钮中心若真镂空就会透出红色
        sw = real_user32.GetSystemMetrics(0)
        sh = real_user32.GetSystemMetrics(1)
        bg = tk.Toplevel(app.root)
        bg.overrideredirect(True)
        bg.geometry(f"{sw}x{sh}+0+0")
        bg.configure(bg='#FF0000')
        bg.attributes('-topmost', True)
        bg.update_idletasks()
        bg.update()
        bg.lift()
        app.root.lift()
        app.root.update()
        # 撤掉命中层：它 alpha 0.008 会让取色略偏暗，测"纯像素"时先拿掉
        app._destroy_hit_layer()
        app.redraw_all_buttons()
        app.root.update()
        app.root.lift()
        app.root.update_idletasks()

        a = [b for b in app.buttons_config if b.get('name') == 'A'][0]

        def sample_edge():
            """沿按钮上边缘扫点，取**最不像背景红**的那颗 = 边框最实的像素。

            注意取 max 而不是 min：边框本身是半透明暗红，扫描范围里一定会扫到
            框外/框内的纯红像素，取最小等于永远选中纯红，那就什么也验不出来。
            """
            cands = []
            for dx in (a['w'] // 2, a['w'] // 3, 2 * a['w'] // 3):
                for dy in range(-3, 6):
                    c = rgb_at(*btn_point(app, a, dx, dy))
                    if c is not None:
                        cands.append(c)
            return max(cands, key=lambda c: diff(c, RED)) if cands else None

        # 中心有文字和它的描边，取内部 1/4 处 —— 那里一定是纯镂空区
        cx, cy = btn_point(app, a, a['w'] // 4, a['h'] // 4)
        center_px = rgb_at(cx, cy)
        edge_px = sample_edge()

        ok_env = near(center_px, RED, 40) or (center_px is not None and center_px[0] > 150
                                              and center_px[1] < 120)
        if not ok_env:
            # 被别的窗口挡住了（终端/IDE），这组没法测，如实说明
            ck("取色环境可用（窗口没被遮挡）", False,
               f'center={center_px} 可能被其它窗口遮挡')
        else:
            ck("按钮中心透出背后的红色 = 真镂空", near(center_px, RED, 20), center_px)
            ck("按钮边框不是红色（边框是真实像素，吃 alpha 所以偏暗）",
               diff(edge_px, RED) > 12, edge_px)
            ck("镂空处与边框颜色明显不同", diff(center_px, edge_px) > 12,
               (center_px, edge_px))
            # 空隙处也应该是红的（这层没有实底）
            gap_x = phys(app.root.winfo_rootx() + 280)
            gap_y = phys(app.root.winfo_rooty() + 105)
            gap_px = rgb_at(gap_x, gap_y)
            ck("按钮之间的空隙也是透的", near(gap_px, RED, 20), gap_px)
            # 切换配置按钮同样镂空
            swb = [b for b in app.buttons_config if b.get('role') == 'config_switch'][0]
            scx, scy = btn_point(app, swb, swb['w'] // 4, swb['h'] // 4)
            ck("切换配置按钮内部也是透的", near(rgb_at(scx, scy), RED, 20), rgb_at(scx, scy))

        ck.group("B2 透明度只作用于边框文字")
        app.set_alpha(10)
        app.root.update()
        c10 = rgb_at(cx, cy)
        e10 = sample_edge()
        app.set_alpha(90)
        app.root.update()
        c90 = rgb_at(cx, cy)
        e90 = sample_edge()
        if ok_env:
            ck("10% 时中心仍是纯透", near(c10, RED, 20), c10)
            ck("90% 时中心还是纯透（色键不受 alpha 影响）", near(c90, RED, 20), c90)
            ck("镂空处两个档位完全一样", diff(c10, c90) <= 4, (c10, c90))
            ck("边框两个档位明显不同（alpha 真的作用在它身上）",
               diff(e10, e90) > 25, (e10, e90))
            ck("低透明度时边框更接近背景红", diff(e10, RED) <= diff(e90, RED),
               (diff(e10, RED), diff(e90, RED)))
        else:
            ck("10% 时中心仍是纯透", False, '环境不可用')
            ck("90% 时中心还是纯透（色键不受 alpha 影响）", False, '环境不可用')
            ck("镂空处两个档位完全一样", False, '环境不可用')
            ck("边框两个档位明显不同（alpha 真的作用在它身上）", False, '环境不可用')
            ck("低透明度时边框更接近背景红", False, '环境不可用')

        ck.group("B3 编辑态不该镂空")
        app.to_edit()
        app.root.update()
        app.set_alpha(90)
        app.root.update()
        a2 = [b for b in app.buttons_config if b.get('name') == 'A'][0]
        c2x, c2y = btn_point(app, a2, a2['w'] // 4, a2['h'] // 4)
        edit_px = rgb_at(c2x, c2y)
        ck("编辑态按钮中心不是红的（有实底）", not near(edit_px, RED, 60), edit_px)
        ck("编辑态填充是卡片色", app.body_fill(a2) == mod.COLOR_BTN_BG, app.body_fill(a2))

    finally:
        try:
            if bg is not None:
                bg.destroy()
        except Exception:
            pass
        if app:
            H.close_app(app)
        sb.close()

    return ck.summary()


if __name__ == '__main__':
    sys.exit(main())
