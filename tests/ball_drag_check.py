"""悬浮球（隐藏态）拖动 / 点击展开 专项。

对应 2026-12-03 用户反馈：「悬浮窗隐藏和打开时候长按拖动就会出bug」。

原来隐藏态有两套互不同步的拖动实现（canvas item 的 on_ball_down/move/up +
心跳 _process_hidden_mode），修完只留心跳一套，这里把行为逐条钉死：
  · 隐藏后 1s 锁内按下长按 → 锁一结束就接管，不能整次吞掉
  · 位移 >3px 才算拖；拖过之后松手不能展开（哪怕总时长 <0.3s）
  · 没拖动、<0.3s 松手 = 点击展开
  · 鼠标在球外按下松开，球不跟着动、也不能展开
  · 每次拖完/展开完状态位必须清零（否则心跳永远 8ms 空转 / 下一次点击被判成拖）
  · 展开后窗口尺寸、命中层都恢复

跑法：py -3.14 tests/ball_drag_check.py
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _harness as H

mod = H.load_module()
ck = H.Checker("悬浮球拖动")


def press(app, x, y):
    mod.user32.down = {0x01}
    app._frame(x, y)


def move(app, x, y):
    mod.user32.down = {0x01}
    app._frame(x, y)


def release(app, x, y):
    mod.user32.down = set()
    app._frame(x, y)


def ball_center(app):
    app.root.update()
    return (app.root.winfo_rootx() + 40, app.root.winfo_rooty() + 40)


def make_hidden_app(geo='640x480+100+100'):
    app = H.make_app(mod, config=H.base_config(
        geo=geo,
        buttons=[H.norm_btn(name='A', x=50, y=50, lclick='f')]))
    app.root.update_idletasks()
    app.to_run()
    app.root.update()
    app.to_hide()
    app.root.update()
    # 测试里手动推进帧，不想被 0.15s 锁干扰；需要测锁的用例自己再设回来
    app.ball_locked_until = time.time() - 1
    return app


def t1_hide_state():
    ck.group("隐藏后初始状态")
    app = None
    try:
        app = make_hidden_app()
        ck("进隐藏态", app.is_hidden is True)
        ck("隐藏后无残留按下/拖动状态",
           app.ball_pressed is False and app.ball_dragging is False,
           (app.ball_pressed, app.ball_dragging))
        ck("隐藏后窗口 80x80", app.root.winfo_width() <= 200 and app.root.winfo_height() == 80,
           (app.root.winfo_width(), app.root.winfo_height()))
    finally:
        if app:
            H.close_app(app)


def t2_lock():
    ck.group("隐藏后的短暂锁")
    app = None
    try:
        app = make_hidden_app()
        # 人为把锁设回未来，模拟「隐藏那一下刚结束」
        app.ball_locked_until = time.time() + 5
        x, y = ball_center(app)
        press(app, x, y)
        ck("锁定期内按下不当场开拖",
           app.ball_dragging is False and app.ball_armed is False,
           (app.ball_dragging, app.ball_armed))
        move(app, x + 40, y + 30)
        ck("锁定期内移动球不动", (app.ball_x, app.ball_y) == (app.root.winfo_x(), app.root.winfo_y()),
           (app.root.winfo_x(), app.root.winfo_y(), app.ball_x, app.ball_y))
        # 关键：锁结束后还按着没松 —— 必须补接管，不能整次吞掉
        app.ball_locked_until = time.time() - 1
        move(app, x + 40, y + 30)
        ck("锁结束后按住不放能补接管", app.ball_armed is True, app.ball_armed)
        ck("补接管后同一帧就开始拖", app.ball_dragging is True, app.ball_dragging)
        wx, wy = app.ball_win_start_x, app.ball_win_start_y
        ck("补接管后球追上光标（按下点到当前点）", (app.ball_x, app.ball_y) == (wx + 40, wy + 30),
           ((app.ball_x, app.ball_y), (wx + 40, wy + 30)))
        move(app, x + 70, y + 50)
        ck("补接管后球跟着走", (app.ball_x, app.ball_y) == (wx + 70, wy + 50),
           ((app.ball_x, app.ball_y), (wx + 70, wy + 50)))
        release(app, x + 70, y + 50)
        ck("松手后状态清零", app.ball_pressed is False and app.ball_dragging is False)
        ck("拖动松手不展开", app.is_hidden is True)

        # 锁定期内按下又快速松开：不算点击，不展开（防「隐藏那一下」的残影点击）
        app.to_hide()
        app.root.update()
        app.ball_locked_until = time.time() + 5
        x, y = ball_center(app)
        press(app, x, y)
        release(app, x, y)
        ck("锁定期内的快速点击不展开", app.is_hidden is True)
        ck("这次点击后状态清零", app.ball_pressed is False and app.ball_armed is False)
        app.ball_locked_until = time.time() - 1
    finally:
        if app:
            H.close_app(app)


def t3_drag():
    ck.group("按住拖动")
    app = None
    try:
        app = make_hidden_app()
        x, y = ball_center(app)
        sx, sy = app.root.winfo_x(), app.root.winfo_y()
        press(app, x, y)
        ck("球上按下接管", app.ball_pressed is True and app.ball_dragging is False,
           (app.ball_pressed, app.ball_dragging))
        move(app, x + 2, y + 2)
        ck("2px 抖动不算拖", app.ball_dragging is False and (app.ball_x, app.ball_y) == (sx, sy),
           (app.ball_dragging, app.ball_x, app.ball_y))
        move(app, x + 10, y + 6)
        ck("超过阈值开始拖", app.ball_dragging is True)
        ck("窗口跟着光标位移", (app.ball_x, app.ball_y) == (sx + 10, sy + 6),
           ((app.ball_x, app.ball_y), (sx + 10, sy + 6)))
        move(app, x + 100, y + 60)
        ck("继续拖位置正确", (app.ball_x, app.ball_y) == (sx + 100, sy + 60),
           ((app.ball_x, app.ball_y), (sx + 100, sy + 60)))
        release(app, x + 100, y + 60)
        ck("松手后状态清零", app.ball_pressed is False and app.ball_dragging is False)
        ck("拖完仍然是悬浮球（不展开）", app.is_hidden is True)
        ck("拖完位置保留", (app.ball_x, app.ball_y) == (sx + 100, sy + 60),
           (app.ball_x, app.ball_y))
    finally:
        if app:
            H.close_app(app)


def t4_fast_drag():
    ck.group("快速拖动（原来会被误判成点击而展开）")
    app = None
    try:
        app = make_hidden_app()
        x, y = ball_center(app)
        sx, sy = app.root.winfo_x(), app.root.winfo_y()
        press(app, x, y)
        move(app, x + 30, y + 20)
        release(app, x + 30, y + 20)      # 全程远小于 0.3s
        ck("快速拖动后不展开", app.is_hidden is True)
        ck("快速拖动后位置生效", (app.ball_x, app.ball_y) == (sx + 30, sy + 20),
           ((app.ball_x, app.ball_y), (sx + 30, sy + 20)))
        ck("快速拖动后状态清零", app.ball_pressed is False and app.ball_dragging is False)
        # 拖完再点一下，应该能正常展开
        x, y = ball_center(app)
        press(app, x, y)
        release(app, x, y)
        ck("拖完再点击能展开", app.is_hidden is False)
    finally:
        if app:
            H.close_app(app)


def t5_click_and_hold():
    ck.group("点击展开 / 长按不展开")
    app = None
    try:
        app = make_hidden_app()
        x, y = ball_center(app)
        # 长按不动（>0.3s）再松手：不算点击
        press(app, x, y)
        app.ball_click_time = time.time() - 1.0
        release(app, x, y)
        ck("长按不动松手不展开", app.is_hidden is True)
        ck("长按松手后状态清零", app.ball_pressed is False and app.ball_dragging is False)

        # 短按（无位移）：展开
        x, y = ball_center(app)
        press(app, x, y)
        ck("按下后 ball_pressed", app.ball_pressed is True)
        release(app, x, y)
        ck("短按松手展开", app.is_hidden is False)
        ck("展开后状态清零（原来会卡在 True 让心跳 8ms 空转）",
           app.ball_pressed is False and app.ball_dragging is False,
           (app.ball_pressed, app.ball_dragging))
        app.root.update()
        ck("展开后尺寸恢复", app.root.winfo_width() >= 200 and app.root.winfo_height() >= 200,
           (app.root.winfo_width(), app.root.winfo_height()))
        ck("展开后命中层回来", app.hit_layer is not None)
    finally:
        if app:
            H.close_app(app)


def t6_click_text():
    ck.group("点「展开」两个字也能展开")
    app = None
    try:
        app = make_hidden_app()
        app.root.update()
        tx = app.root.winfo_rootx() + 40
        ty = app.root.winfo_rooty() + 72
        press(app, tx, ty)
        ck("文字区域按下接管", app.ball_pressed is True)
        release(app, tx, ty)
        ck("文字区域短按展开", app.is_hidden is False)
    finally:
        if app:
            H.close_app(app)


def t7_outside():
    ck.group("球外按下不干扰")
    app = None
    try:
        app = make_hidden_app()
        x, y = ball_center(app)
        sx, sy = app.ball_x, app.ball_y
        # 在屏幕另一头按下（隐藏态窗口是透明的，按钮在游戏里）；心跳轮询能看到全局左键
        far_x, far_y = x + 600, y + 500
        press(app, far_x, far_y)
        ck("球外按下不接管", app.ball_pressed is False)
        move(app, far_x + 30, far_y + 20)
        ck("球外拖动球不动", (app.ball_x, app.ball_y) == (sx, sy) and app.ball_dragging is False,
           (app.ball_x, app.ball_y))
        release(app, far_x + 30, far_y + 20)
        ck("球外松手不展开", app.is_hidden is True)
    finally:
        if app:
            H.close_app(app)


def t8_edge_clamp():
    ck.group("拖到屏幕边缘")
    app = None
    try:
        app = make_hidden_app()
        x, y = ball_center(app)
        press(app, x, y)
        move(app, x - 9999, y - 9999)
        ck("拖出左上角被夹到 (0,0)", (app.ball_x, app.ball_y) == (0, 0), (app.ball_x, app.ball_y))
        sw = app.root.winfo_screenwidth()
        sh = app.root.winfo_screenheight()
        move(app, x + 99999, y + 99999)
        ck("拖出右下角被夹到屏幕内",
           (app.ball_x, app.ball_y) == (sw - 80, sh - 80), (app.ball_x, app.ball_y))
        release(app, x + 99999, y + 99999)
    finally:
        if app:
            H.close_app(app)


def t9_hide_show_cycle():
    ck.group("反复隐藏 / 展开")
    app = None
    try:
        app = make_hidden_app(geo='640x480+120+130')
        x, y = ball_center(app)
        # 拖一下
        press(app, x, y)
        move(app, x + 50, y + 40)
        release(app, x + 50, y + 40)
        ck("第一次拖动生效", app.is_hidden is True)
        # 展开
        x, y = ball_center(app)
        press(app, x, y)
        release(app, x, y)
        ck("第一次展开", app.is_hidden is False)
        app.root.update()
        g = app.root.geometry().split('+')[0]
        ck("展开回到隐藏前尺寸", g == '640x480', g)
        # 再隐藏：球应留在上次拖到的位置（记住球的位置）
        bx, by = app.ball_x, app.ball_y
        app.to_hide()
        app.root.update()
        app.ball_locked_until = time.time() - 1
        ck("再隐藏球在记住的位置", (app.root.winfo_x(), app.root.winfo_y()) == (bx, by),
           ((app.root.winfo_x(), app.root.winfo_y()), (bx, by)))
        ck("再隐藏状态干净", app.ball_pressed is False and app.ball_dragging is False)
        # 再拖一次再点开
        x, y = ball_center(app)
        press(app, x, y)
        move(app, x - 20, y - 10)
        release(app, x - 20, y - 10)
        ck("第二次拖动仍然有效且不展开", app.is_hidden is True)
        x, y = ball_center(app)
        press(app, x, y)
        release(app, x, y)
        ck("第二次点击仍能展开（原来的 dragging_ball 脏值会干扰）", app.is_hidden is False)
    finally:
        if app:
            H.close_app(app)


def t10_busy_flag():
    ck.group("心跳 busy 标志（防 8ms 空转）")
    app = None
    try:
        app = make_hidden_app()
        x, y = ball_center(app)
        press(app, x, y)
        busy = (app.ball_pressed or app.ball_dragging)
        ck("按住时 busy 为真（拖动要高帧率跟进）", busy is True)
        app.ball_click_time = time.time() - 1.0   # 长按（>0.3s）再松手，不算点击
        release(app, x, y)
        busy = (app.ball_pressed or app.ball_dragging)
        ck("松手后 busy 归零（不会一直 8ms 空转）", busy is False, busy)
        ck("松手后回到普通隐藏态", app.is_hidden is True)
    finally:
        if app:
            H.close_app(app)


def main():
    print(f"源码: {H.src_path()}")
    t1_hide_state()
    t2_lock()
    t3_drag()
    t4_fast_drag()
    t5_click_and_hold()
    t6_click_text()
    t7_outside()
    t8_edge_clamp()
    t9_hide_show_cycle()
    t10_busy_flag()
    return ck.summary()


if __name__ == '__main__':
    sys.exit(main())
