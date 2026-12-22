# FKB

**中文** · [English](#fkb-english)

**高度自定义的屏幕键盘，鼠标划过就触发。**

FKB 是一款 Windows 下的屏幕键盘工具。任意键盘按键、任意手柄按键，都能摆成屏幕上的方块；
光标移上去就触发，不需要点击，也可以单独改成左键、右键、中键或滚轮触发。
一只鼠标，就能高速控制几十个按键。

- 高度自定义：位置、大小、形状、绑什么键，全部自己定
- 悬浮即触发，不用点击
- 不需要注册、不联网、不上传任何数据
- 单文件免安装，双击即用
- 运行态按钮真镂空，不遮挡游戏画面
- 免费使用，**禁止商用**（见 [LICENSE](LICENSE)）

> 官网（GitHub Pages）：<https://xxfan12138.github.io/FKB/>
> 国内访问 `github.io` 时好时坏，打不开就直连仓库里的 `docs/dl/` 下载。

---

## 功能

| 功能 | 说明 |
|---|---|
| 悬浮即触发 | 光标进入方块范围就按住对应的键，移开立刻松开，全程不用点击 |
| 高度自定义 | 位置、大小、方形或圆形、绑单键还是组合键，全部自己定 |
| 键盘 + 手柄 | 方块可发键盘按键，也可发虚拟 Xbox 360 手柄按键，同一块屏混着摆 |
| 手柄图形化设置 | 选择器是 Xbox 精英手柄风格界面；左右摇杆的上/下/左/右与按下（L3 / R3）各自独立绑定 |
| 四种触发方式 | 悬浮 / 左键 / 右键 / 中键 / 滚轮，可分别绑不同按键，互不干扰 |
| 真镂空透明 | 运行态中间透明，只留细边框与文字，压在游戏画面上不挡视野 |
| 自由拖动缩放 | 按钮位置与大小随手拖，支持方形 / 圆形 |
| 批量拖动 | 框选一片按钮，像整理桌面图标一样整组移动 |
| 多套配置切换 | 不同游戏用不同布局，一键整套替换，位置尺寸一并恢复 |
| 单键 / 组合键 / 长按 / 连发 | 一个按钮可按住不放，也可连发一串按键 |
| 透明度可调 | 滑块只作用于边框与文字，不影响触发范围 |
| 配置导入导出 | 布局存文件，换机器直接搬 |

---

## 下载

| 文件 | 位置 | 说明 |
|---|---|---|
| `FKB1.8b.exe` | [docs/dl/FKB1.8b.exe](docs/dl/FKB1.8b.exe) | 主程序，12.51 MB |
| `ViGEmBus_1.22.0_x64_x86_arm64.exe` | [docs/dl/](docs/dl/) | 虚拟手柄驱动，5.99 MB |

也可以直接打开官网下载：<https://xxfan12138.github.io/FKB/>

如果要用**手柄模式**，还需要安装虚拟手柄驱动 **ViGEmBus 1.22.0**：

- 官方发布页：<https://github.com/nefarius/ViGEmBus/releases/tag/v1.22.0>
- 下载 `ViGEmBus_1.22.0_x64_x86_arm64.exe`，装完**重启电脑**

> 只用键鼠模式可以不装驱动。

---

## 使用

1. **右键 → 以管理员身份运行** `FKB.exe`
   必须给管理员权限，否则发出的按键会被系统挡在游戏外面。
2. 点右下角加号新建方块，拖到顺手的位置
3. 双击方块，设定它要发送哪个键
4. 切到**运行模式**，方块变成半透明镂空状态 —— 此时鼠标移上去就触发，不用点击

不同游戏可以各存一份配置，用一个「切换配置」方块一键换过去。

---

## 从源码运行

需要 Python 3.13+（自带 tkinter）：

```bash
pip install keyboard vgamepad
python "FKB1.8b（修复了悬浮窗长按拖动会导致窗口变形的bug）.py"
```

> 源码运行时**不会**自动提权，需要手动用管理员身份打开终端。

---

## 打包

```bash
py -3.14 -m PyInstaller --noconfirm --clean FKB.spec
```

产物在 `dist/FKB.exe`，约 12.5 MB，已内嵌管理员权限清单。

`FKB.spec` 里 `Analysis([...])` 的入口文件名必须与源码实际文件名一致 —— 源码改名后要同步改这里。

`ViGEmClient.dll` 必须手动列进 `binaries`：运行时由 ctypes 按相对路径加载，PyInstaller 的静态分析看不到它。

---

## 测试

```bash
bash tests/run_all.sh
```

5 组共 297 项，全部通过才会退出码 0：

| 组 | 内容 | 项数 |
|---|---|---|
| `main_check.py` | 冷启动 / 增删 / 拖动 / 边界 / 缩放 / 圆形 / 框选 / 导入导出 / 坏配置防护 / 透明度 / 按键持有 / 模式切换 | 90 |
| `hitlayer_check.py` | 隐形命中层的创建、撤销、几何同步 | 25 |
| `hollow_check.py` | 运行态真镂空（取自屏幕像素）/ 圆形不镂空 / 选中框不抢点击 | 36 |
| `switch_cfg_check.py` | 切换配置按钮：字段 / 设置页 / 落盘 / 运行态切换 / 位置与尺寸预设 / 多按钮兼容 | 109 |
| `vigem_check.py` | 驱动安装链路：查找安装包 / 静默参数 / 服务状态 / 三级兜底 | 37 |

测试基座 `tests/_harness.py` 做了几件必要的事：

- 按 `FKB*.py` + 修改时间自动探测源码，**源码改名不用改测试**
- 打桩 `shell32.IsUserAnAdmin`（否则 import 阶段会静默提权重启自己）
- 拦掉 `sc` / `winget` / `pip install` / `*vigem*.exe`（否则跑一次测试就把系统驱动重装一遍）
- 设 `FKB_NO_VIGEM_INSTALL=1` 跳过驱动安装流程

---

## 目录结构

```
FKB1.8b（…）.py       主程序（单文件 Tkinter）
FKB.spec             PyInstaller 打包配置
resources/icon.ico   图标
tests/               测试套件（5 组）
docs/                官网静态页（GitHub Pages 用 /docs 目录发布）
docs/dl/             官网的下载文件，页面上两个下载按钮指向这里
redist/              本地分发用（驱动安装包 + 安装说明，不进 git）
```

---

## 实现要点

几个不那么显然、但踩过坑的地方：

- **真镂空的原理**是色键：`-transparentcolor "#010001"` 抠掉的像素既不可见、也不参与命中测试。所以运行态必须配一个 `alpha=0.008` 的隐形命中层来接鼠标，否则按钮会变成「看得见点不着」。
- **取顶层窗口句柄一律用 `GetAncestor(GA_ROOT)`**，不能用 `GetParent`：Toplevel 未映射时它返回 0，回退到 `winfo_id()` 会把样式设到内层子窗口上，静默失效。
- **切换配置必须延迟到 `after(0)`**：帧循环正在遍历按钮列表，当场替换会让当前帧拿到作废对象。
- **`cfg_pos` 按配置文件路径存**，不按动作存：同一块按钮可能被别的切换按钮带进某配置，按文件查才永远查得到。

---

## 许可证

[PolyForm Noncommercial License 1.0.0](LICENSE) © 2026 xxFan12138

**不允许商业使用。**

- ✅ 个人使用、学习、研究、兴趣项目 —— 随便用
- ✅ 慈善组织、教育机构、公共研究机构、公共安全或卫生机构、环保组织、政府机构 —— 免费使用
- ✅ 可以修改、可以分发，但必须带上这份许可与版权声明
- ❌ 不能拿去卖钱，不能做成收费产品
- ❌ 不能在商业业务中作为生产工具使用

需要商用授权请先联系作者。

## 说明

FKB 不读取游戏内存、不修改游戏文件、不做画面识别。它做的事情和你在键盘上按键完全一样 —— 只是把「手按键盘」换成了「鼠标划过方块」。仍建议只在单机、本地合作或允许键鼠的游戏中使用。

---

# FKB (English)

**A fully customizable on-screen keyboard — hover, and the key is pressed.**

FKB is an on-screen keyboard for Windows. Any keyboard key or gamepad button can be placed as a
block anywhere on screen. Move the cursor into a block and its key is held down; move out and it is
released — no click involved at any point. Each block can also be bound to left / right / middle
click or the scroll wheel, with a different key for each. One mouse, dozens of keys, at speed.

- **Fully customizable** — position, size, shape and bound keys are all yours to decide
- **Hover to trigger** — no clicking required
- No account, no installer, no network access, no telemetry
- A single portable `.exe`; double-click to run
- Blocks are genuinely hollowed out at runtime, so they never cover the game
- Free to use, **not for commercial use** (see [LICENSE](LICENSE))

> Website: <https://xxfan12138.github.io/FKB/>
> `github.io` can be slow or unreachable from mainland China. If it does not load, download the
> files straight from [`docs/dl/`](docs/dl/).

---

## Features

| Feature | Description |
|---|---|
| Hover to trigger | Cursor entering a block holds its key down; leaving releases it. No click involved. |
| Fully customizable | Position, size, rectangle or circle, single key or key combo — all configurable |
| Keyboard + gamepad | A block can send keyboard keys or virtual Xbox 360 gamepad buttons; mix both on one screen |
| Graphical gamepad setup | Xbox Elite-style controller picker; left/right stick up/down/left/right and press (L3 / R3) are independently bindable |
| Four trigger modes | Hover / left / right / middle click / wheel, each bindable to a different key |
| True hollow rendering | Transparent interior at runtime, only a thin outline and a label remain |
| Drag and resize | Move and resize freely; rectangle and circle shapes |
| Marquee drag | Box-select a group and move it like desktop icons |
| Switchable profiles | One profile per game, swapped in one click, position and size restored |
| Single key / combo / hold / repeat | Hold a key down, or fire a sequence |
| Adjustable opacity | Affects the outline and label only, never the hit area |
| Import / export | Save a layout to a file and move it to another machine |

---

## Download

| File | Location | Notes |
|---|---|---|
| `FKB1.8b.exe` | [`docs/dl/FKB1.8b.exe`](docs/dl/FKB1.8b.exe) | Main program, 12.51 MB |
| `ViGEmBus_1.22.0_x64_x86_arm64.exe` | [`docs/dl/`](docs/dl/) | Virtual gamepad driver, 5.99 MB |

The driver is only needed for **gamepad mode**. Keyboard-only usage does not require it.

ViGEmBus is a kernel driver, so **reboot after installing** — otherwise the virtual gamepad will not
be available. Official release page:
<https://github.com/nefarius/ViGEmBus/releases/tag/v1.22.0>

---

## Usage

1. Right-click `FKB.exe` → **Run as administrator**.
   This is mandatory: without elevation the key events are blocked outside the app.
2. Click **+** in the bottom-right corner to create a block, then drag it where you want it.
3. Double-click the block to bind the key it should send.
4. Switch to **Run** mode. Blocks become semi-transparent and hollow, and hovering over one now
   triggers it.

Each game can keep its own profile; a "switch profile" block swaps the entire layout in one click,
restoring positions and sizes.

---

## Run from source

Requires Python 3.13+ with tkinter:

```bash
pip install keyboard vgamepad
python "FKB1.8b（修复了悬浮窗长按拖动会导致窗口变形的bug）.py"
```

> Running from source does **not** self-elevate. Open the terminal as administrator yourself.

---

## Build

```bash
py -3.14 -m PyInstaller --noconfirm --clean FKB.spec
```

Output is `dist/FKB.exe`, about 12.5 MB, with an embedded `requireAdministrator` manifest.

- The entry filename inside `FKB.spec` must match the actual source filename. Renaming the source
  means editing that line, or the build fails to find the entry point.
- `ViGEmClient.dll` must be listed in `binaries` manually. It is loaded at runtime via ctypes from a
  relative path, so PyInstaller's static analysis never sees it.

---

## Tests

```bash
bash tests/run_all.sh
```

5 groups, 297 checks in total. Exit code 0 only if everything passes.

| Group | Covers | # |
|---|---|---|
| `main_check.py` | Cold start / add & delete / drag / bounds / resize / circle / marquee / import-export / bad config / opacity / key-hold counting / mode switching | 90 |
| `hitlayer_check.py` | Invisible hit layer: creation, teardown, geometry sync | 25 |
| `hollow_check.py` | Real hollowing (sampled from screen pixels) / circle not hollowed / selection box not stealing clicks | 36 |
| `switch_cfg_check.py` | Profile-switch blocks: fields / settings page / persistence / runtime switching / position & size presets / multi-block compatibility | 109 |
| `vigem_check.py` | Driver install chain: locating the installer / silent switches / service state / three-level fallback | 37 |

The harness (`tests/_harness.py`) does a few necessary things:

- auto-detects the newest `FKB*.py`, so **renaming the source doesn't break the tests**
- stubs `shell32.IsUserAnAdmin` (otherwise importing the module silently relaunches it elevated)
- blocks `sc` / `winget` / `pip install` / `*vigem*.exe` (otherwise one test run reinstalls the
  system driver)
- sets `FKB_NO_VIGEM_INSTALL=1` to skip the driver install flow

---

## Project layout

```
FKB1.8b（…）.py       Main program (single-file Tkinter)
FKB.spec            PyInstaller configuration
resources/icon.ico  Icon
tests/              Test suite (5 groups)
docs/               Website (published by GitHub Pages from /docs)
docs/dl/            Downloadable files referenced by the website
redist/             Local distribution only (driver installer + notes, not in git)
```

---

## Implementation notes

A few non-obvious points, all of them learned the hard way:

- **True hollowing uses a color key**: `-transparentcolor "#010001"`. Keyed-out pixels are both
  invisible *and* excluded from hit testing, which is why run mode needs an invisible
  `alpha=0.008` hit layer underneath — otherwise blocks become "visible but unclickable".
- **Always get the top-level window handle with `GetAncestor(GA_ROOT)`**, never `GetParent`.
  An unmapped Toplevel returns 0 from `GetParent`, and falling back to `winfo_id()` applies the
  style to an inner child window, failing silently.
- **Profile switching must be deferred with `after(0)`**: the frame loop is iterating the button
  list at that moment, and swapping it in place would leave the current frame holding dead objects.
- **`cfg_pos` is keyed by profile file path, not by action**: the same block can be carried into a
  profile by a different switch block, so looking it up by file is the only reliable key.

---

## License

[PolyForm Noncommercial License 1.0.0](LICENSE) © 2026 xxFan12138

**Commercial use is not permitted.**

- ✅ Personal use, study, research and hobby projects — free
- ✅ Charitable, educational, public research, public safety or health, environmental and government
  organizations — free
- ✅ You may modify and redistribute it, provided this license and the copyright notice travel with it
- ❌ No selling it or building a paid product on it
- ❌ No using it as a production tool inside a business

A commercial license is available on request — contact the author.

## Disclaimer

FKB does not read game memory, modify game files, or perform screen recognition. It does exactly
what pressing a key on your keyboard does — it simply replaces "hand on keyboard" with "cursor over
a block". It is still advisable to use it in single-player, local co-op, or games that permit
keyboard and mouse input.
