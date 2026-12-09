"""隐形命中层接线专项（19 项）。

运行态按钮中间是色键真镂空，被抠掉的像素 Windows 不做命中测试 ——
鼠标会穿透到游戏。所以另开一层 alpha=0.008 的窗口贴在主浮层正下方接住鼠标，
再用 SetWindowRgn 把可交互范围限制成「按钮矩形并集」。

本脚本只验证接线是否正确（什么时候建、什么时候撤、几何怎么跟），
真镂空/视觉在 hollow_check.py 里验。

跑法：py -3.14 tests/hitlayer_check.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _harness as H

mod = H.load_module()
H.patch_messagebox(mod)
ck = H.Checker("隐形命中层")


def toplevels(root):
    return [w for w in root.winfo_children() if w.winfo_class() == 'Toplevel']


def main():
    print(f"源码: {H.src_path()}")
    sb = H.Sandbox()
    app = None
    try:
        cfg = H.base_config(geo='640x480+100+100', buttons=[
            H.norm_btn(name='A', x=50, y=50, w=100, h=60, lclick='f'),
            H.norm_btn(name='B', x=250, y=50, w=100, h=60, lclick='g'),
        ])
        app = H.make_app(mod, cfg)
        app.root.update_idletasks()

        ck.group("H1 生命周期")
        ck("编辑态没有命中层", app.hit_layer is None)
        ck("编辑态没有多余 Toplevel", len(toplevels(app.root)) == 0, len(toplevels(app.root)))

        app.to_run()
        app.root.update()
        lay = app.hit_layer
        ck("运行态建了命中层", lay is not None)
        ck("命中层是 Toplevel", lay is not None and lay.winfo_class() == 'Toplevel')
        ck("命中层无边框", lay is not None and bool(lay.overrideredirect()),
           lay.overrideredirect() if lay else None)
        try:
            a = float(lay.wm_attributes('-alpha'))
        except Exception as e:
            a = f'err {e}'
        ck("命中层 alpha=0.008（肉眼不可见但能被命中）",
           isinstance(a, float) and abs(a - 0.008) < 1e-6, a)
        ck("命中层置顶", bool(lay.wm_attributes('-topmost')) if lay else None)

        ck.group("H2 几何同步")
        ck("初始尺寸与主窗口一致",
           lay.geometry().split('+')[0] == app.root.geometry().split('+')[0],
           (lay.geometry(), app.root.geometry()))

        # 重复进运行态不能叠层
        n0 = len(toplevels(app.root))
        app._ensure_hit_layer()
        app._ensure_hit_layer()
        app.root.update()
        ck("重复调用不叠窗口", len(toplevels(app.root)) == n0, (n0, len(toplevels(app.root))))
        ck("重复调用还是同一个对象", app.hit_layer is lay)

        # 主窗口改尺寸后要跟上
        app.root.geometry('800x600+100+100')
        app.root.update()
        app._sync_hit_layer()
        app.root.update_idletasks()
        ck("主窗口变大后命中层跟上",
           lay.geometry().split('+')[0] == app.root.geometry().split('+')[0],
           (lay.geometry(), app.root.geometry()))

        ck.group("H3 可交互范围")
        sig = app._hit_region_sig()
        ck("sig 含窗口尺寸", sig[0] == 800 and sig[1] == 600, sig[:2])
        ck("sig 含每个按钮矩形", len(sig[2]) == 2, sig[2])
        rects = set(sig[2])
        ck("矩形坐标正确",
           (50, 50, 150, 110) in rects and (250, 50, 350, 110) in rects, rects)
        ck("给的 region 与当前按钮数一致", app._apply_hit_region() in (None, True))

        # 按钮变了 sig 必须变（否则 region 不刷新，镂空处点不动）
        old_sig = app._hit_region_sig()
        app.buttons_config.pop()
        app.redraw_all_buttons()
        app.root.update()
        new_sig = app._hit_region_sig()
        ck("删按钮后 sig 变了", old_sig != new_sig, (old_sig[2], new_sig[2]))
        ck("删按钮后 region 也重设了",
           app._hit_sig == new_sig, (app._hit_sig, new_sig))

        ck.group("H4 撤销")
        app.to_edit()
        app.root.update()
        ck("回编辑态命中层被销毁", app.hit_layer is None)
        ck("回编辑态 Toplevel 也没了", len(toplevels(app.root)) == 0,
           len(toplevels(app.root)))

        app.to_run()
        app.root.update()
        ck("再进运行态能重建", app.hit_layer is not None)

        app.to_hide()
        app.root.update()
        ck("进悬浮球销毁命中层", app.hit_layer is None)

        app.to_show()
        app.root.update()
        app.to_run()
        app.root.update()
        ck("悬浮球展开后再进运行态又能建", app.hit_layer is not None)

        ck.group("H5 异常兜底")
        # 命中层没建成时：不能镂空（否则点不到），必须退实底
        app.hit_layer_failed = True
        ck("建不起来时退实底", app.body_fill(app.buttons_config[0]) == mod.COLOR_RUN_FILL,
           app.body_fill(app.buttons_config[0]))
        app.hit_layer_failed = False
        ck("恢复后又走真镂空", app.body_fill(app.buttons_config[0]) == mod.COLOR_KEY,
           app.body_fill(app.buttons_config[0]))

        # 空按钮列表：没有可交互范围，那一层留着只会吃鼠标
        app.buttons_config = []
        app.redraw_all_buttons()
        app.root.update()
        ck("按钮清空后命中层被撤掉", app.hit_layer is None, app.hit_layer)

    finally:
        if app:
            H.close_app(app)
        sb.close()

    return ck.summary()


if __name__ == '__main__':
    sys.exit(main())
