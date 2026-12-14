# 起爆器 GitHub Actions 部署指南

## 一次性设置（5 分钟）

### 1. 在 GitHub 创建仓库
- 登录 GitHub → New Repository
- 名称：`qibao-scanner`
- 公开（Public）
- 不要初始化 README

### 2. 推送代码
```bash
cd F:\股票量化测试
git init
git add .
git commit -m "Initial: qibao scanner with GitHub Actions"
git branch -M main
git remote add origin https://github.com/你的用户名/qibao-scanner.git
git push -u origin main
```

### 3. 启用 GitHub Pages
工作流使用 peaceiris/actions-gh-pages，会把构建好的页面自动推送到 `gh-pages` 分支（首次手动触发 Actions 后才会创建该分支）。
- 先在仓库 → Actions → Daily Qibao Scan → Run workflow 手动跑一次（首次拉 60 天数据，约 15 分钟）
- 等工作流绿色成功后 → Settings → Pages
- Source: Deploy from branch
- Branch: `gh-pages`, folder: `/ (root)`
- Save → 等 1 分钟，页面顶部出现你的 URL
- URL 格式：`https://jackliu15549.github.io/qibao-scanner/`

### 4. 更新 App URL
编辑 `C:\Users\liuni\qibao_app\app\src\main\java\com\qibao\MainActivity.java`：
```java
private static final String ONLINE_URL =
    "https://你的用户名.github.io/qibao-scanner/";
```
重新编译 APK：`cd C:\Users\liuni\qibao_app && cmd //c build.bat`
安装：`adb install -r qibao_app.apk`

## 每日自动运行

GitHub Actions 会在每个交易日早上 9:05（北京时间）自动：
1. 拉取最近 7 天日线数据（首次运行拉 60 天，约 15 分钟）
2. 运行起爆器扫描
3. 生成市场快照
4. 构建页面
5. 部署到 GitHub Pages

手机 App 下拉刷新即可看到最新数据。

## 手动触发
GitHub 仓库 → Actions → Daily Qibao Scan → Run workflow

## 架构
```
GitHub Actions (每天 9:05)
  ├─ fetch_stock_list_baostock.py  → 股票列表
  ├─ fetch_daily_cloud.py           → 增量拉取日线
  ├─ qibao_scanner.py               → 起爆器扫描
  ├─ market_snapshot.py             → 市场快照
  ├─ build_page.py                  → 构建 HTML
  └─ deploy to GitHub Pages         → 部署

手机 App (WebView)
  └─ 加载 GitHub Pages URL
     ├─ 扫描结果：构建时写死在 HTML（每日更新）
     ├─ K 线图：腾讯接口实时拉取
     └─ 下拉刷新：重新加载页面
```
