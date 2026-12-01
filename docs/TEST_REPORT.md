# ApexPackLedger v1.0.16 开箱自动计数：测试报告与技术原理

> **实测结论：全部通过（准确率 100%）**
> 基于实录 2K 开箱视频（`2560×1440 @ 30fps`，时长 `104.00s`），`v1.0.16` 完整识别出全部 **3 批开箱，共 21 个普通组合包（`6 + 3 + 12 = 21`）**，待补批次 `0`，且每批均完整落库 **「开箱数量图」+「开箱结果产物图」**（共 6 张 `960×540` WebP 凭证）。

---

## 一、实测结果总览

### 1.1 测试方式
- **冻结版 EXE 离线回放基线**：直接调用打包完成的 `ApexPackLedger.exe --replay` 参数验证内置 `PP-OCRv6_rec_small.onnx`、`screens.json`、`PackScreenDetector` 与 `Counter`（退出码 `0`，识别 `6 + 3 + 12 = 21`）。
- **全链路实时管线模拟**：按真实采样节拍（`0.30s` 探测 / `0.20s` 活跃采样 / `0.55s` 奖励稳定延时）向 `Desktop.live()` 逐帧喂入 104 秒视频（共采样 `474` 帧），完整走通画面判定 → OCR 读数 → 防误计状态机 → 双截图 WebP 压缩 → SQLite 账本写入 → UI 展示。

### 1.2 逐批核对明细

| 批次 | 视频时间点 | 开箱前库存 | 识别数量 | 类型 | 账本记录依据 | 截图凭证（WebP 体积） | 核对结论 |
| :---: | :---: | :---: | :---: | :---: | :--- | :---: | :--- |
| **第 1 批** | `00:38.8` | 20（火花 `4/10`） | **6 个** | 普通（蓝色） | 已核对开启数量和奖励画面。 | 数量 `35.3 KB` / 结果 `54.4 KB` | 准确（开完触发火花奖励 `+1` 赠包，库存变 `15`） |
| **第 2 批** | `01:01.4` | 15（火花已完成） | **3 个** | 普通（蓝色） | 已核对开启数量和奖励画面。 | 数量 `34.7 KB` / 结果 `36.6 KB` | 准确（9 件物品 = 3×3，库存变 `12`） |
| **第 3 批** | `01:24.8` | 12 | **12 个** | 普通（蓝色） | 已核对开启数量和奖励画面。 | 数量 `35.4 KB` / 结果 `52.8 KB` | 准确（开出 **150 传家宝碎片**，库存归 `0`） |
| **合计** | `104.0s` | 购入 20 + 赠 1 | **21 个** | — | 待补 `0` / 账本累计 `21` | **6 / 6 张完整** | **100% 精准无漏误** |

> **说明**：为什么购入 20 个箱子却实际开了 **21 个**？从第 1 批开箱数量图右上角可见「火花奖励」初始进度为 `4/10`；开启第 1 批 `6` 个后刚好达到 `10/10` 触发系统赠送 `+1` 个组合包，因此第 2 批前库存变为 `20 - 6 + 1 = 15` 个，最终实开 `6 + 3 + 12 = 21` 个。

---

## 二、各批次实存产物截图（直接取自 SQLite `pack_screenshots`）

### 第 1 批：开启 **6 个**普通（蓝色）组合包

**开箱结果产物图**（18 件奖励，含传说沃特森边框「盯紧赛场」）：

![第 1 批 · 开箱结果截图](images/batch_1_reward_6.png)

**开箱数量凭证图**（底部「升级 6 个」，库存 20，右上火花 `4/10`）：

![第 1 批 · 开箱数量截图](images/batch_1_qty_6.png)

---

### 第 2 批：开启 **3 个**普通（蓝色）组合包

**开箱结果产物图**（9 件奖励，含史诗侵蚀表情动作「设计瑕疵」）：

![第 2 批 · 开箱结果截图](images/batch_2_reward_3.png)

**开箱数量凭证图**（底部「升级 3 个」，库存 15，右上火花已完成）：

![第 2 批 · 开箱数量截图](images/batch_2_qty_3.png)

---

### 第 3 批：开启 **12 个**普通（蓝色）组合包（出传家宝碎片）

**开箱结果产物图**（含神话货币 **150 传家宝碎片** + 3 件传说奖励）：

![第 3 批 · 开箱结果截图](images/batch_3_reward_12.png)

**开箱数量凭证图**（底部「升级 12 个」，库存 12）：

![第 3 批 · 开箱数量截图](images/batch_3_qty_12.png)

---

### 独立 EXE 实机运行界面

![ApexPackLedger 独立 EXE 实机界面](images/standalone_pack_ledger.png)

---

## 三、技术原理解析

整个功能采用 **「低开销视觉锚点初筛 → 局部缓存 OCR → 严格防误计状态机 → 双图去重落库」** 四级离线流水线：

```mermaid
flowchart LR
    A["前台窗口检测<br/>foreground_apex_window<br/>+ grab_client 截屏"] --> B["一级初筛: 边缘指纹模板匹配<br/>PackScreenDetector.scores<br/>(chooser / batch / single)"]
    B -- "非开箱页 (score < 0.63)" --> A
    B -- "chooser 开箱选择页" --> C["二级精读: RapidOCR PP-OCRv6<br/>LineReader 帧差缓存<br/>读按钮/升级N个/稀有度"]
    C --> D["三级核验: 防误计状态机 Counter<br/>稳定读数 + 长按手势 + 过场动画<br/>+ 奖励页连续两帧确认"]
    B -- "batch / single 奖励页" --> D
    D -- "0.55s 奖励画面稳定" --> E["四级落库: SQLite + WebP<br/>Ledger.add (SHA-256 去重)<br/>存开箱数量图 & 开箱结果图"]
```

### 3.1 前台窗口抓取与自适应采样
- 通过 Win32 API（`GetForegroundWindow` + `QueryFullProcessImageNameW` / `GetWindowTextW`）精准识别前台进程为 `r5apex` / `r5apex_dx12` 或标题为 `Apex Legends` / `Apex 英雄` 的窗口，仅截取游戏客户区。
- 非开箱界面按 `PROBE_INTERVAL = 0.30s` 低频探测；进入开箱页、过场动画或奖励页后自动提频至 `SAMPLE_INTERVAL = 0.20s`。

### 3.2 高鲁棒边缘指纹模板匹配（零 OCR 毫秒级页面判定）
- 所有 ROI 坐标以 `2560×1440` 为基准比例换算（兼容 `1080p / 2K / 4K`，并在 `16:10` 或带鱼屏下自动尝试居中 `16:9` HUD 裁剪）。
- 对 3 个关键锚点区域（`chooser`、`batch`、`single`）提取高斯差分高通边缘指纹（缩放至 `120×24`），与 `pack_tracker/data/screens.json` 内标准模板计算加权交并比（阈值 `MIN_ANCHOR = 0.63`）。非开箱页完全不触发 OCR。

### 3.3 局部裁剪 RapidOCR（PP-OCRv6）+ 帧差缓存
- 仅在 `chooser` 页面对底部 3 个小区域进行单线程 ONNX 推理（`MIN_OCR = 0.88`）：主按钮区识别 `开启N个` / `按住打开`，长按状态下自动转读上方浮条的 `升级N个` 与稀有度标签。
- 每次推理前对缩放后的 `256×48` 灰度裁剪区做帧差比较，若 `mean(absdiff) < 1.5` 直接复用缓存结果，大幅节省 CPU。

### 3.4 严格防误计状态机 `Counter`
1. **读数新鲜度与稳定性**：离开开箱页时候选数量需在 `0.85s` 内读到；多连开箱需至少连续 `2` 次一致读数且检测到 `holding = True`（出现过「按住打开」），同时抓拍「开箱数量图」。
2. **必须经过过场动画**：必须在 `28.0s` 时间窗内经过 `other` 开箱动画过场并进入奖励页。
3. **奖励页双帧防抖 + 形态一致校验**：奖励页需在 `1.25s` 内连续两帧稳定命中，并校验单开/批量数量一致性；缺少前期数量时记为待确认批次供人工补填，绝不猜测。
4. **奖励定格抓拍**：进入奖励页后持续刷新 `0.55s` 避开转场闪白，定格清晰画面作为「开箱结果产物图」。

### 3.5 双图 WebP 压缩与本地 SQLite 去重存储
- `client/screenshot_codec.py` 将两张截图等比缩放至长边 `960px` 并压缩为 `quality=82` 的 WebP（单张约 `35–55 KB`）。
- `pack_tracker/ledger.py` 以 `SHA-256` 为主键存入本地 SQLite `pack_screenshots` 表实现内容去重。

---

## 四、源码文件位置

| 模块 | 文件路径 | 核心类 / 函数 |
| :--- | :--- | :--- |
| 视觉锚点与局部 OCR | [`pack_tracker/vision.py`](../pack_tracker/vision.py) | `PackScreenDetector`、`LineReader`、`fingerprint` |
| 防误计状态机 | [`pack_tracker/counter.py`](../pack_tracker/counter.py) | `Counter.observe()`、`_choose()`、`_completed()` |
| 本地 SQLite 账本 | [`pack_tracker/ledger.py`](../pack_tracker/ledger.py) | `Ledger.add()`、`attach_receipt()` |
| 独立窗口 UI 与实时线程 | [`pack_tracker/desktop.py`](../pack_tracker/desktop.py) | `Desktop.live()`、`--replay` CLI |
| 离线视频回放 | [`pack_tracker/replay.py`](../pack_tracker/replay.py) | `run_replay()` |
| 边缘指纹模板 | [`pack_tracker/data/screens.json`](../pack_tracker/data/screens.json) | `chooser` / `batch` / `single` 模板 |
| 前台窗口识别与截屏 | [`client/capture.py`](../client/capture.py) | `foreground_apex_window()`、`grab_client()` |
| WebP 截图压缩与查看 | [`client/screenshot_codec.py`](../client/screenshot_codec.py)、[`client/pack_receipts.py`](../client/pack_receipts.py) | `compressed()`、`PackReceipts` |
| 单元测试 | [`pack_tracker/test_counter.py`](../pack_tracker/test_counter.py) | `CounterTests`、`LedgerTests` |
