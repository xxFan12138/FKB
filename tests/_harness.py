"""FKB 测试公共设施。

放在项目目录而不是系统 Temp：Temp 会被磁盘清理/重启清空，
脚本一丢整套回归就跑不了了（2026-12-03 真丢过一次）。

源码文件名带中文和全角括号，而且用户会随版本改名 —— 这里不写死路径，
按"目录里最新的 FKB*.py"自动探测，改名后不用改测试。
"""
import os
import sys
import json
import shutil
import tempfile
import importlib.util

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.dirname(TESTS_DIR)

# 测试期统一的假屏幕尺寸（GetSystemMetrics 返回值），默认够大
DEFAULT_SCREEN = (1920, 1080)


def find_src():
    """把项目根目录里最新的 FKB*.py 当源码（用户改名也不用改这里）。"""
    cands = []
    for f in os.listdir(PROJ):
        if not f.endswith('.py') or f.startswith('_'):
            continue
        p = os.path.join(PROJ, f)
        if not os.path.isfile(p):
            continue
        # 只认 FKB 开头的单文件源码，排除 HKB 之类
        if not f.upper().startswith('FKB'):
            continue
        cands.append(p)
    if not cands:
        raise SystemExit(f"在 {PROJ} 里找不到 FKB*.py")
    cands.sort(key=os.path.getmtime, reverse=True)
    return cands[0]


class FakeUser32:
    """替掉模块级 user32：让按键状态、屏幕尺寸、窗口区域全部可控。"""

    def __init__(self, screen=DEFAULT_SCREEN):
        self.down = set()
        self.cursor = (0, 0)
        self.screen = screen
        self.regions = []       # SetWindowRgn 调用记录
        self.pos_calls = []     # SetWindowPos 调用记录
        self.style_calls = []

    # --- 按键 ---
    def GetAsyncKeyState(self, vk):
        return -32768 if vk in self.down else 0

    # --- 屏幕 ---
    def GetSystemMetrics(self, idx):
        if idx == 0:
            return self.screen[0]
        if idx == 1:
            return self.screen[1]
        return 0

    # --- 光标 ---
    def GetCursorPos(self, ptr):
        import ctypes
        class PT(ctypes.Structure):
            _fields_ = [('x', ctypes.c_long), ('y', ctypes.c_long)]
        p = ctypes.cast(ptr, ctypes.POINTER(PT))
        p.contents.x, p.contents.y = int(self.cursor[0]), int(self.cursor[1])
        return 1

    def SetCursorPos(self, x, y):
        self.cursor = (int(x), int(y))
        return 1

    # --- 窗口 ---
    def GetDC(self, hwnd):
        return 1

    def ReleaseDC(self, hwnd, hdc):
        return 1

    def GetAncestor(self, hwnd, flags):
        return int(hwnd or 0)

    def GetParent(self, hwnd):
        return 0

    def GetWindowLongW(self, hwnd, idx):
        return 0

    def SetWindowLongW(self, hwnd, idx, val):
        self.style_calls.append((idx, val))
        return 0

    def SetWindowPos(self, hwnd, after, x, y, cx, cy, flags):
        self.pos_calls.append((hwnd, after, x, y, cx, cy, flags))
        return 1

    def SetWindowRgn(self, hwnd, rgn, redraw):
        self.regions.append(hwnd)
        return 1

    def SendInput(self, *a):
        return 0


class FakeGdi32:
    def __init__(self):
        self.deleted = []

    def CreateRectRgn(self, l, t, r, b):
        return len(self.deleted) + 1000

    def CombineRgn(self, dst, a, b, mode):
        return 1

    def DeleteObject(self, obj):
        self.deleted.append(obj)
        return 1


def _stub_external_commands():
    """模块级 `vg = load_vgamepad()` 会真的去跑 sc / winget / pip / 随附的驱动安装包。

    测试机器上不该因为"跑个单元测试"就去装 ViGEmBus 驱动或者联网 pip install。
    这里把这几类命令拦掉：返回失败，源码会走自己的 except 分支，手柄标记为不可用
    （测试本来也不用真手柄）。

    注意还要拦**安装包 exe**：源码现在会优先跑 redist/ 里那份 ViGEmBus 安装包，
    拦不住的话跑一次测试就把系统驱动重装一遍。
    """
    import subprocess
    blocked = ('sc', 'sc.exe', 'winget', 'winget.exe')

    def _is_blocked(args):
        try:
            if isinstance(args, (list, tuple)) and args:
                head = str(args[0]).lower()
            else:
                head = str(args).lower()
        except Exception:
            return False
        if head in blocked:
            return True
        s = str(args).lower()
        if 'pip' in s and 'install' in s:
            return True
        # redist 里的驱动 / 运行库安装包，一律不许真跑
        if head.endswith('.exe') and ('vigem' in head or 'vc_redist' in head):
            return True
        return False

    class _R:
        returncode = 1
        stdout = ''
        stderr = 'blocked in tests'

    real_run = getattr(subprocess, '_fkb_real_run', subprocess.run)
    real_call = getattr(subprocess, '_fkb_real_check_call', subprocess.check_call)
    subprocess._fkb_real_run = real_run
    subprocess._fkb_real_check_call = real_call

    def run(args, *a, **kw):
        if _is_blocked(args):
            if kw.get('check'):
                raise subprocess.CalledProcessError(1, args)
            return _R()
        return real_run(args, *a, **kw)

    def check_call(args, *a, **kw):
        if _is_blocked(args):
            raise subprocess.CalledProcessError(1, args)
        return real_call(args, *a, **kw)

    subprocess.run = run
    subprocess.check_call = check_call


_mod_cache = {}


def _stub_admin_probe():
    """源码在模块级就调了 run_as_admin()。

    非管理员进程 import 它，会走 ShellExecuteW("runas") 重新拉起一个提权副本，
    然后 sys.exit() —— 表现出来就是"测试脚本一行输出都没有、退出码 0"。
    测试进程天然不该提权，这里直接把探针改成"已经是管理员"。
    """
    import ctypes
    try:
        ctypes.windll.shell32.IsUserAnAdmin = lambda: 1
    except Exception:
        # 万一 shell32 是只读描述符，退回改 shell32 对象本身
        try:
            shell32 = ctypes.windll.shell32
            shell32.IsUserAnAdmin = lambda: 1
        except Exception:
            pass


def load_module(screen=DEFAULT_SCREEN):
    """import 源码模块，并把 Win32 句柄换成假的。

    重复调用返回同一个模块对象（Tk 全局状态不允许多份）。
    """
    if 'mod' in _mod_cache:
        return _mod_cache['mod']
    src = find_src()
    # 源码现在会优先跑 redist/ 里的 ViGEmBus 安装包并轮询等它就绪。
    # 测试环境必须整段跳过：既不能装驱动，也别为 10×1.5s 的轮询白等。
    os.environ['FKB_NO_VIGEM_INSTALL'] = '1'
    _stub_admin_probe()
    _stub_external_commands()
    spec = importlib.util.spec_from_file_location('fkbmod', src)
    mod = importlib.util.module_from_spec(spec)
    sys.modules['fkbmod'] = mod
    spec.loader.exec_module(mod)
    mod.user32 = FakeUser32(screen)
    mod.gdi32 = FakeGdi32()
    # 键注入打桩：测试只关心"有没有发键"，不关心真的发出去
    mod._sent = []
    mod.inject_key_events = lambda items, up=False: mod._sent.append(('raw', up, items))
    mod.PressKeys = lambda specs: mod._sent.append(('press', False, specs))
    mod.ReleaseKeys = lambda specs: mod._sent.append(('release', True, specs))
    mod.PressKey = lambda code, extended=False: mod._sent.append(('pkey', code))
    mod.ReleaseKey = lambda code, extended=False: mod._sent.append(('rkey', code))
    _mod_cache['mod'] = mod
    _mod_cache['src'] = src
    return mod


def src_path():
    load_module()
    return _mod_cache['src']


class Sandbox:
    """一个独立的工作目录：config.json 落在里面，用完删掉。"""

    def __init__(self):
        self.dir = tempfile.mkdtemp(prefix='fkbcase_')
        self._old = os.getcwd()
        os.chdir(self.dir)

    def write_config(self, data):
        with open(os.path.join(self.dir, 'config.json'), 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False)

    def path(self, name):
        return os.path.join(self.dir, name)

    def close(self):
        try:
            os.chdir(self._old)
        except Exception:
            pass
        shutil.rmtree(self.dir, ignore_errors=True)


def patch_messagebox(mod):
    """把 messagebox 换成记录器。

    messagebox.* 是模态的，测试里一旦弹出来就会把整个进程挂住等人点确定。
    返回一个 list，每次调用追加 (kind, args)。
    """
    events = []

    def rec(kind):
        def _f(*a, **k):
            events.append((kind, a))
            return 'ok'
        return _f

    mod.messagebox.showinfo = rec('info')
    mod.messagebox.showerror = rec('error')
    mod.messagebox.showwarning = rec('warning')
    mod.messagebox.askyesno = lambda *a, **k: (events.append(('askyesno', a)) or True)
    return events


def base_config(geo='640x480+100+100', buttons=None):
    return {
        'geometry': geo,
        'transparency': 0.3,
        'buttons': buttons or [],
    }


def norm_btn(**kw):
    """造一个按钮 dict（字段和运行时一致）。"""
    b = {'x': 20, 'y': 20, 'w': 100, 'h': 60, 'name': '测试键',
         'hover': '', 'lclick': '', 'rclick': '', 'mclick': '',
         'wheelup': '', 'wheeldown': '', 'shape': 'rect'}
    b.update(kw)
    return b


def make_app(mod, config=None, geo=None, keep_loop=False):
    """在沙箱里起一个 FloatingApp。调用方负责 app.quit()/close。"""
    import tkinter as tk
    if config is not None:
        mod_dir = os.getcwd()
        with open(os.path.join(mod_dir, 'config.json'), 'w', encoding='utf-8') as f:
            json.dump(config, f, ensure_ascii=False)
    root = tk.Tk()
    if geo:
        root.geometry(geo)
    app = mod.FloatingApp(root)
    root.update_idletasks()
    root.update()
    if not keep_loop:
        # 关掉 50ms 心跳：测试里只想在明确调用的时刻跑帧，
        # 否则 root.update() 会顺带跑心跳，状态难以预测
        try:
            if app._loop_after_id:
                root.after_cancel(app._loop_after_id)
                app._loop_after_id = None
        except Exception:
            pass
    return app


class Checker:
    def __init__(self, title):
        self.title = title
        self.items = []

    def __call__(self, name, cond, info=''):
        ok = bool(cond)
        self.items.append((name, ok, info))
        mark = 'PASS' if ok else 'FAIL'
        line = f"  [{mark}] {name}"
        if info != '' and not ok:
            line += f"   <- {info}"
        elif info != '':
            line += f"   ({info})"
        print(line, flush=True)
        return ok

    def group(self, name):
        print(f"\n[{name}]", flush=True)

    def summary(self):
        total = len(self.items)
        bad = [i for i in self.items if not i[1]]
        print(f"\n{'=' * 60}", flush=True)
        print(f"{self.title}: {total - len(bad)}/{total} 通过", flush=True)
        if bad:
            print("失败项:", flush=True)
            for n, _, info in bad:
                print(f"  - {n}  {info}", flush=True)
        print('=' * 60, flush=True)
        return 0 if not bad else 1


def close_app(app):
    """安全收尾：停心跳、销毁命中层、销毁窗口。"""
    try:
        app._stop_all_click_loops()
    except Exception:
        pass
    try:
        app._release_all_holds()
    except Exception:
        pass
    try:
        if app._loop_after_id:
            app.root.after_cancel(app._loop_after_id)
    except Exception:
        pass
    try:
        app._destroy_hit_layer()
    except Exception:
        pass
    try:
        app.root.destroy()
    except Exception:
        pass
