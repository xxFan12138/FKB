"""FKB 虚拟手柄驱动（ViGEmBus）安装流程检查。

为什么单独一组：手柄是核心功能，而驱动是**唯一装不进 exe 的外部依赖**。
以前的实现是"只试 winget，失败了只写一行日志"——用户看到的症状就是
"手柄按键完全没反应"，根本不知道缺驱动。现在改成三级兜底：

    已装 → 随附安装包（离线可用）→ winget → 明确弹窗告诉用户怎么装

这组测试盯的就是这条链路的每一段，以及随附安装包的查找规则。

跑法：py -3.14 tests/vigem_check.py
"""
import os
import sys
import time
import tempfile
import shutil

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _harness as H

mod = H.load_module()
msgs = H.patch_messagebox(mod)
ck = H.Checker("ViGEmBus 驱动安装")


# ---------------------------------------------------------------- 替身
class _R:
    def __init__(self, rc=0, out=''):
        self.returncode = rc
        self.stdout = out
        self.stderr = ''


class FakeSP:
    """替掉 mod.subprocess：记录每次命令行，按脚本回答。

    一行真实命令都不会跑 —— 测试绝不能去装/卸系统驱动。
    """

    def __init__(self):
        self.calls = []          # [[argv...], ...]
        self.sc_state = 'STOPPED'
        self.installer_rc = 0
        self.winget_rc = 0

    def run(self, args, *a, **kw):
        argv = [str(x) for x in (args if isinstance(args, (list, tuple)) else [args])]
        self.calls.append(argv)
        head = argv[0].lower()
        name = os.path.basename(head)

        if name in ('sc', 'sc.exe'):
            verb = argv[1].lower() if len(argv) > 1 else ''
            if verb == 'query':
                return _R(0, f"SERVICE_NAME: ViGEmBus\r\n"
                             f"        STATE   : 4  {self.sc_state}\r\n")
            return _R(0, '')
        if 'winget' in name:
            rc = self.winget_rc
        else:
            rc = self.installer_rc
        if kw.get('check') and rc != 0:
            import subprocess as _sp
            raise _sp.CalledProcessError(rc, args)
        return _R(rc, '')

    def check_call(self, args, *a, **kw):
        return self.run(args, *a, **kw)

    def argv_of(self, idx):
        return self.calls[idx]

    def kinds(self):
        out = []
        for c in self.calls:
            name = os.path.basename(c[0].lower())
            if name in ('sc', 'sc.exe'):
                out.append('sc:' + (c[1].lower() if len(c) > 1 else ''))
            elif 'winget' in name:
                out.append('winget')
            else:
                out.append('installer')
        return out


class FakeTime:
    """把 sleep 变成空转：等驱动的 10×1.5s 轮询不该让测试跑 15 秒。"""

    def __init__(self):
        self.slept = []

    def sleep(self, s):
        self.slept.append(s)

    def __getattr__(self, k):
        return getattr(time, k)


class Patch:
    """临时替换模块级全局，退出时原样还原。"""

    def __init__(self, **kw):
        self.kw = kw
        self.old = {}

    def __enter__(self):
        for k, v in self.kw.items():
            self.old[k] = getattr(mod, k)
            setattr(mod, k, v)
        return self

    def __exit__(self, *exc):
        for k, v in self.old.items():
            setattr(mod, k, v)
        return False


def fresh():
    """一套干净的替身：subprocess + time + messagebox 记录清空。"""
    sp = FakeSP()
    tp = FakeTime()
    msgs.clear()
    mod.subprocess = sp
    mod.time = tp
    return sp, tp


def restore():
    mod.subprocess = __import__('subprocess')
    mod.time = time


# ---------------------------------------------------------------- 1 路径解析
def t1_app_dir():
    ck.group("1 程序目录解析")
    real = os.path.normcase(os.path.abspath(os.path.join(H.PROJ)))
    ck("app_dir() 指向源码所在目录",
       os.path.normcase(os.path.abspath(mod.app_dir())) == real,
       mod.app_dir())
    ck("app_dir() 返回绝对路径", os.path.isabs(mod.app_dir()))


def t2_find_setup():
    ck.group("2 随附安装包查找规则")
    sb = tempfile.mkdtemp(prefix='vigemcase_')
    # 名字随便，但必须按 VIGEM_SETUP_NAME 走 —— 换了这个常量测试要跟着改
    name = mod.VIGEM_SETUP_NAME
    try:
        with Patch(app_dir=lambda: sb):
            ck("空目录 -> None", mod.find_vigem_setup() is None)

            os.makedirs(os.path.join(sb, 'redist'), exist_ok=True)
            p1 = os.path.join(sb, 'redist', name)
            open(p1, 'wb').write(b'MZ')
            ck("redist/ 标准位置能认", mod.find_vigem_setup() == p1,
               mod.find_vigem_setup())

            os.remove(p1)
            p2 = os.path.join(sb, name)          # 和 exe 并排平铺
            open(p2, 'wb').write(b'MZ')
            ck("和 exe 并排平铺也能认", mod.find_vigem_setup() == p2,
               mod.find_vigem_setup())
            os.remove(p2)

            p3 = os.path.join(sb, 'redist', 'ViGEmBus_9.9.9_x64.exe')
            open(p3, 'wb').write(b'MZ')          # 换了版本号
            ck("redist/ 里换了版本号也能认", mod.find_vigem_setup() == p3,
               mod.find_vigem_setup())
            os.remove(p3)

            p4 = os.path.join(sb, 'redist', '随便一个.exe')
            open(p4, 'wb').write(b'MZ')
            ck("redist/ 里无关的 exe 不会被误认", mod.find_vigem_setup() is None,
               mod.find_vigem_setup())
            os.remove(p4)
    finally:
        shutil.rmtree(sb, ignore_errors=True)

    # 真实项目里应该有 redist/
    ck("真实项目里的 redist 能被找到（打包前自查）",
       mod.find_vigem_setup() is not None,
       mod.find_vigem_setup())


# ---------------------------------------------------------------- 3 静默参数
def t3_silent_args():
    ck.group("3 静默安装参数")
    sp, tp = fresh()
    try:
        with Patch(check_vigem_installed=lambda: False):
            mod._run_vigem_setup(r'C:\fake\ViGEmBus.exe', silent=True)
        ck("静默参数取自 winget 官方清单",
           sp.argv_of(0) == [r'C:\fake\ViGEmBus.exe', '/exenoui', '/qn', '/norestart'],
           sp.argv_of(0))
        ck("静默装完会试着起服务",
           'sc:start' in sp.kinds(), sp.kinds())

        sp, tp = fresh()
        with Patch(check_vigem_installed=lambda: False):
            mod._run_vigem_setup(r'C:\fake\ViGEmBus.exe', silent=False)
        ck("交互模式不加任何开关",
           sp.argv_of(0) == [r'C:\fake\ViGEmBus.exe'], sp.argv_of(0))

        sp, tp = fresh()
        with Patch(check_vigem_installed=lambda: False):
            mod._run_vigem_setup(r'C:\fake\ViGEmBus.exe')
        ck("默认就是静默（不弹安装向导）",
           '/qn' in sp.argv_of(0), sp.argv_of(0))
    finally:
        restore()


# ---------------------------------------------------------------- 4 服务状态
def t4_service_state():
    ck.group("4 驱动服务状态判定")
    sp, tp = fresh()
    try:
        sp.sc_state = 'RUNNING'
        ck("RUNNING -> 已运行", mod._vigem_service_running() is True)
        sp.sc_state = 'STOPPED'
        ck("STOPPED -> 未运行", mod._vigem_service_running() is False)
        sp.sc_state = '4  RUN_PENDING'
        ck("中间态不算就绪", mod._vigem_service_running() is False)

        def boom(*a, **k):
            raise OSError('sc 不存在')
        sp.run = boom
        ck("查不到服务也不崩，按未装处理", mod._vigem_service_running() is False)
    finally:
        restore()


# ---------------------------------------------------------------- 5 三级兜底
def t5_install_order():
    ck.group("5 三级兜底顺序")
    state = {'ready': False, 'install_ok': True}

    def fake_check():
        return state['ready']

    def fake_run_setup(setup, silent=True):
        # 模拟"装完就好了"
        sp.calls.append([str(setup)])
        if state['install_ok']:
            state['ready'] = True
            return True
        return False

    # ① 已就绪 -> 什么都不做
    sp, tp = fresh()
    try:
        state['ready'] = True
        with Patch(check_vigem_installed=fake_check,
                   find_vigem_setup=lambda: r'C:\fake\ViGEmBus.exe',
                   _run_vigem_setup=fake_run_setup,
                   _NO_VIGEM_INSTALL=False):
            r = mod.install_vigem()
        ck("已就绪直接返回 True", r is True)
        ck("已就绪不跑安装器、不碰 winget",
           sp.kinds() == [], sp.kinds())

        # ② 未就绪 + 有本地包 -> 先跑本地包，命中就结束
        state.update(ready=False, install_ok=True)
        sp, tp = fresh()
        with Patch(check_vigem_installed=fake_check,
                   find_vigem_setup=lambda: r'C:\fake\ViGEmBus.exe',
                   _run_vigem_setup=fake_run_setup,
                   _NO_VIGEM_INSTALL=False):
            r = mod.install_vigem()
        ck("有随附包时优先用本地包", r is True)
        ck("本地包成功就不再走 winget",
           'winget' not in sp.kinds(), sp.kinds())

        # ③ 本地包静默失败 -> 退到 winget
        state.update(ready=False, install_ok=False)
        sp, tp = fresh()
        with Patch(check_vigem_installed=fake_check,
                   find_vigem_setup=lambda: r'C:\fake\ViGEmBus.exe',
                   _run_vigem_setup=fake_run_setup,
                   _try_winget_vigem=lambda: (state.update(ready=True) or True),
                   _NO_VIGEM_INSTALL=False):
            r = mod.install_vigem()
        ck("本地包不灵时退到 winget，成功返回 True", r is True)

        # ④ 两条路都断 -> False + 必须弹窗
        state.update(ready=False, install_ok=False)
        sp, tp = fresh()
        with Patch(check_vigem_installed=fake_check,
                   find_vigem_setup=lambda: r'C:\fake\ViGEmBus.exe',
                   _run_vigem_setup=fake_run_setup,
                   _try_winget_vigem=lambda: False,
                   _NO_VIGEM_INSTALL=False):
            r = mod.install_vigem()
        ck("全失败返回 False", r is False)
        warn = [m for m in msgs if m[0] == 'warning']
        ck("全失败必须弹窗告诉用户", len(warn) == 1, msgs)
        if warn:
            text = str(warn[0][1][-1])
            ck("弹窗里写了安装包路径", r'C:\fake\ViGEmBus.exe' in text, text[:120])
            ck("弹窗里写了要右键以管理员身份运行", '管理员' in text, text[:120])

        # ⑤ 连随附包都没有 -> 弹窗给下载地址
        state.update(ready=False)
        sp, tp = fresh()
        with Patch(check_vigem_installed=fake_check,
                   find_vigem_setup=lambda: None,
                   _try_winget_vigem=lambda: False,
                   _NO_VIGEM_INSTALL=False):
            r = mod.install_vigem()
        ck("没有随附包也返回 False", r is False)
        warn = [m for m in msgs if m[0] == 'warning']
        ck("没有随附包时弹窗给出下载地址",
           warn and mod.VIGEM_SETUP_URL in str(warn[0][1][-1]),
           str(warn[0][1][-1])[:160] if warn else '没弹窗')
        ck("没有随附包时不空跑 winget 以外的安装器",
           'installer' not in sp.kinds(), sp.kinds())
    finally:
        restore()


# ---------------------------------------------------------------- 6 测试闸门
def t6_gate():
    ck.group("6 测试环境闸门")
    sp, tp = fresh()
    try:
        with Patch(check_vigem_installed=lambda: False, _NO_VIGEM_INSTALL=True):
            r = mod.install_vigem()
        ck("FKB_NO_VIGEM_INSTALL=1 时直接放弃", r is False)
        ck("闸门生效后一条命令都不跑", sp.calls == [], sp.calls)
        ck("闸门生效后不弹窗烦人",
           not [m for m in msgs if m[0] == 'warning'], msgs)
    finally:
        restore()


# ---------------------------------------------------------------- 7 常量一致性
def t7_constants():
    ck.group("7 常量与文档一致")
    ck("安装包文件名是 1.22.0 三合一版",
       mod.VIGEM_SETUP_NAME == 'ViGEmBus_1.22.0_x64_x86_arm64.exe',
       mod.VIGEM_SETUP_NAME)
    ck("下载地址与文件名对得上",
       mod.VIGEM_SETUP_URL.endswith('/' + mod.VIGEM_SETUP_NAME),
       mod.VIGEM_SETUP_URL)
    ck("redist 目录名是 redist", mod.VIGEM_REDIST_DIR == 'redist')

    real = os.path.join(H.PROJ, 'redist', mod.VIGEM_SETUP_NAME)
    ck("项目里真的有这份安装包", os.path.isfile(real), real)
    if os.path.isfile(real):
        sz = os.path.getsize(real)
        ck("安装包大小对得上（6278576 字节）", sz == 6278576, str(sz))
    note = os.path.join(H.PROJ, 'redist', '安装说明.txt')
    ck("redist 里有安装说明", os.path.isfile(note), note)


def main():
    print(f"源码: {H.src_path()}")
    t1_app_dir()
    t2_find_setup()
    t3_silent_args()
    t4_service_state()
    t5_install_order()
    t6_gate()
    t7_constants()
    return ck.summary()


if __name__ == '__main__':
    sys.exit(main())
