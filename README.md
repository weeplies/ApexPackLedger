# ApexPackLedger — Apex Legends 自动开箱计数器

一款专为 **Apex Legends（简体中文 / 繁體中文 / English 三语界面）** 打造的 Windows 轻量级纯本地自动开箱计数器，采用 **多分辨率几何锚点定位 + RapidOCR（PP-OCRv6）统一字高局部识别 + 防误计状态机**，全程 **100% 离线运行**、不修改游戏内存、不上传任何隐私数据。

![ApexPackLedger 界面预览](docs/images/standalone_pack_ledger_v1_1_0.png)

## v1.2.0 更新日志（新增了什么 / 修改了什么）

### ✨ 新增内容
1. **简体中文 + 繁體中文 + English 三语游戏界面全 6 区适配**（无需更换 OCR 模型，内置 `PP-OCRv6_rec_small.onnx` 字典 18,708 字原生 0 缺失覆盖繁中与英文）：
   - **页面主标题**：新增繁中 `開啟組合包` / `開啟APEX組合包` / `組合包獎勵`，以及英文 `OPEN PACKS` / `OPEN APEX PACKS` / `PACK REWARDS` / `APEX PACK REWARDS`；
   - **大厅防误计导航**：新增繁中 `遊玩 + 商店` 与英文 `PLAY + STORE`，按 `Esc` 退出开箱页同样立即清零暂存；
   - **底部主按钮 & 长按升级行**：新增繁中 `開啟 N 個` / `按住開啟` / `按住打開` / `升級 N 個`，以及英文 `OPEN N (PACKS)` / `HOLD TO OPEN` / `UPGRADE N (PACKS)`；
   - **单抽奖励页底部剩余栏**：新增繁中 `APEX 組合包 + 剩餘(數)` 与英文 `APEX PACK(S) + REMAINING`；
   - **繁中 & 英文动态活动箱支持**：支持自动识别繁中与英文活动组合包名称（如 `《Apex 英雄》| 哥吉拉`、`Apex Legends | Godzilla` 等）并各自独立统计，同时严格过滤价格（`75,000` / `$75`）与三语按钮控制词。
2. **三语标准箱型统一归并进现有火花计数与数据库字段**：
   - `Rare` / `稀有` → **`稀有`**
   - `Epic` / `史詩` / `史诗` → **`史诗`**
   - `Legendary` / `傳說` / `傳說級` / `传说` → **`传说`**
   - 切换不同语言客户端游玩时，所有标准箱自动汇总到同一套 `稀有 / 史诗 / 传说` 字段与**火花计数器**中，不会重复分裂统计。
3. **新增三语全链路单元测试（总计 69 项单测全通过）**：覆盖三语全 6 区识别、本地 RapidOCR 实跑英文标题/单抽剩余栏、旧库繁/英历史别名自动合并、防 `"Threshold"` 被 `"HOLD"` 误伤等边界用例。

### 🔧 修改内容
1. **放宽多语言几何宽高与字距门限**（`pack_tracker/vision.py`）：
   - 标题区新增**紧/宽两档横向聚类**（`0.022 / 0.037`），既防 `cl_showpos 1` 与中文标题黏连，又兼容宽字距英文多词标题（横向搜索扩至 `0.54H`）；
   - 拓宽主按钮居中裁切（`0.17 ~ 0.83`）、橙框长按裁切（`0.34 ~ 0.85`）与上方升级行裁切，容纳较宽的 `OPEN 50 PACKS` / `HOLD TO OPEN` / `UPGRADE 50 PACKS`；
   - 放宽单抽奖励页橙字宽度与白字同宽比例（`0.70w ~ 2.8w`），适配英文 `REMAINING` 与 `APEX PACKS` 近乎同宽的排版特征。
2. **增强旧账本与已有汇总表的自动归一化迁移**（`pack_tracker/ledger.py`）：
   - 启动打开旧 `history.sqlite3` 时，不仅回填旧库，还会将 `entries` 和 `pack_type_counts` 中已存在的繁中/英文标准箱别名自动原子合并到 `稀有 / 史诗 / 传说`。

---

## 核心特性

- **三语自适应**：支持 **简体中文 / 繁體中文 / English** 游戏客户端界面，标准箱统一计入 `稀有 / 史诗 / 传说` 火花计数，活动箱按名称各自独立统计。
- **全比例多分辨率自适应**：实测覆盖 **`4:3`（1920×1440）、`16:10`（1920×1200 / 2560×1600）、`16:9`（1920×1080 / 2560×1440）、`21:9`（3438×1438）**（拉伸全屏与原生无拉伸均已通过），抗左上角 `cl_showpos 1` 坐标叠字干扰。
- **火花计数器 & 动态箱型分类统计**：数据库内置 `pack_type_counts` 动态汇总表——已有相同箱型自动累加，遇到新活动箱自动按识别名称新增字段。
- **单抽 & 连抽 & 活动箱全流程防误计**：开箱页自动提频至 **`15 fps`（67ms）**，稳稳捕捉 `100ms` 级极速 `+1 / -1` 微调与鼠标悬停变橙状态；仅调数字未开箱、按 `Esc` 返回大厅或中途切屏均不会误计。
- **双凭证自动截图落库**：每笔自动记录保存 **「开箱数量截图」** 与 **「开箱奖励截图」**（`960px` WebP 压缩 + SHA-256 去重存入本地 SQLite `%LOCALAPPDATA%\ApexPackLedger\history.sqlite3`）。
- **离线视频回放验证**：支持 GUI 一键导入录屏视频，或通过 `--replay` / `--realtime` / `--metrics` / `--ledger-dir` 命令行批量评测识别准确率。

## 下载使用（Windows）

前往本仓库的 **[Releases](https://github.com/weeplies/ApexPackLedger/releases)** 页面下载最新版单文件 `ApexPackLedger.exe`（已内置 RapidOCR 模型，无需安装 Python，双击即用）。

> 账本默认保存于 `%LOCALAPPDATA%\ApexPackLedger\history.sqlite3`，可通过环境变量 `APEX_PACK_DATA_DIR` 自定义存储路径。

## 实测报告与技术原理

- **[多分辨率最终验收与三语技术识别报告（含 6 大识别位置、三语输出结果与 19 轮实测对比）](docs/MULTIRES_FINAL_REPORT.md)**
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
| `pack_tracker/vision.py` | 全比例多分辨率 + 简/繁/英三语锚点定位与 RapidOCR（PP-OCRv6）局部读数 |
| `pack_tracker/counter.py` | 防误计开箱状态机（含活动箱长按暂存与 `Esc` 取消清零） |
| `pack_tracker/ledger.py` | SQLite 本地账本、`pack_type_counts` 动态箱型表、三语归一化迁移与双截图去重 |
| `pack_tracker/replay.py` | 实时/离线回放采样驱动（开箱页 `15 fps`、动画/奖励 `6 fps`、空闲 `3.3 fps`） |
| `pack_tracker/data/screens.json` | 16:9 边缘指纹快速通道模板 |
| `pack_tracker/ApexPackLedger.spec` | PyInstaller 单文件打包配置 |
| `pack_tracker/test_counter.py` | 多分辨率、三语识别、动态箱型、火花统计、状态机与桌面 UI 回归单元测试 |
| `client/` | Evo 暗色主题、Win32 前台窗口抓取、纯离线本地凭证查看器 |

## 许可证与使用条款

本项目采用 **[ApexPackLedger 非商业使用软件许可协议（LICENSE）](LICENSE)** 发布：

- ✅ **允许**：个人免费使用、学习研究、Fork、修改源码与非商业分享；
- ⚠️ **条件**：需保留原作者署名（`weeplies`）与本许可证全文，修改后对外分发需注明改动且同样保持非商业；
- ❌ **禁止商用**：严禁倒卖、打包收费、卡密激活、集成进付费工具/会员福利或用于任何直接/间接商业变现；如需商业授权，请联系：`lelegeleweeply@gmail.com`。
- 📌 **声明**：本工具为纯本地离线社区工具，不读取/不修改游戏内存，与 Electronic Arts / Respawn Entertainment 无任何关联。
