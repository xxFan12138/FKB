import sys
import time
import tkinter as tk
from tkinter import messagebox, filedialog
from tkinter import font as tkfont
import ctypes
import json
import os
import math
import subprocess
import logging
import threading
import uuid

# ================= 打包后的路径锚定 =================
# config.json 和 fkb_debug.log 都是按相对路径读写的。源码运行没这问题，
# 但双击 exe 时工作目录可能是别处（快捷方式、开始菜单、右键"以管理员身份运行"），
# 那样配置会读取不到、日志也会散落在外面。打包后统一锚到 exe 所在目录。
if getattr(sys, 'frozen', False):
    try:
        os.chdir(os.path.dirname(sys.executable))
    except Exception:
        pass

# ================= 日志系统 =================
logging.basicConfig(
    filename='fkb_debug.log',
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)

# ================= 可选管理员权限 =================
def run_as_admin():
    if ctypes.windll.shell32.IsUserAnAdmin():
        logging.info("已拥有管理员权限")
        return
    try:
        ctypes.windll.shell32.ShellExecuteW(
            None, "runas", sys.executable, f'"{sys.argv[0]}"', None, 1
        )
        sys.exit()
    except Exception as e:
        logging.warning(f"提权请求失败: {e}")

try:
    run_as_admin()
except SystemExit:
    sys.exit()

try:
    import keyboard
except ImportError:
    messagebox.showerror("缺少依赖", "请安装 keyboard 库：\npip install keyboard")
    sys.exit(1)

# ================= 提高进程优先级 =================
def set_process_priority():
    """将当前进程设为高优先级，确保系统卡顿时仍能流畅响应"""
    try:
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetCurrentProcess()
        HIGH_PRIORITY_CLASS = 0x00000080  # 高优先级
        kernel32.SetPriorityClass(handle, HIGH_PRIORITY_CLASS)
        logging.info("进程优先级已提升至高优先级")
    except Exception as e:
        logging.warning(f"提升进程优先级失败: {e}")

# ================= 提高系统计时器精度 =================
def boost_timer_resolution():
    """把 Windows 计时器分辨率从默认 15.6ms 提到 1ms。
    不加这句，Tk 的 after(20) 实际会跑到 30ms，after(80) 会跑到 90ms，
    连点的间隔就永远对不上设置值。"""
    try:
        ok = ctypes.windll.winmm.timeBeginPeriod(1)
        logging.info(f"计时器分辨率已提升至 1ms (ret={ok})")
    except Exception as e:
        logging.warning(f"提升计时器分辨率失败: {e}")

# ================= 检测显示器刷新率 =================
def get_display_refresh_rate():
    """获取主显示器刷新率（Hz），失败时默认60Hz"""
    try:
        hdc = ctypes.windll.user32.GetDC(None)
        # VREFRESH 索引为 116
        vrefresh = ctypes.windll.gdi32.GetDeviceCaps(hdc, 116)
        ctypes.windll.user32.ReleaseDC(None, hdc)
        return vrefresh if vrefresh > 0 else 60
    except:
        return 60

# ================= ViGEmBus 与 vgamepad =================
VGAMEPAD_AVAILABLE = False

# 虚拟手柄的外部依赖只有一个：内核驱动 ViGEmBus。
# 其余全部打进 exe 了 —— VCRUNTIME140 / VCRUNTIME140_1 / ucrtbase / api-ms-win-crt-*
# / python314.dll / vgamepad 的 ViGEmClient.dll 都在包里，用户不用再装任何运行库。
# 驱动的官方安装包随程序放在 exe 同级的 redist 目录，离线也能装（见 redist/安装说明.txt）。
VIGEM_SETUP_NAME = 'ViGEmBus_1.22.0_x64_x86_arm64.exe'
VIGEM_SETUP_URL = ('https://github.com/nefarius/ViGEmBus/releases/download/'
                   'v1.22.0/ViGEmBus_1.22.0_x64_x86_arm64.exe')
VIGEM_REDIST_DIR = 'redist'

# 自动化测试里不许真去装驱动（会改系统状态、还会卡 30 秒等超时）。
_NO_VIGEM_INSTALL = os.environ.get('FKB_NO_VIGEM_INSTALL') == '1'


def app_dir():
    """程序所在目录。打包后是 exe 所在目录，源码运行是 .py 所在目录。"""
    if getattr(sys, 'frozen', False):
        return os.path.dirname(os.path.abspath(sys.executable))
    try:
        return os.path.dirname(os.path.abspath(__file__))
    except NameError:
        return os.getcwd()


def find_vigem_setup():
    """找随程序附带的 ViGEmBus 安装包，没有就返回 None。

    认三种放法（用户很可能图省事直接把安装包拖出来）：
        redist/ViGEmBus_1.22.0_x64_x86_arm64.exe   ← 推荐
        ViGEmBus_1.22.0_x64_x86_arm64.exe          ← 和 exe 并排放
        redist/ 里任意 ViGEmBus*.exe               ← 换了版本也认
    """
    base = app_dir()
    for cand in (os.path.join(base, VIGEM_REDIST_DIR, VIGEM_SETUP_NAME),
                 os.path.join(base, VIGEM_SETUP_NAME)):
        if os.path.isfile(cand):
            return cand
    rd = os.path.join(base, VIGEM_REDIST_DIR)
    if os.path.isdir(rd):
        try:
            for f in sorted(os.listdir(rd)):
                if f.lower().startswith('vigem') and f.lower().endswith('.exe'):
                    return os.path.join(rd, f)
        except OSError:
            pass
    return None


def _vigem_service_running():
    """只查服务状态，不碰 vgamepad —— 装完立刻用它判断，快且不会抛。"""
    try:
        r = subprocess.run(['sc', 'query', 'ViGEmBus'],
                           capture_output=True, text=True)
        return 'RUNNING' in (r.stdout or '')
    except Exception as e:
        logging.warning(f"ViGEmBus 查询异常: {e}")
        return False


def _start_vigem_service():
    try:
        subprocess.run(['sc', 'start', 'ViGEmBus'], capture_output=True, timeout=15)
    except Exception as e:
        logging.warning(f"启动 ViGEmBus 服务失败: {e}")


def _wait_vigem_ready(times=10):
    """刚装完服务一般是 Stopped，起来要几秒。别急着判失败，轮询等一下。"""
    _start_vigem_service()
    for _ in range(times):
        if check_vigem_installed():
            return True
        time.sleep(1.5)
    return False


def check_vigem_installed():
    """服务在跑 + 真的能开出一个虚拟手柄，两条都过才算就绪。"""
    if not _vigem_service_running():
        return False
    try:
        import vgamepad as vg
        test = vg.VX360Gamepad()
        test.update()
        del test
        return True
    except Exception as e:
        logging.warning(f"vgamepad 测试失败: {e}")
        return False


def _run_vigem_setup(setup, silent=True):
    """跑随附的安装包。

    静默参数 /exenoui /qn /norestart 取自 winget 官方清单
    （microsoft/winget-pkgs 里 ViGEm.ViGEmBus 1.22.0 的 InstallerSwitches），不是猜的。
    这个安装包是 Advanced Installer 打的 EXE 引导器，认这套开关。
    """
    args = [setup] + (['/exenoui', '/qn', '/norestart'] if silent else [])
    logging.info(f"运行 ViGEmBus 安装包: {setup}（{'静默' if silent else '交互'}）")
    try:
        p = subprocess.run(args, capture_output=True, timeout=600)
        logging.info(f"ViGEmBus 安装器退出码: {getattr(p, 'returncode', '?')}")
    except Exception as e:
        logging.error(f"ViGEmBus 安装器运行失败: {e}")
        return False
    return _wait_vigem_ready()


def _try_winget_vigem():
    """备用路线：机器上有 winget、能联网时走这条。"""
    try:
        subprocess.run(
            ['winget', 'install', '--id=ViGEm.ViGEmBus', '-e',
             '--silent', '--accept-package-agreements'],
            check=True, capture_output=True, text=True, timeout=180)
    except Exception as e:
        logging.warning(f"winget 安装 ViGEmBus 失败: {e}")
        return False
    return _wait_vigem_ready()


def _explain_vigem_missing(setup):
    """到这一步说明自动装不上了。必须把话说明白 ——
    否则用户只会看到"手柄按键没反应"，根本不知道是缺驱动。"""
    if setup:
        msg = ("虚拟手柄驱动（ViGEmBus）没装上，手柄按键会不起作用。\n\n"
               "程序已经试过自带的安装包，没成功。请手动装一次：\n\n"
               "1. 先关掉本程序\n"
               "2. 右键「以管理员身份运行」：\n"
               f"     {setup}\n"
               "3. 一路下一步装完，重启电脑\n\n"
               "装完再打开本程序即可。")
    else:
        msg = ("虚拟手柄驱动（ViGEmBus）没装上，手柄按键会不起作用。\n\n"
               "程序目录里没找到自带的安装包（redist\\"
               f"{VIGEM_SETUP_NAME}）。\n\n"
               "请从这里下载 ViGEmBus 1.22.0，装完重启电脑：\n"
               f"{VIGEM_SETUP_URL}")
    logging.error("ViGEmBus 不可用，已提示用户手动安装")
    try:
        messagebox.showwarning("虚拟手柄不可用", msg)
    except Exception:
        pass


def install_vigem():
    if check_vigem_installed():
        logging.info("ViGEmBus 已就绪")
        return True
    if _NO_VIGEM_INSTALL:
        logging.info("FKB_NO_VIGEM_INSTALL=1，跳过驱动安装（测试环境）")
        return False

    logging.warning("ViGEmBus 未就绪，开始自动安装")

    # 顺序是有意的：先本地包。离线可用、版本固定、不用等 winget 联网拉索引；
    # winget 放后面兜底（没带 redist 的机器走这条）。
    setup = find_vigem_setup()
    if setup:
        if _run_vigem_setup(setup, silent=True):
            logging.info("ViGEmBus 安装成功（随附安装包）")
            return True
        logging.warning("随附安装包静默安装未生效，改试 winget")
    else:
        logging.warning("没找到随附安装包，期望位置: "
                        + os.path.join(app_dir(), VIGEM_REDIST_DIR))

    if _try_winget_vigem():
        logging.info("ViGEmBus 安装成功（winget）")
        return True

    _explain_vigem_missing(setup)
    return False

def load_vgamepad():
    global VGAMEPAD_AVAILABLE
    if not install_vigem():
        return None
    try:
        import vgamepad as vg
    except ImportError:
        # 打包成 exe 后 sys.executable 是 FKB.exe 本身，
        # 再拿它跑 "-m pip install" 等于无限启动自己，务必拦掉。
        if getattr(sys, 'frozen', False):
            logging.error("打包环境里缺少 vgamepad 模块")
            messagebox.showerror("依赖错误",
                                 "当前程序缺少 vgamepad 模块，\n手柄功能将不可用。")
            return None
        logging.info("安装 vgamepad Python 库...")
        try:
            subprocess.check_call([sys.executable, '-m', 'pip', 'install', 'vgamepad'],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            import vgamepad as vg
        except Exception as e:
            logging.error(f"vgamepad 安装失败: {e}")
            messagebox.showerror("依赖错误", "无法安装 vgamepad 库")
            return None
    try:
        test = vg.VX360Gamepad()
        test.update()
        del test
        VGAMEPAD_AVAILABLE = True
        logging.info("虚拟手柄功能就绪")
        return vg
    except Exception as e:
        logging.error(f"虚拟手柄初始化失败: {e}")
        messagebox.showwarning("手柄错误", f"虚拟手柄初始化失败:\n{e}")
        return None

vg = load_vgamepad()
if VGAMEPAD_AVAILABLE and vg:
    from vgamepad import VX360Gamepad
else:
    VX360Gamepad = None

GP_BUTTONS = {
    'A': 0x1000, 'B': 0x2000, 'X': 0x4000, 'Y': 0x8000,
    'RB': 0x0200, 'LB': 0x0100, 'RT': 0x0400, 'LT': 0x0800,
    'START': 0x0010, 'SELECT': 0x0020,
    'LS': 0x0040, 'RS': 0x0080,
    'L3': 0x0040, 'R3': 0x0080,      # 摇杆按下：LS/RS 的别名，界面上显示 L3 / R3
    # 十字键（D-pad）：方向由独立按钮位控制
    'DUP': 0x0001, 'DDOWN': 0x0002, 'DLEFT': 0x0004, 'DRIGHT': 0x0008,
    # 旧版配置兼容：LUP..RRIGHT 以前在界面上叫"左右摇杆"，实际按的也是十字键
    'LUP': 0x0001, 'LDOWN': 0x0002, 'LLEFT': 0x0004, 'LRIGHT': 0x0008,
    'RUP': 0x0001, 'RDOWN': 0x0002, 'RLEFT': 0x0004, 'RRIGHT': 0x0008,
}

# ★ 独立摇杆方向：左右摇杆的上下左右各是一条独立指令，靠模拟量（0/±1）驱动，
#   不再和十字键共用按键位。值 = (哪一侧, 方向)。
#   按住多个方向会自动合成（斜向归一到 0.707），松开一个回到剩下的方向。
GP_STICK_DIRS = {
    'LSUP': ('left', 'up'), 'LSDOWN': ('left', 'down'),
    'LSLEFT': ('left', 'left'), 'LSRIGHT': ('left', 'right'),
    'RSUP': ('right', 'up'), 'RSDOWN': ('right', 'down'),
    'RSLEFT': ('right', 'left'), 'RSRIGHT': ('right', 'right'),
}

# 手柄图形界面上显示的中文名（也用于插入后的状态提示）
GP_LABELS = {
    'A': 'A 键', 'B': 'B 键', 'X': 'X 键', 'Y': 'Y 键',
    'LB': '左肩键 LB', 'RB': '右肩键 RB', 'LT': '左扳机 LT', 'RT': '右扳机 RT',
    'START': '菜单键', 'SELECT': '视图键',
    'LS': '左摇杆按下（L3）', 'RS': '右摇杆按下（R3）',
    'L3': '左摇杆按下（L3）', 'R3': '右摇杆按下（R3）',
    'DUP': '十字键 上', 'DDOWN': '十字键 下',
    'DLEFT': '十字键 左', 'DRIGHT': '十字键 右',
    'LSUP': '左摇杆 上', 'LSDOWN': '左摇杆 下',
    'LSLEFT': '左摇杆 左', 'LSRIGHT': '左摇杆 右',
    'RSUP': '右摇杆 上', 'RSDOWN': '右摇杆 下',
    'RSLEFT': '右摇杆 左', 'RSRIGHT': '右摇杆 右',
    'LUP': '十字键 上（旧）', 'LDOWN': '十字键 下（旧）',
    'LLEFT': '十字键 左（旧）', 'LRIGHT': '十字键 右（旧）',
    'RUP': '十字键 上（旧）', 'RDOWN': '十字键 下（旧）',
    'RLEFT': '十字键 左（旧）', 'RRIGHT': '十字键 右（旧）',
}


def is_gamepad_code(name):
    """这个名字是不是合法的 gp: 指令（按位按键 或 独立摇杆方向）。"""
    return name in GP_BUTTONS or name in GP_STICK_DIRS

APP_TITLE = "FKB"
CONFIG_FILE = "config.json"

# 「切换配置」按钮能绑定的动作。
# 故意不给「悬浮」：鼠标只要从按钮上路过就会换配置，这是灾难级的误触，
# 所以悬浮永远不参与配置切换（普通按钮的悬浮绑定不受影响）。
CFG_SWITCH_ACTIONS = ('lclick', 'rclick', 'mclick', 'wheelup', 'wheeldown')
CFG_SWITCH_LABELS = {'lclick': '左键', 'rclick': '右键', 'mclick': '中键',
                     'wheelup': '滚轮上', 'wheeldown': '滚轮下'}

# ================= 视觉主题 =================
# 风格：iOS 深色系统色板 + 锤子那种「深色底 + 极细描边 + 只用一个强调色」的克制感。
# 原来的青(#00FFFF)/洋红(#FF0055)/亮绿(#00FF00)是工程调试色，对比度刺眼且互相打架。
# 这里只保留一个强调色（系统蓝），其余靠「底色的层级差」分层：
#   画布底 → 卡片底 → 卡片悬停底，三级灰阶拉开层次，不靠彩色边框。
# 全脚本的绘制都走这些变量，改这里就等于整体换皮。
COLOR_BG = "#0E0E12"            # 画布底色
COLOR_PANEL = "#141419"         # 底部工具条底色
COLOR_CARD = "#1C1C22"          # 控件底
COLOR_CARD_HI = "#26262E"       # 控件悬停底
COLOR_STROKE = "#2E2E38"        # 细描边 / 分隔线

COLOR_BTN_BG = COLOR_CARD
COLOR_BTN_BORDER = "#3A3A46"    # 编辑态控件描边（很淡，靠底色分层）
# 运行态的描边要压在游戏画面上，用柔和的灰白（纯白太扎眼，纯灰看不见）
# 运行态描边 = 红色（常态）。压在游戏画面上要一眼看清"按钮在哪"。
# 触发时（悬停/按住）换成蓝色（COLOR_ACCENT / COLOR_ACTIVE），和常态形成冷暖对比：
#   红 = 没在按，蓝 = 正在触发。
COLOR_RUN_STROKE = "#FF453A"    # 运行态常态描边：iOS 系统红（和退出按钮同一支红）
COLOR_RUN_HALO = "#05050A"       # 运行态文字的深色描边副本（压在游戏画面上保证可读）
# ★ 窗口透明色键。运行模式下窗口用 -transparentcolor 抠掉这个颜色：
#   被抠掉的像素「既看不见、也不参与命中测试」——这正是"按钮中间镂空"的来源。
#   注意一个推论：抠掉的像素点不到，所以运行态必须配一个"隐形命中层"接鼠标
#   （见 _ensure_hit_layer），否则按钮会变成"看得见点不着"。
COLOR_KEY = "#010001"

# 运行态的「兜底实底色」。只在命中层建不起来（系统不让再开窗口）时使用：
# 这时按钮没法镂空，就退回"看不见但点得到"的实底 —— 色值 (1,0,2) 肉眼等同纯黑，
# 却又不是色键，所以像素还在、能命中、不穿透。
COLOR_RUN_FILL = "#010002"
COLOR_KNOB_TEXT = "#16161C"     # 摇杆圆盘是浅色渐变，字必须用深色，否则糊成一片
COLOR_TEXT = "#F5F5F7"          # 正文（iOS label）
COLOR_TEXT_DIM = "#8E8E93"      # 次要文字（iOS secondaryLabel）
COLOR_TEXT_FAINT = "#6C6C74"    # 更弱（提示）

COLOR_ACCENT = "#0A84FF"        # iOS 系统蓝：悬停 / 主按钮 / 强调
COLOR_ACCENT_HI = "#3B9BFF"     # 强调色悬停
COLOR_ACCENT_LO = "#0A6BD6"     # 强调色按下
COLOR_HOVER = COLOR_ACCENT
COLOR_ACTIVE = "#64D2FF"        # 按下：更亮的蓝（iOS 里按下的高亮感）

COLOR_DANGER = "#FF453A"        # iOS 系统红
COLOR_SUCCESS = "#30D158"       # iOS 系统绿

COLOR_SYS_BG = "#1C1C22"
COLOR_SYS_BORDER = "#3A3A46"
COLOR_SYS_TEXT = "#E8E8ED"

COLOR_BALL_CORE = "#0A84FF"
COLOR_BALL_RING = "#3A3A46"

COLOR_GLORY_BG = "#16161C"
COLOR_GLORY_BORDER = "#BF5AF2"  # iOS 系统紫
COLOR_GLORY_RING = "#FFFFFF"
COLOR_GLORY_DOT = "#FFFFFF"

# 字体：Tk 按名字找系统字体，找不到会静默退回默认字体，不会报错。
# 中文界面用微软雅黑 UI 比 Consolas/Arial 舒服很多（那两个本来就没有中文字形，
# 实际一直是靠系统兜底字体在显示，字重和基线都不统一）。
UI_FONT = "Microsoft YaHei UI"
UI_FONT_SM = 8
UI_FONT_BASE = 9
UI_FONT_LG = 10

# 摇杆刻度盘的渐变色（圆心 -> 外圈）。原来是 (192,192,192) 到纯黑，偏脏偏灰；
# 换成带一点冷调的灰蓝，和整体色板是一路的，同时保住「一圈圈刻度」的层次。
GRAD_LIGHT = (198, 206, 220)
GRAD_DARK = (10, 10, 14)

GLORY_RING_RADIUS = 90

# ---------- 方形摇杆（横向只管左右，纵向只管上下，四角可以同时拉满） ----------
# 圆形摇杆是"归一"：斜着推会把两轴一起压到 0.707 —— 开车时方向盘拉满，纵向就被压没了
# （表现为"打满方向就没油门，油门拉满就转不了弯"）。方形摇杆不做归一：
# 横轴、纵轴各自独立夹到 ±1，所以四个角可以同时拉满，两边互不牵制。
SQUARE_STICK_SHAPE = 'square_joystick'
STICK_FULL_RATIO = 0.75      # 屏幕模拟摇杆：推到 75% 行程就算拉满（圆形摇杆也是这个值）


def square_stick_output(dx, dy, half):
    """方形摇杆的输出 (x, y)。

    dx / dy = 指针相对摇杆中心的偏移（像素，向右/向下为正）；
    half    = 摇杆半边长（像素）。返回值 x 向右为正、y 向上为正，各自在 [-1, 1]。
    """
    if half <= 0:
        return (0.0, 0.0)
    full = half * STICK_FULL_RATIO
    x = max(-1.0, min(1.0, dx / full))
    y = max(-1.0, min(1.0, -dy / full))
    return (x, y)


def circle_stick_output(dx, dy, radius):
    """圆形摇杆的输出 (x, y)：按距离归一，斜向时两轴都会小于 1（保留原行为）。"""
    dist = math.hypot(dx, dy)
    if dist <= 0:
        return (0.0, 0.0)
    factor = min(1.0, dist / (radius * STICK_FULL_RATIO))
    return (factor * (dx / dist), -factor * (dy / dist))

# 连点时每次「真正按住」的时长(ms)。0 会导致按下即刻松开，游戏按帧采样时大量漏拍。
# 可在编辑窗口里对每个动作单独设置（按住(ms)），这里的值只作为默认。
CLICK_PRESS_MS = 20

# 运行模式是否显示 Windows 自带指针。
# True  = 用系统指针，不再画自制光标（默认）
# False = 隐藏系统指针，改由程序在画布上画一个青色箭头（旧行为）
SHOW_SYSTEM_CURSOR = True

# 运行模式「隐形命中层」开关（★ 已重新启用，配真镂空）。
# 原理（HKB 同款）：按钮中间用色键抠成透明，那些像素 Windows 不做命中测试，
#   鼠标会直接穿透到游戏；所以再开一个 alpha=1/255 的 Toplevel 贴在主浮层正下方，
#   肉眼看不见，但 alpha>0 就能命中；再用 SetWindowRgn 把它的可交互范围
#   限制成「所有按钮矩形的并集」，按钮之间的空隙照旧穿透，行为与以前一致。
# 上一版把它关掉的真因不是方案不可行，而是 set_window_style 用 GetParent 取错了句柄
#   （Toplevel 未映射时返回 0），WS_EX_NOACTIVATE 从来没设到真正的顶层窗口上，
#   于是这个副窗口一创建就把前台从游戏那里抢走 —— 用户体感就是"点一下游戏就卡死"。
#   现在改用 GetAncestor(GA_ROOT) 取顶层，并在映射后复查一次，问题已消除。
HIT_LAYER_ENABLED = True

# 运行模式窗口不透明度的下限 = 滑块的最小档（10%）。
# 不能再高了：滑块只有 10~90，地板一旦高于 0.1，低端几档就完全没反应。
RUN_ALPHA_FLOOR = 0.1

# 编辑模式下「按住多久才允许移动按钮」(秒)。防止双击进编辑窗时，鼠标那一点点位移把按钮带跑。
# 改按钮大小（右下角三角）不受此限制。
DRAG_HOLD_SECONDS = 0.5

user32 = ctypes.windll.user32
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
except:
    pass

# ★ 显式声明这几个 API 的签名，否则 64 位下 HWND 会按 int32 解析被截断成负数，
#   传回去就变成"句柄无效"，样式设置了却毫无反应（很难查的那种静默失败）。
try:
    user32.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint]
    user32.GetAncestor.restype = ctypes.c_void_p
    user32.GetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int]
    user32.GetWindowLongW.restype = ctypes.c_long
    user32.SetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_long]
    user32.SetWindowLongW.restype = ctypes.c_long
    user32.SetWindowRgn.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_bool]
    user32.SetWindowRgn.restype = ctypes.c_int
    user32.SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p,
                                    ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                    ctypes.c_uint]
    user32.SetWindowPos.restype = ctypes.c_bool
except Exception:
    pass

# 区域句柄同理：HRGN 也是 64 位整数，不声明 restype 会被截断成 int32
gdi32 = ctypes.windll.gdi32
try:
    gdi32.CreateRectRgn.argtypes = [ctypes.c_int] * 4
    gdi32.CreateRectRgn.restype = ctypes.c_void_p
    gdi32.CombineRgn.argtypes = [ctypes.c_void_p, ctypes.c_void_p,
                                 ctypes.c_void_p, ctypes.c_int]
    gdi32.CombineRgn.restype = ctypes.c_int
    gdi32.DeleteObject.argtypes = [ctypes.c_void_p]
    gdi32.DeleteObject.restype = ctypes.c_bool
except Exception:
    pass

DEFAULT_BUTTONS = [
    {'x': 50, 'y': 100, 'w': 100, 'h': 80, 'name': '左上', 'hover': 'w+a',
     'lclick': 'j', 'rclick': 'k', 'mclick': '', 'wheelup': '', 'wheeldown': ''},
    {'x': 200, 'y': 100, 'w': 100, 'h': 80, 'name': '右上', 'hover': 'w+d',
     'lclick': 'j', 'rclick': 'k', 'mclick': '', 'wheelup': '', 'wheeldown': ''},
    {'x': 125, 'y': 200, 'w': 100, 'h': 80, 'name': '后退', 'hover': 's',
     'lclick': 'j', 'rclick': 'k', 'mclick': '', 'wheelup': '', 'wheeldown': ''},
]

# ================= 默认模式：整只 Windows 键盘 =================
# 目录里一份配置文件都没有时，程序自动进这套「默认模式」（不是原来那三个示意按钮）：
# 主键区 + 编辑导航区 + 小键盘，按实体键盘的位置摆好，一个键一块按钮。
# 键名沿用「选择按键」虚拟键盘那一套（get_key_spec 认得），点一下就发那个键。

KB_UNIT = 40          # 1u（一个标准键位）的像素宽
KB_GAP = 4            # 键与键之间的缝
KB_PAD_X = 16         # 键盘左边距
KB_PAD_Y = 52         # 键盘上边距：让开左上角的「退出 / 隐藏」
KB_FONT_SIZE = 8      # 键位窄，字号要比普通按钮小一号

# 默认键盘里这几个修饰键默认用「切换按下」：点一下锁住，再点一下解锁。
# 鼠标只有一个，没法同时"按住 Ctrl"又去点别的键 —— 切换按下就是为这种情况准备的。
KB_TOGGLE_KEYS = frozenset(('lctrl', 'rctrl', 'lshift', 'rshift', 'lalt', 'ralt'))
KB_GEO = "960x420+60+60"     # 默认模式配套的窗口尺寸（键盘总宽 22.5u）

# 半个键宽的空隙（只占位，不生成按钮）
_KB_SPACE = ("", None, 0.5)


def _kb_row(specs):
    """把一行 [(标签, 键名, 宽u) ...] 摊平成 [(标签, 键名, 起始x_u, 宽u) ...]。"""
    out = []
    x = 0.0
    for label, key, wu in specs:
        out.append((label, key, x, wu))
        x += wu
    return out


def _kb_chars(chars):
    """连续的单字符键（字母数字符号），每个 1u。"""
    return [(c, c, 1) for c in chars]


# 主键区：0 ~ 15u
_KB_MAIN = [
    (0, 0.0, _kb_row([("Esc", "esc", 1.5), _KB_SPACE,
                      ("F1", "f1", 1), ("F2", "f2", 1), ("F3", "f3", 1),
                      ("F4", "f4", 1), _KB_SPACE,
                      ("F5", "f5", 1), ("F6", "f6", 1), ("F7", "f7", 1),
                      ("F8", "f8", 1), _KB_SPACE,
                      ("F9", "f9", 1), ("F10", "f10", 1), ("F11", "f11", 1),
                      ("F12", "f12", 1)])),
    (1, 0.0, _kb_row(_kb_chars("`1234567890-=") + [("Backspace", "backspace", 2)])),
    (2, 0.0, _kb_row([("Tab", "tab", 1.5)] + _kb_chars("qwertyuiop[]")
                     + [("\\", "\\", 1.5)])),
    (3, 0.0, _kb_row([("Caps", "caps", 1.75)] + _kb_chars("asdfghjkl;'")
                     + [("Enter", "enter", 2.25)])),
    (4, 0.0, _kb_row([("LShift", "lshift", 2.25)] + _kb_chars("zxcvbnm,./")
                     + [("RShift", "rshift", 2.75)])),
    (5, 0.0, _kb_row([("LCtrl", "lctrl", 1.25), ("Win", "win", 1.25),
                      ("LAlt", "lalt", 1.25), ("Space", "space", 7.5),
                      ("RAlt", "ralt", 1.25), ("Menu", "menu", 1.25),
                      ("RCtrl", "rctrl", 1.25)])),
]

# 编辑导航区：15.25 ~ 18.25u
# PrtSc / Pause 单发扫描码注入不生效（要 E0 2A E0 B7 这种组合序列），
# 留空不绑按键 —— 宁可这个键点了没反应，也不能在团战里发错键。
_KB_NAV = [
    (0, 15.25, _kb_row([("Prt", "", 1), ("Scr", "scroll lock", 1),
                        ("Pau", "", 1)])),
    (1, 15.25, _kb_row([("Ins", "insert", 1), ("Home", "home", 1),
                        ("PgUp", "pgup", 1)])),
    (2, 15.25, _kb_row([("Del", "delete", 1), ("End", "end", 1),
                        ("PgDn", "pgdn", 1)])),
    (4, 16.25, _kb_row([("↑", "up", 1)])),
    (5, 15.25, _kb_row([("←", "left", 1), ("↓", "down", 1), ("→", "right", 1)])),
]

# 小键盘：18.5 ~ 22.5u。数字发的是**主键盘**同名数字（NumLock 关掉时小键盘会变成
# 导航键，团战里等于误触），所以标签统一加 N 前缀，免得和主键区混淆。
_KB_NUMPAD = [
    (1, 18.5, _kb_row([("Num", "num lock", 1), ("N/", "/", 1),
                       ("N*", "*", 1), ("N-", "-", 1)])),
    (2, 18.5, _kb_row([("N7", "7", 1), ("N8", "8", 1), ("N9", "9", 1)])),
    (3, 18.5, _kb_row([("N4", "4", 1), ("N5", "5", 1), ("N6", "6", 1)])),
    (4, 18.5, _kb_row([("N1", "1", 1), ("N2", "2", 1), ("N3", "3", 1)])),
    (5, 18.5, _kb_row([("N0", "0", 2), ("N.", ".", 1)])),
]

# 跨两行的大键：(标签, 键名, x_u, y_u, 宽u, 高u)
# N+ 没有安全的单键映射（'+' 会被解析成主键盘的 '='），留空不绑。
_KB_TALL = [
    ("N+", "", 21.5, 2, 1, 2),
    ("NEnt", "enter", 21.5, 4, 1, 2),
]


def default_keyboard_buttons():
    """默认模式：整只 Windows 键盘的按钮列表（每块按钮的 lclick = 那个键）。"""
    btns = []

    def add(label, key, xu, yu, wu, hu=1.0):
        x = int(round(KB_PAD_X + xu * KB_UNIT))
        y = int(round(KB_PAD_Y + yu * KB_UNIT))
        w = max(20, int(round(wu * KB_UNIT - KB_GAP)))
        h = max(20, int(round(hu * KB_UNIT - KB_GAP)))
        item = {'x': x, 'y': y, 'w': w, 'h': h, 'name': label,
                'hover': '', 'lclick': key, 'rclick': '', 'mclick': '',
                'wheelup': '', 'wheeldown': '', 'shape': 'rect',
                # 键位只有 1u 宽，默认字号放不下 "Backspace" 这类长标签，
                # 键盘键统一用小一号，避免文字压到隔壁键上
                'font_size': KB_FONT_SIZE}
        if key in KB_TOGGLE_KEYS:
            # Ctrl / Shift / Alt：默认就是「切换按下」+「按其他键后一起松开」——
            # 点一下锁住，接着按别的键（Ctrl+V），松开 V 的那一刻 Ctrl 跟着松。
            item['lclick_mode'] = 'toggle'
            item['lclick_release_with_others'] = True
        btns.append(item)

    for rows in (_KB_MAIN, _KB_NAV, _KB_NUMPAD):
        for yu, x0, items in rows:
            for label, key, x, wu in items:
                if not label:          # 占位空隙，不生成按钮
                    continue
                add(label, key, x0 + x, yu, wu)
    for label, key, xu, yu, wu, hu in _KB_TALL:
        add(label, key, xu, yu, wu, hu)
    return btns


# ---- 切换配置按钮的「配置内容缓存」----
# 切换配置按钮以前只记一条外部 json 路径：文件被挪走、被删、或者以后导出/保存
# 的规则一变，按钮就再也切不过去了。这里把绑定的每份配置**内容**也存一份在
# 主 config.json 里（btn['cfg_data'][路径] = 那份配置的完整内容），
# 切换时"磁盘读得到就用磁盘（最新），读不到就用缓存"—— 怎么都不会失效。
# 缓存里再嵌套的缓存一律剔掉（见 slim_config_for_cache），所以不会无限套娃。

def cfg_path_key(path):
    """配置路径在 cfg_pos / cfg_data 里的 key（和源码其它地方一致）。"""
    return os.path.normcase(os.path.normpath(path)) if path else ''


def read_config_json(path):
    """读一份配置 json，返回 dict；文件不在 / 读不了 / 不是对象都返回 None。"""
    if not path:
        return None
    try:
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except Exception:
        return None
    return data if isinstance(data, dict) else None


# 按钮上的运行时字段：缓存和落盘时都不能带（带了既没用又会把文件撑大）
_RUNTIME_BTN_KEYS = frozenset((
    'id_rect', 'id_text', 'id_resize', 'active_hover', 'id_poly',
    'last_visual_state', 'lclick_after_id', 'mclick_after_id',
    'rclick_after_id', 'hover_after_id', 'pressed_keys', 'seq_after_ids',
    'gradient_ids', 'deleted', 'glory_ring_ids', 'glory_dot_id', 'stick_cap_id',
    'hover_toggled', 'lclick_toggled', 'rclick_toggled', 'mclick_toggled',
))


def slim_config_for_cache(data):
    """把一份配置洗成可以内嵌进主配置的样子；不是配置对象就返回 None。

    ★ 必须剔掉里面所有切换按钮的 cfg_data：否则 A 缓存 B、B 又缓存 A，
      每保存一次体积翻一倍，写到磁盘上就是套娃。
    """
    if not isinstance(data, dict):
        return None
    out = {}
    for k in ('geometry', 'transparency', 'ball_x', 'ball_y'):
        if k in data:
            out[k] = data[k]
    btns = []
    raw = data.get('buttons')
    if isinstance(raw, list):
        for b in raw:
            if not isinstance(b, dict):
                continue
            item = {k: v for k, v in b.items()
                    if k not in _RUNTIME_BTN_KEYS and k != 'cfg_data'}
            btns.append(item)
    out['buttons'] = btns
    return out


def sanitize_button(btn):
    btn.setdefault('shape', 'rect')
    btn.setdefault('x', 0)
    btn.setdefault('y', 0)
    if btn['shape'] == 'circle':
        btn.setdefault('r', 50)
        btn.setdefault('w', btn['r'] * 2)
        btn.setdefault('h', btn['r'] * 2)
    else:
        btn.setdefault('w', 80)
        btn.setdefault('h', 80)
    btn.setdefault('name', '未命名')
    btn.setdefault('hover', '')
    btn.setdefault('lclick', '')
    btn.setdefault('rclick', '')
    btn.setdefault('mclick', '')
    btn.setdefault('wheelup', '')
    btn.setdefault('wheeldown', '')
    btn.setdefault('joystick', 'left')
    if btn['shape'] == 'glory_joystick':
        btn.setdefault('joystick', 'left')
    for action in ['lclick', 'mclick', 'rclick', 'hover']:
        btn.setdefault(f'{action}_mode', 'hold')
        btn.setdefault(f'{action}_interval', 80)
        btn.setdefault(f'{action}_press', CLICK_PRESS_MS)
        btn.setdefault(f'{action}_after_id', None)
        btn.setdefault(f'{action}_cancel_on_release', False)
        btn.setdefault(f'{action}_toggled', False)     # 切换按下：当前是不是"按着"的那一半
        # 按其他键后一起松开：别的按钮松开时，这个还按着的键跟着一起松
        btn.setdefault(f'{action}_release_with_others', False)
    btn['gradient_ids'] = []
    btn['pressed_keys'] = {'hover': [], 'lclick': [], 'mclick': [], 'rclick': []}
    btn['seq_after_ids'] = {'hover': [], 'lclick': [], 'mclick': [], 'rclick': []}

    # ★ 类型清洗：setdefault 只补"缺的键"，补不了"值写错了的键"。
    #   配置是用户能手改的纯文本文件，x 写成 "abc"、w 写成 -5、name 写成 123
    #   都很常见（手滑、旧版本、别的工具导出）。这些值以前会一路留到画布 API 里，
    #   在启动阶段抛 TypeError —— 表现为"改了配置就再也打不开软件"。
    #   这里统一转成 int/str 并夹到合理区间，坏值退回默认。
    def _num(v, default, lo=None, hi=None):
        try:
            if isinstance(v, bool) or v is None:
                raise TypeError
            n = int(round(float(v)))
        except (TypeError, ValueError):
            n = default
        if lo is not None:
            n = max(lo, n)
        if hi is not None:
            n = min(hi, n)
        return n

    btn['x'] = _num(btn.get('x'), 0, -100000, 100000)
    btn['y'] = _num(btn.get('y'), 0, -100000, 100000)
    if btn.get('shape') == 'circle':
        btn['r'] = _num(btn.get('r'), 50, 20, 8000)
        btn['w'] = btn['h'] = btn['r'] * 2
    else:
        btn['w'] = _num(btn.get('w'), 80, 10, 20000)
        btn['h'] = _num(btn.get('h'), 80, 10, 20000)
    # 键位名/名字必须是字符串：数字被当成序列去 split 会直接抛异常
    for _k in ('name', 'hover', 'lclick', 'rclick', 'mclick',
               'wheelup', 'wheeldown', 'shape', 'role', 'joystick'):
        v = btn.get(_k)
        if v is not None and not isinstance(v, str):
            btn[_k] = str(v)
    # 枚举值只认已知的几种，别的（含 None）一律回默认，避免下游分支全落空
    if btn.get('shape') not in ('rect', 'circle', 'glory_joystick', SQUARE_STICK_SHAPE):
        btn['shape'] = 'rect'
    if btn.get('shape') == SQUARE_STICK_SHAPE:
        # 方形摇杆必须正方：缩放/手改配置把高宽改歪了也拉回来（以宽为准）
        btn['h'] = btn['w']
        if btn.get('joystick') not in ('left', 'right'):
            btn['joystick'] = 'left'
    if btn.get('role') not in ('normal', 'config_switch'):
        btn['role'] = 'normal'
    for _a in ('lclick', 'mclick', 'rclick', 'hover'):
        if btn.get(f'{_a}_mode') not in ('hold', 'click', 'toggle'):
            btn[f'{_a}_mode'] = 'hold'
        btn[f'{_a}_interval'] = _num(btn.get(f'{_a}_interval'), 80, 10, 60000)
        btn[f'{_a}_press'] = _num(btn.get(f'{_a}_press'), CLICK_PRESS_MS, 0, 60000)
        # 「一起松开」只有切换按下才谈得上（按住模式本来就是松手就松），
        # 手改配置把它打开却没开切换按下时，直接补成切换按下，免得开关变成摆设
        _rwo = btn.get(f'{_a}_release_with_others')
        if isinstance(_rwo, bool):
            pass
        elif isinstance(_rwo, str):
            _rwo = _rwo.strip().lower() in ('true', '1', 'yes', 'on')
        elif isinstance(_rwo, (int, float)):
            _rwo = (_rwo == 1)
        else:
            _rwo = False
        btn[f'{_a}_release_with_others'] = bool(_rwo)
        if btn[f'{_a}_release_with_others'] and btn[f'{_a}_mode'] != 'toggle':
            btn[f'{_a}_mode'] = 'toggle'
    # ---- 切换配置按钮 ----
    # role 缺省 = 普通按键按钮。切换配置按钮只是"外形和行为像普通按钮"，
    # 但它按下时不发按键，而是把整份配置换成绑定的那个 json。
    btn.setdefault('role', 'normal')
    if btn.get('role') == 'config_switch':
        # sid 用来在换配置时认出"还是我这一块按钮"，避免新配置里那份同款被叠上来
        if not btn.get('sid'):
            btn['sid'] = uuid.uuid4().hex[:10]
        for _a in CFG_SWITCH_ACTIONS:
            btn.setdefault(f'cfg_{_a}', '')
        # 位置按**配置文件**存：{归一化路径: {'x':.., 'y':..}}
        # 不按动作存的原因：同一块按钮可能被别的切换按钮"带进"某个配置，
        # 那时它并不知道自己是被哪个动作唤起来的；按文件查才永远查得到。
        # 顺带把早期按动作存的 cfg_pos_<action> 迁进来（有 cfg_<action> 路径才算）。
        _pos = btn.get('cfg_pos')
        _clean = {}

        def _pos_item(src):
            """把一条位置记录洗成 {'x','y'[,'w','h']}；w/h 缺省表示"用按钮自己的尺寸"。"""
            if not isinstance(src, dict):
                return None
            try:
                _x = int(round(float(src.get('x'))))
                _y = int(round(float(src.get('y'))))
            except (TypeError, ValueError):
                return None
            item = {'x': max(0, min(100000, _x)), 'y': max(0, min(100000, _y))}
            if src.get('w') is not None and src.get('h') is not None:
                try:
                    item['w'] = max(20, min(8000, int(round(float(src.get('w'))))))
                    item['h'] = max(20, min(8000, int(round(float(src.get('h'))))))
                except (TypeError, ValueError):
                    pass
            return item

        if isinstance(_pos, dict):
            for _k, _v in _pos.items():
                if not isinstance(_k, str) or not _k.strip():
                    continue
                _item = _pos_item(_v)
                if _item:
                    _clean[os.path.normcase(os.path.normpath(_k))] = _item
        for _a in CFG_SWITCH_ACTIONS:
            _old = btn.pop(f'cfg_pos_{_a}', None)
            _path = btn.get(f'cfg_{_a}') or ''
            if _old and _path:
                _item = _pos_item(_old)
                if _item:
                    _clean[os.path.normcase(os.path.normpath(_path))] = _item
        btn['cfg_pos'] = _clean
        # 配置内容缓存：{归一化路径: 那份配置的内容}。坏值一律丢掉，
        # 里面的嵌套缓存也要再洗一遍（防的是被手改过的配置文件里带着脏数据）。
        _raw_cache = btn.get('cfg_data')
        _cache = {}
        if isinstance(_raw_cache, dict):
            for _k, _v in _raw_cache.items():
                if not isinstance(_k, str) or not _k.strip():
                    continue
                _item = slim_config_for_cache(_v)
                if _item is not None:
                    _cache[cfg_path_key(_k)] = _item
        btn['cfg_data'] = _cache
    else:
        # 普通按钮不该带切换配置那套字段：手改的配置里塞进来的，一律清掉
        for _k in ('cfg_data', 'cfg_pos', 'sid'):
            btn.pop(_k, None)
    return btn


# ================= 自绘控件（换皮用） =================
# Tk 原生控件在 Windows 上是「方块 + 立体边框」，怎么调配色都做不出圆角，
# 所以工具条和滑块用 Canvas 自绘。尺寸、排列顺序、点击行为与原控件一致，
# 只换外观。

def rounded_rect_points(x, y, w, h, radius=None, steps=6):
    """圆角矩形的多边形顶点（闭合）。包围盒严格等于 x/y/w/h。

    Tkinter 的 create_polygon 没有圆角选项，这里用四段圆弧 + 多点近似的办法：
    每个角画 steps+1 个点，画出来和真圆角肉眼看不出差别，但不需要额外控件。
    radius 省略时按短边 18% 取（小控件不至于圆到变形，长条会自动成胶囊）。
    """
    if radius is None:
        radius = min(min(w, h) * 0.22, 18.0)
    r = max(0.0, min(float(radius), w / 2.0, h / 2.0))
    if r < 0.6:
        return [x, y, x + w, y, x + w, y + h, x, y + h]
    pts = []
    corners = ((x + w - r, y + r, -90.0),      # 右上
               (x + w - r, y + h - r, 0.0),    # 右下
               (x + r, y + h - r, 90.0),       # 左下
               (x + r, y + r, 180.0))          # 左上
    for cx, cy, start in corners:
        for i in range(steps + 1):
            a = math.radians(start + 90.0 * i / steps)
            pts.extend([cx + r * math.cos(a), cy + r * math.sin(a)])
    return pts


class PillButton(tk.Canvas):
    """胶囊按钮：圆角 + 悬停描边 + 按下反馈。

    kind:
        'plain'   次级按钮（深卡片底 + 细描边）
        'primary' 主按钮（实心强调色）
        'danger'  危险操作（深底 + 红字，悬停才上红边）
    高度固定、宽度按文字自适应，和原来那排 tk.Button 的占位基本一致，
    所以工具条的排列、间距、可点区域都不变。
    """

    HEIGHT = 30
    PAD_X = 8

    def __init__(self, master, text, command, kind="plain", bg=None,
                 height=None, min_width=0, font_size=None, lock_width=None):
        self._text = text
        self._command = command
        self._kind = kind
        # 锁定宽度：文本会变的按钮（比如「位置」显示坐标）用它，
        # 否则文字一长一短整排控件就跟着跳。
        self._lock_width = int(lock_width) if lock_width else None
        self._min_width = int(min_width or 0)
        self._bg = bg or COLOR_PANEL
        self._ch = int(height or self.HEIGHT)
        self._font_size = font_size or UI_FONT_BASE
        font = (UI_FONT, self._font_size)
        try:
            tw = tkfont.Font(font=font).measure(text)
        except Exception:
            tw = len(text) * 12
        self._cw = self._lock_width or max(int(min_width), tw + self.PAD_X * 2)
        super().__init__(master, width=self._cw, height=self._ch, bg=self._bg,
                         highlightthickness=0, bd=0, takefocus=0)
        self._hover = False
        self._pressed = False
        self.configure(cursor="hand2")
        self._draw()
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<Button-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)

    def set_text(self, text):
        """改文字。锁了宽度就不重算尺寸，避免整排控件左右跳。"""
        text = str(text)
        if text == self._text:
            return
        self._text = text
        if self._lock_width is None:
            try:
                tw = tkfont.Font(font=(UI_FONT, self._font_size)).measure(text)
            except Exception:
                tw = len(text) * 12
            new_w = max(self._min_width, tw + self.PAD_X * 2)
            if new_w != self._cw:
                self._cw = new_w
                try:
                    self.configure(width=self._cw)
                except tk.TclError:
                    return
        self._draw()

    def get_text(self):
        return self._text

    # ---- 配色 ----
    def _colors(self):
        if self._kind == "primary":
            base, stroke, fg = COLOR_ACCENT, COLOR_ACCENT, "#FFFFFF"
            if self._hover:
                base = COLOR_ACCENT_HI
            if self._pressed:
                base = COLOR_ACCENT_LO
            return base, stroke, fg
        if self._kind == "danger":
            base, stroke, fg = COLOR_CARD, COLOR_STROKE, COLOR_DANGER
            if self._hover:
                base, stroke = "#2A1518", COLOR_DANGER
            if self._pressed:
                base, stroke = "#3A1D1C", COLOR_DANGER
            return base, stroke, fg
        base, stroke, fg = COLOR_CARD, COLOR_STROKE, COLOR_TEXT
        if self._hover:
            base, stroke, fg = COLOR_CARD_HI, COLOR_ACCENT, COLOR_ACCENT
        if self._pressed:
            base, stroke, fg = "#22303F", COLOR_ACCENT, COLOR_ACCENT_HI
        return base, stroke, fg

    def _draw(self):
        try:
            self.delete("all")
        except tk.TclError:
            return
        base, stroke, fg = self._colors()
        pts = rounded_rect_points(1, 1, self._cw - 2, self._ch - 2,
                                  (self._ch - 2) / 2.0, 8)
        self.create_polygon(pts, fill=base, outline=stroke, width=1)
        self.create_text(self._cw / 2.0, self._ch / 2.0,
                         text=self._text, fill=fg,
                         font=(UI_FONT, self._font_size))

    # ---- 交互（与原生按钮一致：左键按下高亮，松开触发） ----
    def invoke(self):
        """和 tk.Button.invoke() 对齐：脚本/按键可以直接触发，不用模拟鼠标。"""
        if self._command:
            self._command()

    def _on_enter(self, _e=None):
        self._hover = True
        self._draw()

    def _on_leave(self, _e=None):
        self._hover = False
        self._pressed = False
        self._draw()

    def _on_press(self, _e=None):
        self._pressed = True
        self._draw()

    def _on_release(self, _e=None):
        if not self._pressed:
            return
        self._pressed = False
        self._draw()
        # command 里可能直接切模式把这条工具条整个销毁，所以放在最后、且不再碰 self
        if self._command:
            self._command()


class ThinSlider(tk.Canvas):
    """细轨道 + 圆形把手的滑块，替代 tk.Scale。

    值域和回调与原来的 Scale 完全一致（command 收到 10~90 的字符串），
    拖动/点击都能改值，只是长得像 iOS 的滑动条。
    """

    HEIGHT = 26
    KNOB = 14
    TRACK = 4

    def __init__(self, master, from_, to, command, value, length=120, bg=None):
        self._min = float(from_)
        self._max = float(to)
        self._command = command
        self._bg = bg or COLOR_PANEL
        self._len = int(length)
        super().__init__(master, width=self._len, height=self.HEIGHT, bg=self._bg,
                         highlightthickness=0, bd=0, takefocus=0)
        self._value = max(self._min, min(self._max, float(value)))
        self._hover = False
        self._drag = False
        self._draw()
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<Button-1>", self._on_press)
        self.bind("<B1-Motion>", self._on_drag)
        self.bind("<ButtonRelease-1>", self._on_release)

    # ---- 值 <-> 坐标 ----
    def _track_span(self):
        x0 = self.KNOB / 2.0 + 1
        x1 = self._len - self.KNOB / 2.0 - 1
        return x0, x1

    def _value_x(self):
        x0, x1 = self._track_span()
        t = (self._value - self._min) / max(1e-6, (self._max - self._min))
        return x0 + (x1 - x0) * t

    def _x_value(self, x):
        x0, x1 = self._track_span()
        t = (float(x) - x0) / max(1e-6, (x1 - x0))
        t = max(0.0, min(1.0, t))
        return self._min + (self._max - self._min) * t

    def _set_from_x(self, x, notify=True):
        v = int(round(self._x_value(x)))
        if v == int(self._value):
            self._value = float(v)
            return
        self._value = float(v)
        self._draw()
        if notify and self._command:
            try:
                self._command(str(v))
            except Exception:
                logging.exception("滑块回调失败")

    # ---- 绘制 ----
    def _draw(self):
        try:
            self.delete("all")
        except tk.TclError:
            return
        x0, x1 = self._track_span()
        cy = self.HEIGHT / 2.0
        kx = self._value_x()
        # 已选段用强调色，未选段用细描边色：一眼能看出当前值
        self.create_line(x0, cy, x1, cy, fill=COLOR_STROKE,
                         width=self.TRACK, capstyle=tk.ROUND)
        if kx > x0:
            self.create_line(x0, cy, kx, cy, fill=COLOR_ACCENT,
                             width=self.TRACK, capstyle=tk.ROUND)
        r = self.KNOB / 2.0
        ring = COLOR_ACCENT if (self._hover or self._drag) else "#FFFFFF"
        self.create_oval(kx - r, cy - r, kx + r, cy + r,
                         fill="#FFFFFF", outline=ring,
                         width=2 if (self._hover or self._drag) else 1)

    # ---- 交互 ----
    def _on_enter(self, _e=None):
        self._hover = True
        self.configure(cursor="hand2")
        self._draw()

    def _on_leave(self, _e=None):
        self._hover = False
        self._draw()

    def _on_press(self, e):
        self._drag = True
        self._set_from_x(e.x)

    def _on_drag(self, e):
        if self._drag:
            self._set_from_x(e.x)

    def _on_release(self, _e=None):
        self._drag = False
        self._draw()


# ================= 设置页控件（iOS / 锤子那种分组卡片） =================
# 这一组控件只服务于「编辑按钮」窗口。设计出发点：
#   1. Tk 原生 Entry/Checkbutton 是硬边直角 + 系统灰，怎么调色都不现代；
#   2. 所以卡片底、输入框、开关、图标全部 Canvas 自绘，文字仍用系统字体；
#   3. 视觉三层：页面底(最深) → 卡片(中) → 输入框(最亮)，靠明度差分层，
#      不用彩色边框，只在焦点/悬停时给一点强调色。

class Card(tk.Canvas):
    """圆角卡片容器。子控件用 place 放上来，背景随宽度变化自动重绘。"""

    def __init__(self, master, height=100, radius=14, bg=None,
                 fill=None, line=None):
        self._radius = radius
        self._fill = fill or COLOR_CARD
        self._line = line or "#242430"
        self._bg = bg or COLOR_PANEL
        super().__init__(master, height=height, bg=self._bg,
                         highlightthickness=0, bd=0, takefocus=0)
        self.bind("<Configure>", self._redraw)

    def _redraw(self, _e=None):
        w, h = self.winfo_width(), self.winfo_height()
        if w < 4 or h < 4:
            return
        self.delete("card")
        self.create_polygon(rounded_rect_points(0.5, 0.5, w - 1, h - 1, self._radius),
                            fill=self._fill, outline=self._line, width=1,
                            tags="card")
        self.tag_lower("card")


class RoundField(tk.Canvas):
    """圆角输入框。对外 get/insert/delete/focus_set 与 Entry 完全一致。

    Tk 的 Entry 是直角硬边，塞不进圆角。做法：Canvas 画圆角底，内嵌一个
    同色无边框 Entry，并让 Entry 左右各缩进 12px —— 圆角那四个角露出的
    是 Canvas 的底色，看起来就是一个完整的圆角输入框。
    """

    PAD_X = 12

    def __init__(self, master, value="", width=200, height=40,
                 textvariable=None, font=None, justify="left", bg=None):
        self._bg = bg or COLOR_CARD
        self._ch = int(height)
        self._cw = int(width)
        self._font = font or (UI_FONT, 12)
        super().__init__(master, width=self._cw, height=self._ch, bg=self._bg,
                         highlightthickness=0, bd=0, takefocus=0)
        self._shape = self.create_polygon(
            rounded_rect_points(1, 1, self._cw - 2, self._ch - 2, min(10, self._ch / 2 - 1)),
            fill=COLOR_CARD_HI, outline=COLOR_STROKE, width=1)
        self.entry = tk.Entry(self, textvariable=textvariable, font=self._font,
                              bg=COLOR_CARD_HI, fg=COLOR_TEXT, justify=justify,
                              insertbackground=COLOR_ACCENT,
                              relief="flat", bd=0, highlightthickness=0)
        if textvariable is None and value != "":
            self.entry.insert(0, str(value))
        try:
            line_h = tkfont.Font(font=self._font).metrics("linespace")
        except Exception:
            line_h = 18
        line_h = min(line_h, self._ch - 8)
        self.entry.place(x=self.PAD_X, y=(self._ch - line_h) // 2,
                         width=max(20, self._cw - self.PAD_X * 2), height=line_h)
        self.entry.bind("<FocusIn>", self._on_focus, add="+")
        self.entry.bind("<FocusOut>", self._on_blur, add="+")

    def _on_focus(self, _e=None):
        self.itemconfigure(self._shape, outline=COLOR_ACCENT)

    def _on_blur(self, _e=None):
        self.itemconfigure(self._shape, outline=COLOR_STROKE)

    # ---- 转发成 Entry 的用法 ----
    def get(self):
        return self.entry.get()

    def insert(self, index, text):
        self.entry.insert(index, text)

    def delete(self, first, last=None):
        self.entry.delete(first, last)

    def focus_set(self):
        self.entry.focus_set()

    def bind_entry(self, seq, func):
        self.entry.bind(seq, func)


class ToggleSwitch(tk.Canvas):
    """iOS 风格小开关。get()/set() 与 BooleanVar 用法一致，方便直接替换。"""

    W, H = 38, 22

    def __init__(self, master, value=False, command=None, bg=None):
        self._value = bool(value)
        self._command = command
        self._bg = bg or COLOR_CARD
        super().__init__(master, width=self.W, height=self.H, bg=self._bg,
                         highlightthickness=0, bd=0, takefocus=0)
        self.configure(cursor="hand2")
        self._draw()
        self.bind("<Button-1>", self._toggle)

    def _draw(self):
        self.delete("all")
        # 关闭态轨道要比卡片亮一档，否则只剩一个白点在飘（看不出这是开关）
        track = COLOR_ACCENT if self._value else "#4A4A56"
        self.create_polygon(rounded_rect_points(0, 0, self.W, self.H, self.H / 2, 10),
                            fill=track, outline="")
        r = self.H / 2 - 3
        cx = (self.W - self.H / 2) if self._value else (self.H / 2)
        self.create_oval(cx - r, self.H / 2 - r, cx + r, self.H / 2 + r,
                         fill="#FFFFFF", outline="")

    def _toggle(self, _e=None):
        self._value = not self._value
        self._draw()
        if self._command:
            self._command(self._value)

    def get(self):
        return self._value

    def set(self, value):
        self._value = bool(value)
        self._draw()


class IconButton(tk.Canvas):
    """矢量图标按钮（键盘 / 手柄 / 秒表）。

    原来是三个彩色 emoji（⌨️🎮⏱️），在深色卡片上一坨花色，而且每个系统的
    emoji 字体还不一样。这里改成 1.6px 单色线条图标：常态灰、悬停亮白 +
    浅色圆角底，和整个界面的三级灰阶是一套语言。
    """

    SIZE = 36
    RADIUS = 10

    def __init__(self, master, kind, command, bg=None):
        self._kind = kind
        self._command = command
        self._bg = bg or COLOR_CARD
        self._hover = False
        super().__init__(master, width=self.SIZE, height=self.SIZE, bg=self._bg,
                         highlightthickness=0, bd=0, takefocus=0)
        self.configure(cursor="hand2")
        self._draw()
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<Button-1>", self._on_click)

    def _on_enter(self, _e=None):
        self._hover = True
        self._draw()

    def _on_leave(self, _e=None):
        self._hover = False
        self._draw()

    def _on_click(self, _e=None):
        if self._command:
            self._command()

    def _draw(self):
        self.delete("all")
        if self._hover:
            self.create_polygon(
                rounded_rect_points(0, 0, self.SIZE, self.SIZE, self.RADIUS),
                fill=COLOR_CARD_HI, outline="")
        c = COLOR_TEXT if self._hover else COLOR_TEXT_DIM
        w = 1.8
        # 统一画在 36x36 的中间 20x20 区域（8..28），三个图标视觉重量一致。
        # 细节必须少：图标实际显示只有 20px，塞多了就是一团噪点。
        if self._kind == 'keyboard':
            # 键帽外框 + 一排五个按键点 + 底部空格条
            self.create_polygon(rounded_rect_points(9, 10.5, 18, 14, 3),
                                fill="", outline=c, width=w)
            for gx in (11.0, 13.6, 16.2, 18.8, 21.4):
                self.create_rectangle(gx, 13.7, gx + 1.9, 15.6, fill=c, outline="")
            self.create_line(13.2, 19.8, 22.8, 19.8, fill=c, width=w,
                             capstyle=tk.ROUND)
        elif self._kind == 'gamepad':
            # 手柄俯视轮廓：上缘平、两侧握把下探、中间收腰。不用 smooth——
            # 点少的时候样条会把收腰抹平，画出来像个护目镜。
            pts = [10.0, 11.0, 14.0, 10.0, 22.0, 10.0, 26.0, 11.0, 27.5, 14.5,
                   25.5, 22.0, 22.0, 22.5, 20.0, 17.5, 16.0, 17.5, 14.0, 22.5,
                   10.5, 22.0, 8.5, 14.5]
            self.create_polygon(pts, fill="", outline=c, width=w)
            # 左握把十字 + 右握把两点
            self.create_line(11.2, 16.0, 14.8, 16.0, fill=c, width=w, capstyle=tk.ROUND)
            self.create_line(13.0, 14.2, 13.0, 17.8, fill=c, width=w, capstyle=tk.ROUND)
            self.create_oval(21.4, 14.4, 23.2, 16.2, fill=c, outline="")
            self.create_oval(23.8, 17.2, 25.6, 19.0, fill=c, outline="")
        else:   # timer（秒表）
            self.create_oval(9.5, 12.5, 26.5, 29.5, outline=c, width=w)
            self.create_line(15.5, 9.5, 20.5, 9.5, fill=c, width=w, capstyle=tk.ROUND)
            self.create_line(18, 9.5, 18, 12.5, fill=c, width=w)
            self.create_line(18, 21, 18, 16.5, fill=c, width=w, capstyle=tk.ROUND)
            self.create_line(18, 21, 21, 22.8, fill=c, width=w, capstyle=tk.ROUND)


class FileChip(tk.Canvas):
    """可点击的「文件条」：左边显示选中的配置文件，右边一个文件夹图标。

    对标 RoundField 的圆角底 + 极细描边，但它是按钮不是输入框 ——
    没有可编辑的值，点一下弹文件选择框。
    路径太长时从中间省略（保留盘符和文件名尾巴），否则整条塞不下。
    """

    PAD_X = 12

    def __init__(self, master, text="", width=300, height=36,
                 command=None, placeholder="未选择配置", bg=None):
        self._command = command
        self._placeholder = placeholder
        self._text = text or ""
        self._cw = int(width)
        self._ch = int(height)
        self._bg = bg or COLOR_CARD
        self._hover = False
        self._font = (UI_FONT, UI_FONT_BASE)
        super().__init__(master, width=self._cw, height=self._ch, bg=self._bg,
                         highlightthickness=0, bd=0, takefocus=0)
        self.configure(cursor="hand2")
        self._draw()
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<Button-1>", self._on_click)

    def set_text(self, text):
        self._text = text or ""
        self._draw()

    def get_text(self):
        return self._text

    def _on_enter(self, _e=None):
        self._hover = True
        self._draw()

    def _on_leave(self, _e=None):
        self._hover = False
        self._draw()

    def _on_click(self, _e=None):
        if self._command:
            self._command()

    def _elide(self, s, max_px):
        try:
            f = tkfont.Font(font=self._font)
        except Exception:
            return s
        if f.measure(s) <= max_px:
            return s
        # 中间省略：前面留盘符/目录头，后面留文件名尾巴
        head, tail = s[:max(1, len(s) // 3)], s[len(s) // 3:]
        while tail:
            cand = head + "…" + tail
            if f.measure(cand) <= max_px:
                return cand
            tail = tail[1:]
        return "…"

    def _draw(self):
        self.delete("all")
        stroke = COLOR_ACCENT if self._hover else COLOR_STROKE
        fill = COLOR_CARD_HI if self._hover else COLOR_CARD
        self.create_polygon(
            rounded_rect_points(1, 1, self._cw - 2, self._ch - 2,
                                min(10, self._ch / 2 - 1), 8),
            fill=fill, outline=stroke, width=1)
        # 右侧文件夹图标（1.6px 线条）
        ix, iy = self._cw - 24, self._ch / 2
        c = COLOR_ACCENT if self._hover else COLOR_TEXT_DIM
        self.create_polygon([ix - 7, iy - 5, ix - 1, iy - 5, ix + 0.5, iy - 3,
                             ix + 7, iy - 3, ix + 7, iy + 5, ix - 7, iy + 5],
                            fill="", outline=c, width=1.4)
        text = self._text or self._placeholder
        color = COLOR_TEXT if self._text else COLOR_TEXT_FAINT
        avail = self._cw - self.PAD_X * 2 - 28
        self.create_text(self.PAD_X, self._ch / 2, anchor="w",
                         text=self._elide(text, avail),
                         fill=color, font=self._font)


class FloatingApp:
    def __init__(self, root):
        self.root = root
        self.root.title(APP_TITLE)

        # ★ 应用高帧率适配
        set_process_priority()
        boost_timer_resolution()
        try:
            # 缩短 GIL 切换间隔，让连点线程能更及时地被调度（界面线程很忙）
            sys.setswitchinterval(0.0005)
        except Exception:
            pass
        refresh = get_display_refresh_rate()
        self.frame_delay = max(1, int(1000 / refresh))  # 至少 1ms
        logging.info(f"检测到显示器刷新率: {refresh}Hz, 帧间隔: {self.frame_delay}ms")
        # 慢速心跳间隔(ms)：无交互时只跑这个；摇杆/荣耀摇杆/拖悬浮球时会自动提到 8ms
        self.tick_delay = 50
        # 鼠标移动帧的最小间隔(秒)：高回报率鼠标一秒能发上千条 <Motion>，
        # 这里按刷新率限流，保证不高于改造前的帧率
        self._motion_min_gap = max(0.004, self.frame_delay / 1000.0)
        self._last_frame_ts = 0.0

        self.buttons_config = []
        self.current_mode = 'main'
        self.transparency = 0.3
        # 当前这套按钮是从哪个 json 来的（启动时 = 主配置）。
        # 切换走之前必须把当前内容写回这里，否则在 A 里改的布局一切到 B 就没了。
        self.current_cfg_path = CONFIG_FILE

        self.win_x = 0
        self.win_y = 0
        self.win_w = 640
        self.win_h = 480
        self.saved_geometry = "640x480+100+100"

        self.ball_x = None
        self.ball_y = None

        self.left_was_down = False
        self.right_was_down = False
        self.middle_was_down = False
        self.holding_btn_left = None
        self.holding_btn_right = None
        self.holding_btn_middle = None

        self.is_hidden = False
        self.ball_drag_start_x = 0
        self.ball_drag_start_y = 0
        self.ball_win_start_x = 0
        self.ball_win_start_y = 0
        self.ball_click_time = 0
        # ★ 悬浮球只留一套状态机（心跳里的 _process_hidden_mode）：
        #   ball_pressed  = 在球上按住了（拖动/点击的候选）
        #   ball_dragging = 按住且位移已超过阈值（真的在拖）
        #   以前还有个 dragging_ball 给 canvas 事件用，两套状态互不同步，拖动完会留脏值。
        self.ball_pressed = False       # 按在球上了（拖动/点击候选）
        self.ball_armed = False         # 已过锁定期，可以真的拖
        self.ball_click_ok = True       # 这次按下允许当"点击展开"（锁定期内按下的那次不算）
        self.ball_dragging = False      # 按住且位移已超过阈值（真的在拖）
        self.ball_locked_until = 0      # 刚进悬浮球时的短暂锁（防同一次点击误触）

        self.cursor_initialized = False

        # ★ 运行模式的隐形命中层（按钮中间镂空后用来接鼠标事件），平时为 None
        self.hit_layer = None
        self.hit_layer_failed = False
        self._hit_sig = None
        self._hit_style_ok = False

        # ★ 编辑模式拖动保护：按住够久才允许移动按钮
        self.drag_btn_idx = None
        self.drag_arm_at = 0.0
        self.drag_ready = False
        self.drag_grab_dx = 0
        self.drag_grab_dy = 0

        # ★ 框选 + 批量移动（Windows 桌面同款）
        #   selected_btns 存的是 self.buttons_config 的下标；redraw 时索引会变，
        #   所以任何一次 redraw 都要先 clear_selection()。
        self.selected_btns = set()
        self.marquee_start = None          # 框选起点（画布坐标），None = 没在框选
        self.resize_group = None           # 整组缩放时记下的原始位置尺寸
        self.marquee_rect = None           # 选框矩形 item id
        self.marquee_base = set()          # Ctrl 加选前的选中集合

        # ★ 帧计数：用来发现"按钮处理被整帧跳过"（切模式/荣耀摇杆/悬浮球/异常），
        #   跳过后下一帧把悬停状态复位，避免标记卡在 True 导致再也不触发
        self._frame_id = 0
        self._last_buttons_frame = 0

        # ★ 按键持有计数：扫描码 -> 还有几个「持有者」按着它。
        #   两个按钮可能用到同一个键（比如上排 8 是 w+h、14 是 w+d+h，都含 w，
        #   而且 h 也是共用的）。旧代码谁松手就直接发 keyup，结果离开 8 时
        #   把 14 刚按下的 w/h 一起放掉 —— 表现就是"来回移动后按键失效"。
        #   现在只有计数归零才真的发 keyup。
        self._key_hold = {}
        self._key_lock = threading.RLock()

        self.gamepad = None
        self.active_joystick_btn = None
        self.active_joystick_type = None

        self._last_js_left = (0.0, 0.0)
        self._last_js_right = (0.0, 0.0)
        # ★ 独立摇杆方向键的按住计数：gp:LSUP 这类指令按住时给对应轴 +1，
        #   松开要等计数归零才回中（两个按钮绑同一方向时不会互相松掉）。
        self._stick_dir_hold = {
            'left': {'up': 0, 'down': 0, 'left': 0, 'right': 0},
            'right': {'up': 0, 'down': 0, 'left': 0, 'right': 0},
        }

        # 连点循环令牌：每个 (按钮, 动作) 只允许存在一个循环，旧循环靠令牌失效自杀
        self._click_tokens = {}
        self._click_token_next = 0
        self._frame_count = 0
        self._loop_after_id = None          # 心跳 after id，退出时用于取消
        # 虚拟手柄会被界面线程和连点线程同时写入，必须串行化
        self._gp_lock = threading.RLock()

        self.glory_active_btn_idx = None
        self.glory_left_active = False
        self.glory_right_held = False
        self.glory_middle_held = False
        self.glory_ring_center = (0, 0)

        self.load_config()
        self.root.attributes("-topmost", True)
        self.root.protocol("WM_DELETE_WINDOW", self.quit)
        self.root.configure(bg=COLOR_BG)

        self.canvas = tk.Canvas(self.root, bg=COLOR_BG, highlightthickness=0)
        self.canvas.pack(fill=tk.BOTH, expand=True)
        self.root.bind_all("<MouseWheel>", self.on_mouse_wheel)
        # 松手时清掉拖动状态（画布级绑定，不影响按钮/缩放三角上的绑定）
        self.canvas.bind("<ButtonRelease-1>", self.on_drag_release, add="+")
        # ★ 事件驱动（只绑一次，绝不能在 setup_ui 里绑，否则每切回运行模式就多叠一层）：
        #   鼠标一动立刻跑一帧，静止时只靠 50ms 心跳。处理器内部判断 current_mode，
        #   编辑模式下自动空转，不影响原有拖动/缩放绑定。
        self.canvas.bind("<Motion>", self._on_motion, add="+")
        self.canvas.bind("<Enter>", self._on_mouse_enter_leave, add="+")
        self.canvas.bind("<Leave>", self._on_mouse_enter_leave, add="+")
        for _ev in ("<Button-1>", "<Button-2>", "<Button-3>",
                    "<ButtonRelease-1>", "<ButtonRelease-2>", "<ButtonRelease-3>"):
            self.canvas.bind(_ev, self._on_mouse_event, add="+")

        # ★ 框选批量移动（只在编辑模式生效，处理函数内部判断 current_mode）。
        #   注意：按钮 item 上的 <Button-1> 没有 return "break"，所以画布级绑定也会触发，
        #   于是「点在按钮身上」这件事必须在 on_marquee_press 里靠几何命中排除掉；
        #   而缩放三角的 <Button-1> 返回了 "break"，天然不会走到这里。
        self.canvas.bind("<Button-1>", self.on_marquee_press, add="+")
        self.canvas.bind("<B1-Motion>", self.on_marquee_drag, add="+")
        self.canvas.bind("<ButtonRelease-1>", self.on_marquee_release, add="+")
        # ★ 右键菜单（批量删除）+ Delete / Ctrl+A（只在编辑模式生效，处理函数内部判断）
        self.canvas.bind("<Button-3>", self.on_context_menu, add="+")
        self.root.bind_all("<Delete>", self._on_delete_key)
        self.root.bind_all("<Control-a>", self._on_select_all_key)

        self.redraw_all_buttons()
        self.ui_frame = tk.Frame(self.root, bg=COLOR_PANEL, bd=0)
        self.ui_frame.place(relx=0.5, rely=0.92, anchor=tk.CENTER)
        self.setup_ui()
        self.update_loop()

    # ---------- 配置读写 ----------
    def load_config(self):
        default_geo = "640x640+100+100"
        buttons_loaded = False
        if os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                geo = data.get('geometry', default_geo)
                try:
                    wh = geo.split('+')[0].split('x')
                    w, h = int(wh[0]), int(wh[1])
                    # 下界防止窗口小到没有意义；上界防止配置被改坏成一亿像素把 Tk 卡死
                    if w < 200 or h < 200 or w > 20000 or h > 20000:
                        geo = default_geo
                except:
                    geo = default_geo
                self.root.geometry(geo)
                self.saved_geometry = geo
                # ★ 透明度必须校验后夹紧：配置被手改坏成 "abc" 时，
                #   setup_ui 里 int(self.transparency*100) 会直接抛异常 -> 软件启动即崩
                try:
                    t = float(data.get('transparency', 0.3))
                except (TypeError, ValueError):
                    t = 0.3
                self.transparency = max(0.1, min(0.9, t))
                self.ball_x = data.get('ball_x', None)
                self.ball_y = data.get('ball_y', None)
                raw_btns = data.get('buttons')
                # ★ 必须是 isinstance 判断：老写法 `if raw_btns:` 会把空列表当成
                #   "没有配置"，导致"把按钮全删了保存"重启后又变回默认三个按钮。
                if isinstance(raw_btns, list):
                    self.buttons_config = [sanitize_button(dict(b)) for b in raw_btns
                                           if isinstance(b, dict) and not b.get('deleted')]
                    buttons_loaded = True
            except Exception as e:
                logging.error(f"加载配置文件失败: {e}")
                messagebox.showwarning("配置损坏", f"配置文件读取失败，将使用默认配置。\n错误: {e}")
        if not buttons_loaded:
            # ★ 目录里一份配置文件都没有 → 自动进「默认模式」：整只 Windows 键盘。
            #   窗口尺寸跟着换成能装下整只键盘的那套（KB_GEO）。
            self.buttons_config = [sanitize_button(dict(b))
                                   for b in default_keyboard_buttons()]
            self.root.geometry(KB_GEO)
            self.saved_geometry = KB_GEO
            self.transparency = 0.3
            self.ball_x = None
            self.ball_y = None
            logging.info("目录里没有配置文件：已自动载入默认模式（整只 Windows 键盘）")
        self.root.update()
        self.update_geo_cache()

    def update_geo_cache(self):
        if not self.is_hidden:
            try:
                w = self.root.winfo_width()
                h = self.root.winfo_height()
                if w > 100 and h > 100:
                    self.win_w = w
                    self.win_h = h
                    self.win_x = self.root.winfo_rootx()
                    self.win_y = self.root.winfo_rooty()
            except:
                pass

    def _config_snapshot(self):
        """把「当前这套」整理成能写盘的 dict（运行时字段全部剔掉）。"""
        current_geo = self.root.geometry()
        try:
            wh = current_geo.split('+')[0].split('x')
            w, h = int(wh[0]), int(wh[1])
            if w < 200 or h < 200:
                geo_to_save = self.saved_geometry
            else:
                geo_to_save = current_geo
        except:
            geo_to_save = self.saved_geometry
        ball_x_to_save = self.ball_x
        ball_y_to_save = self.ball_y
        if self.is_hidden:
            ball_x_to_save = self.root.winfo_x()
            ball_y_to_save = self.root.winfo_y()
        clean_btns = []
        for b in self.buttons_config:
            clean_btn = {k: v for k, v in b.items()
                         if k not in ['id_rect', 'id_text', 'id_resize',
                                      'active_hover', 'id_poly', 'last_visual_state',
                                      'lclick_after_id', 'mclick_after_id',
                                      'rclick_after_id', 'hover_after_id',
                                      'pressed_keys', 'seq_after_ids',
                                      'gradient_ids', 'deleted',
                                      'glory_ring_ids', 'glory_dot_id',
                                      'stick_cap_id',
                                      'hover_toggled', 'lclick_toggled',
                                      'rclick_toggled', 'mclick_toggled']}
            clean_btns.append(clean_btn)
        return {
            'geometry': geo_to_save,
            'transparency': self.transparency,
            'buttons': clean_btns,
            'ball_x': ball_x_to_save,
            'ball_y': ball_y_to_save
        }

    def _write_config_file(self, filepath, data):
        try:
            with open(filepath, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            return True
        except:
            return False

    def _save_to_file(self, filepath):
        return self._write_config_file(filepath, self._config_snapshot())

    def save_config(self):
        self._save_to_file(CONFIG_FILE)

    def export_config(self):
        filepath = filedialog.asksaveasfilename(defaultextension=".json",
                                                filetypes=[("配置", "*.json")],
                                                title="导出配置")
        if filepath and self._save_to_file(filepath):
            messagebox.showinfo("成功", "配置已导出！")

    def import_config(self):
        filepath = filedialog.askopenfilename(filetypes=[("配置", "*.json")],
                                              title="导入配置")
        if not filepath:
            return
        try:
            with open(filepath, 'r', encoding='utf-8') as f:
                data = json.load(f)
            if not isinstance(data, dict):
                raise ValueError("文件内容不是一个配置对象")
            # ★ 换按钮之前先把旧的按住状态全部放掉：旧索引马上失效，
            #   否则 holding_btn_* 会指向不存在的按钮，键卡在按下状态
            self._release_all_holds()
            if isinstance(data.get('geometry'), str):
                self.root.geometry(data['geometry'])
                self.saved_geometry = data['geometry']
            if isinstance(data.get('transparency'), (int, float)) and not isinstance(data.get('transparency'), bool):
                self.transparency = max(0.1, min(0.9, float(data['transparency'])))
            # ★ 导出时写了悬浮球坐标，导入也要读回来，否则两边不对等
            if isinstance(data.get('ball_x'), (int, float)):
                self.ball_x = int(data['ball_x'])
            if isinstance(data.get('ball_y'), (int, float)):
                self.ball_y = int(data['ball_y'])
            if isinstance(data.get('buttons'), list):
                self.buttons_config = [sanitize_button(dict(b)) for b in data['buttons']
                                       if isinstance(b, dict) and not b.get('deleted')]
            self.root.update_idletasks()
            # ★ 几何变了必须刷新坐标缓存：on_mouse_wheel 用的是 win_x/win_y 缓存，
            #   不刷新的话导入后滚轮会整体偏一个位移，打不中按钮
            self.update_geo_cache()
            self.redraw_all_buttons()
            if self.current_mode == 'main':
                self.setup_ui()
            elif self.current_mode == 'run':
                self.root.attributes("-alpha", self.run_alpha())
            self.save_config()
            # 导入 = 把外面那份内容装进主配置，之后"当前这套"就属于主配置了
            self.current_cfg_path = CONFIG_FILE
            messagebox.showinfo("成功", "配置已装载！")
        except Exception as e:
            messagebox.showerror("错误", f"导入失败:\n{e}")

    # ---------- 切换配置按钮 ----------
    def _cfg_data_of(self, btn, path):
        """这块按钮为「这份配置」缓存的内容（没有就 None）。"""
        try:
            d = btn.get('cfg_data')
            if not isinstance(d, dict):
                return None
            item = d.get(cfg_path_key(path))
            return item if isinstance(item, dict) else None
        except Exception:
            return None

    def _remember_cfg_data(self, btn, path, data):
        """把刚读到的那份配置存进按钮的缓存（以后文件丢了也切得过去）。"""
        item = slim_config_for_cache(data)
        if item is None or not path:
            return False
        try:
            if not isinstance(btn.get('cfg_data'), dict):
                btn['cfg_data'] = {}
            btn['cfg_data'][cfg_path_key(path)] = item
            return True
        except Exception:
            return False

    def _cfg_path_bound(self, path):
        """有没有切换按钮把 path 这份配置绑在某个动作上。"""
        try:
            key = cfg_path_key(os.path.abspath(path))
        except Exception:
            return False
        for b in self.buttons_config:
            if not isinstance(b, dict) or b.get('role') != 'config_switch':
                continue
            for a in CFG_SWITCH_ACTIONS:
                p = (b.get(f'cfg_{a}') or '').strip()
                if p and cfg_path_key(os.path.abspath(p)) == key:
                    return True
        return False

    def _refresh_cfg_cache(self, path, data):
        """把刚写回磁盘的这份内容，同步进绑了它的那些切换按钮的缓存里。"""
        key = cfg_path_key(path)
        for b in self.buttons_config:
            if not isinstance(b, dict) or b.get('role') != 'config_switch':
                continue
            bound = any((b.get(f'cfg_{a}') or '').strip()
                        and cfg_path_key(b.get(f'cfg_{a}')) == key
                        for a in CFG_SWITCH_ACTIONS)
            has = isinstance(b.get('cfg_data'), dict) and key in b['cfg_data']
            if bound or has:
                self._remember_cfg_data(b, path, data)

    def _save_current_to_source(self):
        """切走之前，把「当前这套」写回它自己的那个 json。

        ★ 不写回的话：在配置 A 里挪了按钮 / 改了窗口 / 增删了按键，
          切到 B 之后再切回 A，读到的还是 A.json 里的旧内容 ——
          用户看到的就是"改完一切换就重置"。
        """
        path = getattr(self, 'current_cfg_path', '') or CONFIG_FILE
        try:
            data = self._config_snapshot()
            ok = self._write_config_file(path, data)
        except Exception:
            logging.exception("切换前保存当前配置失败")
            return False
        if ok:
            try:
                self._refresh_cfg_cache(path, data)
            except Exception:
                logging.exception("刷新配置缓存失败")
        else:
            logging.warning(f"切换前写回当前配置失败: {path}")
        return ok

    def switch_config_via(self, btn, action):
        """按 btn 上 action 绑定的配置文件，把当前这套按钮换掉。

        读取顺序：**磁盘优先，缓存兜底**。
        磁盘读得到就用磁盘那份（用户在外部改过文件要立刻生效），并顺手刷新缓存；
        读不到（文件被挪走 / 被删 / 写坏了）就改用按钮里存的那份内容 ——
        这样即使以后导出、保存的规则变了，切换也不会失效。
        """
        path = (btn.get(f'cfg_{action}') or '').strip()
        if not path:
            return False
        # ★ 先把当前这套写回它自己的 json，再去读目标。
        #   顺序不能反：目标可能就是当前这份（自己切自己），先存后读才拿得到最新的。
        self._save_current_to_source()
        data = read_config_json(path)
        if data is None:
            data = self._cfg_data_of(btn, path)
            if data is None:
                if os.path.exists(path):
                    logging.error(f"切换配置：文件读不了也没有缓存 {path}")
                    msg = f"读不了这份配置：\n{path}"
                else:
                    logging.error(f"切换配置：文件不存在也没有缓存 {path}")
                    msg = f"配置文件不存在：\n{path}"
                # 运行态不弹窗：全屏游戏里弹个框等于把游戏打断
                if self.current_mode == 'main':
                    messagebox.showerror("切换失败", msg)
                return False
            logging.warning(f"切换配置：文件读不到，改用内置缓存 {path}")
            if self.current_mode == 'main':
                messagebox.showinfo(
                    "用的是内置缓存",
                    f"这个配置文件读不到了：\n{path}\n\n"
                    f"已经改用按钮里存的那份内容，切换照常生效。")
        return self.apply_config_file(path, keep_btn=btn,
                                      place_at=self.switch_pos_of(btn, path),
                                      data=data)

    def switch_pos_of(self, btn, path):
        """这块按钮为「这份配置」预设的位置（没有就 None）。"""
        try:
            d = btn.get('cfg_pos') or {}
            return d.get(os.path.normcase(os.path.normpath(path)))
        except Exception:
            return None

    def _request_config_switch(self, btn, action):
        """把"换配置"排到本帧结束之后再执行。

        ★ 不能在帧循环里直接换：换配置会整体替换 self.buttons_config，
          正在遍历的列表、以及 holding_btn_* 都还指着旧对象，
          当场换掉的话松手时可能把别的按钮的键放掉（键卡住）。
          after(0) 排到事件队列末尾，等这一帧干净跑完再动手。
        """
        try:
            self.root.after(0, lambda: self.switch_config_via(btn, action))
        except Exception:
            logging.exception("切换配置排队失败")

    def apply_config_file(self, filepath, keep_btn=None, place_at=None, data=None):
        """载入一份配置，并让 keep_btn（发起切换的那块按钮）留在该在的位置。

        为什么不直接复用 import_config：那个函数会把整份按钮列表换掉，
        发起切换的按钮自己也被删掉了 —— 换完就再也切不回来。
        这里把它从旧列表里"拎出来"，再把新配置里同一个 sid 的那份剔掉，
        最后放回去：尺寸、绑定一个都不变。

        place_at: 用户在设置页为「这份配置」指定的位置 {'x','y'}。
          - 给了：切过去就把按钮摆到那儿（每份配置各有一个位置）
          - 没给（老配置 / 用户点了"不指定"）：沿用原位，再按需要撑大窗口

        data: 已经读好的配置内容（切换时由 switch_config_via 传进来，
          可能是磁盘上的，也可能是按钮里的缓存）。不传就自己去读文件。
        """
        # ★ 换掉之前先把「当前这套」写回它自己的 json —— 在 A 里改的布局不能因为切到 B 就丢。
        #   switch_config_via 已经先存过一次，这里再存一次内容相同，幂等；
        #   直接调用本函数（不经过 switch_config_via）时也靠这一行兜住。
        self._save_current_to_source()
        if data is None:
            try:
                with open(filepath, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                if not isinstance(data, dict):
                    raise ValueError("文件内容不是一个配置对象")
            except Exception as e:
                logging.error(f"切换配置失败: {e}")
                if self.current_mode == 'main':
                    messagebox.showerror("切换失败", f"读不了这份配置：\n{filepath}\n\n{e}")
                return False
        if not isinstance(data, dict):
            logging.error(f"切换配置失败: 内容不是配置对象 {filepath}")
            return False
        # 顺手把这份内容记进按钮的缓存：以后文件不在了也切得过去
        if keep_btn is not None:
            self._remember_cfg_data(keep_btn, filepath, data)

        # 1) 旧按钮的按住状态全部放掉：下标马上要失效
        self._release_all_holds()
        self._stop_all_click_loops()
        self._full_reset_glory_joystick()
        self.holding_btn_left = None
        self.holding_btn_right = None
        self.holding_btn_middle = None

        # 2) 几何 / 透明度（和导入配置一套规则，坏值一律忽略）
        if isinstance(data.get('geometry'), str):
            try:
                wh = data['geometry'].split('+')[0].split('x')
                gw, gh = int(wh[0]), int(wh[1])
                if 200 <= gw <= 20000 and 200 <= gh <= 20000:
                    self.root.geometry(data['geometry'])
                    self.saved_geometry = data['geometry']
            except Exception:
                pass
        t = data.get('transparency')
        if isinstance(t, (int, float)) and not isinstance(t, bool):
            self.transparency = max(0.1, min(0.9, float(t)))

        # 3) 按钮列表
        raw = data.get('buttons')
        new_btns = []
        if isinstance(raw, list):
            new_btns = [sanitize_button(dict(b)) for b in raw
                        if isinstance(b, dict) and not b.get('deleted')]
        # ★ 所有「切换配置」按钮都要活下来，并且各自摆到"本配置对应的位置"。
        #   只保发起者的话：A 里放了两块（一块切 B、一块切 C），切到 B 之后
        #   第二块就没了 —— 用户再也切不回去。它们本质是遥控器，应该常驻。
        old_switches = [b for b in self.buttons_config
                        if b.get('role') == 'config_switch' and not b.get('deleted')]
        if keep_btn is not None and not any(b is keep_btn for b in old_switches):
            old_switches.append(keep_btn)
        keep_sids = {b.get('sid') for b in old_switches if b.get('sid')}
        if keep_sids:
            # 目标配置里若带着同一块按钮（同 sid，导出时写进去的），剔掉副本
            new_btns = [b for b in new_btns
                        if not (b.get('role') == 'config_switch'
                                and b.get('sid') in keep_sids)]
        for b in old_switches:
            b['deleted'] = False
        new_btns.extend(old_switches)
        self.buttons_config = new_btns

        # 4) 应用到"这份配置专属的位置"
        #    用户预先为每份配置指定过落点，就照那个落点摆 —— 这是常规路径：
        #    各配置的窗口大小和布局本来就不同，位置就该跟着配置走。
        placed = 0
        for b in old_switches:
            if b is keep_btn and isinstance(place_at, dict):
                p = place_at
            else:
                p = self.switch_pos_of(b, filepath)
            if isinstance(p, dict):
                try:
                    b['x'] = max(0, int(p['x']))
                    b['y'] = max(0, int(p['y']))
                    # 尺寸也按这份配置的预设走（没存就保持按钮自己的尺寸）
                    if p.get('w') and p.get('h'):
                        b['w'] = max(20, int(p['w']))
                        b['h'] = max(20, int(p['h']))
                    placed += 1
                    logging.info(f"切换配置：{b.get('name')} 按预设定位到 "
                                 f"({b['x']}, {b['y']}) {b['w']}×{b['h']}")
                except (TypeError, ValueError, KeyError):
                    logging.warning(f"切换配置：位置值不合法 {p}")
        if placed:
            logging.info(f"切换配置：{placed} 块切换按钮按各自预设定位")

        # 5) 兜底：没指定位置（老配置），或指定的位置仍然超出窗口时，
        #    保证按钮看得见 —— 装不下就撑大窗口，绝不悄悄挪按钮。
        self.root.update_idletasks()
        if old_switches:
            self._grow_window_for(*old_switches)

        self.update_geo_cache()
        self.redraw_all_buttons()       # 运行态里它自己会顺带同步命中层
        if self.current_mode == 'main':
            self.setup_ui()
        elif self.current_mode == 'run':
            try:
                self.root.attributes("-alpha", self.run_alpha())
            except Exception:
                pass
        # 主 config.json 平时只当"运行态快照"用；但如果用户把它本身绑成了某份配置
        # （切换按钮的某个动作指向 config.json），那它就是一份正经配置，
        # 切换后不能拿新内容把它覆盖掉 —— 否则那份配置又被重置了。
        if self._cfg_path_bound(CONFIG_FILE):
            logging.info("主配置被切换按钮绑定，切换后不覆盖它")
        else:
            self.save_config()
        self.current_cfg_path = filepath
        return True

    def _grow_window_for(self, *btns):
        """保证这些按钮完整落在窗口里：不够大就把窗口撑大，按钮位置一律不动。

        为什么必须撑窗口：
          切换配置会连窗口尺寸一起换成目标配置的。目标配置要是比按钮所在的位置小，
          这块按钮就跑到窗口外面去了 —— 画布外的东西既画不出来也点不到，
          结果就是"切过去之后再也切不回来"（等于把自己锁死在那一套配置里）。
          这里是撑大窗口而不是把按钮挪进来：按钮位置是用户的肌肉记忆，不能动；
          多出来的那一条在运行态是色键透明的，肉眼完全看不出来。

        支持多个按钮（多块切换按钮同时常驻时，要按它们的并集算需求尺寸）。

        屏幕都装不下时才退一步：窗口封顶到屏幕边缘，再把按钮夹回窗口
          （否则它跑到屏幕外，撑多大窗口都没用）。
        """
        try:
            btns = [b for b in btns if isinstance(b, dict)]
            if not btns:
                return
            W = self.root.winfo_width()
            H = self.root.winfo_height()
            if W <= 100 or H <= 100:
                return
            need_w, need_h = W, H
            for b in btns:
                need_w = max(need_w, int(b['x']) + int(b['w']))
                need_h = max(need_h, int(b['y']) + int(b['h']))
            if need_w == W and need_h == H:
                return
            x, y = self.root.winfo_x(), self.root.winfo_y()
            sw = user32.GetSystemMetrics(0) or self.root.winfo_screenwidth()
            sh = user32.GetSystemMetrics(1) or self.root.winfo_screenheight()
            new_w = int(min(need_w, max(200, sw - max(0, x))))
            new_h = int(min(need_h, max(200, sh - max(0, y))))
            if new_w != W or new_h != H:
                if x >= 0 and y >= 0:
                    self.root.geometry("%dx%d+%d+%d" % (new_w, new_h, x, y))
                else:
                    # 坐标是负的（副屏在主屏左边/上面）时不能拼 "+-1920"，
                    # 那样 Tk 会当成"距右边缘 1920"。省掉位置，让 Tk 保留原位置。
                    self.root.geometry("%dx%d" % (new_w, new_h))
                self.root.update_idletasks()
                try:
                    self.saved_geometry = self.root.geometry()
                except Exception:
                    pass
                W, H = self.root.winfo_width(), self.root.winfo_height()
            # 屏幕都装不下（按钮本身就落在屏幕外）：只能把它夹回来，否则永远点不到
            for b in btns:
                if int(b['x']) + int(b['w']) > W:
                    b['x'] = int(max(0, W - int(b['w'])))
                if int(b['y']) + int(b['h']) > H:
                    b['y'] = int(max(0, H - int(b['h'])))
        except Exception:
            logging.exception("撑大窗口失败")

    def apply_dark_titlebar(self, window=None):
        """把系统标题栏刷成深色（Win10 1809+）。

        深色界面配一条浅色标题栏非常割裂，而 Tk 没有 API 能改标题栏配色，
        只能问 DWM 要「沉浸式深色模式」。属性号 20 是新版，19 是 1809 的旧编号，
        哪个成功用哪个；都失败就静默放弃（老系统上只是标题栏浅色，不影响使用）。
        弹窗也要调，否则主窗口深、弹窗白，更难看。
        """
        win = window or self.root
        if not win.winfo_ismapped():
            # 窗口还没映射时 GetParent 拿不到外框句柄，刷了也不生效；
            # 等一拍（窗口出来之后）再刷。
            try:
                win.after(60, lambda w=win: self.apply_dark_titlebar(w))
            except Exception:
                pass
            return
        try:
            hwnd = ctypes.windll.user32.GetParent(win.winfo_id())
            if not hwnd:
                hwnd = win.winfo_id()
            dark = ctypes.c_int(1)
            for attr in (20, 19):
                r = ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    ctypes.c_void_p(hwnd), ctypes.c_int(attr),
                    ctypes.byref(dark), ctypes.sizeof(dark))
                if r == 0:
                    break
        except Exception:
            pass

    # ================= Win32 扩展样式 =================
    GWL_EXSTYLE = -20
    WS_EX_LAYERED = 0x00080000
    WS_EX_TRANSPARENT = 0x00000020
    WS_EX_NOACTIVATE = 0x08000000
    WS_EX_TOOLWINDOW = 0x00000080

    def _top_hwnd(self, window):
        """取 window 对应的**真正顶层** HWND。

        ★ 为什么不能用 GetParent（上一版就是栽在这里）：
          - Tk 的 Toplevel 有两层 HWND：外层 wrapper（真正承载窗口、决定焦点和
            Z 序的那个）和内层 winfo_id()。两者不是同一个窗口。
          - Toplevel 刚创建、还没映射时 GetParent() 直接返回 0，旧代码就回退到
            winfo_id()，于是 WS_EX_NOACTIVATE 被设到了**内层子窗口**上 —— 等于没设。
            命中层因此一创建就把前台从游戏那里抢走（"点一下游戏就卡死"）。
          - GetAncestor(GA_ROOT) 不管窗口有没有映射，都返回真正的顶层。
        """
        wid = window.winfo_id()
        hwnd = 0
        try:
            hwnd = user32.GetAncestor(ctypes.c_void_p(wid), 2) or 0    # GA_ROOT = 2
        except Exception:
            hwnd = 0
        if not hwnd:
            try:
                hwnd = int(window.wm_frame(), 16) or 0                 # wm_frame 是 "0x..." 字符串
            except Exception:
                hwnd = 0
        return int(hwnd) if hwnd else wid

    @staticmethod
    def _sgn32(v):
        """32 位样式值转成 ctypes c_long 能接受的有符号数（否则溢出报错）。"""
        v &= 0xFFFFFFFF
        return v - 0x100000000 if v >= 0x80000000 else v

    def get_ex_style(self, window_or_hwnd):
        try:
            hwnd = (window_or_hwnd if isinstance(window_or_hwnd, int)
                    else self._top_hwnd(window_or_hwnd))
            return int(user32.GetWindowLongW(ctypes.c_void_p(hwnd), self.GWL_EXSTYLE)) & 0xFFFFFFFF
        except Exception:
            return 0

    def set_window_style(self, window, style_type):
        try:
            hwnd = self._top_hwnd(window)
            old_style = self.get_ex_style(hwnd)
            new_style = old_style
            if style_type == 'normal':
                new_style = (old_style & ~self.WS_EX_NOACTIVATE
                             & ~self.WS_EX_TRANSPARENT & ~self.WS_EX_TOOLWINDOW)
            elif style_type == 'no_focus':
                # 不激活 + 不穿透：鼠标能落在本窗口上，但点击不会把它/别的东西激活
                new_style = ((old_style | self.WS_EX_LAYERED | self.WS_EX_NOACTIVATE)
                             & ~self.WS_EX_TRANSPARENT)
            elif style_type == 'no_focus_tool':
                # 命中层用：在 no_focus 基础上再加 TOOLWINDOW，
                # 让它不占任务栏、不进 Alt+Tab，进一步降低"抢焦点"的可能
                new_style = ((old_style | self.WS_EX_LAYERED | self.WS_EX_NOACTIVATE
                              | self.WS_EX_TOOLWINDOW) & ~self.WS_EX_TRANSPARENT)
            elif style_type == 'click_through':
                new_style = (old_style | self.WS_EX_LAYERED
                             | self.WS_EX_TRANSPARENT | self.WS_EX_NOACTIVATE)
            if new_style != old_style:
                user32.SetWindowLongW(ctypes.c_void_p(hwnd), self.GWL_EXSTYLE,
                                      self._sgn32(new_style))
            return hwnd
        except Exception:
            logging.exception("设置窗口样式失败 style=%s", style_type)
            return 0

    def draw_joystick_gradient(self, btn_data, index):
        cx, cy, r = btn_data['x'], btn_data['y'], btn_data['r']
        light_color = GRAD_LIGHT
        dark_color  = GRAD_DARK
        total_circles = 20
        ovals = []
        for i in range(total_circles - 1, -1, -1):
            t = i / (total_circles - 1)
            force = min(1.0, t / 0.75)
            r_col = int(light_color[0] + (dark_color[0] - light_color[0]) * force)
            g_col = int(light_color[1] + (dark_color[1] - light_color[1]) * force)
            b_col = int(light_color[2] + (dark_color[2] - light_color[2]) * force)
            fill_color = f'#{r_col:02x}{g_col:02x}{b_col:02x}'
            radius = t * r
            oval = self.canvas.create_oval(cx - radius, cy - radius,
                                           cx + radius, cy + radius,
                                           fill=fill_color, outline='',
                                           tags=(f'gradient_{index}',))
            ovals.append(oval)
        btn_data['gradient_ids'] = ovals

    def square_cap_half(self, btn_data):
        """方形摇杆帽的半边长（随按钮大小走，夹在 4~28 像素）。"""
        half = min(btn_data['w'], btn_data['h']) / 2.0
        return max(4, min(28, int(half * 0.22)))

    def draw_square_stick_gradient(self, btn_data, index):
        """方形摇杆的底板：同心方形渐变 + 十字刻度线 + 四角标记。

        四角标记是刻意画的：方形摇杆的四个角可以同时拉满（横竖互不牵制），
        和圆形摇杆"斜着推两轴都只有 0.707"是两种手感，角上的小方块就是在提示这件事。
        """
        x, y, w, h = btn_data['x'], btn_data['y'], btn_data['w'], btn_data['h']
        light_color = GRAD_LIGHT
        dark_color = GRAD_DARK
        total = 20
        tag = f'sqgradient_{index}'
        ids = []
        cx, cy = x + w / 2.0, y + h / 2.0
        for i in range(total - 1, -1, -1):
            t = i / (total - 1)
            force = min(1.0, t / 0.75)
            r_col = int(light_color[0] + (dark_color[0] - light_color[0]) * force)
            g_col = int(light_color[1] + (dark_color[1] - light_color[1]) * force)
            b_col = int(light_color[2] + (dark_color[2] - light_color[2]) * force)
            fill_color = f'#{r_col:02x}{g_col:02x}{b_col:02x}'
            hw = t * w / 2.0
            hh = t * h / 2.0
            ids.append(self.canvas.create_rectangle(cx - hw, cy - hh, cx + hw, cy + hh,
                                                    fill=fill_color, outline='',
                                                    tags=(tag,)))
        # 十字刻度线：把底板分成四个象限，一眼看出横轴管左右、纵轴管上下
        line_color = '#565C6C'
        ids.append(self.canvas.create_line(x + 6, cy, x + w - 6, cy,
                                           fill=line_color, width=1, tags=(tag,)))
        ids.append(self.canvas.create_line(cx, y + 6, cx, y + h - 6,
                                           fill=line_color, width=1, tags=(tag,)))
        # 四角标记
        m = max(4, int(min(w, h) * 0.07))
        pad = 5
        for px, py in ((x + pad, y + pad),
                       (x + w - pad - m, y + pad),
                       (x + pad, y + h - pad - m),
                       (x + w - pad - m, y + h - pad - m)):
            ids.append(self.canvas.create_rectangle(px, py, px + m, py + m,
                                                    fill=COLOR_ACCENT, outline='',
                                                    tags=(tag,)))
        btn_data['gradient_ids'] = ids

    def _update_square_cap(self, btn, rel_x, rel_y):
        """运行态：把方形摇杆帽挪到指针位置（夹在底板范围内）。"""
        cap = btn.get('stick_cap_id')
        if not cap:
            return
        try:
            x, y, w, h = btn['x'], btn['y'], btn['w'], btn['h']
            ch = self.square_cap_half(btn)
            cx = max(x + ch, min(x + w - ch, rel_x))
            cy = max(y + ch, min(y + h - ch, rel_y))
            self.canvas.coords(cap, cx - ch, cy - ch, cx + ch, cy + ch)
        except Exception:
            logging.exception("方形摇杆帽更新失败")

    def redraw_all_buttons(self):
        # 重画会重排 buttons_config 的下标，旧的选中集合可能指到别的按钮上，先清掉
        self.clear_selection()
        self._clear_toggles()      # 切换按下还压着的键先放掉，不然重绘后没人知道它按着
        self.canvas.delete("all")
        self.cursor_initialized = False
        self._full_reset_glory_joystick()
        if self.is_hidden:
            self.draw_floating_ball()
            return
        valid_buttons = []
        for idx, btn in enumerate(self.buttons_config):
            if btn.get('deleted'):
                continue
            sanitize_button(btn)
            self.create_button_visual(btn, len(valid_buttons))
            valid_buttons.append(btn)
        self.buttons_config = valid_buttons
        if self.current_mode == 'run':
            self.draw_control_ui()
            self.canvas.tag_raise("exit_btn_ui")
            self.canvas.tag_raise("hide_btn_ui")
            self._sync_hit_layer()         # 按钮集合变了，命中范围跟着更新

    def draw_system_btn(self, x, y, text, tag_name):
        """左上角的「退出 / 隐藏」。改成胶囊 + 极细描边，退出用系统红文字区分。"""
        w, h = 80, 35
        danger = 'exit' in tag_name
        points = self.get_rounded_points(x, y, w, h, h / 2.0, 10)
        self.canvas.create_polygon(points, fill=COLOR_SYS_BG,
                                   outline=COLOR_SYS_BORDER, width=1, tags=tag_name)
        self.canvas.create_text(x + w / 2, y + h / 2, text=text,
                                fill=COLOR_DANGER if danger else COLOR_SYS_TEXT,
                                font=(UI_FONT, UI_FONT_SM), tags=tag_name)

    def draw_control_ui(self):
        self.draw_system_btn(10, 10, "退出(F12)", "exit_btn_ui")
        self.draw_system_btn(100, 10, "隐藏[-]", "hide_btn_ui")

    def body_fill(self, btn):
        """按钮本体的填充色。

        ★ 运行模式 = 真镂空：填 COLOR_KEY，交给窗口的 -transparentcolor 抠掉。
          抠掉之后：游戏画面从这里原样透出来，而且**不受窗口 alpha 影响**
          （色键像素永远是全透明），所以"透明度滑块只作用于边框和文字"是天然成立的：
          边框和文字是真实像素，跟着 -alpha 走；中间是空的，永远是 100% 透。
        代价：抠掉的像素 Windows 不做命中测试，鼠标会穿透到游戏 ——
          这就需要下面的「隐形命中层」在前面接住（_ensure_hit_layer）。
          万一命中层建不起来（hit_layer_failed），退回兜底实底 COLOR_RUN_FILL，
          视觉上几乎看不出差别，但至少"看得见就点得到"。
        圆形摇杆返回 '' —— 中间那圈渐变色盘是刻度，本来就不透明，不能抠。
        """
        if btn.get('shape') in ('circle', SQUARE_STICK_SHAPE):
            return ''                       # 摇杆：中间是渐变刻度盘，不填底色
        if self.current_mode == 'run':
            if self.hit_layer_failed:
                return COLOR_RUN_FILL       # 兜底：命中层没建成，只好用"看不见的实底"
            return COLOR_KEY                # 真镂空（被 -transparentcolor 抠掉）
        if btn.get('shape') == 'glory_joystick':
            return COLOR_GLORY_BG
        return COLOR_BTN_BG

    # ---------- 运行模式的「隐形命中层」 ----------
    # 按钮中间要真正镂空，就只能用色键把那些像素抠成透明；而 Windows 对被抠掉的像素
    # 不做命中测试 —— 点在按钮中间的鼠标移动/滚轮/点击会直接穿透到下面的游戏，
    # 悬停还会失去事件驱动（只能等 50ms 心跳）。
    # 解决办法（HKB 同款）：另开一个 alpha=2/255 的窗口贴在主浮层正下方。肉眼看不见，
    # 但 alpha>0 就能命中；再用 SetWindowRgn 把它的可交互范围限制在按钮矩形并集里，
    # 按钮之间的空隙照旧穿透，行为和以前完全一致。

    def _ensure_hit_layer(self):
        """进运行模式时准备命中层（重复调用安全）。"""
        if not HIT_LAYER_ENABLED or self.current_mode != 'run' or self.is_hidden:
            # 编辑模式 / 悬浮球：不需要也不该有这一层（它虽然看不见，但会吃鼠标）
            if self.hit_layer is not None:
                self._destroy_hit_layer()
            return
        # 已有且还活着就只做同步，别重复建（重复建会多出一层看不见的窗口）
        if self.hit_layer is not None:
            try:
                if self.hit_layer.winfo_exists():
                    self._sync_hit_layer()
                    return
            except Exception:
                pass
            self._destroy_hit_layer()
        try:
            lay = tk.Toplevel(self.root)
            # ★ 先 withdraw 再配：Tk 创建 Toplevel 的瞬间就会把窗口显示出来，
            #   而那一刻 NOACTIVATE 还没设上 —— 这一瞬就是"抢一次前台"。
            #   藏起来 → 设好样式 → 再显形，就不会有这一下。
            lay.withdraw()
            lay.overrideredirect(True)
            lay.configure(bg='#000000')
            # 2/255：肉眼完全看不见，但 alpha>0 才参与命中测试（0 会被跳过）
            lay.wm_attributes('-alpha', 0.008)
            cv = tk.Canvas(lay, width=1, height=1, bg='#000000',
                           highlightthickness=0, bd=0)
            cv.pack(fill=tk.BOTH, expand=True)
            cv.bind("<Motion>", self._on_motion)
            cv.bind("<Enter>", self._on_mouse_enter_leave)
            cv.bind("<Leave>", self._on_mouse_enter_leave)
            for ev in ("<Button-1>", "<ButtonRelease-1>",
                       "<Button-2>", "<ButtonRelease-2>",
                       "<Button-3>", "<ButtonRelease-3>"):
                cv.bind(ev, self._on_mouse_event)
            # 滚轮不用绑：主窗口用的 bind_all，同进程的这层也一并收到
            self.hit_layer = lay
            self._hit_style_ok = False
            self._harden_hit_layer()          # ① 显形前先设 NOACTIVATE + TOOLWINDOW
            lay.geometry(self.root.geometry())
            lay.wm_attributes('-topmost', True)
            lay.deiconify()
            lay.update_idletasks()
            self._harden_hit_layer()          # ② 显形后复查（wrapper 句柄这时才确定）
            self.hit_layer_failed = False
            self._sync_hit_layer()
            # 成功路径不在这里重画：调用方（to_run / to_show）紧接着就会画，
            # 由它们统一按"真镂空"渲染（此时 hit_layer_failed 已归零）。
        except Exception:
            logging.exception("命中层创建失败，退回实底按钮")
            self._destroy_hit_layer()
            self.hit_layer_failed = True
            self.redraw_all_buttons()

    def _harden_hit_layer(self):
        """给命中层设上 NOACTIVATE / TOOLWINDOW，并记录是否真的设成功。"""
        lay = self.hit_layer
        if lay is None:
            return False
        try:
            hwnd = self.set_window_style(lay, 'no_focus_tool')
            ex = self.get_ex_style(hwnd)
            self._hit_style_ok = bool(ex & self.WS_EX_NOACTIVATE)
            if not self._hit_style_ok:
                logging.warning("命中层 NOACTIVATE 未生效 hwnd=%s EX=0x%X", hwnd, ex)
            return self._hit_style_ok
        except Exception:
            logging.exception("命中层样式加固失败")
            self._hit_style_ok = False
            return False

    def _sync_hit_layer(self):
        """让命中层和主浮层完全同框，并按当前按钮刷新可交互范围。"""
        lay = self.hit_layer
        if lay is None:
            return
        if self.current_mode != 'run' or self.is_hidden:
            return
        try:
            geo = self.root.geometry()
            if lay.geometry() != geo:
                lay.geometry(geo)
            if not getattr(self, '_hit_style_ok', False):
                # 样式还没设上（比如创建时窗口未映射拿不到 wrapper 句柄），补一次
                self._harden_hit_layer()
            self._zstack_hit_below_main()
            sig = self._hit_region_sig()
            if sig != getattr(self, '_hit_sig', None):
                self._apply_hit_region()
                self._hit_sig = sig
        except Exception:
            logging.exception("命中层同步失败")

    def _zstack_hit_below_main(self):
        """把命中层精确放到主浮层**正下方**。

        两个窗口都在 topmost 带里：主浮层每帧 lift() 会把自己抬到带内最顶上，
        命中层紧跟其后。于是在按钮中间被"抠掉"的像素上点下去，落点正好是命中层
        —— 既不会被游戏吃掉，也不会盖住主窗口的边框和文字。
        """
        lay = self.hit_layer
        if lay is None:
            return
        try:
            main = self._top_hwnd(self.root)
            hit = self._top_hwnd(lay)
            if not main or not hit:
                return
            SWP_NOSIZE = 0x0001
            SWP_NOMOVE = 0x0002
            SWP_NOACTIVATE = 0x0010
            flags = SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE
            user32.SetWindowPos(ctypes.c_void_p(hit), ctypes.c_void_p(-1),
                                0, 0, 0, 0, flags)          # HWND_TOPMOST：确保在 topmost 带
            user32.SetWindowPos(ctypes.c_void_p(hit), ctypes.c_void_p(main),
                                0, 0, 0, 0, flags)          # 紧贴主窗口下面
        except Exception:
            pass

    def _hit_region_sig(self):
        out = []
        for b in self.buttons_config:
            if b.get('deleted'):
                continue
            if b.get('shape') == 'circle':
                r = b.get('r', b['w'] // 2)
                out.append((b['x'] - r, b['y'] - r, b['x'] + r, b['y'] + r))
            else:
                out.append((b['x'], b['y'], b['x'] + b['w'], b['y'] + b['h']))
        return (self.root.winfo_width(), self.root.winfo_height(), tuple(out))

    def _apply_hit_region(self):
        """把命中层的可交互范围限制成「所有按钮矩形的并集」。"""
        lay = self.hit_layer
        if lay is None:
            return
        try:
            # ★ 必须用真正的顶层句柄：区域设在子窗口上等于没设，
            #   整个副窗口就都能点，按钮之间的空隙会被它挡住（体感"点哪都没反应"）
            hwnd = self._top_hwnd(lay)
            rgn = gdi32.CreateRectRgn(0, 0, 0, 0)
            empty = True
            for b in self.buttons_config:
                if b.get('deleted'):
                    continue
                if b.get('shape') == 'circle':
                    r = int(b.get('r', b['w'] // 2))
                    sub = gdi32.CreateRectRgn(int(b['x'] - r), int(b['y'] - r),
                                              int(b['x'] + r), int(b['y'] + r))
                else:
                    sub = gdi32.CreateRectRgn(int(b['x']), int(b['y']),
                                              int(b['x'] + b['w']), int(b['y'] + b['h']))
                gdi32.CombineRgn(rgn, rgn, sub, 2)      # RGN_OR
                gdi32.DeleteObject(sub)
                empty = False
            if empty:
                gdi32.DeleteObject(rgn)
                self._destroy_hit_layer()
                return
            user32.SetWindowRgn(ctypes.c_void_p(hwnd), rgn, True)   # 成功后区域归系统管，不要再 DeleteObject
        except Exception:
            logging.exception("命中层区域设置失败")

    def _destroy_hit_layer(self):
        lay = self.hit_layer
        self.hit_layer = None
        self._hit_sig = None
        self._hit_style_ok = False
        if lay is not None:
            try:
                lay.destroy()
            except Exception:
                pass

    def draw_floating_ball(self):
        """悬浮球。原来是六边形，硬邦邦的；改成圆底 + 细环 + 强调色圆心。
        ★ 不在这里绑 <Button-1>/<B1-Motion>/<ButtonRelease-1>：
          隐藏态的点击/拖动统一由心跳 _process_hidden_mode 按真实鼠标状态处理，
          以前 canvas item 绑定 + 心跳两套各拖各的，状态位互相踩（见 _process_hidden_mode）。"""
        cx, cy = 40, 40
        r = 25
        self.canvas.create_oval(cx - r, cy - r, cx + r, cy + r,
                                fill=COLOR_CARD, outline=COLOR_BALL_RING,
                                width=1, tags="float_ball")
        self.canvas.create_oval(cx - 9, cy - 9, cx + 9, cy + 9,
                                fill=COLOR_BALL_CORE, outline="", tags="float_ball")
        self.canvas.create_text(cx, cy + 32, text="展开", fill=COLOR_TEXT_DIM,
                                font=(UI_FONT, UI_FONT_SM), tags="float_ball")

    def get_rounded_points(self, x, y, w, h, radius=None, steps=6):
        """圆角矩形顶点。包围盒严格等于 x/y/w/h，所以拖动、缩放、命中判定都不受影响。"""
        return rounded_rect_points(x, y, w, h, radius, steps)

    def get_chamfered_points(self, x, y, w, h, cut=10):
        """旧名字保留（原来画的是斜切角，土）。现在统一返回圆角，cut 当半径用。"""
        return rounded_rect_points(x, y, w, h, cut)

    def create_button_visual(self, btn_data, index):
        tags_poly = f"btn_poly_{index}"
        tags_text = f"btn_text_{index}"
        tags_resize = f"btn_resize_{index}"
        if 'active_hover' not in btn_data:
            btn_data['active_hover'] = False
        btn_data['last_visual_state'] = 'init'

        # 编辑态用 1px 极细描边 + 淡灰（靠底色分层，不用彩色框）；
        # 运行态压在游戏画面上，2px 且用红色（触发时会被状态机改成蓝色）。
        ow = 2 if self.current_mode == 'run' else 1
        base_stroke = COLOR_RUN_STROKE if self.current_mode == 'run' else COLOR_BTN_BORDER
        font = (UI_FONT, btn_data.get('font_size') or UI_FONT_LG)

        if btn_data.get('shape') == 'glory_joystick':
            x, y, w, h = btn_data['x'], btn_data['y'], btn_data['w'], btn_data['h']
            points = self.get_rounded_points(x, y, w, h)
            poly = self.canvas.create_polygon(points, fill=self.body_fill(btn_data),
                                              outline=COLOR_GLORY_BORDER, width=ow,
                                              tags=tags_poly)
            text = self.canvas.create_text(x + w/2, y + h/2 - 25, text=btn_data['name'],
                                           font=font, fill=COLOR_TEXT,
                                           tags=tags_text)
            resize_size = 12
            rx, ry = x + w, y + h
            resize_tri = self.canvas.create_polygon(rx, ry, rx - resize_size, ry,
                                                    rx, ry - resize_size,
                                                    fill=COLOR_ACCENT, outline='',
                                                    tags=tags_resize)
            btn_data['id_poly'] = poly
            btn_data['id_text'] = text
            btn_data['id_resize'] = resize_tri
            btn_data['glory_ring_ids'] = []
            btn_data['glory_dot_id'] = None
        elif btn_data.get('shape') == 'circle':
            cx, cy = btn_data['x'], btn_data['y']
            r = btn_data.get('r', btn_data['w'] // 2)
            self.draw_joystick_gradient(btn_data, index)
            poly = self.canvas.create_oval(cx - r, cy - r, cx + r, cy + r,
                                           fill='', outline=base_stroke,
                                           width=ow, tags=tags_poly)
            # 圆盘中心是浅色渐变，白字会糊；改成深色字，顺带像「带标签的旋钮」
            text = self.canvas.create_text(cx, cy, text=btn_data['name'],
                                           font=font, fill=COLOR_KNOB_TEXT,
                                           tags=tags_text)
            resize_size = 12
            rx, ry = cx + r, cy + r
            resize_tri = self.canvas.create_rectangle(rx - resize_size, ry - resize_size,
                                                      rx, ry, fill=COLOR_ACCENT,
                                                      outline='', tags=tags_resize)
            self.canvas.tag_lower(f'gradient_{index}')
            btn_data['id_poly'] = poly
            btn_data['id_text'] = text
            btn_data['id_resize'] = resize_tri
        elif btn_data.get('shape') == SQUARE_STICK_SHAPE:
            x, y, w, h = btn_data['x'], btn_data['y'], btn_data['w'], btn_data['h']
            self.draw_square_stick_gradient(btn_data, index)
            points = self.get_rounded_points(x, y, w, h)
            poly = self.canvas.create_polygon(points, fill='', outline=base_stroke,
                                              width=ow, tags=tags_poly)
            # 文字压在底板下沿（那一圈是渐变的暗部），所以用浅色字
            text = self.canvas.create_text(x + w / 2, y + h - 14,
                                           text=btn_data['name'], font=font,
                                           fill=COLOR_TEXT, tags=tags_text)
            ch = self.square_cap_half(btn_data)
            cap = self.canvas.create_rectangle(x + w / 2 - ch, y + h / 2 - ch,
                                               x + w / 2 + ch, y + h / 2 + ch,
                                               fill=COLOR_ACCENT, outline='white',
                                               width=1, tags=f'btn_cap_{index}')
            resize_size = 12
            rx, ry = x + w, y + h
            resize_tri = self.canvas.create_rectangle(rx - resize_size, ry - resize_size,
                                                      rx, ry, fill=COLOR_ACCENT,
                                                      outline='', tags=tags_resize)
            self.canvas.tag_lower(f'sqgradient_{index}')
            self.canvas.tag_raise(cap)
            btn_data['id_poly'] = poly
            btn_data['id_text'] = text
            btn_data['id_resize'] = resize_tri
            btn_data['stick_cap_id'] = cap
        else:
            points = self.get_rounded_points(btn_data['x'], btn_data['y'],
                                             btn_data['w'], btn_data['h'])
            poly = self.canvas.create_polygon(points, fill=self.body_fill(btn_data),
                                              outline=base_stroke, width=ow,
                                              tags=tags_poly)
            text = self.canvas.create_text(btn_data['x'] + btn_data['w'] / 2,
                                           btn_data['y'] + btn_data['h'] / 2,
                                           text=btn_data['name'],
                                           font=font, fill=COLOR_TEXT,
                                           tags=tags_text)
            resize_size = 12
            rx, ry = btn_data['x'] + btn_data['w'], btn_data['y'] + btn_data['h']
            resize_tri = self.canvas.create_polygon(rx, ry, rx - resize_size, ry,
                                                    rx, ry - resize_size,
                                                    fill=COLOR_ACCENT, outline='',
                                                    tags=tags_resize)
            btn_data['id_poly'] = poly
            btn_data['id_text'] = text
            btn_data['id_resize'] = resize_tri

        # ★ 运行模式：按钮没有底色了，文字直接压在游戏画面上。
        #   用上下左右 4 个 1px 的深色副本拼一圈「描边」——比单方向的投影干净，
        #   不会出现偏一个像素的重影；亮底暗底都读得出来。
        #   同时把编辑用的缩放手柄藏起来（只留边缘和文字）。
        if self.current_mode == 'run':
            tx, ty = self.canvas.coords(text)
            for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                halo = self.canvas.create_text(tx + dx, ty + dy, text=btn_data['name'],
                                               font=font, fill=COLOR_RUN_HALO,
                                               tags=tags_text + "_sh")
                self.canvas.tag_lower(halo, text)
            self.canvas.itemconfigure(resize_tri, state='hidden')

        if self.current_mode == 'main':
            for tag in [tags_poly, tags_text]:
                self.canvas.tag_bind(tag, "<Button-1>", lambda e, idx=index: self.on_drag_press(e, idx))
                self.canvas.tag_bind(tag, "<B1-Motion>", lambda e, idx=index: self.on_drag(e, idx))
                self.canvas.tag_bind(tag, "<Double-Button-1>", lambda e, idx=index: self.edit_btn(idx))
            self.canvas.tag_bind(tags_resize, "<B1-Motion>", lambda e, idx=index: self.on_resize(e, idx))
            self.canvas.tag_bind(tags_resize, "<Button-1>",
                                 lambda e, idx=index: self.on_resize_press(e, idx))
            # 方形摇杆帽压在底板正中：不给它绑事件的话，点在帽上就既拖不动也框选不了
            if btn_data.get('stick_cap_id'):
                cap_tag = f"btn_cap_{index}"
                self.canvas.tag_bind(cap_tag, "<Button-1>",
                                     lambda e, idx=index: self.on_drag_press(e, idx))
                self.canvas.tag_bind(cap_tag, "<B1-Motion>",
                                     lambda e, idx=index: self.on_drag(e, idx))
                self.canvas.tag_bind(cap_tag, "<Double-Button-1>",
                                     lambda e, idx=index: self.edit_btn(idx))

    def update_cursor_visuals(self, x, y):
        # 用系统指针时不画自制光标，避免出现两个指针
        if SHOW_SYSTEM_CURSOR:
            if self.cursor_initialized:
                self.canvas.delete("v_cursor")
                self.cursor_initialized = False
            return
        if not self.cursor_initialized:
            self.canvas.create_polygon(0, 0, 0, 0, fill=COLOR_BG,
                                       outline=COLOR_ACCENT, width=3,
                                       tags=("v_cursor", "v_cursor_body"), smooth=False)
            self.canvas.create_oval(0, 0, 0, 0, fill=COLOR_ACCENT,
                                    outline=COLOR_TEXT, width=1,
                                    tags=("v_cursor", "v_cursor_core"))
            self.cursor_initialized = True
            self.canvas.tag_raise("v_cursor")
        arrow_points = [x, y, x + 16, y + 16, x + 12, y + 28,
                        x, y + 20, x - 12, y + 28, x - 16, y + 16]
        self.canvas.coords("v_cursor_body", *arrow_points)
        core_y = y + 18
        self.canvas.coords("v_cursor_core", x - 3, core_y - 3, x + 3, core_y + 3)
        self.canvas.tag_raise("v_cursor")

    # ---------- UI 切换 ----------
    def setup_ui(self):
        for w in self.ui_frame.winfo_children():
            w.destroy()
        if self.current_mode == 'main':
            self.root.overrideredirect(False)
            self.root.attributes("-alpha", 1.0)
            self.root.configure(bg=COLOR_BG, cursor="arrow")
            self.canvas.configure(bg=COLOR_BG)
            self.root.wm_attributes("-transparentcolor", "")
            self.set_window_style(self.root, 'normal')
            self.apply_dark_titlebar()
            self.canvas.delete("v_cursor", "exit_btn_ui", "hide_btn_ui", "float_ball")
            # 工具条：按钮的排列顺序、间距、回调都和原来一模一样，
            # 只是把原生方块按钮换成自绘胶囊（原生按钮做不出圆角）。
            row1 = tk.Frame(self.ui_frame, bg=COLOR_PANEL)
            row1.pack(side=tk.TOP, pady=5, fill=tk.X)
            PillButton(row1, "✚ 新建", self.add_btn).pack(side=tk.LEFT, padx=5)
            PillButton(row1, "🕹 左摇杆", self.add_left_joystick_btn).pack(side=tk.LEFT, padx=5)
            PillButton(row1, "🕹 右摇杆", self.add_right_joystick_btn).pack(side=tk.LEFT, padx=5)
            PillButton(row1, "◈ 荣耀摇杆", self.add_glory_joystick_btn).pack(side=tk.LEFT, padx=5)
            PillButton(row1, "⇄ 切换配置", self.add_config_switch_btn).pack(side=tk.LEFT, padx=5)
            PillButton(row1, "▶ 运行", self.to_run, kind="primary").pack(side=tk.LEFT, padx=5)
            row2 = tk.Frame(self.ui_frame, bg=COLOR_PANEL)
            row2.pack(side=tk.TOP, pady=5, fill=tk.X)
            tk.Label(row2, text="透明度:", bg=COLOR_PANEL, fg=COLOR_TEXT_DIM,
                     font=(UI_FONT, UI_FONT_BASE)).pack(side=tk.LEFT, padx=5)
            s = ThinSlider(row2, from_=10, to=90, command=self.set_alpha,
                           value=int(self.transparency * 100), length=120,
                           bg=COLOR_PANEL)
            s.pack(side=tk.LEFT)
            # 导出/导入挪到第二行：第一行加上「切换配置」之后 640 宽已经排不下
            PillButton(row2, "⬆ 导出", self.export_config).pack(side=tk.LEFT, padx=(14, 5))
            PillButton(row2, "⬇ 导入", self.import_config).pack(side=tk.LEFT, padx=5)
            # 方形摇杆：第一行已经排满，放第二行。开车时方向盘拉满不会把油门压没
            # （不用 ▢ 这类符号：微软雅黑 UI 里没有字形，会显示成空豆腐块）
            PillButton(row2, "方形左", lambda: self.add_square_joystick_btn('left')).pack(
                side=tk.LEFT, padx=(14, 5))
            PillButton(row2, "方形右", lambda: self.add_square_joystick_btn('right')).pack(
                side=tk.LEFT, padx=5)
        elif self.current_mode == 'run':
            self.ui_frame.place_forget()
            self.save_config()
            self.root.overrideredirect(True)
            self.root.attributes("-alpha", self.run_alpha())
            self.root.configure(bg=COLOR_KEY,
                                cursor="arrow" if SHOW_SYSTEM_CURSOR else "none")
            self.canvas.configure(bg=COLOR_KEY)
            self.root.wm_attributes("-transparentcolor", COLOR_KEY)
            self.set_window_style(self.root, 'no_focus')
            self.init_gamepad()

    def init_gamepad(self):
        if not VGAMEPAD_AVAILABLE or VX360Gamepad is None:
            return
        try:
            if self.gamepad is None:
                self.gamepad = VX360Gamepad()
            self.gamepad.update()
        except Exception as e:
            logging.error(f"手柄初始化失败: {e}")

    def release_gamepad(self):
        if self.gamepad:
            try:
                # 与连点线程共用同一个手柄对象，必须串行化
                with self._gp_lock:
                    self.gamepad.reset()
                    self.gamepad.update()
            except:
                pass
            self.gamepad = None
        # ★ 手柄对象销毁了，方向键计数和"上次已下发值"必须一起归零，
        #   否则下次进运行态时新开的手柄还会按旧方向自己走。
        self._clear_stick_dirs()
        self._last_js_left = (0.0, 0.0)
        self._last_js_right = (0.0, 0.0)

    # ---------- 独立摇杆方向（gp:LSUP 等）与模拟摇杆的合并 ----------
    def _clear_stick_dirs(self):
        for side in ('left', 'right'):
            for d in ('up', 'down', 'left', 'right'):
                self._stick_dir_hold[side][d] = 0

    def _stick_vec(self, side):
        """这一侧摇杆由方向键产生的目标值（斜向归一到 0.707，避免斜着走快一截）。"""
        c = self._stick_dir_hold[side]
        x = (1.0 if c['right'] else 0.0) - (1.0 if c['left'] else 0.0)
        y = (1.0 if c['up'] else 0.0) - (1.0 if c['down'] else 0.0)
        if x and y:
            x *= 0.7071067811865476
            y *= 0.7071067811865476
        return (x, y)

    def _apply_sticks(self, left=None, right=None):
        """把左右摇杆的目标值写进虚拟手柄（只在变化时下发 + update）。

        left / right 传 (x, y) 表示屏幕模拟摇杆（圆形/荣耀摇杆）接管了那一侧；
        传 None 则用 gp:LSxx / gp:RSxx 方向键的合成值。这样：用方向键按住 + 另一侧
        用模拟摇杆不会互相清零，两侧完全独立。
        """
        if not self.gamepad or not VGAMEPAD_AVAILABLE:
            return
        if left is None:
            left = self._stick_vec('left')
        if right is None:
            right = self._stick_vec('right')
        if left != self._last_js_left or right != self._last_js_right:
            self.gamepad.left_joystick_float(*left)
            self.gamepad.right_joystick_float(*right)
            self.gamepad.update()
            self._last_js_left = left
            self._last_js_right = right

    def set_alpha(self, v):
        """拖动透明度滑块。

        ★ 必须立刻应用到运行态窗口 —— 原来这里只存了 self.transparency，
        窗口 alpha 要等到下次重新进运行模式才更新，拖了等于没拖（"透明度失灵"）。
        """
        self.transparency = int(v) / 100.0
        if self.current_mode == 'run':
            try:
                self.root.attributes("-alpha", self.run_alpha())
            except Exception:
                pass

    def run_alpha(self):
        """运行模式窗口的不透明度 = 滑块值（10%~90% 全程有效）。

        ★ 这里只做 0.1 的夹紧，不再加 0.3/0.45 的地板。
        为什么：滑块只有 10~90 这几个档，地板一旦高于 0.1，低端几档就完全没反应
        （用户说的"透明度失灵"就是这么来的 —— 拖到 10 和拖到 30 一个样）。
        现在 10% 就是真 10%：按钮内部那层近乎黑的填充被压成 10%，
        相当于"强制全透明"，只剩边框和文字的一点点影子；
        往上拖，边框和文字逐渐变实。
        """
        t = max(0.0, min(1.0, float(self.transparency)))
        return max(RUN_ALPHA_FLOOR, t)

    def to_edit(self):
        self._destroy_hit_layer()          # 回编辑模式先撤掉隐形命中层
        self.current_mode = 'main'
        self.is_hidden = False
        self.release_gamepad()
        self._full_reset_glory_joystick()
        self._stop_all_click_loops()
        for btn in self.buttons_config:
            for action in ['hover', 'lclick', 'mclick', 'rclick']:
                self._cancel_sequence(btn, action)
                after_id = btn.get(f'{action}_after_id')
                if after_id:
                    self.root.after_cancel(after_id)
                    btn[f'{action}_after_id'] = None
        self.ui_frame.place(relx=0.5, rely=0.92, anchor=tk.CENTER)
        self.setup_ui()
        self.redraw_all_buttons()

    def to_run(self):
        self.update_geo_cache()
        self.current_mode = 'run'
        self.is_hidden = False
        self.release_gamepad()
        self._full_reset_glory_joystick()
        self._release_all_holds()          # ★ 进运行前清干净，避免带着旧按键状态进来
        self.setup_ui()
        self.root.update()                 # 让 overrideredirect 生效，客户区尺寸定型
        # ★ 必须放在这里：编辑模式有标题栏和边框，切成 overrideredirect 后
        #   客户区左上角会偏移(实测 9,38)。开头那次缓存取的是带边框的坐标，
        #   不在这里补刷一次的话，on_mouse_wheel 的命中判定会一直偏这个位移。
        self.update_geo_cache()
        # ★ 顺序：先建命中层 → 再画按钮。
        #   运行态按钮是"真镂空"（填色键），能不能镂空取决于命中层有没有就绪；
        #   先画的话按钮会按兜底实底画出来，看着就像"没镂空"。
        self._ensure_hit_layer()
        self.redraw_all_buttons()
        self._sync_hit_layer()

    def to_hide(self):
        try:
            w = self.root.winfo_width()
            h = self.root.winfo_height()
            if w > 100 and h > 100:
                self.saved_geometry = self.root.geometry()
        except:
            pass
        self.is_hidden = True
        self._full_reset_glory_joystick()
        self._stop_all_click_loops()
        # ★ 进悬浮球前必须把按住的键放掉。否则悬停 hold 按下的键会一直压着，
        #   直到展开悬浮球才被自愈逻辑释放（表现为角色一直走 / 技能一直按着）。
        self._release_all_holds()
        target_x = self.ball_x if self.ball_x is not None else self.root.winfo_x()
        target_y = self.ball_y if self.ball_y is not None else self.root.winfo_y()
        target_x, target_y = self._clamp_ball(target_x, target_y)
        self.ball_x, self.ball_y = target_x, target_y
        self.root.geometry(f"80x80+{target_x}+{target_y}")
        # ★ 锁只用来挡「隐藏那一下的同一次点击」，0.15s 足够；原来设 1.0s，
        #   用户隐藏完立刻去拖球会被整段吞掉（而且锁结束也不会补上，因为按下边沿已经过了）。
        self.ball_locked_until = time.time() + 0.15
        self.ball_pressed = False
        self.ball_armed = False
        self.ball_dragging = False
        self._destroy_hit_layer()          # 悬浮球本身是实心的，不需要命中层
        self.redraw_all_buttons()

    def to_show(self):
        self.is_hidden = False
        self.ball_pressed = False
        self.ball_armed = False
        self.ball_dragging = False
        self._full_reset_glory_joystick()
        geo = self.saved_geometry
        if "80x80" in geo:
            geo = "640x480+100+100"
        self.root.geometry(geo)
        self.root.update()
        self.update_geo_cache()
        self._ensure_hit_layer()           # 从悬浮球展开，命中层要跟着回来（内部会重画按钮）
        self.redraw_all_buttons()
        self._sync_hit_layer()

    def quit(self):
        self._stop_all_click_loops()
        self._destroy_hit_layer()          # 先撤命中层，别让它比主窗口活得久
        # ★ 退出前必须放掉按住的键，否则关掉软件后目标程序里那个键还"按着"
        self._release_all_holds()
        # 先取消心跳，避免 destroy 之后 Tcl 报 "invalid command name ...update_loop"
        try:
            if self._loop_after_id:
                self.root.after_cancel(self._loop_after_id)
                self._loop_after_id = None
        except Exception:
            pass
        self.release_gamepad()
        self.save_config()
        self.root.destroy()
        sys.exit()

    # ---------- 按钮操作 ----------
    def add_btn(self):
        cw = self.root.winfo_width()
        ch = self.root.winfo_height()
        new_btn = {'x': cw // 2 - 40, 'y': ch // 2 - 40, 'w': 80, 'h': 80,
                   'name': '按钮', 'hover': '', 'lclick': '', 'rclick': '',
                   'mclick': '', 'wheelup': '', 'wheeldown': '', 'shape': 'rect'}
        sanitize_button(new_btn)
        self.buttons_config.append(new_btn)
        self.redraw_all_buttons()

    def add_config_switch_btn(self):
        """新建一块「切换配置」按钮。

        外形、拖动、缩放、双击改设置全部和普通按钮一样，
        区别只有两点：按下去不发按键（发的是"换配置"），设置页里绑的是配置文件。
        比普通按钮宽一点：它上面要写"切换配置"四个字。
        """
        cw = self.root.winfo_width()
        ch = self.root.winfo_height()
        w, h = 120, 80
        new_btn = {'x': max(0, cw // 2 - w // 2), 'y': max(0, ch // 2 - h // 2),
                   'w': w, 'h': h, 'name': '切换配置', 'role': 'config_switch',
                   'hover': '', 'lclick': '', 'rclick': '',
                   'mclick': '', 'wheelup': '', 'wheeldown': '', 'shape': 'rect'}
        sanitize_button(new_btn)
        self.buttons_config.append(new_btn)
        self.redraw_all_buttons()

    def add_left_joystick_btn(self):
        cw = self.root.winfo_width()
        ch = self.root.winfo_height()
        r = 50
        new_btn = {'x': cw // 2, 'y': ch // 2, 'r': r, 'w': r * 2, 'h': r * 2,
                   'name': '左摇杆', 'hover': '', 'lclick': '', 'rclick': '',
                   'mclick': '', 'wheelup': '', 'wheeldown': '',
                   'shape': 'circle', 'joystick': 'left'}
        sanitize_button(new_btn)
        self.buttons_config.append(new_btn)
        self.redraw_all_buttons()

    def add_right_joystick_btn(self):
        cw = self.root.winfo_width()
        ch = self.root.winfo_height()
        r = 50
        new_btn = {'x': cw // 2, 'y': ch // 2, 'r': r, 'w': r * 2, 'h': r * 2,
                   'name': '右摇杆', 'hover': '', 'lclick': '', 'rclick': '',
                   'mclick': '', 'wheelup': '', 'wheeldown': '',
                   'shape': 'circle', 'joystick': 'right'}
        sanitize_button(new_btn)
        self.buttons_config.append(new_btn)
        self.redraw_all_buttons()

    def add_glory_joystick_btn(self):
        cw = self.root.winfo_width()
        ch = self.root.winfo_height()
        new_btn = {'x': cw // 2 - 60, 'y': ch // 2 - 60, 'w': 120, 'h': 120,
                   'name': '荣耀摇杆', 'hover': '', 'lclick': '', 'rclick': '',
                   'mclick': '', 'wheelup': '', 'wheeldown': '',
                   'shape': 'glory_joystick', 'joystick': 'left'}
        sanitize_button(new_btn)
        self.buttons_config.append(new_btn)
        self.redraw_all_buttons()

    def add_square_joystick_btn(self, side='left'):
        """方形摇杆：横向只管左右、纵向只管上下，四个角可以同时拉满。

        和圆形摇杆的区别只在输出算法：圆形按距离归一（斜向两轴都只有 0.707，
        开车时"方向盘拉满就没油门"），方形两轴各自独立夹到 ±1，互不牵制。
        """
        cw = self.root.winfo_width()
        ch = self.root.winfo_height()
        size = 120
        new_btn = {'x': max(0, cw // 2 - size // 2), 'y': max(0, ch // 2 - size // 2),
                   'w': size, 'h': size,
                   'name': '方形左摇杆' if side == 'left' else '方形右摇杆',
                   'hover': '', 'lclick': '', 'rclick': '',
                   'mclick': '', 'wheelup': '', 'wheeldown': '',
                   'shape': SQUARE_STICK_SHAPE, 'joystick': side}
        sanitize_button(new_btn)
        self.buttons_config.append(new_btn)
        self.redraw_all_buttons()

    def on_drag_press(self, e, idx):
        """按下只做记录，不移动。必须按住 DRAG_HOLD_SECONDS 才允许拖动"""
        if self.current_mode != 'main': return
        if idx >= len(self.buttons_config): return
        btn = self.buttons_config[idx]
        if btn.get('deleted'): return
        # ★ 选区和拖动的配合（和 Windows 资源管理器一致）：
        #   Ctrl+点 = 把这个按钮加进/移出选中；
        #   没有 Ctrl 而按在**未选中**的按钮上 = 之前的选中作废，只拖它一个；
        #   按在**已选中**的按钮上 = 保住选中，待会儿整组一起拖。
        if getattr(e, 'state', 0) & 0x0004:
            if idx in self.selected_btns:
                self.set_selection(self.selected_btns - {idx})
            else:
                self.set_selection(self.selected_btns | {idx})
        elif self.selected_btns and idx not in self.selected_btns:
            self.clear_selection()
        # 框选状态要收掉：这是"点"不是"框"
        self.marquee_start = None
        self.marquee_base = set()
        self.canvas.delete("marquee")
        self.marquee_rect = None

        self.drag_btn_idx = idx
        self.drag_arm_at = time.time() + DRAG_HOLD_SECONDS
        self.drag_ready = False
        # 记住按下点相对按钮左上角(圆心)的偏移，拖动时保持相对位置，不会突然把按钮吸到光标中心
        self.drag_grab_dx = e.x - btn['x']
        self.drag_grab_dy = e.y - btn['y']

    def on_drag_release(self, e=None):
        self.drag_btn_idx = None
        self.drag_ready = False
        self.resize_group = None

    # ---------- 框选 + 批量移动 ----------
    # 逻辑照搬 Windows 桌面框选文件：
    #   1) 空白处按住拖出选框，**碰到就选中**（不是完全包含才选中）；
    #   2) 按住 Ctrl 框选 = 在已有选中上累加；
    #   3) 拖任意一个**已选中**的按钮，整组跟着走，相对位置不变；
    #   4) 点空白处（不拖）取消选中；点未选中的按钮则选中作废、只拖它。

    def btn_bbox(self, btn):
        """按钮的包围盒 (x0, y0, x1, y1)。圆形按钮的 x/y 是圆心，不是左上角。"""
        if btn.get('shape') == 'circle':
            r = btn.get('r', max(1, btn['w'] // 2))
            return (btn['x'] - r, btn['y'] - r, btn['x'] + r, btn['y'] + r)
        return (btn['x'], btn['y'], btn['x'] + btn['w'], btn['y'] + btn['h'])

    def point_on_btn(self, btn, x, y, margin=0):
        """光标是否压在按钮身上（圆形按半径算，矩形按包围盒算）。
        margin 给选中虚线框留的余量 —— 框画在按钮外面 4px，点在框上不该算"点空白"。"""
        if btn.get('shape') == 'circle':
            r = btn.get('r', max(1, btn['w'] // 2)) + margin
            return math.hypot(x - btn['x'], y - btn['y']) <= r
        x0, y0, x1, y1 = self.btn_bbox(btn)
        return (x0 - margin) <= x <= (x1 + margin) and (y0 - margin) <= y <= (y1 + margin)

    def _marquee_hits(self, x0, y0, x1, y1):
        """和选框相交的按钮下标集合。用相交而不是包含 —— 和 Windows 一致。"""
        hits = set()
        for i, b in enumerate(self.buttons_config):
            if b.get('deleted'):
                continue
            bx0, by0, bx1, by1 = self.btn_bbox(b)
            if bx0 <= x1 and bx1 >= x0 and by0 <= y1 and by1 >= y0:
                hits.add(i)
        return hits

    def on_marquee_press(self, e):
        if self.current_mode != 'main' or self.is_hidden:
            return
        # 压在按钮身上：这次是拖按钮，不是框选（item 绑定没 break，会两个都触发）
        for b in self.buttons_config:
            if b.get('deleted'):
                continue
            if self.point_on_btn(b, e.x, e.y, margin=6):
                self.marquee_start = None
                return
        self.marquee_additive = bool(e.state & 0x0004)
        self.marquee_base = set(self.selected_btns) if self.marquee_additive else set()
        self.marquee_start = (e.x, e.y)
        # 空白处按下立刻清空旧选中（Windows 就是这样，按下那一刻就取消）
        self.set_selection(self.marquee_base)
        self.canvas.delete("marquee")
        self.marquee_rect = self.canvas.create_rectangle(
            e.x, e.y, e.x, e.y, outline=COLOR_ACCENT, dash=(4, 3),
            width=1, tags="marquee")

    def on_marquee_drag(self, e):
        if self.current_mode != 'main' or self.marquee_start is None:
            return
        x0, y0 = self.marquee_start
        ax, ay = min(x0, e.x), min(y0, e.y)
        bx, by = max(x0, e.x), max(y0, e.y)
        if self.marquee_rect is not None:
            self.canvas.coords(self.marquee_rect, ax, ay, bx, by)
            self.canvas.tag_raise("marquee")
        else:
            self.marquee_rect = self.canvas.create_rectangle(
                ax, ay, bx, by, outline=COLOR_ACCENT, dash=(4, 3),
                width=1, tags="marquee")
        self.set_selection(self.marquee_base | self._marquee_hits(ax, ay, bx, by))

    def on_marquee_release(self, e=None):
        self.marquee_start = None
        self.marquee_base = set()
        self.canvas.delete("marquee")
        self.marquee_rect = None
        if self.current_mode == 'main':
            self._draw_selection()          # 选框撤掉后重画一次选中框，保证层级在最上面

    def set_selection(self, idxs):
        """改选中集合。只在真的变了的时候重画，避免拖动过程里每帧闪。"""
        clean = {i for i in idxs
                 if 0 <= i < len(self.buttons_config)
                 and not self.buttons_config[i].get('deleted')}
        if clean == self.selected_btns:
            return
        self.selected_btns = clean
        self._draw_selection()

    def clear_selection(self):
        self.marquee_start = None
        self.marquee_base = set()
        self.marquee_rect = None
        if self.canvas is not None:
            self.canvas.delete("marquee", "sel_ring", "sel_hint")
        self.selected_btns = set()

    # ---------- 批量删除（Windows 资源管理器那一套） ----------
    def delete_selected(self):
        """把选中的按钮全部删掉。返回删掉了几块。"""
        if self.current_mode != 'main' or self.is_hidden or not self.selected_btns:
            return 0
        idxs = [i for i in self.selected_btns
                if 0 <= i < len(self.buttons_config)
                and not self.buttons_config[i].get('deleted')]
        if not idxs:
            return 0
        for i in idxs:
            self.buttons_config[i]['deleted'] = True
        self.clear_selection()
        self.redraw_all_buttons()      # 重画时会把 deleted 的从列表里剔掉
        logging.info(f"批量删除：删掉 {len(idxs)} 块按钮")
        return len(idxs)

    def select_all(self):
        if self.current_mode != 'main' or self.is_hidden:
            return
        self.set_selection(range(len(self.buttons_config)))

    def on_context_menu(self, e):
        """右键菜单：选中 → 右键 → 删除，和 Windows 资源管理器一样。

        Windows 的规矩照搬：右键点在**没选中**的项上 = 只选它一个；
        右键点在**已选中**的项上 = 保持整组选中（这样才能"框选一堆再右键删除"）。
        """
        if self.current_mode != 'main' or self.is_hidden:
            return
        hit = None
        for i, b in enumerate(self.buttons_config):
            if b.get('deleted'):
                continue
            if self.point_on_btn(b, e.x, e.y, margin=6):
                hit = i
                break
        if hit is not None and hit not in self.selected_btns:
            self.set_selection({hit})
        n = len(self.selected_btns)
        menu = tk.Menu(self.root, tearoff=0, bg=COLOR_CARD, fg=COLOR_TEXT,
                       activebackground=COLOR_ACCENT, activeforeground="#FFFFFF",
                       bd=0, font=(UI_FONT, UI_FONT_BASE))
        if n:
            menu.add_command(label=f"删除选中的 {n} 个按钮",
                             command=self.delete_selected)
            menu.add_separator()
        menu.add_command(label="全选", command=self.select_all)
        if n:
            menu.add_command(label="取消选中", command=self.clear_selection)
        try:
            menu.tk_popup(e.x_root, e.y_root)
        finally:
            menu.grab_release()

    def _on_delete_key(self, _e=None):
        """Delete 键删掉选中的按钮（输入框里按 Delete 仍然是删字）。"""
        try:
            w = self.root.focus_get()
            if w is not None and w.winfo_class() in ('Entry', 'Text', 'TEntry'):
                return
        except Exception:
            pass
        if self.current_mode != 'main' or self.is_hidden or not self.selected_btns:
            return
        self.delete_selected()
        return "break"

    def _on_select_all_key(self, _e=None):
        try:
            w = self.root.focus_get()
            if w is not None and w.winfo_class() in ('Entry', 'Text', 'TEntry'):
                return
        except Exception:
            pass
        if self.current_mode != 'main' or self.is_hidden:
            return
        self.select_all()
        return "break"

    def _draw_selection(self):
        """选中标记：每个选中按钮外面套一圈蓝色虚线（圆形按钮用椭圆）。

        ★ 必须把选中标记压到**所有按钮下面**（tag_lower）。
          Tk 的 canvas 命中测试对 `fill=""` 的多边形照样按"内部算命中"处理 ——
          虚线框画在上面时，点按钮中心拿到的是虚线框而不是按钮，
          按钮的 <Button-1> 绑定根本不触发（表现为"选中之后按钮点不动了"）。
          压到下面既不影响观感（框本来就在按钮外面 4px），又让按钮始终优先。
        """
        self.canvas.delete("sel_ring", "sel_hint")
        if self.current_mode != 'main' or self.is_hidden or not self.selected_btns:
            return
        for i in sorted(self.selected_btns):
            b = self.buttons_config[i]
            x0, y0, x1, y1 = self.btn_bbox(b)
            x0, y0, x1, y1 = x0 - 4, y0 - 4, x1 + 4, y1 + 4
            if b.get('shape') == 'circle':
                self.canvas.create_oval(x0, y0, x1, y1, outline=COLOR_ACCENT,
                                        dash=(4, 3), width=1, tags="sel_ring")
            else:
                self.canvas.create_polygon(
                    rounded_rect_points(x0, y0, x1 - x0, y1 - y0, 10),
                    fill='', outline=COLOR_ACCENT, dash=(4, 3),
                    width=1, tags="sel_ring")
        # 左上角提示条：告诉用户现在选中了几个、怎么整体挪
        n = len(self.selected_btns)
        tip = self.canvas.create_text(
            24, 26, anchor="w",
            text=(f"已选中 {n} 个按钮　·　拖动任一选中的按钮整体移动　·　"
                  f"拖右下角小三角整体缩放　·　右键或 Delete 删除　·　点空白处取消"),
            fill=COLOR_TEXT, font=(UI_FONT, UI_FONT_BASE), tags="sel_hint")
        bx0, by0, bx1, by1 = self.canvas.bbox(tip)
        plate = self.canvas.create_polygon(
            rounded_rect_points(bx0 - 12, by0 - 7, (bx1 - bx0) + 24, (by1 - by0) + 14, 9),
            fill=COLOR_CARD, outline=COLOR_STROKE, width=1, tags="sel_hint")
        self.canvas.tag_lower(plate, tip)
        self.canvas.tag_lower("sel_ring")
        self.canvas.tag_lower("sel_hint")

    def on_drag(self, e, idx):
        if self.current_mode != 'main': return
        if idx >= len(self.buttons_config): return
        if self.drag_btn_idx != idx: return        # 不是在这个按钮上按下的，不跟着动
        btn = self.buttons_config[idx]
        if btn.get('deleted'): return
        if not self.drag_ready:
            if time.time() < self.drag_arm_at:
                return                             # 还没按够时长：这段时间的位移一律忽略
            self.drag_ready = True
            # 到点这一刻以当前位置重新锚定，避免把 0.5 秒里攒下的位移一次性跳过去
            self.drag_grab_dx = e.x - btn['x']
            self.drag_grab_dy = e.y - btn['y']
            return
        new_x = e.x - self.drag_grab_dx
        new_y = e.y - self.drag_grab_dy

        # ★ 整组拖动：按住的这个按钮在选中集合里、且选中不止一个 → 整组平移。
        #   边界按**整组并集包围盒**夹，不会出现"最左边那个被拖出窗口"的情况。
        group = [i for i in sorted(self.selected_btns)
                 if i < len(self.buttons_config)
                 and not self.buttons_config[i].get('deleted')]
        if idx in self.selected_btns and len(group) > 1:
            dx = new_x - btn['x']
            dy = new_y - btn['y']
            W, H = self.root.winfo_width(), self.root.winfo_height()
            boxes = [self.btn_bbox(self.buttons_config[i]) for i in group]
            gx0 = min(b[0] for b in boxes); gy0 = min(b[1] for b in boxes)
            gx1 = max(b[2] for b in boxes); gy1 = max(b[3] for b in boxes)
            # 只有整组放得下才夹；选中范围本身就比窗口大时不给它推（否则会来回跳）
            dx = max(-gx0, min(W - gx1, dx)) if (gx1 - gx0) <= W else 0
            dy = max(-gy0, min(H - gy1, dy)) if (gy1 - gy0) <= H else 0
            if dx == 0 and dy == 0:
                return
            for i in group:
                b = self.buttons_config[i]
                b['x'] += dx
                b['y'] += dy
                self.update_btn_coords(i)
            self.canvas.move("sel_ring", dx, dy)
            return

        old_x, old_y = btn['x'], btn['y']
        if btn.get('shape') == 'circle':
            r = btn.get('r', btn['w'] // 2)
            btn['x'] = max(r, min(self.root.winfo_width() - r, new_x))
            btn['y'] = max(r, min(self.root.winfo_height() - r, new_y))
        else:
            btn['x'] = max(0, min(self.root.winfo_width() - btn['w'], new_x))
            btn['y'] = max(0, min(self.root.winfo_height() - btn['h'], new_y))
        self.update_btn_coords(idx)
        # 单选拖动时，它自己的选中虚线框也要跟着挪（平移比重画不闪）
        if idx in self.selected_btns:
            self.canvas.move("sel_ring", btn['x'] - old_x, btn['y'] - old_y)

    def on_resize_press(self, e, idx):
        """按下缩放手柄：记下整组的原始位置尺寸，之后按比例整体缩放。

        只拖一个按钮时不做记录（走原来的单按钮缩放）。
        """
        if self.current_mode != 'main':
            return "break"
        if idx >= len(self.buttons_config):
            return "break"
        btn = self.buttons_config[idx]
        if btn.get('deleted'):
            return "break"
        group = [i for i in sorted(self.selected_btns)
                 if i < len(self.buttons_config)
                 and not self.buttons_config[i].get('deleted')]
        if idx in self.selected_btns and len(group) > 1:
            boxes = {i: self.btn_bbox(self.buttons_config[i]) for i in group}
            self.resize_group = {
                'idx': idx,
                'gx0': min(b[0] for b in boxes.values()),
                'gy0': min(b[1] for b in boxes.values()),
                'boxes': boxes,
                'bx': btn['x'], 'by': btn['y'],
                'bw': max(1, int(btn['w'])), 'bh': max(1, int(btn['h'])),
            }
        else:
            self.resize_group = None
        return "break"

    def on_resize(self, e, idx):
        if self.current_mode != 'main': return
        if idx >= len(self.buttons_config): return
        btn = self.buttons_config[idx]
        g = getattr(self, 'resize_group', None)
        if g is not None and g.get('idx') == idx:
            # ★ 整组等比缩放：按被拖的这块按钮算横竖比例，
            #   整组以并集包围盒的左上角为锚点一起放大/缩小，相对位置不变。
            if btn.get('shape') == 'circle':
                new_w = max(40, (e.x - g['bx']) * 2)
                new_h = max(40, (e.y - g['by']) * 2)
            else:
                new_w = max(40, e.x - g['bx'])
                new_h = max(40, e.y - g['by'])
            sx = max(0.2, min(20.0, new_w / float(g['bw'])))
            sy = max(0.2, min(20.0, new_h / float(g['bh'])))
            gx0, gy0 = g['gx0'], g['gy0']
            for i, (bx0, by0, bx1, by1) in g['boxes'].items():
                if i >= len(self.buttons_config):
                    continue
                b = self.buttons_config[i]
                nx0 = gx0 + (bx0 - gx0) * sx
                ny0 = gy0 + (by0 - gy0) * sy
                nx1 = gx0 + (bx1 - gx0) * sx
                ny1 = gy0 + (by1 - gy0) * sy
                if b.get('shape') == 'circle':
                    r = max(20, int(round((nx1 - nx0) / 2.0)))
                    b['r'] = r
                    b['w'] = b['h'] = r * 2
                    b['x'] = int(round((nx0 + nx1) / 2.0))
                    b['y'] = int(round((ny0 + ny1) / 2.0))
                else:
                    b['x'] = int(round(nx0))
                    b['y'] = int(round(ny0))
                    b['w'] = max(20, int(round(nx1 - nx0)))
                    b['h'] = max(20, int(round(ny1 - ny0)))
                    if b.get('shape') == SQUARE_STICK_SHAPE:
                        b['h'] = b['w']          # 方形摇杆保持正方
                self.update_btn_coords(i)
            self._draw_selection()
            return
        if btn.get('shape') == 'circle':
            dx = e.x - btn['x']
            dy = e.y - btn['y']
            new_r = int(math.hypot(dx, dy))
            new_r = max(20, new_r)
            btn['r'] = new_r
            btn['w'] = new_r * 2
            btn['h'] = new_r * 2
        else:
            new_w = max(40, e.x - btn['x'])
            new_h = max(40, e.y - btn['y'])
            if btn.get('shape') == SQUARE_STICK_SHAPE:
                new_h = new_w               # 方形摇杆保持正方
            btn['w'] = new_w
            btn['h'] = new_h
        self.update_btn_coords(idx)

    def update_btn_coords(self, idx):
        btn = self.buttons_config[idx]
        if btn.get('shape') == 'glory_joystick':
            points = self.get_rounded_points(btn['x'], btn['y'], btn['w'], btn['h'])
            self.canvas.coords(btn['id_poly'], *points)
            self.canvas.coords(btn['id_text'], btn['x'] + btn['w'] / 2, btn['y'] + btn['h'] / 2 - 25)
            resize_size = 12
            rx, ry = btn['x'] + btn['w'], btn['y'] + btn['h']
            self.canvas.coords(btn['id_resize'], rx, ry, rx - resize_size, ry, rx, ry - resize_size)
        elif btn.get('shape') == 'circle':
            for gid in btn.get('gradient_ids', []):
                self.canvas.delete(gid)
            self.draw_joystick_gradient(btn, idx)
            cx, cy, r = btn['x'], btn['y'], btn['r']
            self.canvas.coords(btn['id_poly'], cx - r, cy - r, cx + r, cy + r)
            self.canvas.coords(btn['id_text'], cx, cy)
            resize_size = 12
            self.canvas.coords(btn['id_resize'],
                               cx + r - resize_size, cy + r - resize_size, cx + r, cy + r)
            self.canvas.tag_lower(f'gradient_{idx}')
        elif btn.get('shape') == SQUARE_STICK_SHAPE:
            for gid in btn.get('gradient_ids', []):
                self.canvas.delete(gid)
            self.draw_square_stick_gradient(btn, idx)
            x, y, w, h = btn['x'], btn['y'], btn['w'], btn['h']
            points = self.get_rounded_points(x, y, w, h)
            self.canvas.coords(btn['id_poly'], *points)
            self.canvas.coords(btn['id_text'], x + w / 2, y + h - 14)
            resize_size = 12
            self.canvas.coords(btn['id_resize'],
                               x + w - resize_size, y + h - resize_size, x + w, y + h)
            self.canvas.tag_lower(f'sqgradient_{idx}')
            if btn.get('stick_cap_id'):
                ch = self.square_cap_half(btn)
                self.canvas.coords(btn['stick_cap_id'],
                                   x + w / 2 - ch, y + h / 2 - ch,
                                   x + w / 2 + ch, y + h / 2 + ch)
                self.canvas.tag_raise(btn['stick_cap_id'])
        else:
            points = self.get_rounded_points(btn['x'], btn['y'], btn['w'], btn['h'])
            self.canvas.coords(btn['id_poly'], *points)
            self.canvas.coords(btn['id_text'], btn['x'] + btn['w'] / 2, btn['y'] + btn['h'] / 2)
            resize_size = 12
            rx, ry = btn['x'] + btn['w'], btn['y'] + btn['h']
            self.canvas.coords(btn['id_resize'], rx, ry, rx - resize_size, ry, rx, ry - resize_size)

    def open_virtual_keyboard(self, entry_widget):
        vk = tk.Toplevel(self.root)
        vk.title("选择按键")
        # 字号提到 11 之后每行更宽更高，窗口同步放大；仍然留足余量，
        # 否则最下面一排（Insert/Home/PgUp/Delete/End/PgDn）会被挤出窗口点不到。
        vk.geometry("900x570")
        vk.resizable(False, False)
        vk.configure(bg=COLOR_PANEL)
        vk.attributes("-topmost", True)
        self.set_window_style(vk, 'normal')
        self.apply_dark_titlebar(vk)
        keys_layout = [
            ["Esc", "F1", "F2", "F3", "F4", "F5", "F6", "F7", "F8", "F9", "F10", "F11", "F12"],
            ["`", "1", "2", "3", "4", "5", "6", "7", "8", "9", "0", "-", "=", "Backspace"],
            ["Tab", "q", "w", "e", "r", "t", "y", "u", "i", "o", "p", "[", "]", "\\"],
            ["Caps", "a", "s", "d", "f", "g", "h", "j", "k", "l", ";", "'", "Enter"],
            # 左右修饰键分开：点哪个就发哪个（旧版两个 Shift 都发左 Shift）
            ["LShift", "z", "x", "c", "v", "b", "n", "m", ",", ".", "/", "Up", "RShift"],
            ["LCtrl", "Win", "LAlt", "Space", "RAlt", "Left", "Down", "Right", "RCtrl"],
            ["Insert", "Home", "PgUp", "Delete", "End", "PgDn"]
        ]
        def on_key_click(key):
            current_text = entry_widget.get().strip()
            if current_text:
                entry_widget.delete(0, tk.END)
                entry_widget.insert(0, f"{current_text}+{key}")
            else:
                entry_widget.delete(0, tk.END)
                entry_widget.insert(0, key)
        def clear_entry():
            entry_widget.delete(0, tk.END)
        main_frame = tk.Frame(vk, bg=COLOR_PANEL)
        main_frame.pack(expand=True, fill="both", padx=10, pady=10)
        for row_keys in keys_layout:
            row_frame = tk.Frame(main_frame, bg=COLOR_PANEL)
            row_frame.pack(fill="x", pady=2)
            for key in row_keys:
                # 按标签长度自适应：LShift/Backspace 这类长标签不会被截断
                width = 8 if key == "Space" else max(4, min(9, len(key) + 1))
                btn = tk.Button(row_frame, text=key, width=width, height=2,
                                bg=COLOR_BTN_BG, fg=COLOR_TEXT, relief="flat", bd=0,
                                font=(UI_FONT, 11),
                                activebackground=COLOR_ACCENT,
                                activeforeground="#FFFFFF",
                                command=lambda k=key: on_key_click(k))
                btn.pack(side="left", padx=2, fill="x", expand=True if key == "Space" else False)
        bottom_frame = tk.Frame(vk, bg=COLOR_PANEL)
        bottom_frame.pack(side="bottom", fill="x", pady=10)
        PillButton(bottom_frame, "清除当前框", clear_entry, kind="danger",
                   bg=COLOR_PANEL, height=40, min_width=140).pack(side="left", padx=24)
        PillButton(bottom_frame, "完成关闭", vk.destroy, kind="primary",
                   bg=COLOR_PANEL, height=40, min_width=140).pack(side="right", padx=24)

    def open_gamepad_selector(self, entry_widget):
        """手柄按键选择器：照 Xbox 精英手柄 Series 2 实拍图画的图形界面。

        点手柄上的部件 = 往输入框插入 gp:XXX（规则和旧版一致，可连续点组成组合键）。
        除了传统按键，左右摇杆的 上/下/左/右 和 按下 都是独立的：
          · 摇杆四向是模拟量指令（gp:LSUP / gp:LSDOWN / …），左右两侧互不影响；
            界面上是摇杆外圈的四段扇形 + 朝外的小三角
          · 摇杆帽中心 = 按下（gp:LS / gp:RS，即 L3 / R3）
          · 十字键是另一组独立方向键（gp:DUP…），界面上是银色圆盘的四个面
        """
        top = tk.Toplevel(self.root)
        top.title("手柄设置 · 选择手柄按键")
        top.configure(bg=COLOR_PANEL)
        top.resizable(False, False)
        top.attributes("-topmost", True)
        self.set_window_style(top, 'normal')
        self.apply_dark_titlebar(top)

        # ---------- 头部 ----------
        head = tk.Frame(top, bg=COLOR_PANEL)
        head.pack(fill="x", padx=22, pady=(16, 2))
        tk.Label(head, text="手柄设置", bg=COLOR_PANEL, fg=COLOR_TEXT,
                 font=(UI_FONT, 18, "bold")).pack(anchor="w")
        tk.Label(head,
                 text="点击手柄上的按键即可插入 gp: 指令　·　摇杆外圈四段 = 上下左右，摇杆帽 = 按下（L3 / R3）　·　可连续点击组成组合键",
                 bg=COLOR_PANEL, fg=COLOR_TEXT_FAINT,
                 font=(UI_FONT, 9)).pack(anchor="w", pady=(2, 0))

        cv = tk.Canvas(top, width=890, height=536, bg=COLOR_PANEL,
                       highlightthickness=0, bd=0)
        cv.pack(padx=10)

        HINT = "把鼠标移到部件上会显示名称；点一下插入 gp: 指令"
        status_var = tk.StringVar(value=HINT)

        def on_click(code):
            cur = entry_widget.get().strip()
            if cur and not cur.endswith('+'):
                cur += '+'
            entry_widget.delete(0, tk.END)
            entry_widget.insert(0, cur + f'gp:{code}')
            status_var.set(f"已插入 gp:{code}　（{GP_LABELS.get(code, code)}）")

        def clickable(code, items):
            """把一组 canvas item 变成可点区域：悬停高亮描边 + 显示名称 + 点击插入。"""
            tag = f"gpclick_{code}"
            for it in items:
                cv.addtag_withtag(tag, it)
            base = {}
            for it in items:
                try:
                    outline = cv.itemcget(it, 'outline')
                except tk.TclError:
                    continue
                if outline:
                    base[it] = outline

            def _hi(on):
                for it, col in base.items():
                    try:
                        cv.itemconfigure(it, outline=(COLOR_ACCENT if on else col))
                    except tk.TclError:
                        pass

            def _enter(_e=None):
                _hi(True)
                cv.configure(cursor="hand2")
                status_var.set(f"{GP_LABELS.get(code, code)}　gp:{code}")

            def _leave(_e=None):
                _hi(False)
                cv.configure(cursor="")
                status_var.set(HINT)

            cv.tag_bind(tag, "<Enter>", _enter)
            cv.tag_bind(tag, "<Leave>", _leave)
            cv.tag_bind(tag, "<Button-1>", lambda _e: on_click(code))

        # ---------- 画法小工具 ----------
        # 整只手柄按实拍图比例摆：先在"照片坐标系"里定位置，再映射到画布
        SCALE = 0.9

        def mx(x):
            return 445 + (x - 533) * SCALE

        def my(y):
            return 84 + (y - 105) * SCALE

        def rr(x, y, w, h, r, **kw):
            return cv.create_polygon(rounded_rect_points(x, y, w, h, r),
                                     smooth=False, **kw)

        def tri(cx, cy, direction, size=12, **kw):
            s = size / 2.0
            if direction == 'up':
                pts = [cx, cy - s, cx + s, cy + s * 0.8, cx - s, cy + s * 0.8]
            elif direction == 'down':
                pts = [cx, cy + s, cx + s, cy - s * 0.8, cx - s, cy - s * 0.8]
            elif direction == 'left':
                pts = [cx - s, cy, cx + s * 0.8, cy - s, cx + s * 0.8, cy + s]
            else:
                pts = [cx + s, cy, cx - s * 0.8, cy - s, cx - s * 0.8, cy + s]
            return cv.create_polygon(pts, smooth=False, **kw)

        def sector(cx, cy, r0, r1, a0, a1, steps=14):
            """环形扇区顶点（角度制，0 = 右，90 = 下）。"""
            pts = []
            for i in range(steps + 1):
                a = math.radians(a0 + (a1 - a0) * i / steps)
                pts.extend([cx + r1 * math.cos(a), cy + r1 * math.sin(a)])
            for i in range(steps + 1):
                a = math.radians(a1 - (a1 - a0) * i / steps)
                pts.extend([cx + r0 * math.cos(a), cy + r0 * math.sin(a)])
            return pts

        def capsule(x0, y0, x1, y1, thick, **kw):
            """沿 (x0,y0)-(x1,y1) 的胶囊形斜条（肩键 / 扳机）。"""
            dx, dy = x1 - x0, y1 - y0
            n = math.hypot(dx, dy) or 1.0
            r = thick / 2.0
            base = math.degrees(math.atan2(dy / n, dx / n))
            pts = []
            steps = 10
            for i in range(steps + 1):
                a = math.radians(base - 90 + 180.0 * i / steps)
                pts.extend([x1 + r * math.cos(a), y1 + r * math.sin(a)])
            for i in range(steps + 1):
                a = math.radians(base + 90 + 180.0 * i / steps)
                pts.extend([x0 + r * math.cos(a), y0 + r * math.sin(a)])
            return cv.create_polygon(pts, smooth=False, **kw)

        def bezier(p0, p1, p2, steps=14):
            out = []
            for i in range(steps + 1):
                t = i / steps
                out.append((round((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t * t * p2[0], 1),
                            round((1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t * t * p2[1], 1)))
            flat = []
            for x, y in out:
                flat.extend([x, y])
            return flat

        def mirror(points, cx=533):
            return [(2 * cx - x, y) for (x, y) in points]

        # ---------- 扳机 LT / RT（在机身后面，只露出上沿） ----------
        for code, a, b in (('LT', (292, 122), (420, 96)), ('RT', (774, 122), (646, 96))):
            x0, y0 = mx(a[0]), my(a[1])
            x1, y1 = mx(b[0]), my(b[1])
            it = capsule(x0, y0, x1, y1, 26, fill="#161618", outline="#3C3C44", width=2)
            tx = cv.create_text((x0 + x1) / 2, (y0 + y1) / 2 - 1, text=code,
                                fill="#8E8E98", font=(UI_FONT, 9, 'bold'))
            clickable(code, [it, tx])

        # ---------- 机身（俯视轮廓，smooth 曲线） ----------
        left = [
            (533, 104), (470, 106), (400, 112), (340, 122), (290, 138), (252, 162),
            (226, 196), (206, 240), (190, 300), (176, 360), (168, 420), (168, 480),
            (184, 535), (214, 580), (250, 596), (288, 590), (318, 560), (340, 514),
            (366, 470), (404, 446), (470, 438), (533, 436),
        ]
        outer = left + list(reversed(mirror(left)))[1:-1]
        outer_cv = []
        for x, y in outer:
            outer_cv.extend([mx(x), my(y)])
        cv.create_polygon(outer_cv, smooth=True, splinesteps=28,
                          fill="#222226", outline="#4A4A54", width=2)
        # 面板受光面
        hl = [(533, 112), (430, 118), (340, 132), (280, 160), (240, 210), (224, 280),
              (230, 330), (300, 300), (380, 300), (533, 310),
              (686, 300), (766, 300), (836, 330), (842, 280), (826, 210),
              (786, 160), (726, 132), (636, 118)]
        hl_cv = []
        for x, y in hl:
            hl_cv.extend([mx(x), my(y)])
        cv.create_polygon(hl_cv, smooth=True, splinesteps=24,
                          fill="#2B2B30", outline="")

        # 握把橡胶纹（点阵质感）
        grip_l = [(218, 268), (200, 336), (186, 404), (178, 472), (192, 532),
                  (222, 574), (256, 590), (288, 582), (312, 554), (330, 514),
                  (338, 468), (322, 420), (298, 372), (266, 330), (240, 296)]
        for pts in (grip_l, mirror(grip_l)):
            g = []
            for x, y in pts:
                g.extend([mx(x), my(y)])
            cv.create_polygon(g, smooth=True, splinesteps=20, fill="#1B1B1E",
                              outline="#34343A", width=1)
            cv.create_polygon(g, smooth=True, splinesteps=20, fill="#4A4A52",
                              outline="", stipple="gray25")

        # ---------- 肩键 LB / RB（压在机身肩部上沿） ----------
        for code, a, b in (('LB', (252, 158), (398, 114)), ('RB', (814, 158), (668, 114))):
            x0, y0 = mx(a[0]), my(a[1])
            x1, y1 = mx(b[0]), my(b[1])
            it = capsule(x0, y0, x1, y1, 22, fill="#2E2E33", outline="#52525C", width=2)
            tx = cv.create_text((x0 + x1) / 2, (y0 + y1) / 2, text=code,
                                fill="#D8D8E0", font=(UI_FONT, 9, 'bold'))
            clickable(code, [it, tx])

        # ---------- Xbox 键（装饰，不绑定指令） ----------
        gx, gy = mx(533), my(160)
        cv.create_oval(gx - 32, gy - 32, gx + 32, gy + 32, fill="#1E2327", outline="")
        cv.create_oval(gx - 26, gy - 26, gx + 26, gy + 26, fill="#2B3136", outline="")
        cv.create_oval(gx - 21, gy - 21, gx + 21, gy + 21,
                       fill="#EEF2F6", outline="#A9B4BE", width=1)
        for sgn in (-1, 1):
            cv.create_line(bezier((gx + sgn * 13, gy - 13), (gx + sgn * 4, gy - 1),
                                  (gx - sgn * 12, gy + 13)),
                           fill="#2A3038", width=3, capstyle=tk.ROUND, smooth=True)

        # ---------- 视图键 / 分享键 / 菜单键 ----------
        vx, vy = mx(478), my(232)
        vbg = cv.create_oval(vx - 15, vy - 15, vx + 15, vy + 15,
                             fill="#0F0F11", outline="#3A3A42", width=1)
        s1 = cv.create_rectangle(vx - 7, vy - 6, vx + 2, vy + 3,
                                 outline="#B8B8C2", width=1)
        s2 = cv.create_rectangle(vx - 2, vy - 3, vx + 7, vy + 6,
                                 outline="#B8B8C2", width=1)
        clickable('SELECT', [vbg, s1, s2])
        mx_, my_ = mx(590), my(232)
        mbg = cv.create_oval(mx_ - 15, my_ - 15, mx_ + 15, my_ + 15,
                             fill="#0F0F11", outline="#3A3A42", width=1)
        lines = [cv.create_line(mx_ - 7, my_ - 5 + i * 5, mx_ + 7, my_ - 5 + i * 5,
                                fill="#B8B8C2", width=2) for i in range(3)]
        clickable('START', [mbg] + lines)
        rr(mx(533) - 13, my(266) - 5, 26, 10, 5,
           fill="#0E0E10", outline="#3A3A42", width=1)      # 分享键（装饰）

        # ---------- 配置文件指示灯（三条） ----------
        lx, ly = mx(533), my(352)
        for i in range(3):
            rr(lx - 11, ly - 15 + i * 12, 22, 6, 3, fill="#DCE8FF", outline="")

        # ---------- 摇杆（外圈四段 = 四向，摇杆帽 = 按下） ----------
        def stick(px, py, prefix, cap_code, cap_label):
            cx, cy = mx(px), my(py)
            cv.create_oval(cx - 52, cy - 52, cx + 52, cy + 52,
                           fill="#070708", outline="#2A2A30", width=2)
            cv.create_oval(cx - 47, cy - 47, cx + 47, cy + 47,
                           fill="#101012", outline="#585860", width=2)
            for d, ang in (('up', -90), ('right', 0), ('down', 90), ('left', 180)):
                wedge = cv.create_polygon(sector(cx, cy, 30, 45, ang - 31, ang + 31),
                                          smooth=False, fill="#2A2A30",
                                          outline="#40404A", width=1)
                a = math.radians(ang)
                arr = tri(cx + 37.5 * math.cos(a), cy + 37.5 * math.sin(a), d,
                          size=10, fill="#C8C8D4", outline="")
                clickable(prefix + d.upper(), [wedge, arr])
            cap = cv.create_oval(cx - 27, cy - 27, cx + 27, cy + 27,
                                 fill="#242428", outline="#8C8C96", width=2)
            cv.create_oval(cx - 22, cy - 22, cx + 22, cy + 22,
                           fill="", outline="#3A3A42", width=1)
            cv.create_oval(cx - 16, cy - 16, cx + 16, cy + 16,
                           fill="", outline="#303036", width=1)
            txt = cv.create_text(cx, cy, text=cap_label, fill="#C8C8D2",
                                 font=(UI_FONT, 9, 'bold'))
            clickable(cap_code, [cap, txt])

        stick(335, 215, 'LS', 'LS', 'L3')
        stick(640, 345, 'RS', 'RS', 'R3')

        # ---------- ABXY（黑色亮面键 + 白字） ----------
        for code, (px, py) in {'Y': (722, 193), 'X': (675, 240),
                               'B': (770, 245), 'A': (725, 290)}.items():
            fx, fy = mx(px), my(py)
            cv.create_oval(fx - 25, fy - 25, fx + 25, fy + 25,
                           fill="#060607", outline="#2A2A30", width=2)
            btn = cv.create_oval(fx - 21, fy - 21, fx + 21, fy + 21,
                                 fill="#141416", outline="#3C3C44", width=1)
            cv.create_arc(fx - 17, fy - 17, fx + 17, fy + 17, start=110, extent=70,
                          style=tk.ARC, outline="#4A4A54", width=2)
            txt = cv.create_text(fx, fy, text=code, fill="#EDEDF2",
                                 font=(UI_FONT, 12, 'bold'))
            clickable(code, [btn, txt])

        # ---------- 十字键（银色多面圆盘，四个面 = 四个方向） ----------
        dcx, dcy = mx(432), my(345)
        R = 53
        cv.create_oval(dcx - R - 5, dcy - R - 5, dcx + R + 5, dcy + R + 5,
                       fill="#060607", outline="#2A2A30", width=2)
        cv.create_oval(dcx - R, dcy - R, dcx + R, dcy + R,
                       fill="#B6B6C0", outline="#86868E", width=1)
        facets = (
            ('UP', -135, -45, "#C6C6D0", 'up'),
            ('RIGHT', -45, 45, "#A6A6B0", 'right'),
            ('DOWN', 45, 135, "#C6C6D0", 'down'),
            ('LEFT', 135, 225, "#A6A6B0", 'left'),
        )
        for name, a0, a1, shade, arrow in facets:
            facet = cv.create_polygon(sector(dcx, dcy, 0, R - 1, a0, a1, steps=16),
                                      smooth=False, fill=shade, outline="")
            ang = math.radians((a0 + a1) / 2.0)
            arr = tri(dcx + 34 * math.cos(ang), dcy + 34 * math.sin(ang), arrow,
                      size=11, fill="#6A6A76", outline="")
            clickable('D' + name, [facet, arr])
        for a in (-45, 45, 135, 225):
            ar = math.radians(a)
            cv.create_line(dcx, dcy, dcx + R * math.cos(ar), dcy + R * math.sin(ar),
                           fill="#8E8E9A", width=1)
        cv.create_oval(dcx - 8, dcy - 8, dcx + 8, dcy + 8,
                       fill="#A6A6B0", outline="#8E8E9A")

        # ---------- 底部状态 + 关闭 ----------
        bar = tk.Frame(top, bg=COLOR_PANEL)
        bar.pack(fill="x", padx=22, pady=(4, 14))
        tk.Label(bar, textvariable=status_var, bg=COLOR_PANEL, fg=COLOR_TEXT_DIM,
                 font=(UI_FONT, 10)).pack(side=tk.LEFT)
        PillButton(bar, "关闭", top.destroy, kind="primary", bg=COLOR_PANEL,
                   height=36, min_width=110, lock_width=110).pack(side=tk.RIGHT)

        # 窗口居中
        top.update_idletasks()
        w = top.winfo_reqwidth()
        h = top.winfo_reqheight()
        sw = top.winfo_screenwidth()
        sh = top.winfo_screenheight()
        px = max(0, (sw - w) // 2)
        py = max(0, (sh - h) // 2 - 20)
        top.geometry(f"{w}x{h}+{px}+{py}")

    def insert_delay(self, entry_widget):
        top = tk.Toplevel(self.root)
        top.title("插入延迟(ms)")
        top.geometry("360x200")
        top.configure(bg=COLOR_PANEL)
        top.attributes("-topmost", True)
        self.set_window_style(top, 'normal')
        self.apply_dark_titlebar(top)
        tk.Label(top, text="延迟时间(毫秒):", bg=COLOR_PANEL, fg=COLOR_TEXT,
                 font=(UI_FONT, 12)).pack(pady=(16, 8))
        var = tk.StringVar()
        entry = tk.Entry(top, textvariable=var, width=10, bg=COLOR_CARD, fg=COLOR_TEXT,
                         font=(UI_FONT, 12), insertbackground=COLOR_ACCENT,
                         relief="flat", bd=0, justify="center",
                         highlightthickness=1, highlightbackground=COLOR_STROKE,
                         highlightcolor=COLOR_ACCENT)
        entry.pack(ipady=5, padx=76, fill="x")
        def ok():
            ms = var.get().strip()
            if ms.isdigit():
                cur = entry_widget.get().strip()
                if cur and not cur.endswith('+'):
                    cur += '+'
                entry_widget.delete(0, tk.END)
                entry_widget.insert(0, cur + f'delay:{ms}')
            top.destroy()
        PillButton(top, "确定", ok, kind="primary", bg=COLOR_PANEL,
                   height=40, min_width=140).pack(pady=14)

    def _read_config_layout(self, filepath, skip_sid=None, btn=None):
        """只读目标配置的窗口尺寸和按钮布局，绝不修改那个文件。

        返回 (宽, 高, [{'x','y','w','h','shape','r','name'}...])。
        同 sid 的切换按钮副本要剔掉 —— 那是导出时带出去的自己，不是目标配置的布局。

        btn 给了的话，文件读不到时改用按钮里缓存的那份内容（和切换同一套规则），
        否则文件一丢，连"重新指定位置"都做不了。
        """
        w, h = 640, 640
        layout = []
        data = read_config_json(filepath)
        if data is None and btn is not None:
            data = self._cfg_data_of(btn, filepath)
        try:
            if not isinstance(data, dict):
                return w, h, layout
            geo = data.get('geometry')
            if isinstance(geo, str):
                try:
                    wh = geo.split('+')[0].split('x')
                    gw, gh = int(wh[0]), int(wh[1])
                    if 200 <= gw <= 20000 and 200 <= gh <= 20000:
                        w, h = gw, gh
                except Exception:
                    pass
            for b in (data.get('buttons') or []):
                if not isinstance(b, dict) or b.get('deleted'):
                    continue
                if skip_sid and b.get('role') == 'config_switch' and b.get('sid') == skip_sid:
                    continue
                try:
                    item = {
                        'x': int(b.get('x', 0)), 'y': int(b.get('y', 0)),
                        'w': int(b.get('w', 80)), 'h': int(b.get('h', 80)),
                        'shape': b.get('shape') or 'rect',
                        'r': b.get('r'), 'name': str(b.get('name', '')),
                    }
                    if item['shape'] == 'circle':
                        if item['r'] is None:
                            item['r'] = max(1, item['w'] // 2)
                        item['r'] = int(item['r'])
                    layout.append(item)
                except Exception:
                    continue
        except Exception:
            logging.exception(f"读取配置布局失败: {filepath}")
        return w, h, layout

    def open_switch_pos_picker(self, parent, action, cfg_path, btn, on_done):
        """「在这份配置里，按钮该出现在哪」—— 打开目标配置的缩略布局，点一下选位置。

        为什么必须让用户自己选：不同配置的窗口大小和按钮布局都不一样，
        A 配置里放得下的位置，换到只有一半大的 B 配置里就跑出窗口了。
        自动"夹回窗口"会把按钮挪到用户没预期的地方（违反"位置不变"），
        自动"撑大窗口"又会让小布局的配置凭空多出一条空白。让用户按配置各指一处最干净。

        on_done(pos)：pos = {'x':..,'y':..}，或 None 表示「不指定，沿用旧行为」。
        """
        tw, th, layout = self._read_config_layout(cfg_path, skip_sid=btn.get('sid'),
                                                   btn=btn)
        MIN_SZ = 20
        _def_w = max(20, int(btn.get('w', 120)))
        _def_h = max(20, int(btn.get('h', 80)))
        _key = os.path.normcase(os.path.normpath(cfg_path))
        cur = (btn.get('cfg_pos') or {}).get(_key)
        pos = {}
        if isinstance(cur, dict):
            pos = {'x': int(cur.get('x', 0) or 0),
                   'y': int(cur.get('y', 0) or 0),
                   'w': int(cur.get('w') or _def_w),
                   'h': int(cur.get('h') or _def_h)}
        else:
            pos = {'x': 0, 'y': 0, 'w': _def_w, 'h': _def_h}
        # 尺寸不能比 20x20 还小（点不到），也不能比目标窗口还大
        pos['w'] = max(MIN_SZ, min(max(MIN_SZ, tw), pos['w']))
        pos['h'] = max(MIN_SZ, min(max(MIN_SZ, th), pos['h']))

        def clamp_xy(nx, ny):
            mx = max(0, tw - pos['w'])
            my = max(0, th - pos['h'])
            return int(max(0, min(mx, nx))), int(max(0, min(my, ny)))

        if isinstance(cur, dict):
            pos['x'], pos['y'] = clamp_xy(pos['x'], pos['y'])
        else:
            # 没指定过：默认落在按钮当前所在位置（越界就夹进来）
            pos['x'], pos['y'] = clamp_xy(int(btn.get('x', 0)), int(btn.get('y', 0)))

        top = tk.Toplevel(parent)
        top.title(f"指定位置 · {CFG_SWITCH_LABELS.get(action, action)}")
        top.configure(bg=COLOR_PANEL)
        top.attributes("-topmost", True)
        top.resizable(False, False)
        self.set_window_style(top, 'normal')
        self.apply_dark_titlebar(top)
        top.transient(parent)

        MAXW, MAXH = 840, 540
        scale = min(1.0, MAXW / float(max(1, tw)), MAXH / float(max(1, th)))
        cw = max(180, int(tw * scale))
        ch = max(140, int(th * scale))

        tk.Label(top, text=f"{os.path.basename(cfg_path)}",
                 bg=COLOR_PANEL, fg=COLOR_TEXT,
                 font=(UI_FONT, 13, "bold")).pack(anchor="w", padx=18, pady=(14, 2))
        tk.Label(top,
                 text=(f"窗口 {tw}×{th}　·　点一下定位置，拖蓝框移动，"
                       f"拖右下角小方块改大小"),
                 bg=COLOR_PANEL, fg=COLOR_TEXT_FAINT,
                 font=(UI_FONT, 9)).pack(anchor="w", padx=18, pady=(0, 10))

        holder = tk.Frame(top, bg=COLOR_BG, bd=0)
        holder.pack(padx=18)
        cv = tk.Canvas(holder, width=cw, height=ch, bg=COLOR_BG,
                       highlightthickness=0, bd=0,
                       cursor="crosshair")
        cv.pack()

        # --- 画目标配置的窗口和里面已有的按钮（只做参考，不可操作）---
        cv.create_rectangle(0, 0, cw - 1, ch - 1,
                            outline=COLOR_STROKE, width=1, dash=(3, 3))
        for it in layout:
            x0 = it['x'] * scale
            y0 = it['y'] * scale
            if it['shape'] == 'circle':
                # 圆形的 x/y 是圆心，不是左上角 —— 标签要按圆的包围盒算，
                # 否则会跑到圆外右下角去
                r = it['r'] * scale
                cv.create_oval(x0 - r, y0 - r, x0 + r, y0 + r,
                               fill=COLOR_CARD, outline=COLOR_STROKE, width=1)
                tx, ty, tw_ = x0 - r, y0 - r, 2 * r
                th_ = 2 * r
            else:
                w_ = max(2, it['w'] * scale)
                h_ = max(2, it['h'] * scale)
                cv.create_polygon(
                    rounded_rect_points(x0, y0, w_, h_, min(w_, h_) * 0.22, 4),
                    fill=COLOR_CARD, outline=COLOR_STROKE, width=1)
                tx, ty, tw_, th_ = x0, y0, w_, h_
            if it['name'] and tw_ > 26:
                cv.create_text(tx + tw_ / 2, ty + th_ / 2,
                               text=it['name'][:6], fill=COLOR_TEXT_FAINT,
                               font=(UI_FONT, 7))

        # --- 可拖动 / 可缩放的"切换按钮"示意 ---
        ghost_items = []
        coord_var = tk.StringVar()
        HANDLE = 5              # 右下角缩放手柄的半边长（画布像素）

        def draw_ghost():
            for i in ghost_items:
                cv.delete(i)
            ghost_items.clear()
            x0 = pos['x'] * scale
            y0 = pos['y'] * scale
            w_ = max(6, pos['w'] * scale)
            h_ = max(6, pos['h'] * scale)
            ghost_items.append(cv.create_polygon(
                rounded_rect_points(x0, y0, w_, h_, min(w_, h_) * 0.22, 5),
                fill="", outline=COLOR_ACCENT, width=2))
            ghost_items.append(cv.create_text(x0 + w_ / 2, y0 + h_ / 2,
                                              text="切换配置", fill=COLOR_ACCENT,
                                              font=(UI_FONT, 8)))
            # 右下角手柄：拖它改大小。
            # 画在框的**内侧** —— 贴在窗口边界上时，画外侧会被画布边缘裁掉，
            # 用户就找不到缩放入口了。
            hx, hy = x0 + w_, y0 + h_
            hs = min(HANDLE * 2.0, w_ * 0.45, h_ * 0.45)
            ghost_items.append(cv.create_rectangle(
                hx - hs, hy - hs, hx, hy,
                fill=COLOR_ACCENT, outline=COLOR_ACCENT))
            coord_var.set(f"X {pos['x']}   Y {pos['y']}   W {pos['w']}   H {pos['h']}")

        def place_at(px, py, centered=True):
            cx = px / scale if scale else px
            cy = py / scale if scale else py
            if centered:
                cx -= pos['w'] / 2.0
                cy -= pos['h'] / 2.0
            nx, ny = clamp_xy(int(round(cx)), int(round(cy)))
            if (nx, ny) != (pos['x'], pos['y']):
                pos['x'], pos['y'] = nx, ny
            draw_ghost()

        def resize_to(nw, nh):
            """改大小。左上角不动，右边/下边不能顶出窗口。"""
            nw = int(max(MIN_SZ, min(max(MIN_SZ, tw - pos['x']), nw)))
            nh = int(max(MIN_SZ, min(max(MIN_SZ, th - pos['y']), nh)))
            if (nw, nh) == (pos['w'], pos['h']):
                return
            pos['w'], pos['h'] = nw, nh
            nx, ny = clamp_xy(pos['x'], pos['y'])
            pos['x'], pos['y'] = nx, ny
            draw_ghost()

        mode = {'m': None}
        drag_dx = [0.0]
        drag_dy = [0.0]
        start = {'x': 0.0, 'y': 0.0, 'w': 0, 'h': 0}

        def hit_handle(ex, ey):
            gx = pos['x'] * scale
            gy = pos['y'] * scale
            gw = max(6, pos['w'] * scale)
            gh = max(6, pos['h'] * scale)
            # 手柄区按框的实际大小收放：小框别整块都变成手柄，否则拖不动
            hs = min(HANDLE * 2.4, gw * 0.45, gh * 0.45)
            return (gx + gw - hs) <= ex <= (gx + gw) and \
                   (gy + gh - hs) <= ey <= (gy + gh)

        def on_press(e):
            gx = pos['x'] * scale
            gy = pos['y'] * scale
            gw = max(6, pos['w'] * scale)
            gh = max(6, pos['h'] * scale)
            if hit_handle(e.x, e.y):
                mode['m'] = 'resize'
                start.update({'x': e.x, 'y': e.y, 'w': pos['w'], 'h': pos['h']})
                return
            if gx <= e.x <= gx + gw and gy <= e.y <= gy + gh:
                # 按在框里：拖动，不跳位
                mode['m'] = 'move'
                drag_dx[0] = e.x - gx
                drag_dy[0] = e.y - gy
            else:
                place_at(e.x, e.y, centered=True)
                mode['m'] = 'move'
                drag_dx[0] = pos['w'] * scale / 2.0
                drag_dy[0] = pos['h'] * scale / 2.0

        def on_drag(e):
            if mode['m'] == 'resize':
                dw = (e.x - start['x']) / scale if scale else (e.x - start['x'])
                dh = (e.y - start['y']) / scale if scale else (e.y - start['y'])
                resize_to(int(round(start['w'] + dw)), int(round(start['h'] + dh)))
                return
            nx = (e.x - drag_dx[0]) / scale if scale else (e.x - drag_dx[0])
            ny = (e.y - drag_dy[0]) / scale if scale else (e.y - drag_dy[0])
            cx, cy = clamp_xy(int(round(nx)), int(round(ny)))
            if (cx, cy) != (pos['x'], pos['y']):
                pos['x'], pos['y'] = cx, cy
                draw_ghost()

        cv.bind("<Button-1>", on_press)
        cv.bind("<B1-Motion>", on_drag)
        draw_ghost()

        # 自动化测试入口：合成鼠标事件在部分环境下投不进 Tk（窗口未激活时会被丢掉），
        # 留两个不依赖事件队列的句柄，测试直接调它验坐标换算。
        top._fkb_place_at = place_at
        top._fkb_resize_to = resize_to
        top._fkb_pos = pos

        # --- 底部 ---
        bar = tk.Frame(top, bg=COLOR_PANEL)
        bar.pack(fill="x", padx=18, pady=(10, 14))
        tk.Label(bar, textvariable=coord_var, bg=COLOR_PANEL, fg=COLOR_TEXT_DIM,
                 font=(UI_FONT, 10)).pack(side=tk.LEFT)

        done = {'v': False}

        def do_clear():
            done['v'] = True
            on_done(None)
            top.destroy()

        def do_cancel():
            on_done(cur if isinstance(cur, dict) else None)
            top.destroy()

        def do_ok():
            done['v'] = True
            on_done({'x': pos['x'], 'y': pos['y'],
                     'w': pos['w'], 'h': pos['h']})
            top.destroy()

        PillButton(bar, "确定", do_ok, kind="primary", bg=COLOR_PANEL,
                   height=32, min_width=76, lock_width=76,
                   font_size=10).pack(side=tk.RIGHT, padx=(6, 0))
        PillButton(bar, "取消", do_cancel, bg=COLOR_PANEL,
                   height=32, min_width=64, lock_width=64,
                   font_size=10).pack(side=tk.RIGHT)
        PillButton(bar, "不指定", do_clear, bg=COLOR_PANEL,
                   height=32, min_width=72, lock_width=72,
                   font_size=10).pack(side=tk.RIGHT, padx=(0, 6))

        top.protocol("WM_DELETE_WINDOW", do_cancel)

        # --- 摆到父窗口附近 ---
        top.update_idletasks()
        pw = top.winfo_reqwidth()
        ph = top.winfo_reqheight()
        sw = user32.GetSystemMetrics(0) or top.winfo_screenwidth()
        sh = user32.GetSystemMetrics(1) or top.winfo_screenheight()
        try:
            px = parent.winfo_rootx() + (parent.winfo_width() - pw) // 2
            py = parent.winfo_rooty() + 60
        except Exception:
            px = py = 100
        px = max(12, min(px, sw - pw - 12))
        py = max(12, min(py, sh - ph - 60))
        top.geometry(f"{pw}x{ph}+{int(px)}+{int(py)}")
        return top

    def edit_btn(self, idx):
        """编辑页：iOS/锤子那种分组卡片式设置。

        设计层次（只用明度分层，不堆彩色边框）：
            页面底  #141419  →  卡片  #1C1C22  →  输入框  #26262E
        强调色只在两处出现：焦点描边、开关打开态。
        操作逻辑和旧版完全一致：七个字段、四个动作的连点/间隔/按住/提前松开、
        保存、删除，三个图标按钮分别还是键盘 / 手柄 / 插入延迟。
        """
        if self.current_mode != 'main': return
        btn = self.buttons_config[idx]
        top = tk.Toplevel(self.root)
        top.title("按钮设置")
        top.configure(bg=COLOR_PANEL)
        top.attributes("-topmost", True)
        top.resizable(False, False)
        self.set_window_style(top, 'normal')
        self.apply_dark_titlebar(top)

        # ---- 尺寸常量（宽度固定，卡片宽 = 窗宽 - 2*INNER） ----
        W = 760
        INNER = 24
        CARD_W = W - INNER * 2                    # 712
        ICON_X = CARD_W - 16 - (3 * 36 + 2 * 4)   # 三个图标右对齐（36 宽 + 4 间距）
        FIELD_X, FIELD_W = 78, 492
        GROUP_FILL = "#23232B"                     # 「切换按下 / 一起松开」分组框底
        GROUP_LINE = "#3A3A48"                     # 分组框描边（开「一起松开」时变蓝）

        entries, mode_vars, interval_vars, press_vars, cancel_vars = {}, {}, {}, {}, {}
        toggle_vars = {}
        together_vars = {}      # 「按其他键后一起松开」开关
        group_cards = {}        # 两个开关共用的分组框（开「一起松开」时描边变蓝）
        page = tk.Frame(top, bg=COLOR_PANEL)
        page.pack(fill="both", expand=True)

        def section(title):
            tk.Label(page, text=title, bg=COLOR_PANEL, fg=COLOR_TEXT_FAINT,
                     font=(UI_FONT, 10)).pack(anchor="w", padx=INNER + 4, pady=(0, 4))

        def new_card(height):
            c = Card(page, height=height)
            c.pack(fill="x", padx=INNER, pady=(0, 8))
            return c

        def icons(parent, target_entry, y):
            """键盘 / 手柄 / 插入延迟 —— 顺序和旧版一模一样"""
            x = ICON_X
            for kind, cmd in (('keyboard', lambda: self.open_virtual_keyboard(target_entry)),
                              ('gamepad', lambda: self.open_gamepad_selector(target_entry)),
                              ('timer', lambda: self.insert_delay(target_entry))):
                IconButton(parent, kind, cmd).place(x=x, y=y)
                x += 40

        # ---------- 标题 ----------
        is_switch = btn.get('role') == 'config_switch'
        tk.Label(page, text="切换配置按钮" if is_switch else "按钮设置",
                 bg=COLOR_PANEL, fg=COLOR_TEXT,
                 font=(UI_FONT, 20, "bold")).pack(anchor="w", padx=INNER, pady=(12, 2))
        tk.Label(page,
                 text=("每个动作绑一份配置，并指定这块按钮在那份配置里出现的位置"
                       if is_switch else
                       "名称与按键改完点保存立即生效　·　右侧三个图标：键盘 / 手柄 / 插入延迟"),
                 bg=COLOR_PANEL, fg=COLOR_TEXT_FAINT,
                 font=(UI_FONT, 10)).pack(anchor="w", padx=INNER + 2, pady=(0, 8))

        # ---------- 名称 ----------
        # 分组标题已经写了「名称」，卡片里就不再重复一遍标签，
        # 让输入框通栏铺满 —— iOS「重命名」那种一行到底的干净感。
        section("名称")
        card = new_card(54)
        fld = RoundField(card, btn.get('name', ''), width=CARD_W - 40, height=38)
        fld.place(x=20, y=8)
        entries['name'] = fld

        cfg_vars, cfg_chips, cfg_pos_btns = {}, {}, {}

        if is_switch:
            # ---------- 切换配置 ----------
            # 一行一个动作：左边选配置文件，中间是「在那份配置里的位置」，右边清除。
            # 位置必须按动作分开存（cfg_pos_<action>）—— 同一块按钮切到不同配置
            # 可以落在完全不同地方，多个切换按钮之间也不会互相串。
            section("切换配置")
            card = new_card(12 + 3 * 44 + 4)
            POS_W, CLEAR_W = 136, 52
            CHIP_W = CARD_W - 74 - 8 - POS_W - 8 - CLEAR_W - 4
            POS_X = 74 + CHIP_W + 8
            CLEAR_X = POS_X + POS_W + 8

            def pos_key(path):
                return os.path.normcase(os.path.normpath(path)) if path else ''

            def get_pos(action):
                p = (cfg_vars[action].get() or '').strip()
                if not p:
                    return None
                return (btn.get('cfg_pos') or {}).get(pos_key(p))

            def set_pos(action, value):
                p = (cfg_vars[action].get() or '').strip()
                if not p:
                    return
                d = btn.setdefault('cfg_pos', {})
                if isinstance(value, dict):
                    item = {'x': int(value['x']), 'y': int(value['y'])}
                    if value.get('w') and value.get('h'):
                        item['w'] = int(value['w'])
                        item['h'] = int(value['h'])
                    d[pos_key(p)] = item
                else:
                    d.pop(pos_key(p), None)

            def pos_label(action):
                p = get_pos(action)
                if not isinstance(p, dict):
                    return "位置/大小"
                if p.get('w') and p.get('h'):
                    return f"{p['x']},{p['y']} · {p['w']}×{p['h']}"
                return f"{p['x']},{p['y']}"

            def update_pos_btn(action):
                b = cfg_pos_btns.get(action)
                if b is None:
                    return
                b.set_text(pos_label(action))

            def ask_pos(action, path=None):
                """打开"在这份配置里选位置"。"""
                path = path or (cfg_vars[action].get() or '').strip()
                if not path:
                    messagebox.showinfo("还没选配置",
                                        "先给这个动作选一个配置文件，再来指定位置。",
                                        parent=top)
                    return
                # 文件不在了但按钮里存着缓存：照样能选位置（和切换同一套规则）
                if read_config_json(path) is None and \
                        self._cfg_data_of(btn, path) is None:
                    messagebox.showerror("打不开配置",
                                         f"这个文件不在了：\n{path}\n\n请重新选择。",
                                         parent=top)
                    return

                def done(p):
                    set_pos(action, p)
                    update_pos_btn(action)

                self.open_switch_pos_picker(top, action, path, btn, done)

            def pick(action):
                var = cfg_vars.get(action)
                chip = cfg_chips.get(action)
                p = filedialog.askopenfilename(
                    parent=top, title="选择要切换到的配置文件",
                    filetypes=[("配置", "*.json"), ("所有文件", "*.*")])
                if p and var is not None:
                    p = os.path.normpath(p)
                    var.set(p)
                    chip.set_text(os.path.basename(p))
                    # ★ 选中的那一刻就把内容存进按钮：以后这个文件挪走 / 删掉 /
                    #   导出规则变了，这块按钮照样切得过去
                    data = read_config_json(p)
                    if data is not None:
                        self._remember_cfg_data(btn, p, data)
                    # 选完文件立刻要求定位：这份配置的窗口多大、按钮该放哪，
                    # 只有用户知道；进来一次就把两件事都办了
                    ask_pos(action, p)

            def clear_row(action):
                v = cfg_vars.get(action)
                c = cfg_chips.get(action)
                # 先按旧路径把位置和缓存清掉，再清文件；顺序反了就找不到 key 了
                set_pos(action, None)
                old = (v.get() or '').strip() if v is not None else ''
                if old and isinstance(btn.get('cfg_data'), dict):
                    btn['cfg_data'].pop(cfg_path_key(old), None)
                if v is not None:
                    v.set('')
                if c is not None:
                    c.set_text('')
                update_pos_btn(action)

            def build_rows(card, actions, y0=12):
                for i, action in enumerate(actions):
                    y = y0 + i * 44
                    tk.Label(card, text=CFG_SWITCH_LABELS[action], bg=COLOR_CARD,
                             fg=COLOR_TEXT_DIM,
                             font=(UI_FONT, 11)).place(x=18, y=y + 9)
                    cur = btn.get(f'cfg_{action}', '')
                    var = tk.StringVar(value=cur)
                    cfg_vars[action] = var
                    chip = FileChip(card, os.path.basename(cur) if cur else '',
                                    width=CHIP_W, height=32,
                                    command=lambda a=action: pick(a))
                    chip.place(x=74, y=y + 2)
                    cfg_chips[action] = chip
                    posb = PillButton(card, "位置",
                                      lambda a=action: ask_pos(a),
                                      bg=COLOR_CARD, height=30,
                                      min_width=POS_W, lock_width=POS_W,
                                      font_size=9)
                    posb.place(x=POS_X, y=y + 3)
                    cfg_pos_btns[action] = posb
                    update_pos_btn(action)
                    PillButton(card, "清除", lambda a=action: clear_row(a),
                               bg=COLOR_CARD, height=30,
                               min_width=CLEAR_W, lock_width=CLEAR_W,
                               font_size=9).place(x=CLEAR_X, y=y + 3)

            build_rows(card, ('lclick', 'rclick', 'mclick'))

            # ---------- 滚轮 ----------
            section("滚轮")
            card = new_card(12 + 2 * 44 + 4)
            build_rows(card, ('wheelup', 'wheeldown'))

        else:
            # ---------- 四个动作 ----------
            section("按键映射")
            for k, txt in (('lclick', '左键'), ('mclick', '中键'),
                           ('hover', '悬浮'), ('rclick', '右键')):
                card = new_card(132)
                tk.Label(card, text=txt, bg=COLOR_CARD, fg=COLOR_TEXT_DIM,
                         font=(UI_FONT, 11)).place(x=20, y=20)
                fld = RoundField(card, btn.get(k, ''), width=FIELD_W, height=36)
                fld.place(x=FIELD_X, y=10)
                entries[k] = fld
                icons(card, fld, 10)

                # 第二行：连点开关 + 间隔 + 按住 + 提前松开
                # 「连点」和「切换按下」互斥：两个都开就没法判断该按哪种方式触发
                def _refresh_group(kk):
                    g = group_cards.get(kk)
                    if g is None:
                        return
                    # 开了「一起松开」就把整框描成蓝色：这两个是一套的
                    g._line = COLOR_ACCENT if together_vars[kk].get() else GROUP_LINE
                    g._redraw()

                def _mode_exclusive(kk, which, value):
                    if which == 'click':
                        if value:
                            toggle_vars[kk].set(False)
                            together_vars[kk].set(False)     # 连点和这一套互斥
                    elif which == 'toggle':
                        if value:
                            mode_vars[kk].set(False)
                        else:
                            together_vars[kk].set(False)     # 没有切换按下，「一起松开」无处可站
                    else:                                   # together
                        if value:
                            # 「一起松开」只在切换按下下才有意义：顺手把切换按下打开
                            mode_vars[kk].set(False)
                            toggle_vars[kk].set(True)
                    _refresh_group(kk)

                sw = ToggleSwitch(card, btn.get(f'{k}_mode', 'hold') == 'click',
                                  command=lambda v, kk=k: _mode_exclusive(kk, 'click', v))
                sw.place(x=20, y=54)
                mode_vars[k] = sw
                tk.Label(card, text="连点", bg=COLOR_CARD, fg=COLOR_TEXT,
                         font=(UI_FONT, 11)).place(x=66, y=56)
                tk.Label(card, text="间隔", bg=COLOR_CARD, fg=COLOR_TEXT_FAINT,
                         font=(UI_FONT, 11)).place(x=112, y=56)
                interval_var = tk.StringVar(value=str(btn.get(f'{k}_interval', 80)))
                interval_vars[k] = interval_var
                RoundField(card, width=64, height=30, textvariable=interval_var,
                           justify="center", font=(UI_FONT, 11)).place(x=150, y=52)
                tk.Label(card, text="ms", bg=COLOR_CARD, fg=COLOR_TEXT_FAINT,
                         font=(UI_FONT, 10)).place(x=218, y=58)
                tk.Label(card, text="按住", bg=COLOR_CARD, fg=COLOR_TEXT_FAINT,
                         font=(UI_FONT, 11)).place(x=254, y=56)
                press_var = tk.StringVar(value=str(btn.get(f'{k}_press', CLICK_PRESS_MS)))
                press_vars[k] = press_var
                RoundField(card, width=64, height=30, textvariable=press_var,
                           justify="center", font=(UI_FONT, 11)).place(x=292, y=52)
                tk.Label(card, text="ms", bg=COLOR_CARD, fg=COLOR_TEXT_FAINT,
                         font=(UI_FONT, 10)).place(x=360, y=58)

                tk.Frame(card, bg="#33333F", width=1, height=22).place(x=396, y=55)
                csw = ToggleSwitch(card, btn.get(f'{k}_cancel_on_release', False))
                csw.place(x=414, y=54)
                cancel_vars[k] = csw
                tk.Label(card, text="提前松开关闭后续", bg=COLOR_CARD, fg=COLOR_TEXT_DIM,
                         font=(UI_FONT, 10)).place(x=460, y=57)

                # 第三行：「切换按下」+「按其他键后一起松开」关在同一个框里。
                # 这两个必须一眼看出是一套：先锁住修饰键，再让别的键松手时带它一起松。
                grp = Card(card, height=36, radius=10, bg=COLOR_CARD,
                           fill=GROUP_FILL, line=GROUP_LINE)
                grp.configure(width=CARD_W - 32)
                grp.place(x=16, y=88)
                group_cards[k] = grp
                tg = ToggleSwitch(grp, btn.get(f'{k}_mode') == 'toggle', bg=GROUP_FILL,
                                  command=lambda v, kk=k: _mode_exclusive(kk, 'toggle', v))
                toggle_vars[k] = tg
                lab1 = tk.Label(grp, text="切换按下", bg=GROUP_FILL, fg=COLOR_TEXT,
                                font=(UI_FONT, 11))
                arrow = tk.Label(grp, text="→", bg=GROUP_FILL, fg=COLOR_TEXT_FAINT,
                                 font=(UI_FONT, 11))
                tw = ToggleSwitch(grp, btn.get(f'{k}_release_with_others', False),
                                  bg=GROUP_FILL,
                                  command=lambda v, kk=k: _mode_exclusive(kk, 'together', v))
                together_vars[k] = tw
                lab2 = tk.Label(grp, text="按其他键后一起松开", bg=GROUP_FILL, fg=COLOR_TEXT,
                                font=(UI_FONT, 11))
                hint = tk.Label(grp, text="例：Ctrl+V，松开 V 时 Ctrl 一起松开",
                                bg=GROUP_FILL, fg=COLOR_TEXT_FAINT,
                                font=(UI_FONT, 9))
                # 按实际字号横着排过去：不同字体下中文宽度不一样，写死 x 必然压字
                gx = 14
                for w_, gap in ((tg, 6), (lab1, 12), (arrow, 12), (tw, 6), (lab2, 14), (hint, 0)):
                    w_.place(x=gx, y=max(0, (36 - w_.winfo_reqheight()) // 2))
                    gx += w_.winfo_reqwidth() + gap
                _refresh_group(k)

            # ---------- 滚轮 ----------
            section("滚轮")
            card = new_card(90)
            for i, (k, txt) in enumerate((('wheelup', '滚轮上'), ('wheeldown', '滚轮下'))):
                y = 10 + i * 38
                tk.Label(card, text=txt, bg=COLOR_CARD, fg=COLOR_TEXT_DIM,
                         font=(UI_FONT, 11)).place(x=20, y=y + 7)
                fld = RoundField(card, btn.get(k, ''), width=FIELD_W, height=32)
                fld.place(x=FIELD_X, y=y)
                entries[k] = fld
                icons(card, fld, y - 2)

        # ---------- 底部操作 ----------
        def save():
            btn['name'] = entries['name'].get()
            if is_switch:
                # 切换配置按钮只存 5 条"动作 -> 配置文件路径"，键位那套字段一律不碰
                for action in CFG_SWITCH_ACTIONS:
                    btn[f'cfg_{action}'] = cfg_vars[action].get().strip()
                # 只留还绑着的路径的缓存：换过几次文件后，主配置里不会堆一堆用不上的内容
                if isinstance(btn.get('cfg_data'), dict):
                    _keep = {cfg_path_key(btn[f'cfg_{a}'])
                             for a in CFG_SWITCH_ACTIONS if btn[f'cfg_{a}']}
                    btn['cfg_data'] = {k: v for k, v in btn['cfg_data'].items()
                                       if k in _keep}
                self.canvas.itemconfigure(btn['id_text'], text=btn['name'])
                top.destroy()
                return
            for k in entries:
                val = entries[k].get().replace(" ", "").lower()
                if k == 'name':
                    val = entries[k].get()
                btn[k] = val
            for action in ['lclick', 'mclick', 'rclick', 'hover']:
                if toggle_vars[action].get():
                    btn[f'{action}_mode'] = 'toggle'
                elif mode_vars[action].get():
                    btn[f'{action}_mode'] = 'click'
                else:
                    btn[f'{action}_mode'] = 'hold'
                try:
                    interval = int(interval_vars[action].get())
                    if interval < 10: interval = 10
                    btn[f'{action}_interval'] = interval
                except:
                    btn[f'{action}_interval'] = 80
                try:
                    press = int(press_vars[action].get())
                    if press < 0: press = 0
                    btn[f'{action}_press'] = press
                except:
                    btn[f'{action}_press'] = CLICK_PRESS_MS
                btn[f'{action}_cancel_on_release'] = cancel_vars[action].get()
                # 「一起松开」只对切换按下有意义：不是切换按下就存 False
                btn[f'{action}_release_with_others'] = bool(
                    together_vars[action].get()
                    and btn[f'{action}_mode'] == 'toggle')
            self.canvas.itemconfigure(btn['id_text'], text=btn['name'])
            top.destroy()

        def delete():
            btn['deleted'] = True
            self.redraw_all_buttons()
            top.destroy()

        PillButton(page, "保存", save, kind="primary", bg=COLOR_PANEL,
                   height=46, min_width=CARD_W, font_size=12).pack(padx=INNER, pady=(12, 8))
        PillButton(page, "删除按钮", delete, kind="danger", bg=COLOR_PANEL,
                   height=40, min_width=CARD_W, font_size=11).pack(padx=INNER, pady=(0, 12))

        # ---------- 按内容定尺寸 + 相对主窗口居中 ----------
        top.update_idletasks()
        sw = user32.GetSystemMetrics(0) or top.winfo_screenwidth()
        sh = user32.GetSystemMetrics(1) or top.winfo_screenheight()
        w = W
        h = top.winfo_reqheight()
        x = self.root.winfo_rootx() + (self.root.winfo_width() - w) // 2
        y = self.root.winfo_rooty() + 24
        x = max(16, min(x, sw - w - 16))
        y = max(16, min(y, sh - h - 90))
        top.geometry(f"{w}x{h}+{int(x)}+{int(y)}")

    # ---------- 荣耀摇杆核心 ----------
    def _draw_glory_ring(self, btn, cx, cy, radius):
        light_color = GRAD_LIGHT
        dark_color  = GRAD_DARK
        total_circles = 20
        ovals = []
        for i in range(total_circles - 1, -1, -1):
            t = i / (total_circles - 1)
            force = min(1.0, t / 0.75)
            r_col = int(light_color[0] + (dark_color[0] - light_color[0]) * force)
            g_col = int(light_color[1] + (dark_color[1] - light_color[1]) * force)
            b_col = int(light_color[2] + (dark_color[2] - light_color[2]) * force)
            fill_color = f'#{r_col:02x}{g_col:02x}{b_col:02x}'
            r = t * radius
            oval = self.canvas.create_oval(cx - r, cy - r,
                                           cx + r, cy + r,
                                           fill=fill_color, outline='',
                                           tags=(f'glory_gradient_{self.glory_active_btn_idx}',))
            ovals.append(oval)
        return ovals

    def _full_reset_glory_joystick(self):
        if self.glory_active_btn_idx is not None:
            btn = self.buttons_config[self.glory_active_btn_idx]
            for gid in btn.get('glory_ring_ids', []):
                self.canvas.delete(gid)
            btn['glory_ring_ids'] = []
            if btn.get('glory_dot_id'):
                self.canvas.delete(btn['glory_dot_id'])
                btn['glory_dot_id'] = None
            for action, hold_attr in [('rclick', 'holding_btn_right'), ('mclick', 'holding_btn_middle')]:
                if getattr(self, hold_attr) == self.glory_active_btn_idx:
                    self.release_hold(btn, action)
                    setattr(self, hold_attr, None)
            btn['active_hover'] = False
            self.glory_active_btn_idx = None
            self.glory_left_active = False
            self.glory_right_held = False
            self.glory_middle_held = False
            self.glory_ring_center = (0, 0)
        if self.gamepad and VGAMEPAD_AVAILABLE:
            with self._gp_lock:          # 连点线程也可能在写手柄
                # 只把"屏幕模拟摇杆"这一侧收回中位；gp:LSxx 方向键按住的还得保持
                self._apply_sticks()

    def _deactivate_left_glory_only(self):
        if self.glory_active_btn_idx is not None and self.glory_left_active:
            btn = self.buttons_config[self.glory_active_btn_idx]
            for gid in btn.get('glory_ring_ids', []):
                self.canvas.delete(gid)
            btn['glory_ring_ids'] = []
            if btn.get('glory_dot_id'):
                self.canvas.delete(btn['glory_dot_id'])
                btn['glory_dot_id'] = None
            self.glory_left_active = False
            if self.gamepad and VGAMEPAD_AVAILABLE:
                with self._gp_lock:
                    self._apply_sticks()
            if (not self.glory_right_held and not self.glory_middle_held and
                self.holding_btn_right != self.glory_active_btn_idx and
                self.holding_btn_middle != self.glory_active_btn_idx):
                self.glory_active_btn_idx = None

    def _create_glory_elements(self, btn, rel_x, rel_y):
        ring_cx = btn['x'] + rel_x
        ring_cy = btn['y'] + rel_y
        self.glory_ring_center = (ring_cx, ring_cy)
        r = GLORY_RING_RADIUS
        btn['glory_ring_ids'] = self._draw_glory_ring(btn, ring_cx, ring_cy, r)
        dot = self.canvas.create_oval(ring_cx - 8, ring_cy - 8,
                                      ring_cx + 8, ring_cy + 8,
                                      fill=COLOR_GLORY_DOT, outline="white", width=1,
                                      tags=f"glory_dot_{self.glory_active_btn_idx}")
        btn['glory_dot_id'] = dot
        self.canvas.tag_raise(dot)

    def _update_glory_joy(self, btn, abs_x, abs_y):
        ring_cx, ring_cy = self.glory_ring_center
        win_x = self.root.winfo_rootx()
        win_y = self.root.winfo_rooty()
        ring_screen_x = ring_cx + win_x
        ring_screen_y = ring_cy + win_y
        cur_sx, cur_sy = abs_x, abs_y
        dx = cur_sx - ring_screen_x
        dy = cur_sy - ring_screen_y
        dist = math.hypot(dx, dy)
        max_dist = GLORY_RING_RADIUS
        if dist > max_dist and dist > 0:
            dx = dx / dist * max_dist
            dy = dy / dist * max_dist
            new_sx = int(ring_screen_x + dx)
            new_sy = int(ring_screen_y + dy)
            ctypes.windll.user32.SetCursorPos(new_sx, new_sy)
            dist = max_dist
        elif dist == 0:
            dx, dy = 0, 0
        dot_rel_x = ring_cx + dx
        dot_rel_y = ring_cy + dy
        self.canvas.coords(btn['glory_dot_id'],
                           dot_rel_x - 8, dot_rel_y - 8, dot_rel_x + 8, dot_rel_y + 8)
        if dist > 0:
            factor = min(1.0, dist / max_dist)
            x_val = factor * (dx / dist)
            y_val = -factor * (dy / dist)
        else:
            x_val = 0.0
            y_val = 0.0
        if self.gamepad and VGAMEPAD_AVAILABLE:
            joystick_type = btn.get('joystick', 'left')
            if joystick_type == 'right':
                self._apply_sticks(right=(x_val, y_val))
            else:
                self._apply_sticks(left=(x_val, y_val))

    # ---------- 序列解析与执行 ----------
    def _parse_sequence(self, keys_str):
        if not keys_str: return []
        items = [k.strip() for k in keys_str.split('+') if k.strip()]
        seq = []
        for k in items:
            if k.startswith('delay:'):
                try:
                    ms = int(k[6:])
                    seq.append(('delay', ms))
                except: pass
            elif k.startswith('gp:'):
                btn_name = k[3:].upper()
                if is_gamepad_code(btn_name):
                    seq.append(('gamepad', btn_name))
            else:
                if k: seq.append(('key', k))
        return seq

    # ---------- 按键按下/松开的统一入口（批量 + 持有计数） ----------
    def _press_specs(self, specs):
        """一批键一次性按下（同一个 SendInput = 真正同时），并登记持有计数"""
        specs = [(s, e) for s, e in specs if s]
        if not specs:
            return
        try:
            PressKeys(specs)
        finally:
            with self._key_lock:
                for scan, _e in specs:
                    self._key_hold[scan] = self._key_hold.get(scan, 0) + 1

    def _release_specs(self, specs):
        """松一批键。只有「没有别的按钮还按着这个键」时才真的发 keyup。
        这条是修「两个按钮共用同一个键、离开一个把另一个的键也放掉」的关键。"""
        specs = [(s, e) for s, e in specs if s]
        if not specs:
            return
        real = []
        with self._key_lock:
            for scan, ext in specs:
                left = self._key_hold.get(scan, 0) - 1
                if left > 0:
                    self._key_hold[scan] = left      # 还有人按着，别放手
                else:
                    self._key_hold.pop(scan, None)
                    real.append((scan, ext))
        if real:
            ReleaseKeys(real)

    def _specs_of_names(self, names):
        """键名列表 -> [(扫描码, 扩展键)]，跳过无法识别的"""
        out = []
        for n in names:
            scan, ext = get_key_spec(n)
            if scan:
                out.append((scan, ext))
        return out

    def _release_pressed(self, btn, action):
        """松开这个按钮这个动作登记过的所有键（一次批量），手柄单独处理"""
        items = btn['pressed_keys'].get(action, [])
        btn['pressed_keys'][action] = []
        specs = []
        gps = []
        for kind, val in items:
            if kind == 'key':
                scan, ext = get_key_spec(val)
                if scan:
                    specs.append((scan, ext))
            else:
                gps.append(val)
        if specs:
            self._release_specs(specs)
        for g in gps:
            self._release_gamepad(g)

    def _cancel_sequence(self, btn, action):
        for after_id in btn['seq_after_ids'].get(action, []):
            try: self.root.after_cancel(after_id)
            except: pass
        btn['seq_after_ids'][action] = []
        self._release_pressed(btn, action)

    def _release_gamepad(self, btn_name):
        if not self.gamepad or not VGAMEPAD_AVAILABLE: return
        try:
            if btn_name in GP_STICK_DIRS:
                # 独立摇杆方向：减计数 → 重算该侧摇杆目标值（另一侧完全不动）
                side, d = GP_STICK_DIRS[btn_name]
                with self._gp_lock:
                    c = self._stick_dir_hold[side][d]
                    self._stick_dir_hold[side][d] = c - 1 if c > 0 else 0
                    self._apply_sticks()
                return
            with self._gp_lock:
                btn_val = GP_BUTTONS[btn_name]
                self.gamepad.release_button(button=btn_val)
                if btn_name == 'LT': self.gamepad.left_trigger_float(0.0)
                elif btn_name == 'RT': self.gamepad.right_trigger_float(0.0)
                self.gamepad.update()
        except: pass

    def _press_gamepad(self, btn_name):
        if not self.gamepad or not VGAMEPAD_AVAILABLE: return
        try:
            if btn_name in GP_STICK_DIRS:
                side, d = GP_STICK_DIRS[btn_name]
                with self._gp_lock:
                    self._stick_dir_hold[side][d] += 1
                    self._apply_sticks()
                return
            with self._gp_lock:
                btn_val = GP_BUTTONS[btn_name]
                self.gamepad.press_button(button=btn_val)
                if btn_name == 'LT': self.gamepad.left_trigger_float(1.0)
                elif btn_name == 'RT': self.gamepad.right_trigger_float(1.0)
                self.gamepad.update()
        except: pass

    def _action_active(self, btn, action):
        """这个动作还该不该继续按住"""
        # 切换按下：只要没被第二次触发松掉，就一直按着（鼠标早就离开了也算）
        if btn.get(f'{action}_toggled'):
            return True
        if action == 'hover': return bool(btn.get('active_hover'))
        try:
            idx = self.buttons_config.index(btn)
        except ValueError:
            return False
        if action == 'lclick': return self.holding_btn_left == idx
        if action == 'rclick': return self.holding_btn_right == idx
        if action == 'mclick': return self.holding_btn_middle == idx
        return True

    def _execute_sequence_step(self, btn, seq, index, action):
        if index >= len(seq): return
        cmd, data = seq[index]
        cancel_on_release = btn.get(f'{action}_cancel_on_release', False)
        if cmd == 'delay':
            after_id = self.root.after(data, lambda: self._execute_sequence_step(btn, seq, index + 1, action))
            btn['seq_after_ids'][action].append(after_id)
            return

        # ★ 把「从这里开始连续的按键」一次性发出去：中间没有 delay 的多个键
        #   必须同批按下，否则 w+h 这种组合会先 W 后 H 差几毫秒，游戏认不出来。
        batch = []
        nxt = index
        while nxt < len(seq) and seq[nxt][0] == 'key':
            batch.append(seq[nxt][1])
            nxt += 1
        if not batch:
            nxt = index + 1        # 手柄指令：只前进一格，否则会原地无限重按

        if batch:
            specs = self._specs_of_names(batch)
            if specs:
                self._press_specs(specs)
            if self._action_active(btn, action):
                for name in batch:
                    if get_key_spec(name)[0]:
                        btn['pressed_keys'][action].append(('key', name))
            elif cancel_on_release:
                # 先放开本批（它们还没登记到 pressed_keys），再清旧账
                if specs:
                    self._release_specs(specs)
                self._cancel_sequence(btn, action)
                return
            else:
                if specs:
                    self.root.after(10, lambda s=list(specs): self._release_specs(s))
        else:
            # gamepad 指令：没有批量可言，按原样下发
            self._press_gamepad(data)
            if self._action_active(btn, action):
                btn['pressed_keys'][action].append(('gamepad', data))
            elif cancel_on_release:
                self._cancel_sequence(btn, action)
                return
            else:
                self.root.after(10, lambda: self._release_gamepad(data))

        after_id = self.root.after(1, lambda: self._execute_sequence_step(btn, seq, nxt, action))
        btn['seq_after_ids'][action].append(after_id)

    def start_hold_sequence(self, btn, keys_str, action):
        self._cancel_sequence(btn, action)
        seq = self._parse_sequence(keys_str)
        if not seq: return
        self._execute_sequence_step(btn, seq, 0, action)

    def release_hold(self, btn, action):
        if btn.get(f'{action}_cancel_on_release', False):
            self._cancel_sequence(btn, action)
        else:
            self._release_pressed(btn, action)

    def _toggle_action(self, btn, action, keys_str):
        """切换按下：触发一次按下并保持，再触发一次松开。

        和「按住」的区别：鼠标离开 / 松开按键都不放手，只有下一次触发才松。
        典型用途是 Ctrl / Shift / Alt —— 点一下锁住，再点一下解锁，
        不用一直把鼠标停在那个键上。
        """
        flag = f'{action}_toggled'
        if btn.get(flag):
            btn[flag] = False
            self._cancel_sequence(btn, action)     # 取消没走完的延迟步骤 + 松开已按下的键
            # 这一下是真的松开了：别的开了「一起松开」的按钮跟着松
            try:
                self._notify_other_release(btn)
            except Exception:
                logging.exception("一起松开失败")
            return False
        btn[flag] = True
        self.start_hold_sequence(btn, keys_str, action)
        return True

    def _clear_toggles(self):
        """把「切换按下」还按着的键全部松开（重绘 / 切模式 / 退出运行态时调用）。

        不清的话：切回编辑模式后 Ctrl 还压着，表现为"键盘卡键"。
        """
        for btn in list(self.buttons_config):
            if not isinstance(btn, dict):
                continue
            for action in ('hover', 'lclick', 'mclick', 'rclick'):
                if btn.get(f'{action}_toggled'):
                    btn[f'{action}_toggled'] = False
                    try:
                        self._cancel_sequence(btn, action)
                    except Exception:
                        logging.exception("切换按下释放失败")

    # ---- 按其他键后一起松开 ----
    def _action_really_held(self, idx, btn, action):
        """这个动作此刻是不是真的按着东西（键还压着 / 连点还在跑 / 还有没走完的步骤）。"""
        try:
            if (idx, action) in self._click_tokens:
                return True
            if btn['pressed_keys'].get(action):
                return True
            if btn['seq_after_ids'].get(action):
                return True
        except Exception:
            return True
        return False

    def _notify_other_release(self, src_btn):
        """别的按钮刚刚真的松开了：把开了「按其他键后一起松开」还按着的键一起放掉。

        例：Ctrl 是切换按下 + 一起松开，V 是普通按住 —— 按住 V 时 Ctrl 一直压着，
        松开 V 的那一刻 Ctrl 跟着松。src_btn 自己不算（自己松开不代表别人也要松）。
        """
        if getattr(self, '_releasing_others', False):
            return                      # 我们自己放掉的键不再往外传染，避免连环误松
        targets = []
        for b in list(self.buttons_config):
            if not isinstance(b, dict) or b is src_btn:
                continue
            for a in ('hover', 'lclick', 'mclick', 'rclick'):
                if b.get(f'{a}_toggled') and b.get(f'{a}_release_with_others'):
                    targets.append((b, a))
        if not targets:
            return
        self._releasing_others = True
        try:
            for b, a in targets:
                b[f'{a}_toggled'] = False
                try:
                    self._cancel_sequence(b, a)
                except Exception:
                    logging.exception("一起松开失败")
        finally:
            self._releasing_others = False

    def execute_wheel_sequence(self, keys_str):
        seq = self._parse_sequence(keys_str)
        if not seq: return
        def exec_step(i):
            if i >= len(seq): return
            cmd, data = seq[i]
            if cmd == 'delay':
                self.root.after(data, lambda: exec_step(i + 1))
            else:
                if cmd == 'key':
                    specs = self._specs_of_names([data])
                    if specs:
                        self._press_specs(specs)
                        self.root.after(10, lambda s=list(specs): self._release_specs(s))
                elif cmd == 'gamepad':
                    self._press_gamepad(data)
                    self.root.after(10, lambda: self._release_gamepad(data))
                exec_step(i + 1)
        exec_step(0)

    def _inject_press(self, seq):
        """只做注入，不碰任何 Tk 对象（工作线程里也能安全调用）

        同一个序列里没被 delay 隔开的键，全部合并成一次 SendInput，
        这样 w+h 是真正的「同一时刻按下」，不会差几毫秒。
        实测：i+q 就是 1 次 SendInput / 2 个事件 / 0.13ms 全下发完。
        """
        held = []
        keys = []
        gp_items = []
        extra = 0
        for cmd, data in seq:
            if cmd == 'delay':
                extra += max(0, int(data))
            elif cmd == 'key':
                # 记下 (扫描码, 扩展键)，松手时按同一组参数发，右 Ctrl 不会被松成左 Ctrl
                scan, ext = get_key_spec(data)
                if scan:
                    keys.append((scan, ext))
            elif cmd == 'gamepad':
                gp_items.append(data)
        # ★ 键盘永远排在第一位：vgamepad 是 COM 调用，一次 update() 可能 1~3ms，
        #   要是让它插在键盘前面，序列里只要带一个手柄键，后面所有键盘键都会被推后
        #   —— 这才会真的出现"多键之间有延迟"。
        if keys:
            self._press_specs(keys)
            held.extend(('key', sp) for sp in keys)
        for data in gp_items:
            self._press_gamepad(data)
            held.append(('gamepad', data))
        return held, extra

    def _inject_release(self, held):
        specs = [val for kind, val in held if kind == 'key']
        if specs:
            try:
                self._release_specs(specs)      # 一次批量松开
            except Exception:
                pass
        for kind, val in held:
            if kind != 'key':
                try:
                    self._release_gamepad(val)
                except Exception:
                    pass

    def _click_target_alive(self, idx, action_key, btn_ref):
        """连点循环的心跳检查：按钮还在、没被删、触发条件仍然成立"""
        try:
            if idx >= len(self.buttons_config): return False
            b = self.buttons_config[idx]
            if b is not btn_ref or not b or b.get('deleted'): return False
            if action_key == 'hover':
                return bool(b.get('active_hover'))
            vk = {'lclick': 0x01, 'rclick': 0x02, 'mclick': 0x04}.get(action_key)
            if vk is None: return False
            return (user32.GetAsyncKeyState(vk) & 0x8000) != 0
        except Exception:
            return False

    def _click_worker(self, idx, action_key, token, seq, interval, press_ms):
        """连点引擎：独立线程跑，绝对时间轴排程，不受界面卡顿影响"""
        key = (idx, action_key)
        try:
            btn_ref = self.buttons_config[idx]
        except Exception:
            return
        press_s = press_ms / 1000.0
        interval_s = interval / 1000.0
        next_at = time.perf_counter()
        try:
            while self._click_tokens.get(key) == token:
                if not self._click_target_alive(idx, action_key, btn_ref):
                    break
                held, extra = self._inject_press(seq)
                try:
                    target = time.perf_counter() + press_s + extra / 1000.0
                    while True:
                        rest = target - time.perf_counter()
                        if rest <= 0: break
                        time.sleep(rest if rest < 0.004 else 0.004)
                finally:
                    self._inject_release(held)
                next_at += interval_s
                now = time.perf_counter()
                if next_at < now + 0.001:
                    next_at = now + interval_s      # 掉拍了就重新对齐，不补连发
                while self._click_tokens.get(key) == token:
                    rest = next_at - time.perf_counter()
                    if rest <= 0: break
                    time.sleep(rest if rest < 0.004 else 0.004)
        except Exception:
            # 线程静默死掉是最难查的故障：至少留日志，并保证最后松一次手
            logging.exception("连点线程异常")
        finally:
            if self._click_tokens.get(key) == token:
                self._click_tokens.pop(key, None)

    def _start_click_loop(self, idx, action_key):
        if idx >= len(self.buttons_config): return
        btn = self.buttons_config[idx]
        if not btn or btn.get('deleted'): return
        keys_str = btn.get(action_key, '')
        if not keys_str: return
        seq = self._parse_sequence(keys_str)
        if not seq: return

        try: interval = int(btn.get(f'{action_key}_interval', 80))
        except: interval = 80
        interval = max(10, interval)
        try: press_ms = int(btn.get(f'{action_key}_press', CLICK_PRESS_MS))
        except: press_ms = CLICK_PRESS_MS
        # 按住时长必须短于间隔，否则上一次还没松手下一次又按下 -> 看起来就是"一直按着"
        if interval > 14:
            press_ms = max(6, min(press_ms, interval - 8))
        else:
            press_ms = max(6, min(press_ms, 8))

        self._stop_click_loop(idx, action_key)      # 先杀掉可能残留的旧循环
        self._cancel_sequence(btn, action_key)      # 再清掉按住模式遗留的定时链

        self._click_token_next += 1
        token = self._click_token_next
        self._click_tokens[(idx, action_key)] = token
        threading.Thread(target=self._click_worker,
                         args=(idx, action_key, token, seq, interval, press_ms),
                         daemon=True).start()

    def _stop_all_click_loops(self):
        """作废所有连点令牌，工作线程会在下一次心跳时自行退出"""
        self._click_tokens.clear()

    def _release_all_holds(self):
        """把所有按钮所有动作的「按住/连点/待执行定时链」全部清干净。
        进入悬浮球、切到编辑模式、导入配置之前都必须调一次：
        否则 hold 模式按下的键会一直压着不放（表现就是角色一直走、技能一直按着）。"""
        for idx, btn in enumerate(list(self.buttons_config)):
            if not isinstance(btn, dict):
                continue
            for action in ('hover', 'lclick', 'mclick', 'rclick'):
                try:
                    self._stop_click_loop(idx, action)
                except Exception:
                    pass
                try:
                    self._cancel_sequence(btn, action)
                except Exception:
                    pass
                btn[f'{action}_after_id'] = None
            btn['active_hover'] = False
        self._clear_toggles()
        self.holding_btn_left = None
        self.holding_btn_right = None
        self.holding_btn_middle = None
        # ★ 持有计数必须一起清：这里已经把上面登记过的键都松过了，
        #   留着旧计数会让之后的按键永远发不出 keyup（或者该松的时候不松）。
        with self._key_lock:
            self._key_hold.clear()
        # ★ 摇杆方向同理：所有键都松一遍之后，方向计数必须归零并把摇杆收回中位
        self._clear_stick_dirs()
        if self.gamepad and VGAMEPAD_AVAILABLE:
            try:
                with self._gp_lock:
                    self._apply_sticks()
            except Exception:
                pass

    def _stop_click_loop(self, idx, action_key):
        self._click_tokens.pop((idx, action_key), None)
        if 0 <= idx < len(self.buttons_config):
            btn = self.buttons_config[idx]
            if btn and btn.get(f'{action_key}_after_id'):
                try: self.root.after_cancel(btn[f'{action_key}_after_id'])
                except: pass
                btn[f'{action_key}_after_id'] = None

    def trigger_click(self, keys_str, press_ms=None):
        """一次真正的「按下 -> 保持 -> 松开」，返回本次按住时长(ms)。
        整条序列一起按下、一起松开；序列里的 delay 累加到按住时长上。"""
        if not keys_str: return 0
        seq = self._parse_sequence(keys_str)
        if not seq: return 0
        held, extra = self._inject_press(seq)
        hold_ms = (CLICK_PRESS_MS if press_ms is None else press_ms) + extra
        if not held:
            return hold_ms
        self.root.after(max(1, int(hold_ms)), lambda: self._inject_release(held))
        return hold_ms

    def on_mouse_wheel(self, event):
        if self.current_mode != 'run' or self.is_hidden: return
        abs_x = event.x_root
        abs_y = event.y_root
        rel_x = abs_x - self.win_x
        rel_y = abs_y - self.win_y
        direction = 'up' if event.delta > 0 else 'down'
        for btn in self.buttons_config:
            if btn.get('deleted'): continue
            if btn.get('shape') == 'circle':
                cx, cy, r = btn['x'], btn['y'], btn['r']
                if (rel_x - cx) ** 2 + (rel_y - cy) ** 2 <= r ** 2:
                    keys = btn.get('wheelup' if direction == 'up' else 'wheeldown')
                    if keys:
                        self.execute_wheel_sequence(keys)
                        self.canvas.itemconfigure(btn['id_poly'], fill=COLOR_ACCENT)
                        self.root.after(100, lambda b=btn: self.restore_btn_color(b))
            elif btn.get('shape') == 'glory_joystick':
                if btn['x'] <= rel_x < btn['x'] + btn['w'] and btn['y'] <= rel_y < btn['y'] + btn['h']:
                    keys = btn.get('wheelup' if direction == 'up' else 'wheeldown')
                    if keys: self.execute_wheel_sequence(keys)
            else:
                if btn['x'] <= rel_x < btn['x'] + btn['w'] and btn['y'] <= rel_y < btn['y'] + btn['h']:
                    if btn.get('role') == 'config_switch':
                        self._request_config_switch(
                            btn, 'wheelup' if direction == 'up' else 'wheeldown')
                        return
                    keys = btn.get('wheelup' if direction == 'up' else 'wheeldown')
                    if keys:
                        self.execute_wheel_sequence(keys)
                        self.canvas.itemconfigure(btn['id_poly'], fill=COLOR_ACCENT)
                        self.root.after(100, lambda b=btn: self.restore_btn_color(b))

    def restore_btn_color(self, btn):
        if not btn.get('deleted'):
            self.canvas.itemconfigure(btn['id_poly'], fill=self.body_fill(btn))

    def _schedule_loop(self, delay_ms):
        """记住心跳的 after id，退出时好取消掉。
        不取消的话 root.destroy() 之后 Tcl 会打一行 'invalid command name ...update_loop'。"""
        try:
            self._loop_after_id = self.root.after(delay_ms, self.update_loop)
        except Exception:
            self._loop_after_id = None

    # ---------- 主循环 (动态帧率) ----------
    # ---------- 主循环：慢速心跳 + 鼠标事件驱动 ----------
    def update_loop(self):
        """慢速心跳。高频触发改由鼠标事件驱动，这里只负责：
        兜底轮询、F12 退出、置顶、以及摇杆/荣耀摇杆在使用时的高频刷新。"""
        try:
            if not self.root.winfo_exists(): return
            self._frame_id += 1
            if self.current_mode != 'run' or not self.root.winfo_viewable():
                self._schedule_loop(self.tick_delay)
                return
            try:
                if user32.GetAsyncKeyState(0x7B) & 0x8000:
                    self.to_edit()
                    self._schedule_loop(200)
                    return
            except: pass

            # ★ 退回 1.6b：每帧都 lift，不再"每 10 帧一次"。
            #   1.6f 试过靠 -topmost 维持、10 帧才 lift 一次，但 topmost 只是 Z 序登记，
            #   全屏/独占游戏会把自己再抬上去，之后整块浮层被压在下面 → "按钮不响应"。
            #   每帧 lift 要多花 1%~2% CPU，但这是 1.6b 一直在用、最稳的方式。
            self.root.lift()
            # ★ 主浮层每帧抬到最顶，命中层必须跟着贴回去（否则它会掉到游戏下面，
            #   按钮镂空处点下去就落进游戏里了 —— 表现为"点按钮没反应"）。
            if self.hit_layer is not None:
                self._zstack_hit_below_main()
            self._frame()
        except Exception as e:
            logging.exception("主循环异常")
        try:
            busy = (self.glory_active_btn_idx is not None
                    or self.active_joystick_btn is not None
                    or self.ball_pressed
                    or self.ball_dragging)
            self._schedule_loop(8 if busy else self.tick_delay)
        except Exception:
            pass

    def _on_motion(self, event=None):
        """鼠标移动：按刷新率限流后驱动一帧。
        限流故意丢掉的是"中间帧"，最后一帧由 50ms 心跳和 <Leave> 事件兜底，
        不会让悬停状态停在错的地方。"""
        if self.current_mode != 'run': return
        if self.glory_active_btn_idx is not None: return   # 荣耀摇杆由 8ms 心跳独占
        now = time.perf_counter()
        if now - self._last_frame_ts < self._motion_min_gap: return
        self._last_frame_ts = now
        self._safe_frame()

    def _on_mouse_event(self, event=None):
        """左/右/中键按下与抬起：不节流，必须立刻进帧，否则会漏掉边沿触发"""
        if self.current_mode != 'run': return
        if self.glory_active_btn_idx is not None: return
        self._last_frame_ts = time.perf_counter()
        self._safe_frame()

    def _on_mouse_enter_leave(self, event=None):
        """进入/离开不透明区域：重新读一次真实光标位置，立刻修正悬停状态"""
        if self.current_mode != 'run': return
        if self.glory_active_btn_idx is not None: return
        self._last_frame_ts = time.perf_counter()
        self._safe_frame()

    def _safe_frame(self):
        # 事件回调里的异常不能往上抛：一抛这帧就废了，状态机会停在半路
        self._frame_id += 1
        try:
            self._frame()
        except Exception:
            logging.exception("鼠标事件帧异常")

    def _frame(self, abs_x=None, abs_y=None):
        """一整帧的按钮逻辑。慢速心跳和鼠标事件都走这里，保证只有一套状态机。"""
        if self.current_mode != 'run': return
        if abs_x is None or abs_y is None:
            abs_x, abs_y = self.root.winfo_pointerxy()
        win_x = self.root.winfo_rootx()
        win_y = self.root.winfo_rooty()
        rel_x = abs_x - win_x
        rel_y = abs_y - win_y
        left_is_down = (user32.GetAsyncKeyState(0x01) & 0x8000) != 0
        right_is_down = (user32.GetAsyncKeyState(0x02) & 0x8000) != 0
        middle_is_down = (user32.GetAsyncKeyState(0x04) & 0x8000) != 0

        if not self.is_hidden and not self.glory_left_active:
            if 0 <= rel_x <= self.win_w and 0 <= rel_y <= self.win_h:
                self.update_cursor_visuals(rel_x, rel_y)
            else:
                self.canvas.delete("v_cursor")
                self.cursor_initialized = False
        else:
            self.canvas.delete("v_cursor")
            self.cursor_initialized = False

        # ---------- 荣耀摇杆专属 ----------
        if self.glory_active_btn_idx is not None:
            btn = self.buttons_config[self.glory_active_btn_idx]

            # 左键
            if left_is_down and not self.left_was_down and not self.glory_left_active:
                self.glory_left_active = True
                self._create_glory_elements(btn, rel_x - btn['x'], rel_y - btn['y'])
            elif left_is_down and self.glory_left_active:
                with self._gp_lock:
                    self._update_glory_joy(btn, abs_x, abs_y)
            elif not left_is_down and self.glory_left_active:
                self._deactivate_left_glory_only()

            # 右键
            if right_is_down:
                if not self.glory_right_held:
                    self.glory_right_held = True
                    self.holding_btn_right = self.glory_active_btn_idx
                    if btn.get('rclick_mode') == 'click':
                        self._start_click_loop(self.glory_active_btn_idx, 'rclick')
                    elif btn.get('rclick_mode') == 'toggle':
                        self._toggle_action(btn, 'rclick', btn['rclick'])
                    else:
                        self.start_hold_sequence(btn, btn['rclick'], 'rclick')
            else:
                if self.glory_right_held:
                    self.glory_right_held = False
                    self.holding_btn_right = None
                    was_held = self._action_really_held(self.glory_active_btn_idx, btn, 'rclick')
                    if btn.get('rclick_mode') == 'click':
                        self._stop_click_loop(self.glory_active_btn_idx, 'rclick')
                    elif btn.get('rclick_mode') == 'toggle':
                        pass        # 切换按下：松开鼠标不松键
                    else:
                        self.release_hold(btn, 'rclick')
                    if was_held and btn.get('rclick_mode') != 'toggle':
                        try:
                            self._notify_other_release(btn)
                        except Exception:
                            logging.exception("一起松开失败")

            # 中键
            if middle_is_down:
                if not self.glory_middle_held:
                    self.glory_middle_held = True
                    self.holding_btn_middle = self.glory_active_btn_idx
                    if btn.get('mclick_mode') == 'click':
                        self._start_click_loop(self.glory_active_btn_idx, 'mclick')
                    elif btn.get('mclick_mode') == 'toggle':
                        self._toggle_action(btn, 'mclick', btn.get('mclick', ''))
                    else:
                        self.start_hold_sequence(btn, btn.get('mclick', ''), 'mclick')
            else:
                if self.glory_middle_held:
                    self.glory_middle_held = False
                    self.holding_btn_middle = None
                    was_held = self._action_really_held(self.glory_active_btn_idx, btn, 'mclick')
                    if btn.get('mclick_mode') == 'click':
                        self._stop_click_loop(self.glory_active_btn_idx, 'mclick')
                    elif btn.get('mclick_mode') == 'toggle':
                        pass        # 切换按下：松开鼠标不松键
                    else:
                        self.release_hold(btn, 'mclick')
                    if was_held and btn.get('mclick_mode') != 'toggle':
                        try:
                            self._notify_other_release(btn)
                        except Exception:
                            logging.exception("一起松开失败")

            if (not self.glory_left_active and not self.glory_right_held and not self.glory_middle_held):
                self.glory_active_btn_idx = None

            self.left_was_down = left_is_down
            self.right_was_down = right_is_down
            self.middle_was_down = middle_is_down
            return

        # ---------- 隐藏模式 ----------
        if self.is_hidden:
            self._process_hidden_mode(abs_x, abs_y, rel_x, rel_y, left_is_down, middle_is_down)
            self.left_was_down = left_is_down
            self.right_was_down = right_is_down      # ★ 三个都要同步，否则右键状态会卡在 True
            self.middle_was_down = middle_is_down
            return

        # ---------- 系统按钮 ----------
        if left_is_down and not self.left_was_down:
            if 10 <= rel_x <= 90 and 10 <= rel_y <= 45:
                self.to_edit()
                self.left_was_down = True
                self.right_was_down = right_is_down
                self.middle_was_down = middle_is_down
                return
            if 100 <= rel_x <= 180 and 10 <= rel_y <= 45:
                self.to_hide()
                self.left_was_down = True
                self.right_was_down = right_is_down
                self.middle_was_down = middle_is_down
                return

        # ---------- 右键/中键直接触发荣耀摇杆 ----------
        if right_is_down and not self.right_was_down:
            for idx, btn in enumerate(self.buttons_config):
                if btn.get('deleted') or btn.get('shape') != 'glory_joystick': continue
                if btn['x'] <= rel_x < btn['x'] + btn['w'] and btn['y'] <= rel_y < btn['y'] + btn['h']:
                    self.glory_active_btn_idx = idx
                    self.glory_right_held = True
                    self.holding_btn_right = idx
                    if btn.get('rclick_mode') == 'click':
                        self._start_click_loop(idx, 'rclick')
                    else:
                        self.start_hold_sequence(btn, btn['rclick'], 'rclick')
                    break
        if middle_is_down and not self.middle_was_down:
            for idx, btn in enumerate(self.buttons_config):
                if btn.get('deleted') or btn.get('shape') != 'glory_joystick': continue
                if btn['x'] <= rel_x < btn['x'] + btn['w'] and btn['y'] <= rel_y < btn['y'] + btn['h']:
                    self.glory_active_btn_idx = idx
                    self.glory_middle_held = True
                    self.holding_btn_middle = idx
                    if btn.get('mclick_mode') == 'click':
                        self._start_click_loop(idx, 'mclick')
                    else:
                        self.start_hold_sequence(btn, btn.get('mclick', ''), 'mclick')
                    break

        # ---------- 左键激活荣耀摇杆 ----------
        if left_is_down and not self.left_was_down:
            for idx, btn in enumerate(self.buttons_config):
                if btn.get('deleted') or btn.get('shape') != 'glory_joystick': continue
                if btn['x'] <= rel_x < btn['x'] + btn['w'] and btn['y'] <= rel_y < btn['y'] + btn['h']:
                    self.glory_active_btn_idx = idx
                    self.glory_left_active = True
                    self._create_glory_elements(btn, rel_x - btn['x'], rel_y - btn['y'])
                    self.left_was_down = True
                    return

        # ---------- 普通按钮与圆形摇杆 ----------
        self._process_run_buttons(rel_x, rel_y, left_is_down, right_is_down, middle_is_down)
        with self._gp_lock:
            self._update_gamepad()
        self.left_was_down = left_is_down
        self.right_was_down = right_is_down
        self.middle_was_down = middle_is_down

    # ---------- 悬浮球（隐藏态）交互 ----------
    BALL_SIZE = 80
    BALL_CX, BALL_CY, BALL_R = 40, 40, 25
    BALL_TEXT_BOX = (18, 60, 62, 80)       # 球下方「展开」两个字的可点范围
    BALL_DRAG_THRESHOLD = 3                # 位移超过这么多像素才算拖（否则算点击）

    def _ball_hit(self, rel_x, rel_y):
        """光标是否落在球的可点区域（圆 + 下方文字）。
        运行态隐藏时窗口是色键透明的：只有球是实像素，别处按下会穿透给游戏。
        心跳轮询读的是全局鼠标状态，拿不到"点在哪"，所以必须按几何位置判断，
        否则在游戏里随便一点，球就跟着光标跑了。"""
        dx = rel_x - self.BALL_CX
        dy = rel_y - self.BALL_CY
        if dx * dx + dy * dy <= self.BALL_R * self.BALL_R:
            return True
        x0, y0, x1, y1 = self.BALL_TEXT_BOX
        return x0 <= rel_x <= x1 and y0 <= rel_y <= y1

    def _clamp_ball(self, x, y):
        s_w = self.root.winfo_screenwidth()
        s_h = self.root.winfo_screenheight()
        n = self.BALL_SIZE
        return max(0, min(s_w - n, int(x))), max(0, min(s_h - n, int(y)))

    def _move_ball_to(self, new_x, new_y):
        new_x, new_y = self._clamp_ball(new_x, new_y)
        self.root.geometry(f"{self.BALL_SIZE}x{self.BALL_SIZE}+{new_x}+{new_y}")
        self.ball_x, self.ball_y = new_x, new_y

    def _process_hidden_mode(self, abs_x, abs_y, rel_x, rel_y, left, middle):
        """隐藏态：按住球拖动 = 移动；短按一下（没拖过、<0.3s）= 展开。

        ★ 这里原来有两套拖动实现同时跑：canvas 上 tag_bind 的 on_ball_down/move/up
          和本函数，各自记状态，出了三个 bug：
            ① 拖动完 dragging_ball 从不清零 → 下一次点击被 on_ball_up 判成"拖过"，
               且心跳 busy 永远为真，一直 8ms 空转；
            ② 快速拖动（按住到松手 <0.3s）心跳这边只看时间不看位移 → 松手就把球展开；
            ③ 隐藏后 1s 锁定期内按下并长按拖动：按下边沿发生在锁内被丢掉，锁结束后
               也不补，整次拖动毫无反应。
          现在只有本函数一套：按下边沿 → 记起点；位移过阈值才算拖；松手时没拖过且短才展开。
        """
        now = time.time()
        locked = now < self.ball_locked_until

        if left:
            if not self.ball_pressed:
                # 按下边沿：只有落点在球上才接管（鼠标在别处按，球不动也不展开）
                if self._ball_hit(rel_x, rel_y):
                    self.ball_pressed = True
                    self.ball_dragging = False
                    self.ball_drag_start_x = abs_x
                    self.ball_drag_start_y = abs_y
                    self.ball_win_start_x = self.root.winfo_x()
                    self.ball_win_start_y = self.root.winfo_y()
                    self.ball_click_time = now
                    # 刚隐藏那 0.15s 内按下的：先记着但不认作点击（可能是隐藏那一下的残影），
                    # 锁一结束如果还按着，再放行拖动 —— 不能把整次长按吞掉。
                    self.ball_armed = not locked
                    self.ball_click_ok = not locked
                return
            if not self.ball_armed:
                if locked:
                    return                      # 锁内先不动；松手也没它的事
                # 锁期间按下并一直按到锁结束：以按下时的位置为起点接管，
                # 球会跟上来贴住光标（不会突然跳），但不认作点击
                self.ball_armed = True
                self.ball_dragging = False
            if not self.ball_dragging:
                dx0 = abs_x - self.ball_drag_start_x
                dy0 = abs_y - self.ball_drag_start_y
                if abs(dx0) > self.BALL_DRAG_THRESHOLD or abs(dy0) > self.BALL_DRAG_THRESHOLD:
                    self.ball_dragging = True
            if self.ball_dragging:
                dx = abs_x - self.ball_drag_start_x
                dy = abs_y - self.ball_drag_start_y
                self._move_ball_to(self.ball_win_start_x + dx, self.ball_win_start_y + dy)
            return

        # 松手（只在真的接管过这次按下时才处理）
        if self.ball_pressed:
            was_click = (self.ball_click_ok and not self.ball_dragging
                         and (now - self.ball_click_time < 0.3))
            self.ball_pressed = False
            self.ball_armed = False
            self.ball_dragging = False
            self.ball_click_ok = True
            if was_click:
                self.to_show()

    def _reassert_hover(self, idx, btn):
        """整帧被跳过之后：确认这个按钮该按的键还按着。
        只有确实丢了才补按，而且补按不先松手 —— 避免按着 W 跑动时被松开一瞬间。"""
        try:
            if btn.get('hover_mode') == 'click':
                if (idx, 'hover') not in self._click_tokens:
                    self._start_click_loop(idx, 'hover')
                return
            if btn.get('hover_mode') == 'toggle' and not btn.get('hover_toggled'):
                return          # 切换按下、当前是"松开"那一半：鼠标停在上面也不该按
            seq_str = (btn.get('hover') or '').strip()
            if not seq_str:
                return
            if not btn['pressed_keys'].get('hover'):
                self.start_hold_sequence(btn, seq_str, 'hover')
        except Exception:
            logging.exception("悬停补按失败")

    def _process_run_buttons(self, rel_x, rel_y, left, right, middle):
        # ★ 自愈：如果上一帧/前几帧整个按钮处理被跳过了（切模式、荣耀摇杆激活、悬浮球、
        #   系统按钮返回、主循环异常），状态机可能停在半路。
        #   注意不能"先全部松手再重按"：那样按着 W 跑动时会被松开一瞬间（游戏里就是卡顿）。
        #   现在的做法是：指针已经不在的按钮照常松开；还在指针下面的按钮只做「补按」，
        #   键确实丢了才补，没丢就一个都不动。
        skipped = (self._frame_id - self._last_buttons_frame) > 1

        active_joy = None
        active_joy_type = None
        for idx, btn in enumerate(self.buttons_config):
            if btn.get('deleted'): continue
            if btn.get('shape') == 'circle':
                cx, cy, r = btn['x'], btn['y'], btn['r']
                if (rel_x - cx) ** 2 + (rel_y - cy) ** 2 <= r ** 2:
                    active_joy = idx
                    active_joy_type = btn.get('joystick', 'left')
                    break
            elif btn.get('shape') == SQUARE_STICK_SHAPE:
                if (btn['x'] <= rel_x < btn['x'] + btn['w']
                        and btn['y'] <= rel_y < btn['y'] + btn['h']):
                    active_joy = idx
                    active_joy_type = btn.get('joystick', 'left')
                    break
        prev_joy = self.active_joystick_btn
        self.active_joystick_btn = active_joy
        self.active_joystick_type = active_joy_type
        # 指针离开方形摇杆：帽回中位（不然会停在最后推到的位置，看着像还按着）
        if (prev_joy is not None and prev_joy != active_joy
                and prev_joy < len(self.buttons_config)):
            pbtn = self.buttons_config[prev_joy]
            if pbtn.get('shape') == SQUARE_STICK_SHAPE:
                self._update_square_cap(pbtn,
                                        pbtn['x'] + pbtn['w'] / 2.0,
                                        pbtn['y'] + pbtn['h'] / 2.0)
        # ★ 本帧真正要松开的按钮先记下来，等所有「新按下的」都按完之后再统一松。
        #   同一帧里从「w+h」滑到「w+a+h」时，w 的持有计数不会掉到 0，
        #   也就不会在游戏里出现一帧的闪断（原来按索引顺序可能先松后按）。
        stale = []
        for idx, btn in enumerate(self.buttons_config):
            if btn.get('deleted') or btn.get('shape') == 'glory_joystick': continue
            if btn.get('shape') == 'circle':
                cx, cy, r = btn['x'], btn['y'], btn['r']
                in_x = (rel_x - cx) ** 2 + (rel_y - cy) ** 2 <= r ** 2
            else:
                in_x = (btn['x'] <= rel_x < btn['x'] + btn['w'] and btn['y'] <= rel_y < btn['y'] + btn['h'])
            target_state = 'normal'
            if in_x:
                target_state = 'hover'
                if left: target_state = 'active_left'
                if right: target_state = 'active_right'
                if middle: target_state = 'active_middle'
            # 切换按下还按着的那一半：不管鼠标在不在上面，都按「按下」的样子亮着
            if any(btn.get(f'{a}_toggled') for a in ('hover', 'lclick', 'rclick', 'mclick')):
                if 'active' not in target_state:
                    target_state = 'active_left'
            if btn.get('last_visual_state') != target_state:
                is_knob = btn.get('shape') == 'circle'
                outline = COLOR_RUN_STROKE
                width = 2
                fill = self.body_fill(btn)      # 运行模式：按钮中间镂空，只留边框和文字
                # 圆形摇杆中间是浅色渐变盘，字得用深色；其余是镂空，用浅色字
                text_fill = COLOR_KNOB_TEXT if is_knob else COLOR_TEXT
                if target_state != 'normal':
                    outline = COLOR_ACCENT
                    width = 3
                    if not is_knob:
                        text_fill = COLOR_ACCENT_HI
                    if 'active' in target_state:
                        outline = COLOR_ACTIVE
                        if not is_knob:
                            text_fill = COLOR_ACTIVE
                self.canvas.itemconfigure(btn['id_poly'], outline=outline, width=width, fill=fill)
                self.canvas.itemconfigure(btn['id_text'], fill=text_fill)
                btn['last_visual_state'] = target_state
            if not in_x:
                # 状态位不要在这里翻：万一后面这一帧抛异常，release 就没人做了，
                # 键会永久卡住（active_hover=False 下一帧也不会再补松）。统一放到延迟块里翻。
                if btn['active_hover']:
                    stale.append((idx, btn))
                continue
            if skipped and btn['active_hover']:
                self._reassert_hover(idx, btn)      # 键丢了就补按，没丢不动
            # 切换配置按钮：按下不发按键，改成"换一套按钮"。
            # 悬浮一律不触发 —— 鼠标路过就换配置是灾难级误触。
            is_switch_btn = btn.get('role') == 'config_switch'
            if not is_switch_btn and not btn['active_hover']:
                btn['active_hover'] = True
                if btn.get('hover_mode') == 'click':
                    self._start_click_loop(idx, 'hover')
                elif btn.get('hover_mode') == 'toggle':
                    self._toggle_action(btn, 'hover', btn['hover'])
                else:
                    self.start_hold_sequence(btn, btn['hover'], 'hover')
            if left and not self.left_was_down:
                self.holding_btn_left = idx
                if is_switch_btn:
                    self._request_config_switch(btn, 'lclick')
                elif btn.get('lclick_mode') == 'click':
                    self._start_click_loop(idx, 'lclick')
                elif btn.get('lclick_mode') == 'toggle':
                    self._toggle_action(btn, 'lclick', btn['lclick'])
                else:
                    self.start_hold_sequence(btn, btn['lclick'], 'lclick')
            if right and not self.right_was_down:
                self.holding_btn_right = idx
                if is_switch_btn:
                    self._request_config_switch(btn, 'rclick')
                elif btn.get('rclick_mode') == 'click':
                    self._start_click_loop(idx, 'rclick')
                elif btn.get('rclick_mode') == 'toggle':
                    self._toggle_action(btn, 'rclick', btn['rclick'])
                else:
                    self.start_hold_sequence(btn, btn['rclick'], 'rclick')
            if middle and not self.middle_was_down:
                self.holding_btn_middle = idx
                if is_switch_btn:
                    self._request_config_switch(btn, 'mclick')
                elif btn.get('mclick_mode') == 'click':
                    self._start_click_loop(idx, 'mclick')
                elif btn.get('mclick_mode') == 'toggle':
                    self._toggle_action(btn, 'mclick', btn.get('mclick', ''))
                else:
                    self.start_hold_sequence(btn, btn.get('mclick', ''), 'mclick')
        # 松开本帧真正离开的按钮。放在最后一步：这样同一帧内「新按下的」已经先执行，
        # 共用键的持有计数就不会被"先松后按"短暂清零。
        for idx, btn in stale:
            was_held = self._action_really_held(idx, btn, 'hover')
            try:
                if btn.get('hover_mode') == 'click':
                    self._stop_click_loop(idx, 'hover')
                elif btn.get('hover_mode') == 'toggle':
                    pass        # 切换按下：鼠标离开不松手，等下一次触发
                else:
                    self.release_hold(btn, 'hover')
            except Exception:
                # 松手失败就先别翻状态位：下一帧它还会进 stale 再试一次，
                # 翻了的话这一帧之后既没人松手、也没人会补按，键就永久卡住了。
                logging.exception("悬停释放失败")
            else:
                btn['active_hover'] = False
                # 真的松开了（切换按下那种"不松手"的不算）→ 通知开了「一起松开」的按钮
                if was_held and btn.get('hover_mode') != 'toggle':
                    try:
                        self._notify_other_release(btn)
                    except Exception:
                        logging.exception("一起松开失败")
        if not left and self.left_was_down and self.holding_btn_left is not None:
            idx = self.holding_btn_left
            if 0 <= idx < len(self.buttons_config):
                btn = self.buttons_config[idx]
                # ★ 不再判断 deleted / shape：按钮就算被删了、是荣耀摇杆，
                #   已经按下去的键也必须放掉，否则会一直卡在按下状态
                was_held = self._action_really_held(idx, btn, 'lclick')
                if btn.get('lclick_mode') == 'click':
                    self._stop_click_loop(idx, 'lclick')
                elif btn.get('lclick_mode') == 'toggle':
                    pass        # 切换按下：松开鼠标不松键
                else:
                    self.release_hold(btn, 'lclick')
                if was_held and btn.get('lclick_mode') != 'toggle':
                    try:
                        self._notify_other_release(btn)
                    except Exception:
                        logging.exception("一起松开失败")
            self.holding_btn_left = None
        if not right and self.right_was_down and self.holding_btn_right is not None:
            idx = self.holding_btn_right
            if 0 <= idx < len(self.buttons_config):
                btn = self.buttons_config[idx]
                was_held = self._action_really_held(idx, btn, 'rclick')
                if btn.get('rclick_mode') == 'click':
                    self._stop_click_loop(idx, 'rclick')
                elif btn.get('rclick_mode') == 'toggle':
                    pass        # 切换按下：松开鼠标不松键
                else:
                    self.release_hold(btn, 'rclick')
                if was_held and btn.get('rclick_mode') != 'toggle':
                    try:
                        self._notify_other_release(btn)
                    except Exception:
                        logging.exception("一起松开失败")
            # ★ 和左边保持一致：无论按钮还在不在，holding 都要清。
            #   放在 if 里面的话，按钮被删掉时 holding 永远清不掉。
            self.holding_btn_right = None
        if not middle and self.middle_was_down and self.holding_btn_middle is not None:
            idx = self.holding_btn_middle
            if 0 <= idx < len(self.buttons_config):
                btn = self.buttons_config[idx]
                was_held = self._action_really_held(idx, btn, 'mclick')
                if btn.get('mclick_mode') == 'click':
                    self._stop_click_loop(idx, 'mclick')
                elif btn.get('mclick_mode') == 'toggle':
                    pass        # 切换按下：松开鼠标不松键
                else:
                    self.release_hold(btn, 'mclick')
                if was_held and btn.get('mclick_mode') != 'toggle':
                    try:
                        self._notify_other_release(btn)
                    except Exception:
                        logging.exception("一起松开失败")
            self.holding_btn_middle = None
        self._last_buttons_frame = self._frame_id     # 本帧完整走完

    def _update_gamepad(self):
        if not self.gamepad or not VGAMEPAD_AVAILABLE: return
        if self.glory_active_btn_idx is not None: return
        if self.active_joystick_btn is None:
            # 没有在用屏幕模拟摇杆：把方向键按住的摇杆目标值下发（没按就是回中）
            self._apply_sticks()
            return
        btn = self.buttons_config[self.active_joystick_btn]
        rel_x = self.root.winfo_pointerx() - self.root.winfo_rootx()
        rel_y = self.root.winfo_pointery() - self.root.winfo_rooty()
        if btn.get('shape') == SQUARE_STICK_SHAPE:
            # 方形摇杆：横轴、纵轴各自独立夹到 ±1 —— 四角可以同时拉满
            x, y, w, h = btn['x'], btn['y'], btn['w'], btn['h']
            x_val, y_val = square_stick_output(rel_x - (x + w / 2.0),
                                               rel_y - (y + h / 2.0),
                                               min(w, h) / 2.0)
            self._update_square_cap(btn, rel_x, rel_y)
        else:
            cx, cy, r = btn['x'], btn['y'], btn['r']
            x_val, y_val = circle_stick_output(rel_x - cx, rel_y - cy, r)
        # 只覆盖这一段模拟摇杆负责的那一侧；另一侧照旧由 gp:RSxx / gp:LSxx 方向键控制
        if self.active_joystick_type == 'left':
            self._apply_sticks(left=(x_val, y_val))
        else:
            self._apply_sticks(right=(x_val, y_val))


# ================= 硬件输入辅助 =================
PUL = ctypes.POINTER(ctypes.c_ulong)
class KeyBdInput(ctypes.Structure):
    _fields_ = [("wVk", ctypes.c_ushort), ("wScan", ctypes.c_ushort),
                ("dwFlags", ctypes.c_ulong), ("time", ctypes.c_ulong),
                ("dwExtraInfo", PUL)]
class HardwareInput(ctypes.Structure):
    _fields_ = [("uMsg", ctypes.c_ulong), ("wParamL", ctypes.c_short),
                ("wParamH", ctypes.c_ushort)]
class MouseInput(ctypes.Structure):
    _fields_ = [("dx", ctypes.c_long), ("dy", ctypes.c_long),
                ("mouseData", ctypes.c_ulong), ("dwFlags", ctypes.c_ulong),
                ("time", ctypes.c_ulong), ("dwExtraInfo", PUL)]
class Input_I(ctypes.Union):
    _fields_ = [("ki", KeyBdInput), ("mi", MouseInput), ("hi", HardwareInput)]
class Input(ctypes.Structure):
    _fields_ = [("type", ctypes.c_ulong), ("ii", Input_I)]
SendInput = ctypes.windll.user32.SendInput

# SendInput 的扫描码注入标志位
KEYEVENTF_EXTENDEDKEY = 0x0001   # 扩展键（E0 前缀），必须靠这个标志表达，不能写进 wScan
KEYEVENTF_KEYUP       = 0x0002   # 抬起
KEYEVENTF_SCANCODE    = 0x0008   # 用 wScan 而不是 wVk

def inject_key_events(items, up=False):
    """一次 SendInput 下发多个按键事件：同一个批次进来，系统看到的就是「同一时刻」。

    为什么必须批量：序列里的多个键（比如 w+h）如果一条一条 SendInput 发，
    两次调用之间至少隔一次系统调用 + 事件队列调度，实测差 2~8ms，
    游戏那边就是先按 W 再按 H，需要同时按的组合技会失败。
    items = [(扫描码, 是否扩展键), ...]"""
    items = [(int(s), bool(e)) for s, e in items if s]
    if not items:
        return
    n = len(items)
    arr = (Input * n)()
    extra = ctypes.c_ulong(0)          # 必须活到 SendInput 调用结束，别写成临时变量
    base = KEYEVENTF_SCANCODE | (KEYEVENTF_KEYUP if up else 0)
    for i, (scan, ext) in enumerate(items):
        ii_ = Input_I()
        ii_.ki = KeyBdInput(0, scan, base | (KEYEVENTF_EXTENDEDKEY if ext else 0),
                            0, ctypes.pointer(extra))
        arr[i] = Input(ctypes.c_ulong(1), ii_)
    SendInput(n, arr, ctypes.sizeof(Input))

def PressKeys(specs):
    inject_key_events(specs, up=False)

def ReleaseKeys(specs):
    inject_key_events(specs, up=True)

def PressKey(hexKeyCode, extended=False):
    inject_key_events([(hexKeyCode, extended)], up=False)

def ReleaseKey(hexKeyCode, extended=False):
    inject_key_events([(hexKeyCode, extended)], up=True)

# 虚拟键盘上的标签名和 keyboard 库的键名对不上时，这里做一层别名映射。
# 不做映射的话 get_scan_code 会返回 0，而注入侧遇到 0 直接跳过 ->
# 表现就是"这个键点了完全没反应"，而且没有任何报错，极难排查。
# 已知：Caps 保存时转小写变成 'caps'、PgDn 变成 'pgdn'，库都不认。
SCAN_ALIASES = {
    'caps': 'caps lock',
    'capslock': 'caps lock',
    'pgdn': 'page down',
    'pgdown': 'page down',
    'pgup': 'page up',
    'del': 'delete',
    'ins': 'insert',
    # 左右修饰键（虚拟键盘上分成 L/R 两组）
    'lshift': 'left shift',
    'rshift': 'right shift',
    'lctrl': 'left ctrl',
    'rctrl': 'right ctrl',
    'lalt': 'left alt',
    'ralt': 'right alt',
    'leftshift': 'left shift',
    'rightshift': 'right shift',
    'leftctrl': 'left ctrl',
    'rightctrl': 'right ctrl',
    'leftalt': 'left alt',
    'rightalt': 'right alt',
}

# 显式扫描码表（Set 2 标准值）。为什么不全靠 keyboard 库？
# 它返回的候选列表顺序不可靠，实测这几处直接取 [0] 是错的：
#   '-'      -> (0x4A, 0x0C)      [0] 是小键盘减号，主键盘减号是 0x0C
#   '/'      -> (0xE035, 0x35)    [0] 带 E0 前缀
#   'up'     -> (0x48,)           少了扩展标志，会被系统当成小键盘 8
#   'right ctrl' -> (0xE11D, 0x1D, 0xE01D)  [0] 是 Pause 的前缀组合
# 所以虚拟键盘上出现过的键全部在这里写死。0xE0xx 表示「扩展键」，注入时会拆成
# 低字节扫描码 + KEYEVENTF_EXTENDEDKEY —— 直接把 0xE01D 塞进 wScan 是不行的，
# Windows 不认，会截成 0x1D，于是右 Ctrl 被当成左 Ctrl。
SCAN_PATCH = {
    'esc': 0x01,
    'backspace': 0x0E, 'tab': 0x0F, 'enter': 0x1C, 'space': 0x39,
    'caps lock': 0x3A, 'capslock': 0x3A,
    '`': 0x29, '-': 0x0C, '=': 0x0D,
    '[': 0x1A, ']': 0x1B, '\\': 0x2B,
    ';': 0x27, "'": 0x28, ',': 0x33, '.': 0x34, '/': 0x35,
    # 修饰键：左右分开
    'left shift': 0x2A, 'shift': 0x2A,
    'right shift': 0x36,
    'left ctrl': 0x1D, 'ctrl': 0x1D, 'left control': 0x1D, 'control': 0x1D,
    'right ctrl': 0xE01D,
    'left alt': 0x38, 'alt': 0x38,
    'right alt': 0xE038,
    'left windows': 0xE05B, 'windows': 0xE05B, 'win': 0xE05B, 'cmd': 0xE05B,
    'right windows': 0xE05C,
    # 导航键：全是扩展键
    'insert': 0xE052, 'delete': 0xE053, 'home': 0xE047, 'end': 0xE04F,
    'page up': 0xE049, 'page down': 0xE051,
    'up': 0xE048, 'down': 0xE050, 'left': 0xE04B, 'right': 0xE04D,
    # NumLock 是「不带 E0」的 0x45（实测 0xE045 系统翻译不出键码）。
    # PrintScreen 要 E0 2A E0 B7 这种组合序列，单发扫描码不生效，
    # 它也不在虚拟键盘上，所以不写进表里，交给库的默认行为。
    'num lock': 0x45, 'menu': 0xE05D,
}
# 字母 / 数字 / F1~F12 有规律，算出来，避免手写错
for _i, _ch in enumerate("qwertyuiop"):
    SCAN_PATCH[_ch] = 0x10 + _i
for _i, _ch in enumerate("asdfghjkl"):
    SCAN_PATCH[_ch] = 0x1E + _i
for _i, _ch in enumerate("zxcvbnm"):
    SCAN_PATCH[_ch] = 0x2C + _i
for _i, _ch in enumerate("1234567890"):
    SCAN_PATCH[_ch] = 0x02 + _i
for _i in range(1, 13):
    SCAN_PATCH[f'f{_i}'] = 0x3A + _i if _i <= 10 else (0x57 if _i == 11 else 0x58)

# 库返回的候选里，落在这一段的多半是小键盘版本（'+' '-' '*' '/' 数字 7~9 等）
_NUMPAD_SCAN = set(range(0x47, 0x54))

_BAD_KEY_NAMES = set()


def get_key_spec(key_name):
    """键名 -> (扫描码, 是否扩展键)。扫描码为 0 表示这个名字不认识。"""
    try:
        raw = str(key_name).strip().lower()
        name = SCAN_ALIASES.get(raw, raw)
        code = SCAN_PATCH.get(name)
        if code is None:
            # 表里没有的（用户手输的 f13、numpad 5 之类）退回库查询。
            # 优先挑「非小键盘」的候选，避免 '-' 被选成小键盘减号。
            codes = list(keyboard.key_to_scan_codes(name)) or []
            plain = [c for c in codes if c <= 0xFF and c not in _NUMPAD_SCAN]
            code = (plain or [c for c in codes if c <= 0xFF] or codes)[0] if codes else 0
        if not code:
            if raw not in _BAD_KEY_NAMES:
                _BAD_KEY_NAMES.add(raw)
                logging.warning(f"无法识别的按键名: {key_name!r}，这个键不会生效")
            return 0, False
        if code > 0xFF:                 # 0xE0xx -> 扩展键
            return (code & 0xFF), True
        return code, False
    except Exception:
        # 只记一次，避免 hold/连点时每帧刷日志
        if key_name not in _BAD_KEY_NAMES:
            _BAD_KEY_NAMES.add(key_name)
            logging.warning(f"无法识别的按键名: {key_name!r}，这个键不会生效")
        return 0, False


def get_scan_code(key_name):
    """兼容形式：扩展键返回 0xE0xx 单值。真正注入请用 get_key_spec。"""
    scan, ext = get_key_spec(key_name)
    return (0xE000 | scan) if ext else scan

# 说明：业务代码一律走 FloatingApp._press_specs / _release_specs，
# 它们会做「批量同步下发 + 持有计数」。这里的 PressKey/ReleaseKey 是裸接口，
# 不参与计数，只给自检脚本和特殊场合用。

if __name__ == "__main__":
    try:
        root = tk.Tk()
        app = FloatingApp(root)
        root.mainloop()
    except Exception as e:
        logging.critical(f"程序启动失败: {e}")
        messagebox.showerror("致命错误", f"程序无法启动:\n{e}\n详情见 fkb_debug.log")
        sys.exit(1)