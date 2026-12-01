# ApexPackLedger — Apex Legends 自动开箱计数器

一款专为 **Apex Legends（简体中文界面）** 打造的 Windows 轻量级纯本地自动开箱计数器，采用 **多分辨率几何锚点定位 + RapidOCR（PP-OCRv6）统一字高局部识别 + 防误计状态机**，全程 **100% 离线运行**、不修改游戏内存、不上传任何隐私数据。

![ApexPackLedger v1.1.0 界面预览](docs/images/standalone_pack_ledger_v1_1_0.png)

## 核心特性（v1.1.0）

- **全比例多分辨率自适应**：原生支持 **`4:3`（1920×1440）、`16:10`（1920×1200 / 2560×1600）、`16:9`（1920×1080 / 2560×1440）、`21:9`（3438×1438）**（拉伸全屏与原生无拉伸均已实测通过），并抗左上角 `cl_showpos 1` 坐标叠字干扰。
- **火花计数器 & 动态箱型分类统计**：
  - 数据库内置 `pack_type_counts` 动态汇总表：**已有相同箱型自动累加，遇到新活动箱以识别到的名称自动新增字段**；
  - **火花计数器**仅统计 **`稀有` + `史诗` + `传说`** 标准箱；任何活动组合包（如 `《Apex Legends》| 哥斯拉` 或未来新活动箱）自动按活动名各自独立统计，互不混算；
  - 向下兼容旧版账本，首次打开自动归一化回填历史记录。
- **单抽 & 连抽 & 活动箱全流程防误计**：
  - 开箱页自动提频至 **`15 fps`（67ms）**，稳稳捕捉 `100ms` 级极速 `+1 / -1` 微调与鼠标悬停变橙状态；
  - 支持活动箱长按后暂存数量、等待奖励页核对入账；仅调数字未开箱、按 `Esc` 返回大厅或中途切屏均不会误计。
- **双凭证自动截图落库**：每一笔自动记录同时保存 **「开箱数量截图」** 与 **「开箱奖励截图」**（`960px` WebP 压缩 + SHA-256 去重存入本地 SQLite `%LOCALAPPDATA%\ApexPackLedger\history.sqlite3`）。
- **离线视频回放验证**：支持 GUI 一键导入录屏视频，或通过 `--replay` / `--realtime` / `--metrics` / `--ledger-dir` 命令行批量评测识别准确率。

## 下载使用（Windows）

前往本仓库的 **[Releases](https://github.com/weeplies/ApexPackLedger/releases)** 页面下载最新版单文件 `ApexPackLedger.exe`（已内置 RapidOCR 模型，无需安装 Python，双击即用）。

> 账本默认保存于 `%LOCALAPPDATA%\ApexPackLedger\history.sqlite3`，可通过环境变量 `APEX_PACK_DATA_DIR` 自定义存储路径。

## 实测报告与技术原理

- **[v1.1.0 多分辨率最终验收与技术识别报告（含 6 大识别位置、输出结果与 19 轮实测对比）](docs/MULTIRES_FINAL_REPORT.md)**
- **[多分辨率初测失败报告与 5 大根因剖析（修复前基线）](docs/MULTIRES_FAILURE_REPORT.md)**
- **[v1.0.16 初始版本测试报告与基础架构说明](docs/TEST_REPORT.md)**

## 从源码运行与打包

```powershell
# 1. 安装依赖
pip install -r requirements.txt

# 2. 准备 RapidOCR 中文小模型 PP-OCRv6_rec_small.onnx，放入 ./models/ 目录
#    或通过环境变量指定路径：$env:APEX_OCR_MODEL = "path\to\PP-OCRv6_rec_small.onnx"

# 3. 启动桌面端
$env:PYTHONPATH = ".\client"
python pack_tracker\desktop.py

# 4. 命令行离线回放测试视频（可加 --realtime 模拟 1.0x 原速挂机）
$env:PYTHONPATH = ".\client"
python pack_tracker\desktop.py --replay "你的开箱录屏.mp4" --metrics

# 5. 运行单元测试
$env:PYTHONPATH = ".;.\client"
python -m unittest discover -s pack_tracker -p "test_*.py" -v

# 6. 重新打包单文件 EXE（需安装 pyinstaller）
$env:APEX_OCR_MODELS_DIR = ".\models"
pyinstaller --noconfirm pack_tracker\ApexPackLedger.spec
```

## 源码结构

| 路径 | 说明 |
| :--- | :--- |
| `pack_tracker/desktop.py` | 独立主窗口 UI（火花计数器 + 动态箱型胶囊）、实时监控线程、离线回放与 CLI |
| `pack_tracker/vision.py` | 全比例多分辨率锚点定位 + RapidOCR（PP-OCRv6）统一字高读数与帧差缓存 |
| `pack_tracker/counter.py` | 防误计开箱状态机（含活动箱长按暂存与 `Esc` 取消清零） |
| `pack_tracker/ledger.py` | SQLite 本地账本、`pack_type_counts` 动态箱型表、旧库迁移与双截图去重 |
| `pack_tracker/replay.py` | 实时/离线回放采样驱动（开箱页 `15 fps`、动画/奖励 `6 fps`、空闲 `3.3 fps`） |
| `pack_tracker/data/screens.json` | 16:9 边缘指纹快速通道模板 |
| `pack_tracker/ApexPackLedger.spec` | PyInstaller 单文件打包配置 |
| `pack_tracker/test_counter.py` | 多分辨率、动态箱型、火花统计、状态机与桌面 UI 回归单元测试 |
| `client/` | Evo 暗色主题、Win32 前台窗口抓取、纯离线本地凭证查看器 |
