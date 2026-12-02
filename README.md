# ApexPackLedger — Apex Legends 自动开箱计数器

一款专为 **Apex Legends（简体中文 / 繁體中文 / English 三语界面）** 打造的 Windows 轻量级纯本地自动开箱计数器，采用 **多分辨率几何锚点定位 + RapidOCR（PP-OCRv6）统一字高局部识别 + 防误计状态机**，全程 **100% 离线运行**、不修改游戏内存、不上传任何隐私数据。

![ApexPackLedger v1.2.1 界面预览](docs/images/standalone_pack_ledger_v1_2_1.png)

## v1.2.1 更新日志（新增了什么 / 修改了什么）

### ✨ 新增内容
1. **「手动补记」支持选择与自定义箱型**（`pack_tracker/desktop.py`）：
   - 由旧版单数量框升级为 Evo 暗色双字段弹窗：支持输入正整数数量 + 下拉选择 **`稀有` / `史诗` / `传说` / 已有活动箱**，或直接输入新活动名；手动补记的 `稀有 / 史诗 / 传说` 立即计入**火花计数器**。
2. **已确认批次支持「修改记录」与「删除记录」**（`pack_tracker/ledger.py`、`pack_tracker/desktop.py`）：
   - 任意记录（含待补与已确认）均可修改数量/箱型或二次确认删除，同一 SQLite 事务内同步更新 `pack_type_counts` 与火花计数，并自动回收已无引用的孤立截图 Blob。
3. **GUI「离线回放结果」弹窗新增火花计数与箱型分类明细**：回放摘要同步展示总计、火花计数、批次数、待补数以及各箱型明细。
4. **PE 文件版本元数据完整嵌入**（`pack_tracker/version_info.txt`）：为 `ApexPackLedger.exe` 正式写入 `ProductName`、`ProductVersion (1.2.1)`、`FileVersion (1.2.1.0)`、`CompanyName` 与 `LegalCopyright`。
5. **支持红色 / 绯红色（神话主题）活动箱标签识别**：`_pack_type()` 补充中心文字带红色/绯红色 HSV 掩码。

### 🔧 修改与安全/性能优化
1. **独立版彻底零外联架构隔离**（`pack_tracker/standalone_services.py`）：
   - 彻底剥离后台上传线程与私有更新模块，实机代理抓包验证启动后 **0 次外联请求**；点击「检查更新」仅打开浏览器访问 GitHub Releases，**不再调用隐藏 PowerShell**。
2. **大幅瘦身与去重打包**（`pack_tracker/ApexPackLedger.spec`）：
   - 消除重复打包的 `libscipy_openblas64`（19.47 MB）与 `geos`（2.51 MB），排除 `setuptools / shapely / PIL._avif / unittest` 等冗余依赖及无用资源；
   - 单文件 EXE 体积由 **`113.09 MB` 直降至 `97.50 MB`（-15.59 MB）**，解包体积从 `265.34 MB` 降至 `228.10 MB`，冷启动提速约 16%。
3. **惰性加载 OCR 模型 + SQLite WAL 并发模式**（`pack_tracker/replay.py`、`pack_tracker/ledger.py`）：
   - 等待 Apex 进入前台的空闲阶段不再提前加载 ONNXRuntime 与 20 MB 模型，空闲常驻工作集内存由 **`161.0 MB` 降至 `84.8 MB`（降幅 47.3%）**；SQLite 开启 `WAL + busy_timeout=5000`。
4. **反作弊低扰动窗口检测**（`client/capture.py`）：
   - 按 `(hwnd, pid)` 缓存前台进程校验结果，开箱页 `OpenProcess` 调用量降低 **99.9%**；已知非 Apex 进程（如浏览器/资源管理器）不再回退窗口标题误匹配。
5. **CLI 边界修复与视觉健壮性增强**（`pack_tracker/desktop.py`、`pack_tracker/vision.py`）：
   - `--replay` 遇到无效视频文件时改为写入 UTF-8 `stderr` 并立即返回退出码 `1`，彻底消除无控制台 EXE 的阻塞弹窗；无 `--output` 时强制 UTF-8 输出 JSON；
   - 清除全部硬编码个人本机路径、修复 `_title()` 两档聚类缓存键互相覆盖问题，并为全部 ROI 切片加上安全边界钳制。

> 历史更新：[`v1.2.0` 新增繁體中文 & English 三语适配](https://github.com/weeplies/ApexPackLedger/releases/tag/v1.2.0) · [`v1.1.0` 多分辨率 4:3/16:10/16:9/21:9 + 火花计数器](https://github.com/weeplies/ApexPackLedger/releases/tag/v1.1.0) · [`v1.0.16` 初始发布](https://github.com/weeplies/ApexPackLedger/releases/tag/v1.0.16)

---

## 核心特性

- **三语自适应**：支持 **简体中文 / 繁體中文 / English** 游戏客户端界面，标准箱统一计入 `稀有 / 史诗 / 传说` 火花计数，活动箱按名称各自独立统计。
- **全比例多分辨率自适应**：实测覆盖 **`4:3`（1920×1440）、`16:10`（1920×1200 / 2560×1600）、`16:9`（1920×1080 / 2560×1440）、`21:9`（3438×1438）**（拉伸全屏与原生无拉伸均已通过），抗左上角 `cl_showpos 1` 坐标叠字干扰。
- **火花计数器 & 动态箱型分类统计**：数据库内置 `pack_type_counts` 动态汇总表——已有相同箱型自动累加，遇到新活动箱自动按识别名称新增字段；支持手动补记、修改与删除记录。
- **单抽 & 连抽 & 活动箱全流程防误计**：开箱页自动提频至 **`15 fps`（67ms）**，稳稳捕捉 `100ms` 级极速 `+1 / -1` 微调与鼠标悬停变橙状态；仅调数字未开箱、按 `Esc` 返回大厅或中途切屏均不会误计。
- **双凭证自动截图落库**：每笔自动记录保存 **「开箱数量截图」** 与 **「开箱奖励截图」**（`960px` WebP 压缩 + SHA-256 去重存入本地 SQLite `%LOCALAPPDATA%\ApexPackLedger\history.sqlite3`）。
- **离线视频回放验证**：支持 GUI 一键导入录屏视频，或通过 `--replay` / `--realtime` / `--metrics` / `--ledger-dir` 命令行批量评测识别准确率。

## 下载使用（Windows）

前往本仓库的 **[Releases](https://github.com/weeplies/ApexPackLedger/releases)** 页面下载最新版单文件 `ApexPackLedger.exe`（已内置 RapidOCR 模型，无需安装 Python，双击即用）。

> 账本默认保存于 `%LOCALAPPDATA%\ApexPackLedger\history.sqlite3`，可通过环境变量 `APEX_PACK_DATA_DIR` 自定义存储路径。

## 实测报告与技术原理

- **[v1.2.1 资源占比与全量 9 视频 1.0× 实时模拟性能报告（CPU / 内存 / 延迟 / 零泄漏验证）](docs/V1_2_1_RESOURCE_BENCHMARK_REPORT.md)**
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
| `pack_tracker/desktop.py` | 独立主窗口 UI（火花计数器、动态箱型胶囊、补记/修改/删除记录）、实时监控与 CLI |
| `pack_tracker/standalone_services.py` | 纯离线本地截图查看器与 GitHub Releases 跳转按钮 |
| `pack_tracker/vision.py` | 全比例多分辨率 + 简/繁/英三语锚点定位与 RapidOCR（PP-OCRv6）局部读数 |
| `pack_tracker/counter.py` | 防误计开箱状态机（含活动箱长按暂存与 `Esc` 取消清零） |
| `pack_tracker/ledger.py` | SQLite（WAL）本地账本、`pack_type_counts` 动态箱型表、三语归一化与孤立截图回收 |
| `pack_tracker/replay.py` | 惰性预热 + 实时/离线回放采样驱动（开箱页 `15 fps`、动画/奖励 `6 fps`、空闲 `3.3 fps`） |
| `pack_tracker/version_info.txt` | Windows PE 文件版本与版权元数据 |
| `pack_tracker/ApexPackLedger.spec` | PyInstaller 去重瘦身单文件打包配置 |
| `pack_tracker/test_counter.py` | 多分辨率、三语识别、动态箱型、账本事务、窗口缓存与桌面 UI 单元测试 |
| `client/` | Evo 暗色主题、低扰动 Win32 前台窗口抓取与本地截图查看器 |

## 许可证与使用条款

本项目采用 **[ApexPackLedger 非商业使用软件许可协议（LICENSE）](LICENSE)** 发布：

- ✅ **允许**：个人免费使用、学习研究、Fork、修改源码与非商业分享；
- ⚠️ **条件**：需保留原作者署名（`weeplies`）与本许可证全文，修改后对外分发需注明改动且同样保持非商业；
- ❌ **禁止商用**：严禁倒卖、打包收费、卡密激活、集成进付费工具/会员福利或用于任何直接/间接商业变现；如需商业授权，请联系：`lelegeleweeply@gmail.com`。
- 📌 **声明**：本工具为纯本地离线社区工具，不读取/不修改游戏内存，与 Electronic Arts / Respawn Entertainment 无任何关联。
