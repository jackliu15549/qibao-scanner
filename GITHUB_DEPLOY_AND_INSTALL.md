# 起爆器：GitHub 云端部署 + 手机无线调试安装记录

- 日期：2026-12-15
- 项目目录：`F:\股票量化测试`
- 安卓工程：`C:\Users\liuni\qibao_app`
- GitHub 仓库：`https://github.com/jackliu15549/qibao-scanner`
- 公网页面：`https://jackliu15549.github.io/qibao-scanner/`
- 手机安装方式：adb over Wi-Fi（无线调试）

## 一、最终效果

| 项目 | 状态 | 证据 |
|---|---|---|
| GitHub 仓库 | 已创建并推送 | `main` 分支，本地已与 `origin/main` 同步 |
| GitHub Actions | 已成功跑完全链路 | 最新一次 run `49356434352`，`conclusion=success` |
| 每日定时 | 工作日北京时间 09:05 | cron `5 1 * * 1-5`，另支持手动触发 |
| GitHub Pages | 已启用并构建完成 | `status=built`，Source = `gh-pages` / `/ (root)` |
| 公网页面 | HTTP 200 | 页面大小 75,907 bytes，标题 `起爆器 · A股量化信号` |
| 页面数据 | 2026-12-14 | 页面顶栏显示 `A股量化信号 · 2026-12-14`，内嵌 `DATA.date=2026-12-14`，9 只信号 |
| APK 编译 | 成功 | `cmd //c build.bat` 退出码 0，`qibao_app.apk` 95,087 bytes |
| APK 内置 URL | 已切换 | dex 中校验到 `https://jackliu15549.github.io/qibao-scanner/`，旧 WorkBuddy URL 已不存在 |
| 手机安装 | 成功 | `adb install -r` 返回 `Success`，包名 `com.qibao`，版本 `2.0` |
| 手机实机验证 | 通过 | 截图显示 2026-12-14、9 只信号，数据来自公网页面 |

## 二、云端架构

```text
GitHub Actions（工作日 09:05 或手动触发）
  ├─ fetch_stock_list_baostock.py   股票列表（baostock，无需 token）
  ├─ fetch_daily_cloud.py           日线：腾讯 K 线接口，8 线程，首次 70 日 / 后续 10 日
  ├─ qibao_scanner.py               起爆器扫描（RSI 过滤 + MACD 豁免 + 分级）
  ├─ market_snapshot.py             指数、涨跌分布、涨幅榜快照
  ├─ build_page.py                  注入数据到 index.html
  └─ peaceiris/actions-gh-pages@v4  发布到 gh-pages 分支

手机 App（WebView）
  └─ 加载 https://jackliu15549.github.io/qibao-scanner/
     ├─ 扫描结果：构建时写死在 HTML（每日更新）
     ├─ K 线图：腾讯接口实时拉取
     └─ 下拉刷新：重新加载页面
```

## 三、排查并修复的问题

| # | 现象 | 根因 | 修复 |
|---|---|---|---|
| 1 | 首次 Actions 跑到 28 分钟被 30 分钟超时杀掉 | 3490 只股票串行拉取，太慢 | 改成 8 线程；工作流超时改 45 分钟 |
| 2 | baostock 版云端拉取 `updated=0 skipped=3490` | GitHub Actions runner 上 baostock 历史行情查询返回 0 行（能登录但拿不到数据） | 日线改用腾讯 `web.ifzq.gtimg.cn` K 线接口 |
| 3 | 日志出现大量 `sz..SH600` 请求失败 | baostock 股票列表代码格式生成错误：`.SH600000` 被拼成 `sz..SH600` | 修正 `ts_code` 生成，并在拉取脚本加 `normalize_code()` 兼容异常格式 |
| 4 | scanner 报 `No objects to concatenate` | 上面两个问题导致 `data/daily` 没有任何 parquet | 数据源与代码格式修复后消失 |
| 5 | market_snapshot 报 `KeyError: 'name'` | baostock 股票列名字段是 `code_name`，不是 `name` | 列表脚本补 `name` 别名；快照脚本兼容两种列名 |
| 6 | 云端缺 `requests` | 快照脚本用了 requests，但 requirements 未列 | `requirements.txt` 补 `requests>=2.31.0` |
| 7 | Pages 部署可能无写权限 | 默认 GITHUB_TOKEN 权限不足 | 工作流加 `permissions: contents: write` |
| 8 | 部署指南与工作流不一致 | 指南写 `main:/deploy/qibao`，实际发布到 `gh-pages` 根 | 指南改为 `gh-pages` / `/ (root)` |

## 四、手机无线调试安装过程

```bash
ADB="C:/Users/liuni/android-sdk/platform-tools/adb.exe"

# 1. 发现局域网 adb 无线调试服务（手机需开启开发者选项 → 无线调试）
"$ADB" mdns services
# 输出：adb-e986f00e-B76Wly  _adb-tls-connect._tcp  192.168.1.4:38941

# 2. 连接（另一个 39253 端口被拒绝，38941 可用）
"$ADB" connect 192.168.1.4:38941
"$ADB" devices -l
# 192.168.1.4:38941  device product:odin model:2106118C device:odin

# 3. 安装覆盖
"$ADB" -s 192.168.1.4:38941 install -r "C:/Users/liuni/qibao_app/qibao_app.apk"
# Success

# 4. 校验与启动
"$ADB" -s 192.168.1.4:38941 shell pm path com.qibao
"$ADB" -s 192.168.1.4:38941 shell dumpsys package com.qibao | grep versionName
"$ADB" -s 192.168.1.4:38941 shell monkey -p com.qibao -c android.intent.category.LAUNCHER 1

# 5. 截图验证
"$ADB" -s 192.168.1.4:38941 exec-out screencap -p > qibao_verify.png
```

实机截图证据：`C:\Users\liuni\WorkBuddy\Claw\qibao_verify_small.png`（已缩放便于查看）。
截图可见：顶栏 `A股量化信号 · 2026-12-14`，`2026-12-14 收盘扫描完成`，`9 只个股触发起爆信号`，底部导航正常。

## 五、App 代码改动

文件：`C:\Users\liuni\qibao_app\app\src\main\java\com\qibao\MainActivity.java`

```java
private static final String ONLINE_URL =
        "https://jackliu15549.github.io/qibao-scanner/";
```

并修正加载参数分隔符（新 URL 没有 query string）：

```java
webView.loadUrl(ONLINE_URL + "?t=" + System.currentTimeMillis());
```

## 六、日常使用

- 数据每天自动更新：工作日 09:05（北京时间）由 GitHub Actions 拉取、扫描并发布到 Pages。
- 手机打开 App 即可看到最新结果；下拉刷新会重新加载页面。
- 手动重跑：GitHub 仓库 → Actions → Daily Qibao Scan → Run workflow。
- 本地改动推送：
  ```bash
  cd F:\股票量化测试
  git add .
  git commit -m "your change"
  git push origin main
  ```
- 本机 DNS 曾把 `github.com` 解析到不可达 IP；若再次出现推送超时，可换一个可用 GitHub 节点或检查网络。浏览器端已正常。

## 七、备注

- Git Credential Manager 的 GitHub OAuth 授权是本机推送代码所需，属于正常授权，凭据保存在本机，不写在项目里。
- WorkBuddy 上已发布的页面仍可访问，但重新编译后的 APK 已指向 GitHub Pages；以后以 GitHub Pages 为准。
- adb 无线连接使用动态端口，手机重启或关闭无线调试后端口会变，重新执行 `adb mdns services` 和 `adb connect IP:PORT` 即可。

## 八、后续优化（2026-12-15 夜间）

- 工作流已加 `push: branches: [main]`：代码 push 到 main 即自动重建并发布，不再需要手动点 Run workflow。
- 刷新按钮与下拉刷新改为带时间戳的全新 URL（`?t=Date.now()`），绕过缓存，确保拿到 Pages 最新页面。
- 顶栏新增数据滞后提示：数据日期超过 2 天会显示「数据滞后 X 天」，避免误把旧信号当最新。
- 「我的」页新增「自动刷新页面」开关（默认开启）：App 在前台且停留非个股页时，每 15 分钟自动加载最新云端数据；可在「我的 → 自动同步」关闭。
- 数据说明修正为与云端一致：股票池约 `POOL.length` 只（不再写死 3212），日线为云端最近 70 个自然日前复权数据（不再是本地 5 年）。
- Android 模拟器 `qibao30` 已配置，但 x86_64 镜像缺少 Hypervisor 驱动无法启动；真机（无线 adb）仍作为主要验证环境。

## 九、v3.0 修复与发布

| 问题 | 根因 | 修复 |
|---|---|---|
| 量比榜无数据 | 腾讯 K 线接口返回的 volume 是“手”，脚本把 amount 写死为 0；快照按 `amount > 5e7` 过滤后全空 | `fetch_daily_cloud.py` 按 `volume × 100 × close` 计算成交额；发布版快照 `volr` 已有 20 条 |
| 大盘指数点击无数据 | 指数卡片没有点击事件 | 点击指数打开底部详情卡，展示点位、涨跌、近 40 日走势、开高低收 |
| 搜索股票无结果 | 搜索池只包含信号和榜单约几十只 | 构建时把全量股票列表注入页面（发布版约 9071 条），“捷荣技术/002855”可搜到 |
| K 线切换日/周后标记不更新 | 切换只改了 `S.ch` 并重绘，没有更新 tab 高亮；OHLC 也没显示周期 | 新增 `setChart()` 同步 tab 高亮，OHLC 行首显示“分时/日K/周K” |

- 页面已重新部署：run `49367764789` 成功；带缓存参数访问验证 `volr=20`、全量股票池、新函数均存在。裸 URL 可能被 CDN 短暂缓存，App 内的刷新带 `?t=` 会拿到最新内容。
- APK 已升级为 **v3.0**（versionCode 3），构建成功并发布到 GitHub Release：
  - 发布页：`https://github.com/jackliu15549/qibao-scanner/releases/tag/v3.0`
  - 下载地址：`https://github.com/jackliu15549/qibao-scanner/releases/download/v3.0/qibao_app_v3.0.apk`
- 模拟器尝试：已安装 Android SDK 的 ARM64 系统镜像并创建 AVD `qibao30arm`，但当前 emulator 37.3.10 不支持在 x86_64 主机上运行 arm64 镜像；下载了官方雷电模拟器 9 安装包（签名有效），静默安装被系统 UAC/用户确认取消，因此未擅自绕过。验证以网页浏览器 + 此前真机截图为主。

## 十、v3.1 修复与发布（2026-12-15）

| 用户反馈 | 根因 | 修复 |
|---|---|---|
| 不能盘中扫描给出结果 | 扫描只在云端 09:05 跑一次，页面数据写死在 HTML | 新增 `build_base.py` 生成最近收盘日静态指标基准；页面交易时段每 60 秒拉实时行情，用实时量比/均线/近高/阳线重跑扫描；无完全命中时展示「候选观察」及缺失条件 |
| 看不到集合竞价信息 | 页面没有任何竞价视图 | 新增「竞价」页 + 个股详情「竞价」tab：展示 09:15-09:25 虚拟撮合曲线、09:25 撮合价/竞价涨幅/竞价量/匹配量；逐笔接口不可用时降级展示开盘竞价结果 |
| 涨跌幅与盘中不一致（捷荣技术 002855） | 页面显示 12-11 收盘静态涨幅，行情软件显示实时涨幅；日线还混用了「手/股」成交量单位 | 所有价格/涨跌幅在交易时段改用腾讯实时行情（最新价÷昨收，不复权）；日线主源改东方财富并直接采用交易所涨跌幅字段，成交量统一换算为股；实测页面与行情源同为 10.61 / -8.69% |

- 页面 JS 通过 `node --check`；浏览器实测：顶栏「盘中」状态、盘中候选列表、捷荣技术实时涨跌幅一致、竞价信息行可见。
- 备用链路：K 线/分时先走东方财富 JSONP，失败再回腾讯；竞价逐笔失败时回退到开盘竞价摘要。
- APK 升级为 **v3.1**（versionCode 4），`aapt dump badging` 校验通过，内置页面已含新功能。
- 云端 workflow 增加 `build_base.py` 步骤，缓存键升级 `qibao-daily-v2-`，避免旧单位数据混入。

## 十一、v3.2 按选股软件标准补齐能力

| 补强点 | 说明 |
|---|---|
| 五档盘口 | 个股详情新增买一~买五/卖一~卖五实时挂单量与委比，收盘后自动标注「收盘盘口」 |
| 关键行情指标 | 涨停/跌停价、振幅、最高最低、换手、成交额、均价、流通/总市值、市盈TTM 等 12 项 |
| 价格提醒 | 个股页设置上限/下限，到价在 App 内提示，同一交易日只提示一次，数据存本机 |
| 涨停梯队 | 首页按连板高度分组展示涨停家数与高标个股 |
| 板块热点 | 行情页展示板块涨幅与主力净流入（东方财富接口，失败时自动省略） |
| 竞价异动 | 竞价榜标注涨停开/高开/低开/跌停开 |
| 刷新频率 | 「我的」页可选 30 秒 / 60 秒 / 2 分钟，按流量与实时性权衡 |
| 图表健壮性 | 页面在后台加载时 canvas 宽度为 0 会把 K 线挤成一条线；改为宽度兜底并在回到前台时重绘 |
| 显示修正 | 涨跌分布图例红绿标注对调（上涨红、下跌绿）；盘口空档显示 `--` |

- APK 升级为 **v3.2**（versionCode 5），Release 与页面同步更新。

## 十二、v3.3 个股页按雪球标准重构

| 项目 | 实现 |
|---|---|
| 行情状态 | 按北京时间区分「盘前/集合竞价/交易中/午间休市/已收盘 12-15 15:00 北京时间」，显示行情源时间戳 |
| 关键指标 | 顶部 15 项标准字段：最高/今开/涨停、最低/昨收/跌停、量比/换手/振幅、成交量/成交额/均价、流通市值/总市值/市盈TTM |
| 图表周期 | 分时/五日/日K/周K/月K/60分/30分/15分/竞价；五日分时显示每日均价线 |
| 成交明细 | 展示最近 10 笔逐笔成交（时间/价格/手数/买卖方向） |
| 盘口 | 五档保留，委比按挂单量计算；去掉与顶部重复的指标网格 |
| 实时口径 | 腾讯实时行情做价格与指标主源；东财 K 线/分时/逐笔，腾讯为备源；开盘 09:15/09:25/09:30、午休 11:30/13:00、收盘 15:00 强制切最新行情，不等常规轮询 |

- APK 升级为 **v3.3**（versionCode 6）。

## 十三、v3.4 信号日历 + 模拟仓

| 功能 | 实现 |
|---|---|
| 信号日历 | 每日扫描结果自动追加到 `results/signal_history.json`，云端任务收盘后回写仓库；新增底部「复盘」页，日历按日期红点标记，点击查看当日扫到的股票，支持月份切换和 `#/review/YYYY-MM-DD` 深链 |
| 模拟仓 | 每只信号股下一交易日开盘价整手买入 10 万；佣金万三最低 5 元、买入过户费万一；卖出加印花税万五；上涨不卖，最低价触及成本 50% 按止损价卖出；展示盈亏、胜率、平均收益、累计盈亏与逐笔持仓明细 |
| 工作流 | 增加 `build_review.py` 步骤与历史回写（commit message 带 `[skip ci]`，任务层过滤避免自我触发） |

已有历史种子：2026-12-14（9 只）、2026-12-15（1 只）。APK 升级为 **v3.4**（versionCode 7）。


