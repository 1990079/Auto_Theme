# Auto Theme Scheduler

根据日出、日落时间自动切换 Windows 浅色 / 深色模式的小工具。太阳时间在本机用 NOAA 公式计算，位置可以使用 Windows 定位服务自动获取，也可以手动选择城市或填写经纬度。

纯 Python 标准库实现，只用当前用户权限，不需要管理员，也不依赖第三方天文接口。

## 环境

- Windows 10 / Windows 11
- Python 3.10 及以上（使用系统 `python.exe` / `pythonw.exe` 运行）
- 自动定位需要开启 Windows 位置服务，并允许桌面应用访问位置

## 快速开始

在项目目录执行：

```powershell
cd D:\Test\auto-theme-scheduler
python auto_theme.py location auto
python auto_theme.py status
python auto_theme.py install
```

如果不想使用 Windows 定位，可以手动选择地点：

```powershell
python auto_theme.py location list
python auto_theme.py location set --city 北京
# 或
python auto_theme.py location set --lat 39.9042 --lng 116.4074 --label 北京
```

`install` 会：

1. 生成 `%APPDATA%\AutoThemeScheduler\auto_theme_startup.py` 启动脚本。
2. 写入当前用户的登录启动项 `HKCU\Software\Microsoft\Windows\CurrentVersion\Run\AutoThemeScheduler`。
3. 用 `pythonw.exe` 在后台启动调度器，之后每次登录自动运行。
4. 调度器启动时解析一次位置、计算当天的日出日落，并立即按当前时间校正主题。

卸载：

```powershell
python auto_theme.py uninstall
```

卸载会停止调度器、移除登录启动项和生成的启动脚本，但保留配置与日志。移动本目录或 Python 安装位置后，需要重新执行一次 `install`。

## 命令

`--config`、`--verbose` 是全局参数，写在子命令前面：

```powershell
python auto_theme.py --config "D:\my\config.json" status
```

| 命令 | 作用 |
| --- | --- |
| `status` | 重新解析位置并按当前日期计算日出日落，显示主题、下次切换、自启与调度器状态 |
| `apply` | 立即按当前计算出的模式切换主题 |
| `apply --dry-run` | 只显示会不会切换，不修改注册表 |
| `location auto` | 使用 Windows 定位；保存后调度器会重新定位并计算 |
| `location set --city 城市` | 手动设置内置城市 |
| `location set --lat 纬度 --lng 经度 [--label 名称]` | 手动设置经纬度 |
| `location list` | 列出内置城市，不会创建或修改配置 |
| `run` | 在当前终端前台运行调度器，适合排查问题 |
| `install` | 注册登录自启并后台启动调度器 |
| `uninstall` | 移除登录自启并停止调度器 |
| `stop` | 只停止正在运行的调度器，不动自启项 |

也可以使用 `python -m auto_theme_scheduler ...`。

## 配置

默认配置文件：`%APPDATA%\AutoThemeScheduler\config.json`，首次运行会自动生成，默认使用自动定位：

```json
{
  "location": {
    "mode": "auto"
  },
  "check_interval_seconds": 30,
  "location_revision": 0
}
```

手动位置的完整形式：

```json
{
  "location": {
    "mode": "manual",
    "label": "北京",
    "latitude": 39.9042,
    "longitude": 116.4074
  },
  "check_interval_seconds": 30,
  "location_revision": 0
}
```

| 字段 | 含义 | 规则 |
| --- | --- | --- |
| `location.mode` | 位置来源 | `auto` 或 `manual` |
| `location.label` | 手动位置的显示名称 | 可省略，最长 80 个字符 |
| `location.latitude` | 纬度 | 手动模式必填，-90 到 90 |
| `location.longitude` | 经度 | 手动模式必填，-180 到 180 |
| `check_interval_seconds` | 后台多久检查一次是否到了切换点 | 整数，5–3600 |
| `location_revision` | 位置修改版本号 | 非负整数；由 `location` 命令自动递增 |

- 自动模式的 `location` 只能包含 `{"mode": "auto"}`，不能附带经纬度。
- 修改 `check_interval_seconds` 不会重新定位或重算太阳时间，只改变检查频率。
- 使用 `location auto` / `location set` 保存位置时会递增 `location_revision`；调度器检测到位置或版本号变化后重新解析定位并计算一次。
- 旧版的 `light_start` / `dark_start` 固定时间字段已不再支持，加载时会直接报错并提示迁移。可以删除旧配置文件让程序重新生成，或手工改成上面的 `location` 配置。
- 配置中有未知字段会拒绝，用来拦住拼写错误。
- 如果调度器运行期间配置暂时写错，它会继续使用上一次有效的太阳时间，并在日志中记录错误。

## 定位说明

### 自动定位

`location auto` 和 `status` 会调用 Windows 定位服务读取当前坐标。需要在 Windows 设置中打开“位置”，并允许桌面应用访问位置：

> 设置 → 隐私和安全性 → 位置

Windows 的定位结果可能来自系统级的 Wi‑Fi / 网络定位，取决于系统设置；但日出日落时间本身始终在本机计算，不会把坐标发送给第三方天文服务。

自动定位失败时，`status` 会返回错误并提示改用手动位置。调度器安装后若自动定位失败，会记入日志并退出，不会带着未知位置盲目切换。

### 手动定位

`location list` 列出内置的中国城市（含中文名和常用英文别名）。也可以直接填写经纬度。

- 手动位置也使用**当前 Windows 系统时区**来计算本地钟点。它适合“我就在这个位置”的场景；如果你选择的是其它时区的远方城市，请在系统里切到对应时区，或改填你本地的经纬度。
- 不填 `--label` 时，城市使用城市名，坐标使用经纬度文本。
- 经纬度超出范围或格式不正确时，保存会被拒绝，原配置保持不变。

## 太阳时间计算

- 使用 NOAA / Meeus 常用的太阳赤纬、均时差公式在本机计算。
- 日出 / 日落采用太阳上边缘在地平线下约 `-0.8333°` 的标准阈值，并考虑大气折射和太阳视半径。
- 日出时刻开始为浅色，日落时刻开始为深色；边界按日出含、日落地不含处理。
- 极昼时全天浅色，极夜时全天深色，此时没有切换时刻。
- 时间按本机当前时区显示。夏令时切换日只使用启动时的固定 UTC 偏移，因此当天的日出 / 日落可能有约一小时的偏差；如果所在地区有夏令时，建议在切换日之后重启一次调度器。
- 计算精度足以满足日常主题切换；它不是官方天文年历，不用于航海、测绘等用途。与 NOAA 参考值对比通常在约一分钟内。

### 只在启动和修改地区时更新时间

这是有意设计的行为：

- 调度器在**启动**时计算一次当天的日出日落。
- 之后只有检测到位置配置或 `location_revision` 改变时，才重新定位并重算。
- 跨过午夜、长期运行、系统时区变化都不会自动重算；它继续使用启动时算出的钟点。
- 需要刷新时间时，重启调度器（`stop` 后 `run`/重新登录），或重新执行 `location auto` / `location set`。

`status` 和 `apply` 每次运行都会按当前日期重新计算，因此它们显示的时间可能比已经运行多日的后台调度器更新的时间更准确。

## 安装与运行说明

- 写入 `HKCU\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize` 下的 `AppsUseLightTheme` 与 `SystemUsesLightTheme`（`1` 为浅色，`0` 为深色）。
- 写入后广播 `WM_SETTINGCHANGE`，参数 `ImmersiveColorSet`，通知资源管理器与正在监听的应用刷新主题。
- 调度器以单实例互斥量运行；`install`、`stop`、`uninstall` 通过命名停止事件让后台调度器正常退出。
- `install` 会等待后台调度器完成首次定位。自动定位最多可能等待约 30 秒；失败时不会留下半安装状态。
- 少数应用不会立即响应系统主题广播，可能需要重启该应用；Windows 设置中个别开关也可能按系统策略覆盖注册表值。
- 调度器需要用户登录后运行；休眠唤醒后会在下一次检查时校正主题。
- 日志文件与配置文件同目录：`auto-theme.log`。日志按 512 KB 轮转，保留两个历史文件。前台运行时可用 `python auto_theme.py --verbose run` 同时输出到控制台。

## 测试

在项目目录执行：

```powershell
python -m compileall -q auto_theme.py auto_theme_scheduler tests
python -m unittest discover -s tests -v
```

测试覆盖太阳时间公式（含极昼 / 极夜与 NOAA 参考值）、日出日落模式与下一次切换、配置校验与读写、位置解析与城市查找、调度循环和重新加载逻辑、CLI 输出、登录启动项、单实例与控制事件，以及生成启动脚本。测试使用临时的 `HKCU\Software\AutoThemeSchedulerTest-*` 注册表项，不修改真实的系统主题设置。

## 限制

- 只支持按本机位置的日出日落切换；不提供固定时间表、随机时间或手动临时覆盖。
- 自动定位依赖 Windows 位置服务及用户授权；失败时请改用 `location set`。
- 手动选择的位置时区固定为当前 Windows 时区，不能为单个位置单独指定时区。
- 后台调度器不会每日自动重算，跨天或夏令时后可能陈旧；按上面的方式重启或修改位置即可刷新。
- 仅作用于当前用户的主题设置，不修改其他用户账户。
