![Auto Theme Scheduler 横幅：左侧是深色夜空，右侧是阳光下的浅色山丘](docs/images/hero.svg)

# Auto Theme Scheduler

**把“什么时候切换深浅色”交给真实的日出和日落。**

Auto Theme Scheduler 是一个只在 Windows 本机运行的自动主题调度器：日出时切到浅色，日落时切回深色。位置可以交给 Windows 定位服务，也可以手动选择内置城市或输入经纬度；日出日落由本机公式计算，不依赖第三方天文接口。整个程序只使用 Python 标准库，不需要管理员权限。

- **本地计算**：使用 NOAA / Meeus 常用太阳公式，不请求在线天文服务。
- **两种定位**：Windows 自动定位，或手动选择 40 座内置城市 / 自定义经纬度。
- **按需刷新**：调度器只在启动和修改位置时重新计算，不会在午夜悄悄换一套时间。
- **轻量可靠**：当前用户登录自启、单实例运行、日志轮转，并处理了极昼、极夜和切换边界。

## 快速开始

环境要求：Windows 10 / 11，Python 3.10 或更高版本。自动定位还需要在 Windows“设置 → 隐私和安全性 → 位置”中允许桌面应用访问位置。

在项目根目录执行：

```powershell
# 1. 让 Windows 定位当前位置，并保存为“自动定位”模式
python auto_theme.py location auto

# 2. 预览位置、当天日出日落、下一次切换时间
python auto_theme.py status

# 3. 安装当前用户登录自启；调度器会立即在后台启动
python auto_theme.py install
```

更喜欢手动选位置？可以这样用：

```powershell
python auto_theme.py location list
python auto_theme.py location set --city 北京

# 也可以直接输入经纬度，并自定义显示名称
python auto_theme.py location set --lat 39.9042 --lng 116.4074 --label 北京
```

保存新位置后，正在运行的调度器会重新定位并计算，不需要重复执行 `install`。卸载自启使用：

```powershell
python auto_theme.py uninstall
```

> 上面的命令按 `python` 已加入 `PATH` 来写；如果你的环境使用 `py`，把 `python` 换成 `py` 即可。

## 一天的自动切换

![北京 2026-12-19 的切换时间轴：00:00 到 07:31:08 为深色，之后为浅色，16:51:27 起恢复深色](docs/images/day-cycle.svg)

图中是程序在北京、2026-12-19、系统时区 UTC+8 下的实际计算结果：

| 事件 | 时间 | 主题 |
| --- | --- | --- |
| 日出 | 07:31:08 | 切到浅色 |
| 日落 | 16:51:27 | 切到深色 |
| 白昼时长 | 9 小时 20 分 19 秒 | — |

日出边界包含在浅色时段内，日落边界包含在深色时段内；也就是说，到了切换的那一秒，主题会立即变成新的模式。示例中的太阳正午为 12:11:18。

## 工作方式

![Auto Theme Scheduler 工作流程：获取位置、本地太阳计算、生成时间表、应用主题](docs/images/architecture.svg)

1. **获取位置**

   自动模式调用 Windows 定位服务，手动模式使用内置城市或用户输入的经纬度。坐标仅用于本机计算日出日落。

2. **本地太阳计算**

   程序用 NOAA / Meeus 的太阳赤纬与均时差公式计算当天的日出、日落和太阳正午。日出日落采用约 `-0.8333°` 的太阳高度阈值，涵盖大气折射和太阳视半径；极昼时全天浅色，极夜时全天深色。

3. **生成时间表**

   调度器启动时按当天的日期和当前 Windows 时区计算一次时间表；之后只在位置配置变化、或 `location_revision` 变化时重新计算。切换前会按检查间隔醒来，确保不会错过边界。

4. **应用主题**

   写入当前用户注册表 `HKCU\Software\Microsoft\Windows\Themes\Personalize` 下的 `AppsUseLightTheme` 和 `SystemUsesLightTheme`，然后广播 `WM_SETTINGCHANGE`（`ImmersiveColorSet`），让开始菜单、任务栏和多数应用立即采用新的浅色或深色模式。

## 命令速查

全局参数 `--config PATH` 和 `--verbose` 要写在子命令前面，例如 `python auto_theme.py --config D:\demo\config.json status`。带 `--verbose` 的 `run` 会同时把日志输出到前台。

| 命令 | 作用 |
| --- | --- |
| `python auto_theme.py status` | 按当前位置和当前日期重新解析、计算，显示太阳时间、当前主题、计划模式、下一次切换、自启状态和调度器状态。不修改后台调度器的时间表。 |
| `python auto_theme.py apply` | 按当前时间立即校正一次主题；修改注册表并广播。 |
| `python auto_theme.py apply --dry-run` | 只显示会切换成什么，不修改主题。 |
| `python auto_theme.py location auto` | 调用 Windows 定位；成功后保存自动模式并递增 `location_revision`。定位失败时不会用无效结果替换原配置。 |
| `python auto_theme.py location set --city 北京` | 手动选择内置城市；支持城市中文名和常用别名。 |
| `python auto_theme.py location set --lat 39.9042 --lng 116.4074 --label 北京` | 手动设置经纬度（纬度 `-90..90`，经度 `-180..180`）；`--label` 可省略。 |
| `python auto_theme.py location list` | 列出全部 40 座内置城市。不会创建或修改配置文件。 |
| `python auto_theme.py run` | 在前台运行调度器；适合调试，按 `Ctrl+C` 退出。 |
| `python auto_theme.py install` | 注册当前用户登录自启、生成启动脚本并立即启动调度器。 |
| `python auto_theme.py uninstall` | 停止调度器、移除登录启动项和启动脚本；保留配置与日志。 |
| `python auto_theme.py stop` | 只停止正在运行的调度器，不修改登录自启。 |

`python -m auto_theme_scheduler ...` 与 `python auto_theme.py ...` 等价。

## 位置与刷新规则

### 自动定位

- 自动模式使用 Windows 定位服务。系统可能结合 Wi-Fi、网络或其它定位来源估算位置；拿到坐标后，日出日落仍由本机计算。
- 如果 Windows 拒绝位置访问，或定位超时，`location auto` 会报错并保留原配置；`status` / `apply` 同样会报错，并提示改用手动位置。
- 已经运行的调度器如果在新一次自动定位中失败，会继续沿用上一份有效时间表，并写入错误日志。
- `status` 和 `apply` 每次都会重新解析位置。也就是说，自动模式下运行它们的时刻，位置可能会更新。

### 手动定位

- 内置位置覆盖 40 座中国城市，足以完成手动选择的常见场景；其它地区请直接输入经纬度。
- 手动位置固定使用**当前 Windows 系统时区**，不支持给某个坐标单独指定时区。如果想按远方城市的作息切换，请先把 Windows 时区切到那里，或直接使用你所在地的经纬度。
- 坐标越界、缺少纬度或经度、同时传入 `--city` 和 `--lat/--lng`、标签过长等错误都会被拒绝；校验失败时原配置保持不变。

### 什么时候重新计算？

| 事件 | 是否重新定位 / 计算太阳时间 |
| --- | --- |
| 调度器启动（登录或 `run`） | 是 |
| 执行 `location auto` 或 `location set`，位置或 `location_revision` 改变 | 是；运行中的调度器会重新解析位置并替换时间表 |
| 只修改 `check_interval_seconds` | 否；只改变检查频率 |
| 跨过午夜、连续运行多天 | **否**；继续使用启动时算出的日出日落钟点 |
| Windows 时区或夏令时发生变化 | **否**；直到下次重算前仍使用原来的固定 UTC 偏移 |
| 执行 `status` 或 `apply` | 是；但它们只影响本次输出 / 本次校正，不修改正在运行的调度器内存中的时间表 |
| 用 `stop` 后再 `run`，或重新登录 | 是 |

这是有意设计的取舍：**调度器不会每天在后台悄悄刷新**。如果希望后台时间表跟上新日期、夏令时变化或新时区，请重启调度器，或重新执行一次 `location auto` / `location set` 来触发重算。

> 如果调度器已经连续运行了几天，`status` 显示的新时间可能和后台正在使用的时间不同：前者按今天重新计算，后者保留启动时的结果。这是预期行为。

## 配置文件与日志

默认配置文件是 `%APPDATA%\AutoThemeScheduler\config.json`，第一次运行需要读取配置的命令时自动创建（`location list` 不会读写配置）。默认内容：

```json
{
  "location": {
    "mode": "auto"
  },
  "check_interval_seconds": 30,
  "location_revision": 0
}
```

手动位置示例：

```json
{
  "location": {
    "mode": "manual",
    "label": "北京",
    "latitude": 39.9042,
    "longitude": 116.4074
  },
  "check_interval_seconds": 30,
  "location_revision": 1
}
```

| 字段 | 说明 |
| --- | --- |
| `location.mode` | `"auto"` 或 `"manual"`。 |
| `location.label` | 可选，手动位置的显示名称，最长 80 个字符。自动模式不接受它。 |
| `location.latitude` / `location.longitude` | 手动模式必填，分别为 `-90..90` 和 `-180..180` 的有限数字。 |
| `check_interval_seconds` | 调度器检查是否到切换点的间隔，整数，范围 `5..3600`，默认 `30`。 |
| `location_revision` | 非负整数。通过 `location auto` / `location set` 保存位置时自动加 1，调度器据此判断是否需要重新计算。 |

补充说明：

- 配置由程序以 UTF-8 写入，并采用“先写临时文件再替换”的方式，避免写到一半留下坏文件。
- 未知字段会被拒绝；旧版本的固定时间字段 `light_start` / `dark_start` 已不再支持，加载时会明确提示改用 `location`。
- 调度器运行期间如果读到无效配置，会记录错误并继续使用上一份有效时间表；配置修好或再次改变位置后才重新生效。
- 日志默认与配置文件放在同一目录，文件名为 `auto-theme.log`。单个日志最多 512 KB，保留两个历史文件；`status` 会显示实际日志路径。
- 推荐通过 `location` 命令修改位置，而不是直接编辑 JSON——命令会先校验坐标、计算一次，再原子写入。

## 安装、后台运行与卸载

`install` 会完成这些事：

1. 在配置目录生成启动脚本 `auto_theme_startup.py`，并写入当前用户的登录启动项 `HKCU\Software\Microsoft\Windows\CurrentVersion\Run\AutoThemeScheduler`。
2. 用 `pythonw.exe` 后台启动调度器；之后每次登录 Windows 都会自动运行。启动时会读取位置、计算当天太阳时间，并立即按当前时刻校正主题。
3. 等待调度器完成首次启动与定位。自动定位最多可能需要约 25 秒，因此 `install` 最多会等待约 30 秒；如果进程提前退出或等待超时，会清理刚写入的启动项与启动脚本并报错，不会留下半安装状态。

其它运行细节：

- 如果已有调度器在运行，`install` 会先停止它，再重新启动。
- 同一时间只允许一个调度器实例；停止通过命名事件通知，退出后释放互斥量。
- `stop` 只停后台进程，登录启动项仍然保留；下次登录或手动 `run` 时还会启动。
- `uninstall` 会停止调度器并移除启动项和启动脚本，但保留 `config.json`、`auto-theme.log` 与历史日志。
- 移动项目目录、移动 Python 安装位置或更换解释器后，请重新执行 `install`。
- 程序只修改当前用户设置，不碰其它用户；少数应用需要重启才会响应主题广播，个别系统开关还可能被策略设置覆盖。用户登录后调度器才会运行，从睡眠唤醒后会在下一次检查时校正。

## 边界与已知限制

- 调度器只跟随本机位置的日出日落，不提供固定时间表、随机时间或临时手动覆盖；想临时切换可以用 `apply` 手动校正。
- 自动定位依赖 Windows 位置服务和用户授权，在关闭定位、权限被拒绝或定位超时的环境中会失败，此时请使用手动位置。
- 手动位置不能单独指定时区；计算使用当前 Windows 时区的固定 UTC 偏移。夏令时切换后，后台调度器不会自动重算，重启或重新选择位置即可修正。
- 太阳时间用于日常主题切换足够准确，与 NOAA 参考值通常相差约 1 分钟内；它不是官方天文年历，也不适用于航海、测绘等专业用途。
- 调度器有意不在午夜自动重算，因此不要把它当作“永远自动跟随最新日期”的时钟使用。

## 项目结构与测试

```text
auto-theme-scheduler/
├─ auto_theme.py                     # 命令行入口
├─ auto_theme_scheduler/
│  ├─ __init__.py / __main__.py      # 包声明与 python -m 入口
│  ├─ cli.py                         # 参数解析、状态展示与各子命令
│  ├─ config.py                      # 配置校验、读写与版本字段
│  ├─ core.py                        # 模式判断、切换边界与下一时刻
│  ├─ daemon.py                      # 常驻循环、位置变更重载、日志
│  ├─ errors.py                      # 统一错误类型
│  ├─ locations.py                   # 内置城市、手动坐标校验与定位
│  ├─ schedule.py                    # 按位置构建太阳时间表
│  ├─ solar.py                       # NOAA / Meeus 日出日落计算
│  ├─ startup.py                     # 当前用户登录自启与启动脚本
│  ├─ windows.py                     # 注册表主题、广播、单实例、停止事件
│  └─ windows_location.ps1           # 调用 Windows 定位服务
├─ tests/                            # 98 个 unittest 用例
├─ docs/images/                      # README 原创 SVG 配图
├─ .gitignore
├─ LICENSE                            # MIT 许可证
└─ README.md
```

本地验证：

```powershell
python -m compileall -q auto_theme.py auto_theme_scheduler tests
python -m unittest discover -s tests -v
```

测试覆盖太阳计算（包括极昼、极夜与 NOAA 参考值）、模式与切换边界、配置校验和读写、位置解析与城市查找、调度循环与位置重载、CLI、登录自启、单实例、停止事件和启动脚本。当前 **98 个测试全部通过**。测试使用临时注册表路径，不会修改你真实的 Windows 主题设置。

README 中的三张配图都是手写 SVG，文件放在 `docs/images/`，可以直接编辑或替换，不依赖任何外部图源。

## 许可证

本项目采用 [MIT License](LICENSE) 发布。你可以自由使用、复制、修改、合并、发布、分发、再许可和/或销售本软件的副本，前提是保留版权声明和许可声明；软件按“原样”提供，不附带任何担保。
