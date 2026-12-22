![Auto Theme Scheduler 横幅：左侧是深色夜空，右侧是阳光下的浅色山丘](docs/images/hero.svg)

# Auto Theme Scheduler

**当前版本：v1.3.0** · Windows 10 / 11 · Python 3.10+

**把“什么时候切换深浅色”交给真实的日出和日落。**

Auto Theme Scheduler 是一个只在 Windows 本机运行的自动主题调度器：日出时切到浅色，日落时切回深色。位置可以交给 Windows 定位服务，也可以手动选择内置城市或输入经纬度；日出日落由本机公式计算，不依赖第三方天文接口。它还附带一个桌面仪表盘，并可以分别为浅色、深色模式设置桌面背景。整个程序运行时只使用 Python 标准库，不需要管理员权限。

- **桌面仪表盘**：查看当前主题、计划模式、下一次切换和最近操作；启动或停止后台调度器、开关开机自启动、更改位置，并为浅色 / 深色模式挑选不同的桌面背景。
- **本地太阳计算**：使用 NOAA / Meeus 常用太阳公式，不请求在线天文服务。
- **两种定位**：Windows 自动定位，或手动选择 40 座内置城市 / 自定义经纬度。
- **按需刷新**：调度器只在启动和修改位置时重新计算，不会在午夜悄悄换一套时间。
- **深浅色桌面背景**：进入对应模式时切换到为该模式选定的图片，支持 BMP / JPG / JPEG / PNG；没有设置的模式不会主动改壁纸。
- **轻量可靠**：当前用户登录自启、单实例运行、日志轮转，并处理了极昼、极夜和切换边界。

## 快速开始

环境要求：Windows 10 / 11，Python 3.10 或更高版本。自动定位还需要在 Windows“设置 → 隐私和安全性 → 位置”中允许桌面应用访问位置。

不想敲命令？直接运行桌面仪表盘：

```powershell
python auto_theme_app.py
```

打包后也可以双击 `dist\AutoThemeScheduler.exe`。在界面里点击“启动调度”会立即启动后台调度器；如需下次登录自动运行，再勾选“开机自启动”。详细说明见[桌面仪表盘](#桌面仪表盘)。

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

`install` 和 `uninstall` 分别是“启动并开启自启”和“停止并移除自启”的组合操作。如果只想单独控制其中一项，可以使用 `start`、`stop` 和 `autostart enable|disable`。

> 上面的命令按 `python` 已加入 `PATH` 来写；如果你的环境使用 `py`，把 `python` 换成 `py` 即可。

## 桌面仪表盘

![桌面仪表盘：当前主题、时段计划、下一次切换、位置与太阳日程、自定义深浅色背景和最近操作](docs/images/gui.png)

运行 `python auto_theme_app.py`（可加 `--config PATH`），或双击打包后的 `dist\AutoThemeScheduler.exe`。界面每 4 秒自动刷新一次后台状态，不会在后台重新做太阳计算；只有启动、更改位置或点击“刷新状态”时，才按当前日期重新解析位置并计算日程。

- **启动调度**：只启动后台调度器；如果当前已经开启开机自启动，会同时把登录启动项刷新为当前程序。它不会替你把自启动打开；如果已有调度器在运行，会先停止再启动。
- **停止调度**：只停止正在运行的调度器，不删除登录自启；下次登录仍会启动。要同时移除自启，可使用 `python auto_theme.py uninstall`，或删除注册表项 `HKCU\Software\Microsoft\Windows\CurrentVersion\Run\AutoThemeScheduler`。
- **开机自启动**：勾选会在当前用户登录启动项中注册当前程序，下次登录 Windows 时生效，不会立即启动后台调度器；取消勾选只移除登录项，不会停止正在运行的调度器。操作结果会在下一次状态刷新时显示。
- **立即应用**：按当前时间立即应用主题和当前模式对应的桌面背景；不会改变后台调度器内存中的时间表。
- **更改位置**：在对话框中选择“自动定位”“内置城市”或“自定义坐标”；校验并保存后，正在运行的调度器会在下一次检查时发现位置变更并重算。
- **刷新状态**：立即重新读取状态并重新计算当天日程，相当于一次 `status`。
- **自定义桌面背景**：分别为“浅色模式背景”和“深色模式背景”选择图片或清除。图片路径会写入配置，原文件不会被复制；调度器每次检查时，如果当前系统壁纸与当前模式的目标图片不一致就切换过去。没有为目标模式设置图片，就不会主动改桌面壁纸。也可以点击“立即应用”让当前模式的背景马上生效。
- **最近操作**：显示界面调用同一套命令行逻辑时的输出和错误。顶部的“调度运行中 / 调度未运行”和“开机自启 已启用 / 未启用”可用来快速判断后台状态；它们和动作栏里的“开机自启动”复选框会保持一致。

> 打包后的 exe 是窗口程序，不提供面向终端的命令行输出；自动化脚本请继续使用源码入口 `python auto_theme.py ...`。exe 内部的 `--cli` 只用于自启后台进程。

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

5. **切换桌面背景（可选）**

   每次检查时，如果当前系统壁纸与当前模式配置的目标图片不一致，就通过 `SystemParametersInfoW` 切换当前用户的桌面背景。主题和壁纸相互独立：主题写入失败不会让调度器退出，背景文件缺失或无法读取也只影响该次壁纸切换并记录日志，不会回滚已经完成的主题切换。

## 命令速查

全局参数 `--config PATH` 和 `--verbose` 要写在子命令前面，例如 `python auto_theme.py --config D:\demo\config.json status`。带 `--verbose` 的 `run` 会同时把日志输出到前台。

| 命令 | 作用 |
| --- | --- |
| `python auto_theme_app.py` | 打开桌面仪表盘；支持 `--config PATH`。 |
| `python auto_theme.py status` | 按当前位置和当前日期重新解析、计算，显示太阳时间、当前主题、计划模式、下一次切换、自启状态和调度器状态。不修改后台调度器的时间表。 |
| `python auto_theme.py apply` | 按当前时间立即校正一次主题并广播，同时应用当前模式对应的桌面背景（若已配置）。 |
| `python auto_theme.py apply --dry-run` | 只显示会切换成什么，不修改主题。 |
| `python auto_theme.py location auto` | 调用 Windows 定位；成功后保存自动模式并递增 `location_revision`。定位失败时不会用无效结果替换原配置。 |
| `python auto_theme.py location set --city 北京` | 手动选择内置城市；支持城市中文名和常用别名。 |
| `python auto_theme.py location set --lat 39.9042 --lng 116.4074 --label 北京` | 手动设置经纬度（纬度 `-90..90`，经度 `-180..180`）；`--label` 可省略。 |
| `python auto_theme.py location list` | 列出全部 40 座内置城市。不会创建或修改配置文件。 |
| `python auto_theme.py run` | 在前台运行调度器，处理主题与桌面背景；适合调试，按 `Ctrl+C` 退出。 |
| `python auto_theme.py install` | 注册当前用户登录自启、生成启动脚本并立即启动调度器；等价于“开启自启 + 启动”。 |
| `python auto_theme.py uninstall` | 停止调度器、移除登录启动项和启动脚本；保留配置与日志；等价于“停止 + 关闭自启”。 |
| `python auto_theme.py stop` | 只停止正在运行的调度器，不修改登录自启。 |
| `python auto_theme.py start` | 只启动后台调度器；如果已经开启登录自启，会刷新启动项为当前程序，不会新增自启。 |
| `python auto_theme.py autostart enable` | 只注册当前用户登录自启，不启动或停止调度器。 |
| `python auto_theme.py autostart disable` | 只移除登录自启，不停止或启动调度器。 |

`python -m auto_theme_scheduler ...` 与 `python auto_theme.py ...` 等价。

`start`、`stop` 与 `autostart enable|disable` 是相互独立的操作；`install` 和 `uninstall` 仍保留原来的组合语义。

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
| 只修改 `backgrounds` | 否；调度器每次检查时按当前模式对齐桌面壁纸，不改变太阳日程 |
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

桌面背景是可选的。只需要给想要更换的模式配置图片；Windows 路径中的反斜杠在 JSON 中要写成 `\\`：

```json
{
  "location": {
    "mode": "manual",
    "label": "北京",
    "latitude": 39.9042,
    "longitude": 116.4074
  },
  "check_interval_seconds": 30,
  "location_revision": 1,
  "backgrounds": {
    "light": "C:\\Users\\you\\Pictures\\day.png",
    "dark": "D:\\Wallpapers\\night.jpg"
  }
}
```

| 字段 | 说明 |
| --- | --- |
| `location.mode` | `"auto"` 或 `"manual"`。 |
| `location.label` | 可选，手动位置的显示名称，最长 80 个字符。自动模式不接受它。 |
| `location.latitude` / `location.longitude` | 手动模式必填，分别为 `-90..90` 和 `-180..180` 的有限数字。 |
| `check_interval_seconds` | 调度器检查是否到切换点的间隔，整数，范围 `5..3600`，默认 `30`。 |
| `location_revision` | 非负整数。通过 `location auto` / `location set` 保存位置时自动加 1，调度器据此判断是否需要重新计算。 |
| `backgrounds.light` / `backgrounds.dark` | 可选。浅色 / 深色模式下使用的桌面背景图片绝对路径；空字符串表示该模式不设置背景。两项都为空时保存的配置会省略 `backgrounds`。 |

补充说明：

- 配置由程序以 UTF-8 写入，并采用“先写临时文件再替换”的方式，避免写到一半留下坏文件。
- 未知字段会被拒绝；旧版本的固定时间字段 `light_start` / `dark_start` 已不再支持，加载时会明确提示改用 `location`。
- 调度器运行期间如果读到无效配置，会记录错误并继续使用上一份有效时间表；配置修好或再次改变位置后才重新生效。
- 日志默认与配置文件放在同一目录，文件名为 `auto-theme.log`。单个日志最多 512 KB，保留两个历史文件；`status` 会显示实际日志路径。
- 推荐通过 `location` 命令修改位置，而不是直接编辑 JSON——命令会先校验坐标、计算一次，再原子写入。
- 背景路径必须是绝对路径，最长 1024 个字符，扩展名只能是 `.bmp`、`.jpg`、`.jpeg` 或 `.png`；应用时还会检查文件是否存在且可读。程序只保存路径，不会复制或移动原始图片；移动图片后请在界面里重新选择，或修改路径。
- 直接在 JSON 中修改背景路径也可以，调度器每次检查都会读取最新配置并按当前模式对齐壁纸。只改 `backgrounds` 不会改变 `location_revision`，也不会触发定位或太阳时间重算。
- 某个模式的背景文件缺失、损坏或格式不受支持时，错误会写入日志，本次壁纸切换会被跳过；已经完成的主题切换不会回滚，另一个模式或修正路径后的下一次检查仍会正常工作。

## 安装、后台运行与卸载

`install` 会完成这些事：

1. 在配置目录生成启动脚本 `auto_theme_startup.py`，并写入当前用户的登录启动项 `HKCU\Software\Microsoft\Windows\CurrentVersion\Run\AutoThemeScheduler`。
2. 用 `pythonw.exe` 后台启动调度器；之后每次登录 Windows 都会自动运行。启动时会读取位置、计算当天太阳时间，并立即按当前时刻校正主题。
3. 等待调度器完成首次启动与定位。自动定位最多可能需要约 25 秒，因此 `install` 最多会等待约 30 秒；如果进程提前退出或等待超时，会清理刚写入的启动项与启动脚本并报错，不会留下半安装状态。

如果使用打包版，在桌面仪表盘里勾选“开机自启动”会写入同一个登录启动项，内容是 `AutoThemeScheduler.exe --cli --config <配置路径> run`：它直接使用 exe 自身启动后台调度器，不依赖 Python，也不需要生成 `auto_theme_startup.py`。勾选或取消只修改登录自启，不会立即启动或停止调度器。点击“启动调度”会立即启动后台调度器；如果自启已开启，会把登录启动项刷新为当前 exe 的路径，如果自启未开启则不会替你打开它。打包版的图形界面和后台调度器使用同一个 exe；不要在命令行中手动运行 `--cli`，它没有控制台输出。

其它运行细节：

- 如果已有调度器在运行，`install` 和 `start` 会先停止它，再重新启动。
- 同一时间只允许一个调度器实例；停止通过命名事件通知，退出后释放互斥量。
- `stop` 只停后台进程，登录启动项仍然保留；下次登录或手动 `run` 时还会启动。`start` 同样不改变自启开关，但会把已有的登录启动项刷新为当前程序的路径。
- `uninstall` 会停止调度器并移除启动项和启动脚本，但保留 `config.json`、`auto-theme.log` 与历史日志。打包版的登录自启也可以在界面里取消勾选“开机自启动”来单独清理；如果源码目录已经删除，可以先结束调度器进程（`pythonw.exe` 或 `AutoThemeScheduler.exe`），再删除注册表项 `HKCU\Software\Microsoft\Windows\CurrentVersion\Run\AutoThemeScheduler`。
- 移动项目目录、移动 Python 安装位置、更换解释器或移动打包后的 exe 后，如果已开启开机自启动，请点击一次“启动调度”（或取消后重新勾选“开机自启动”）来更新登录启动项路径；也可以对源码版重新执行 `install`。如果自启本来关闭，点“启动调度”不会新增自启项。
- 程序只修改当前用户设置，不碰其它用户；少数应用需要重启才会响应主题广播，个别系统开关还可能被策略设置覆盖。用户登录后调度器才会运行，从睡眠唤醒后会在下一次检查时校正。

## 边界与已知限制

- 调度器只跟随本机位置的日出日落，不提供固定时间表、随机时间或临时手动覆盖；想临时切换可以用 `apply` 手动校正。
- 自动定位依赖 Windows 位置服务和用户授权，在关闭定位、权限被拒绝或定位超时的环境中会失败，此时请使用手动位置。
- 手动位置不能单独指定时区；计算使用当前 Windows 时区的固定 UTC 偏移。夏令时切换后，后台调度器不会自动重算，重启或重新选择位置即可修正。
- 太阳时间用于日常主题切换足够准确，与 NOAA 参考值通常相差约 1 分钟内；它不是官方天文年历，也不适用于航海、测绘等专业用途。
- 调度器有意不在午夜自动重算，因此不要把它当作“永远自动跟随最新日期”的时钟使用。
- 桌面背景只支持静态 BMP / JPG / JPEG / PNG 文件；不支持幻灯片放映、纯色背景、锁屏背景或不同显示器使用不同壁纸。它只修改当前用户的桌面壁纸，不会改变锁屏图片或系统强调色。
- 桌面仪表盘是 Tkinter 界面，不是 Windows“设置”的原生页面；后台状态每 4 秒刷新一次，命令执行期间会暂时禁用相关按钮。界面里的操作和命令行使用同一套校验、配置写入与后台控制逻辑。
- 界面中的“开机自启动”复选框只控制登录自启，与当前调度器的启停相互独立：勾选不会立即启动，取消勾选也不会停止正在运行的调度器。
- 打包后的 exe 是未签名的单文件窗口程序，首次启动时需要解包，所以会比源码启动稍慢；Windows SmartScreen 可能显示“未知发布者”。内部 `--cli` 模式没有控制台输出，不适合作为脚本入口；脚本请继续使用源码 `auto_theme.py`。

## 项目结构与测试

```text
auto-theme-scheduler/
├─ auto_theme.py                     # 命令行入口
├─ auto_theme_app.py                 # 桌面仪表盘入口
├─ app_entry.py                      # 打包 exe 的统一入口（GUI / 内部 --cli）
├─ auto_theme_scheduler/
│  ├─ __init__.py / __main__.py      # 包声明与 python -m 入口
│  ├─ cli.py                         # 参数解析、状态展示与各子命令
│  ├─ config.py                      # 配置校验、读写、位置与背景字段
│  ├─ core.py                        # 模式判断、切换边界与下一时刻
│  ├─ daemon.py                      # 常驻循环、位置变更重载、主题与背景
│  ├─ dashboard.py                   # 供界面读取的运行状态快照
│  ├─ errors.py                      # 统一错误类型
│  ├─ gui.py                         # Tkinter 桌面仪表盘
│  ├─ locations.py                   # 内置城市、手动坐标校验与定位
│  ├─ schedule.py                    # 按位置构建太阳时间表
│  ├─ solar.py                       # NOAA / Meeus 日出日落计算
│  ├─ startup.py                     # 当前用户登录自启与启动脚本
│  ├─ wallpaper.py                   # 桌面背景校验、配置与切换
│  ├─ windows.py                     # 注册表主题、广播、单实例、停止事件
│  └─ windows_location.ps1           # 调用 Windows 定位服务
├─ packaging/                        # PyInstaller 配置、版本资源与图标
├─ tests/                            # 149 个 unittest 用例
├─ docs/images/                      # README 原创 SVG 工作图与界面截图
├─ .gitignore
├─ LICENSE                            # MIT 许可证
└─ README.md
```

本地验证：

```powershell
python -m compileall -q auto_theme.py auto_theme_scheduler tests
python -m unittest discover -s tests -v
```

测试覆盖太阳计算（包括极昼、极夜与 NOAA 参考值）、模式与切换边界、配置校验和读写、位置解析与城市查找、调度循环与位置重载、CLI、登录自启、单实例、停止事件、启动脚本、桌面背景、仪表盘状态、GUI 操作和开机自启动开关。当前 **149 个测试全部通过**。测试使用临时注册表路径，不会修改你真实的 Windows 主题设置；调度器和界面逻辑测试使用假对象或模拟命令，不会启动或停止你正在运行的调度器。

### 打包为 Windows 可执行文件

PyInstaller 只用于构建，不是运行依赖。在项目根目录执行：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install pyinstaller
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean packaging\AutoThemeScheduler.spec
```

产物是 `dist\AutoThemeScheduler.exe`：单文件、窗口模式，版本为 1.3.0，内嵌应用图标与版本资源。打包版可以脱离 Python 环境运行，也可以通过界面里的“开机自启动”复选框把自身注册为登录启动项；`build/`、`dist/` 和 `.venv/` 已被 `.gitignore` 忽略，不进入源码仓库。发布包无需包含 `.venv`，但 exe 本身必须保持完整；移动位置后，如果已开启自启，请在界面里重新点击一次“启动调度”，或取消后重新勾选“开机自启动”。

README 中的三张工作图是手写 SVG，另有一张界面截图 `docs/images/gui.png`（由打包版 exe 在演示配置下截取）。这些图片都在 `docs/images/`，可以直接编辑或替换，不依赖任何外部图源；界面图标位于 `packaging/`。

## 版本记录

### v1.3.0

- 桌面仪表盘新增独立的“开机自启动”复选框，启动、停止与登录自启互不绑定。
- 新增 `start` 以及 `autostart enable|disable` 命令；`install` / `uninstall` 仍保留组合语义。
- 修复打包版后台进程继承 PyInstaller 临时环境导致启动卡住的问题，并重新构建 Windows 可执行文件。

### v1.2.0

- 新增 Tkinter 桌面仪表盘：查看状态、启动/停止调度器、手动刷新、更改位置。
- 支持为浅色和深色模式分别配置桌面背景图片。
- 增加 PyInstaller 打包配置、应用图标和 Windows 版本资源。

### v1.1.0

- 用本地太阳计算替代固定时刻表，支持 Windows 自动定位以及手动选择城市或坐标。
- 增加原创 SVG 工作图、界面截图与 MIT 许可证。

### v1.0.0

- 初始版本：按固定时间切换当前用户的 Windows 浅色/深色主题，支持登录自启。

## 许可证

本项目采用 [MIT License](LICENSE) 发布。你可以自由使用、复制、修改、合并、发布、分发、再许可和/或销售本软件的副本，前提是保留版权声明和许可声明；软件按“原样”提供，不附带任何担保。
