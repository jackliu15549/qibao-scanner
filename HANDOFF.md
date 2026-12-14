# 起爆器 App — 任务交接文档

> 最后更新：2026-12-14 03:25

## 项目概述

A股起爆器量化选股模型，每日扫描沪深主板非 ST 股，筛选出 MACD 水上起爆信号股，
通过 **Android App + 公网网页** 交付。App 是 WebView 外壳，加载公网页面；公网页面为单文件 SPA，
数据（信号 + 市场快照）直接内嵌在 HTML 里。

## 核心模型（起爆器）

9 个条件同时满足：

1. MACD 水上金叉：DIF>0, DEA>0, DIF>DEA
2. MACD 红柱连续递增（近 4 日逐日放大）
3. 量比 >= 1.5（当日成交量 >= 1.5 倍 20 日均量）
4. 均线多头排列：MA5 > MA10 > MA20
5. 近 20 日有涨停（至少 1 次）
6. 近 5 日最多 1 阴线（回调只一天 = 强势控盘）
7. 股价 >= 20 日最高 85%（接近新高）
8. 当日阳线（收阳）
9. 沪深主板 · 非 ST · 非停牌

分级：S 级（涨停封板）、A 级（强势加速，macd>=2.0 或 volR>=2.0）、B 级（关注）

## 文件结构

```
F:\股票量化测试\
├── tools\
│   ├── scripts\
│   │   ├── qibao_scanner.py        # 信号扫描器（parquet 日线 → parquet + json）
│   │   ├── market_snapshot.py      # 市场快照：指数/涨跌分布/涨幅榜/量比榜/涨停池
│   │   ├── page_template.html      # 页面模板（含 __DATA_JSON__ / __MARKET_JSON__ 占位符）
│   │   └── build_page.py           # 模板 + 数据 → deploy/qibao/index.html + APK assets
│   ├── update_and_deploy.py        # 一键：扫描 → 快照 → 构建页面
│   ├── server.py                   # 本地看板 HTTP 服务（0.0.0.0:8765，旧版）
│   ├── daily_qibao.bat             # 扫描 + 启动本地服务器
│   └── venv\                       # Python 环境（pandas / requests / pillow）
├── deploy\qibao\
│   └── index.html                  # 公网单文件页面（约 70KB，数据内嵌）
├── deploy\icons\                   # App 图标母版（icon_master.png / icon_512.png）
├── docs\preview\                   # 各页面移动端截图（验收用）
├── results\
│   ├── qibao_scanner.parquet|json  # 信号扫描结果
│   └── market_snapshot.json        # 市场快照
├── data\daily\                     # 3212 只主板股 5 年日线 parquet
└── qibao_app.apk                   # Android APK（v2.0）
```

## 页面结构（同花顺风格 · 深色）

底部 5 Tab：首页 / 行情 / 信号 / 自选 / 我的；路由用 hash，可用系统返回键逐层回退。

| 页面 | 内容 |
|---|---|
| 首页 | 5 大指数横滑卡（含 40 日迷你走势）、今日信号英雄卡（S/A/B 计数）、8 宫格功能入口、今日起爆信号前 5、市场温度（涨跌家数/涨停/均涨/成交额）、涨幅榜前 6 |
| 行情 | 2×2 指数卡、涨跌分布直方图（11 档 + 图例 + 涨停/跌停/中位涨幅/上涨占比）、涨幅榜/量比榜/涨停池切换（涨停池带连板数） |
| 信号 | 全部/S/A/B 分级筛选 + MACD柱/量比/近高/涨幅 排序，行内展示信号标签 |
| 自选 | localStorage 自选股，支持在详情页 ★ 加入/移除 |
| 我的 | 版本、分级标准、9 大条件、数据说明、风险提示 |
| 个股详情 | 实时报价头、分时 / 日K / 周K（Canvas 自绘：蜡烛 + MA5/10/20 + 成交量 + MACD 三区）、9 条件判定清单、指标九宫格、加自选 / 分享 |
| 搜索 | 顶栏放大镜，按名称/代码查本地股票池（信号+榜单+涨停池） |

交互：下拉刷新（下拉指示器 → 重新加载）、Toast、搜索底部弹层、K线均线开关、分享（App 内走原生 Intent，浏览器走 Web Share / 剪贴板）。
颜色遵循 A 股习惯：**涨红跌绿**。

## Android App

- 位置：`C:\Users\liuni\qibao_app\`
- 包名：`com.qibao`，应用名 **起爆器**，versionName 2.0（versionCode 2）
- 图标：`res/mipmap-*/ic_launcher.png`（AI 生成：红色火箭 + K 线，`deploy/icons/icon_master.png` 为母版）
- 技术：WebView 加载公网 URL，失败自动回退 `file:///android_asset/index.html`（离线也能看当日数据）
- 原生桥：`QBBridge.share(text)` / `QBBridge.toast(text)`，分享走系统 Intent
- 构建：`cmd //c build.bat`（JDK17 + build-tools 34，aapt2 编译 res → link → javac → d8 → jar uf dex → zipalign → apksigner）
- 环境：JDK `C:/Users/liuni/jdk-17.0.2`，SDK `C:/Users/liuni/android-sdk`

## 公网部署

- 地址：`https://qibao-scanner.app.workbuddy.host/?sharecode=AUEXNH3RJJ`
- 工具：`workbuddy_sites_deploy`，`directory=F:\股票量化测试\deploy\qibao`（静态站）
- 页面为单文件，数据内嵌（静态托管不支持额外文件请求）
- 管理入口：设置 → 数据管理 → 应用

## 每日更新（一条命令）

```bat
cd /d F:\股票量化测试
tools\venv\Scripts\python.exe tools\update_and_deploy.py
```

会依次执行：扫描信号 → 生成市场快照（含指数/榜单）→ 构建页面到 `deploy/qibao/index.html`。
然后重新发布一次公网（sites 工具，目录不变），手机 App / 浏览器刷新即可。

如需换 APK（页面模板改动后）：

```bat
cd /d C:\Users\liuni\qibao_app
cmd //c build.bat
```

## 已完成功能

- [x] 骨架：5 Tab 同花顺式布局 + hash 路由 + 返回键
- [x] 首页：指数卡 / 信号英雄卡 / 功能宫格 / 市场温度 / 涨幅榜
- [x] 行情页：指数、涨跌分布直方图、涨幅榜 / 量比榜 / 涨停池
- [x] 信号页：分级筛选 + 多维排序
- [x] 个股详情：分时 / 日K / 周K 图表（蜡烛、均线、量能、MACD）
- [x] 9 条件判定清单（带数值）
- [x] 自选股（localStorage）+ 搜索
- [x] 下拉刷新动画
- [x] 分享（原生 Intent / Web Share）
- [x] App 图标定制 + 离线回退
- [ ] 推送通知（新信号出现时）—— 需要常驻服务端 + 推送通道，当前为静态托管，未做
- [ ] 五档盘口 / 逐笔成交 —— 免费接口不提供，未做

## 验证状态

- 页面：在 Edge / Chromium 桌面内核 + 移动视口（440px 宽）逐页验证通过，
  截图见 `docs/preview/`（首页/行情/信号/详情/分时/我的）。
- APK：`apksigner verify` 通过，aapt2 badging 显示 label=起爆器、mipmap 图标五档齐全、
  `assets/index.html` 已内嵌最新页面。
- 模拟器：本机 **未能跑起** Android 模拟器，原因如下（不是 App 问题）：
  1. 本机 Win10 家庭版，`HypervisorPresent=False`，未启用 WHPX / 未装 AEHD 驱动，
     而当前会话无管理员权限，无法安装驱动或启用 Windows 功能（均需重启）；
  2. 用软件模拟（`-accel off` + `ANDROID_I_WANT_MY_TCG=yes`）时 vCPU 不执行
     （qemu 进程 CPU 时间停留在 1~3 秒，adb 一直 offline，无内核输出），
     该版本 emulator(37.3.10) 已不支持可用的 TCG 路径；
  3. `-no-window` 直接 SIGSEGV(139)，带窗口时卡在 crashpad 崩溃对话框；
     另外 emulator 目录缺 `opengl32sw.dll`，Qt 界面 GL 初始化失败。
  → 已安装好 emulator + `system-images;android-30;default;x86_64`，AVD 名为 `qibao30`
    （720×1280@320dpi），一旦开启硬件加速即可直接启动。

### 想在本机跑模拟器（需要管理员 + 重启）

1. 以管理员打开 PowerShell：
   `Enable-WindowsOptionalFeature -Online -FeatureName HypervisorPlatform -All`
2. 重启后：`cd C:\Users\liuni\android-sdk\emulator && .\emulator.exe -avd qibao30`
3. 安装 APK：`adb install -r C:\Users\liuni\qibao_app\qibao_app.apk`
