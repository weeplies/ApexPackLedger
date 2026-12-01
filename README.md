# ApexPackLedger — Apex Legends 自动开箱计数器

一款专为 **Apex Legends（简体中文界面）** 打造的 Windows 轻量级纯本地自动开箱计数器，采用 **边缘指纹模板匹配 + RapidOCR（PP-OCRv6）局部识别 + 防误计状态机**，全程 **100% 离线运行**、不修改游戏内存、不上传任何隐私数据。

![ApexPackLedger 界面预览](docs/images/standalone_pack_ledger.png)

## 核心特性

- **零侵入后台自动计数**：自动检测前台 Apex Legends 窗口（`1080p / 2K / 4K` 及 `16:10` 居中 HUD 自适应），平时 `0.30s` 低频探测，进入开箱页自动提频至 `0.20s`。
- **精准支持单开 & 批量连开**：不仅识别「开启 N 个」，更支持长按批量开启时的「按住打开 + 升级 N 个」状态，自动分辨普通（蓝色）/ 史诗（紫色）/ 传说（金色）组合包。
- **严格防误计状态机**：要求读数新鲜稳定 + 真正经过开箱动画过场 + 奖励页双帧确认；仅调数字未开箱、按 ESC 取消或中途切屏均不会误计。
- **双凭证自动截图落库**：每一笔自动记录同时保存 **「开箱数量截图」** 与 **「开箱结果产物截图」**（`960px` WebP 压缩 + SHA-256 去重存入本地 SQLite `%LOCALAPPDATA%\ApexPackLedger\history.sqlite3`）。
- **离线视频回放验证**：支持 GUI 一键导入录屏视频或通过 `--replay` 命令行批量校验识别准确率。

## 下载使用（Windows）

前往本仓库的 **[Releases](https://github.com/weeplies/ApexPackLedger/releases)** 页面下载最新版单文件 `ApexPackLedger.exe`（已内置 RapidOCR 模型，无需安装 Python，双击即用）。

> 账本默认保存于 `%LOCALAPPDATA%\ApexPackLedger\history.sqlite3`，可通过环境变量 `APEX_PACK_DATA_DIR` 自定义存储路径。

## 实测报告与技术原理

查看完整的实测验证报告（3 批共 21 抽、准确率 100%、含全部实拍截图与五级流水线技术原理）：
👉 **[ApexPackLedger v1.0.16 开箱自动计数测试报告与技术原理](docs/TEST_REPORT.md)**

## 从源码运行与打包

```powershell
# 1. 安装依赖
pip install -r requirements.txt

# 2. 准备 RapidOCR 中文小模型 PP-OCRv6_rec_small.onnx，放入 ./models/ 目录
#    或通过环境变量指定路径：$env:APEX_OCR_MODEL = "path\to\PP-OCRv6_rec_small.onnx"

# 3. 启动桌面端
$env:PYTHONPATH = ".\client"
python pack_tracker\desktop.py

# 4. 命令行离线回放测试视频
$env:PYTHONPATH = ".\client"
python pack_tracker\desktop.py --replay "你的开箱录屏.mp4"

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
| `pack_tracker/desktop.py` | 独立主窗口 UI、实时监控线程、离线视频回放与 `--replay` CLI |
| `pack_tracker/vision.py` | 边缘指纹锚点检测 + RapidOCR（PP-OCRv6）局部读数与帧差缓存 |
| `pack_tracker/counter.py` | 防误计开箱状态机 |
| `pack_tracker/ledger.py` | SQLite 本地账本与双截图 SHA-256 去重存储 |
| `pack_tracker/replay.py` | 离线视频回放驱动 |
| `pack_tracker/data/screens.json` | 开箱页 / 单开奖励页 / 批量奖励页边缘指纹模板 |
| `pack_tracker/ApexPackLedger.spec` | PyInstaller 单文件打包配置 |
| `pack_tracker/test_counter.py` | 状态机与账本单元测试 |
| `client/` | Evo 暗色主题、Win32 前台窗口抓取、WebP 编解码与截图查看器 |
