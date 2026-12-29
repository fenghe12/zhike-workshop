# 智课工坊 v4 架构与设计文档（原课件同风格 + 多智能体 + 通用分层帧率）

本文件记录当前已经完成的 v4 原型设计与通用渲染策略配置 [render_profile.json](file:///Users/Apple/Documents/New%20project/zhike-mooc-manim-20261125/config/render_profile.json)。所有实验在密云 `10.73.144.10` 与本地持久化目录执行，示例课件为哈尔滨工业大学《人工智能：原理与应用》第四章 `ch4-神经网络基础-前10页-中文翻译版.pptx`（共 9 页）。

---

## 1. 整体流程（严格固定 4 个智能体）

系统固定由 **4 个职责不重叠的智能体**协作组成，全部共用密云 `GPU 0` 上已加载的同一份 `Qwen4-35B-A3B-Ultra`（不增加额外显存）。检索、数值计算、碰撞检测和档位打分由确定性 Python 程序承担，不再增加额外智能体。

```mermaid
flowchart LR
    PPT["原课件 PPTX"] --> KB["课程知识库与样式提取"]
    MIC["学生语音流"] --> VAD["Silero VAD 与 SenseVoice 纠错"]
    KB --> RAG["课程检索 (RAG)"]
    VAD --> A1["1. CourseDirectorAgent (分镜/参数改动/节奏标签)"]
    RAG --> A1
    A1 --> PY["Python / NumPy 实算与原画布状态"]
    PY --> A2["2. PedagogyLecturerAgent (口播台词与板书文字)"]
    A1 --> A3["3. VisualCodeAgent (原课件风格 Manim 代码)"]
    PY --> A3
    A3 --> BBOX["外接矩形框重叠与出画检测 (0.1s)"]
    BBOX -->|"有碰撞或报错时回传"| A3
    A1 --> A4["4. GestureEmbodimentAgent (手势与朝大屏视线)"]
    A2 --> TTS["CosyVoice 3 配音"]
    A4 --> VIDU["Vidu S3 短时露脸视频"]
    A1 --> QOS["轻量调度公式 + render_profile.json"]
    QOS --> MANIM["Manim (18-24 FPS)"]
    QOS --> PILLOW["Pillow / 浏览器逐行 (12 FPS 或 0 帧)"]
    TTS --> MUX["1080p 统一封装"]
    MANIM --> MUX
    PILLOW --> MUX
    VIDU --> MUX
```

---

## 2. 视觉风格锁定规则

为了让原课件页、动态数学页、逐行要点页和演播厅大屏保持同一套外观，全部输出锁定以下规范（与已确认的 [result_su_ppt.html](file:///Users/Apple/.gemini/antigravity/scratch/smartcourse_live_stream/result_su_ppt.html) 一致）：

| 要素 | 取值 | 来源与约束 |
| :--- | :--- | :--- |
| 背景底色 | `#D6DFE8` | 直接叠加原课件空白底图 `blank_04plus..08plus.png`，保留分段 `#0066B3` 顶条、居中圆圈页码与左下角校名 |
| 主标题 | `#145396`，常规字重 | 与原课件第 5 页标题位置一致，不加括号调试备注 |
| 节标题与要点符号 | `#0000FF` 空心方块 `□` 与蓝对勾 `✓` | 与原课件示意图和文本页一致 |
| 示意图填充 | 浅绿 `#DFF6E6`、浅紫 `#EBE2FF`、浅蓝 `#F0F4FD` | 从第 5 页原图采样，直角框与细黑边 `#111111`，不使用圆角网页卡片或阴影 |
| 表头颜色 | 浅蓝 `#DCE9F7`，细黑边框 | 避免饱和深蓝色块抢占视线 |
| 统一字体（Linux） | `Noto Sans CJK SC`（TTC `index=2`） | `manim` 与 `pillow_stepwise` 共用同一字体文件与简体字库索引 |
| 画面文字清理 | 关闭底部工程状态栏 | 画面内不放 `F0`、`Silero`、`SenseVoice`、`Qwen4`、`cancel:1` 等调试信息；仅保留底部居中的讲课字幕 |
| 场景过渡 | 经由 `#D6DFE8` 淡入淡出 | 避免演播厅深色画面与浅色课件叠加造成重影 |

网页展示页 [result_offline_suite.html](file:///Users/Apple/.gemini/antigravity/scratch/smartcourse_live_stream/result_offline_suite.html) 同步改为浅灰蓝白底学术配色；浏览器端演示页 [stepwise_browser_demo.html](file:///Users/Apple/.gemini/antigravity/scratch/smartcourse_live_stream/stepwise_browser_demo.html) 直接使用 `blank_04plus.png` 与 `blank_08plus.png` 作为背景。

---

## 3. 固定 4 个智能体的职责划分（共用单份 `Qwen4` 权重）

为了避免角色过多导致延迟上升和提示词重复，系统严格固定为以下 4 个智能体（按需并行触发，不每轮全部执行）。

| 编号 | 角色名称 | 输入 | 输出 | 教育理论对应 | 触发条件 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| 1 | `CourseDirectorAgent`（教学导演与节奏智能体） | 纠错后的学生提问、当前页码与原画布状态、RAG 检索结果 | 参数增量 `patch`、分镜短句数组、画面类别（`static/stepwise/math_glide`）、教学用途 `role`、是否露脸 `show_avatar`、建议停顿 `pause_s` | 认知负荷理论、分段原则、支架式增量答疑 | 每轮必选（其余 3 个可据此并行或跳过） |
| 2 | `PedagogyLecturerAgent`（主讲教师与台词智能体） | 导演分镜、RAG 原课件段落、Python/NumPy 实算字典 | 全部口播台词、简洁板书要点、必要时的自问自答过渡句 | 声音原则、理工科数值准确约束 | 每轮必选（纯静止翻页可跳过） |
| 3 | `VisualCodeAgent`（原课件风格代码生成智能体） | 导演分镜、原课件样式库 `su_theme_ui.py`、`6×6` 离散网格、Python 实算常量；重试时附外接矩形框碰撞报告或报错信息 | 完整 Manim Python 代码，并保存“初稿→碰撞/报错→修复”轨迹用于微调 | 降低视觉再适应外在负荷、离散网格防重叠 | 仅 `math_glide` 或需要新画动态图时触发（取代 `Code2Video` 的 3 个智能体） |
| 4 | `GestureEmbodimentAgent`（讲师肢体与视线引导智能体） | 出镜短句语义、情绪与重点在左屏的大致网格方位（如 `B2`、`D4`） | 英文全身手势与朝大屏目标区域的视线转向描述 `action_phrases` | 信号引导原则（Signaling）、社交临场感 | 仅 `show_avatar = 1` 的短时露脸段触发 |

**由确定性程序承担、不占智能体名额的 4 个模块**：
- **课程检索（RAG）**：基于 `course_kb_ch4.json` 的词法与双字检索。
- **数值计算**：Python/NumPy 先算出加权和、输出 0/1 和真值表，写入提示词约束。
- **档位与出镜打分器**：读取 [render_profile.json](file:///Users/Apple/Documents/New%20project/zhike-mooc-manim-20261125/config/render_profile.json) + `gpu_free_mib` / `queue_len` / `buffer_lead_s` + 导演教学标签，`< 1 ms` 决定档位、帧率与露脸。
- **外接矩形框几何自检**：运行 Manim 后 `< 0.1s` 计算所有对象外接矩形框重叠与安全区越界，发现问题直接回传给第 3 号 `VisualCodeAgent` 修复（最多 2 次），无需另设视觉审阅智能体。

口播文本送入 `CosyVoice 3` 前执行读法预处理（如 `0.4` 转为“零点四”，`θ` 转为“阈值”），字幕仍保留数学符号。

*(注：当前已运行的 v4 演示脚本 [run_v4_multiagent.py](file:///Users/Apple/.gemini/antigravity/scratch/smartcourse_live_stream/su_offline_suite/run_v4_multiagent.py) 为重构前的 4 角色雏形，待按本节新分工改造为上述 4 个智能体。)*

---

## 4. 语音输入、打断与男女声区分

- **女讲师音色**：`Fun-CosyVoice3-0.5B-2512` 搭配参考音频 `FireRedTTS_prompt_1.wav`（开场基频约 **207.8 Hz**）。
- **男学生音色**：`Fun-CosyVoice3-0.5B-2512` 的 `inference_zero_shot`（零样本声音模仿）搭配官方男声片段 `cross_lingual_prompt.wav`（0.25s–5.75s，参考基频 **152.4 Hz**）；收紧句内长停顿后，3 句提问基频分别为 `173.9 Hz`、`167.5 Hz`、`153.8 Hz`，与女讲师区分明显。
- **检测与识别**：`silero_vad.onnx` 按 32ms 帧检测开口与收句（3 帧起音、500ms 静音收句），在 `8.928s` 与 `16.320s` 触发 `{"cancel": 1}` 与 `{"cancel": 2}`（概率分别为 `0.988`、`0.996`）；`sensevoice-small-int8` 配合 17 条课程术语纠错词表（`MP模型→M-P模型`、`B阻→B组`、`法律值/语值/域值→阈值`、`全重→权重`等）转写，3 轮均无同音错字。

---

## 5. 通用渲染策略配置（`render_profile.json`）

新增通用配置文件 [render_profile.json](file:///Users/Apple/Documents/New%20project/zhike-mooc-manim-20261125/config/render_profile.json)（同步副本位于 [su_offline_suite/render_profile.json](file:///Users/Apple/.gemini/antigravity/scratch/smartcourse_live_stream/su_offline_suite/render_profile.json)），将“画面类型判定”与“帧率、清晰度、渲染器参数”解耦。更换课程 PPT 时，只需保持 `theme_mode = "auto_from_pptx"`，无需修改渲染代码。

| 预设档位 | 分辨率 | `static`（静止页） | `stepwise`（逐行文字/表格） | `math_glide`（连续数学动画） | `avatar`（全身讲师） |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `offline_hd`（离线高清） | `1920×1080` | `reuse_frame` / `1 FPS` | `pillow_stepwise` / `12 FPS`（终态 `1 FPS`） | `manim` / `24 FPS` | `vidu` / `24 FPS` |
| `realtime_low_latency`（课堂实时） | `1280×720` | `browser_image` / 服务端 `0` 帧 | `browser_html_css` / 服务端 `0` 帧 | `manim` / `18 FPS` | `vidu` / `18 FPS`（出镜上限 35%） |

封装层统一固定 `container_fps = 24`，内部按各档 `render_fps` 计算变化帧并复制补齐，播放器和音画对齐逻辑无需改动。

---

## 6. 已验证性能与画质改进

### 6.1 分层帧率实测（`4+`、`7+`、`8+`，共 59.46s）

由 [bench_adaptive_fps.py](file:///Users/Apple/.gemini/antigravity/scratch/smartcourse_live_stream/su_offline_suite/bench_adaptive_fps.py) 在密云 `10.73.144.10` 上实测：

| 页面 | 全程 `24` 帧渲染 | 分层帧率（`12` 帧变化 + `1` 帧静止） | 节省帧数 | 合成提速 |
| :--- | :--- | :--- | :--- | :--- |
| `4+`（18.41s） | `442` 帧 / 合成 `4.48s`（总计 `7.88s`） | `166` 帧 / 合成 `1.59s`（总计 `4.84s`） | 62.4% | 2.82× |
| `7+`（24.21s） | `581` 帧 / 合成 `4.67s`（总计 `9.00s`） | `278` 帧 / 合成 `2.01s`（总计 `6.46s`） | 52.2% | 2.32× |
| `8+`（16.84s） | `404` 帧 / 合成 `4.59s`（总计 `7.62s`） | `150` 帧 / 合成 `1.45s`（总计 `4.57s`） | 62.9% | 3.17× |
| 合计 | `1427` 帧 / 合成 `13.73s`（总计 `24.49s`） | `594` 帧 / 合成 `5.04s`（总计 `15.87s`） | **58.4%** | **2.72×** |

静止过渡页（原课件第 4、7、8 页与短暂停顿，约 76 输出帧）仅复用 4 张静止图。其余约 `10.8s` 耗时用于 `ffmpeg` 封装 `24` 帧 MP4；改为浏览器端播放时可省略图层合成与视频编码。

### 6.2 演播厅大屏 1080p 清晰度修复

- 原问题：[miyun_vidu32_worker.py](file:///Users/Apple/.gemini/antigravity/scratch/smartcourse_live_stream/miyun_vidu32_worker.py) 曾将 `1920×1080` 演播厅缩小至 `1280×720`（大屏仅 `686×375` 像素）并使用 `JPEG_Q = 78` 压缩，成片视频码率仅 `119 kbps`。
- 改进：[fix_1080p_sharp.py](file:///Users/Apple/.gemini/antigravity/scratch/smartcourse_live_stream/su_offline_suite/fix_1080p_sharp.py) 在开场与收尾的电视框区域 `[118, 183, 1029, 563]` 直接贴回原图 PNG，整段以 `1920×1080`、`libx264 -preset medium -crf 14` 重编码（码率升至 `468 kbps`，体积 `9.14 MB`，时长 `140.12s`）；同时已将本地与密云上的 [miyun_vidu32_worker.py](file:///Users/Apple/.gemini/antigravity/scratch/smartcourse_live_stream/miyun_vidu32_worker.py) 默认输出改为 `1920×1080`、`JPEG_Q = 95`。

---

## 7. 浏览器端逐行展开与外部工具选型

- 最小原型 [stepwise_browser_demo.html](file:///Users/Apple/.gemini/antigravity/scratch/smartcourse_live_stream/stepwise_browser_demo.html) 直接以 `blank_04plus.png`、`blank_08plus.png` 为底图，用 CSS `clip-path` 与 `opacity` 按 `CosyVoice 3` 配音时间戳逐行展开文字、流程框和真值表。
- 联网检索的同类开源方案及定位：
  - `Reveal.js`（`class="fragment"`）与 `Slidev`（`<v-clicks>` / `v-click`）：适合课堂实时交互，浏览器直接渲染，服务器几乎无绘制开销。
  - `manim-voiceover` 与 `Manim Slides`：适合离线精品数学推导动画。
  - `Typst + Touying`（`#pause`）：适合高速生成重公式静态分页讲义。
  - `Motion Canvas`、`Remotion`：适合模板化算法动画或批量视频制作。

---

## 8. 主要产物索引

| 类别 | 路径 |
| :--- | :--- |
| 通用渲染策略配置 | [config/render_profile.json](file:///Users/Apple/Documents/New%20project/zhike-mooc-manim-20261125/config/render_profile.json) |
| 多智能体 + RAG 脚本 | [run_v4_multiagent.py](file:///Users/Apple/.gemini/antigravity/scratch/smartcourse_live_stream/su_offline_suite/run_v4_multiagent.py) |
| Manim / Pillow 双引擎渲染 | [render_v4_slides_and_video.py](file:///Users/Apple/.gemini/antigravity/scratch/smartcourse_live_stream/su_offline_suite/render_v4_slides_and_video.py) |
| 分层帧率实测脚本 | [bench_adaptive_fps.py](file:///Users/Apple/.gemini/antigravity/scratch/smartcourse_live_stream/su_offline_suite/bench_adaptive_fps.py) |
| 1080p 大屏修复脚本 | [fix_1080p_sharp.py](file:///Users/Apple/.gemini/antigravity/scratch/smartcourse_live_stream/su_offline_suite/fix_1080p_sharp.py) |
| 1080p 最终成片 | [su_v4_clean_lecture_1080p.mp4](file:///Users/Apple/.gemini/antigravity/scratch/smartcourse_live_stream/su_offline_suite/v4_multiagent/su_v4_clean_lecture_1080p.mp4) |
| 大屏清晰度前后对比 | [tv_screen_before_after.jpg](file:///Users/Apple/.gemini/antigravity/scratch/smartcourse_live_stream/su_offline_suite/v4_multiagent/tv_screen_before_after.jpg) |
| 浅色汇报页 | [result_offline_suite.html](file:///Users/Apple/.gemini/antigravity/scratch/smartcourse_live_stream/result_offline_suite.html) |
| 浏览器端逐行原型 | [stepwise_browser_demo.html](file:///Users/Apple/.gemini/antigravity/scratch/smartcourse_live_stream/stepwise_browser_demo.html) |

---

## 9. 当前实施状态与暂缓项

- 已完成并经 `1080p` 抽帧确认（详见 [result_v5_four_agents.html](file:///Users/Apple/.gemini/antigravity/scratch/smartcourse_live_stream/result_v5_four_agents.html)）：
  - `render_profile.json` 已直接驱动 [render_and_assemble_v5.py](file:///Users/Apple/.gemini/antigravity/scratch/smartcourse_live_stream/su_offline_suite/render_and_assemble_v5.py) 完成 `1920×1080` 分层帧率成片（`154.88s`，`8.46 MB`，`4+/7+/8+` 逐行页省去 `59.8%` 重复绘制帧：`1251→503`）。
  - 严格固定 4 智能体并发流程（`CourseDirectorAgent` → 并行 `PedagogyLecturerAgent` / `VisualCodeAgent` / `GestureEmbodimentAgent`）实测总耗时 `89.23s`（折合串行之和 `128.75s`，v4 旧串行参考 `135.17s`）。
  - `su_theme_ui_v5.py` 已加入组内子对象递归重叠检测；`5+` 第三轮 `B(0.2,0)`、y 轴刻度 `0/0.5/1.0`、`w2=0.2` 标注与 `4+`/`8+` 下标字形均已修复；单行字幕已避开左下角“哈尔滨工业大学”。
  - 零智能体认知负荷 + 缓冲联合调度三组对照已验证（全程 24 帧露脸 GPU `242.6s`、仅看缓冲 MPC `192.5s`、联合调度 `60.6s`，露脸占比降至 `25.0%`）。
  - 5 题 `VisualCodeAgent` 对照 `showlab/Code2Video`（同模型 `Qwen4-35B-A3B-Ultra`）已完成并保存修复轨迹 `traces.jsonl`；`auto_deck_theme.py` 已在 `Chapter 2 Early AI Technologies.pptx`（HIT 英文版）与 `SafeVision_PPT_V7.pptx`（非哈工大配色）上完成主题自动提取。
  - 修复 `tts_normalize()` 中“阈值θ”重复读法，已重配 `ans1_v5` 与 `s4p_v5` 两条语音。
- 按约定暂缓：实时麦克风连续对话与低延迟音视频推送（WebRTC，当前仍使用音频流文件验证）；数字人手持激光笔精准指公式坐标（已归档为失败案例，由逐行展开与重点高亮替代）。

---

## 10. 面向教育领域的研究贡献与 `Code2Video` 对照计划

为了避免把通用视频工程简单拼在一起，后续优化围绕三条直接对应课堂学习规律的教育技术贡献展开：

### 10.1 认知负荷感知的算力与镜头联合调度
- **教学依据**：Sweller 认知负荷理论（工作记忆容量有限，分为内在负荷、外在负荷与关联负荷）与 Mayer 多媒体学习原则（分散注意力效应、分段原则、信号引导原则、冗余原则）。
- **与通用 ABR/MPC 的区别**：通用网络控制把每一帧画面当作同等重要；课堂视频中不同教学时刻对注意力与帧率的需求差异很大：
  - **阅读与表格消化段**：减少讲师头像露脸以降低分散注意力效应，逐行页使用 `12 FPS` 或交由浏览器端绘制，把显卡算力留给后台提前计算下一个难点。
  - **提问回应、概念转折与总结段**：安排讲师短时露脸（`18–24 FPS`），配合自然视线转向大屏（信号引导）和 `1.0–2.0s` 停顿（分段原则）。
  - **连续变量变化段（如改变阈值观察输出翻转）**：维持 `24 FPS` 平滑运动，辅助学生建立参数与结果之间的因果关系。
- **对照实验**：在同一批课程讲解上对比“全程 `24 FPS` 露脸”“仅看显卡缓冲的 MPC”与“认知负荷 + 缓冲联合调度”，比较首句等待、GPU 总耗时和理解度/注意力评分。

### 10.2 原课件风格连续约束的任意 Manim 代码生成（结合 `Code2Video`）
- **参考开源基线**：[showlab/Code2Video](https://github.com/showlab/Code2Video)（`arXiv:2510.01174`）采用 `Planner / Coder / Critic` 三智能体和 `6×6` 离散网格布局（`A1–F6`），把连续坐标排版变成网格选择问题。
- **教学场景下的扩展点**：原版 `Code2Video` 从零生成全新的独立画面，既不遵循任课教师原有 `.pptx` 的排版风格（增加学生重新适应画面的外在认知负荷），也不强约束口播与板书的理工科数值一致。本设计将其 `Planner / Coder / Critic` 三智能体合并为第 3 号单智能体 `VisualCodeAgent`，并增加三项教育约束：
  1. **原课件风格注入**：将离散网格映射到原课件正文安全区，所有生成代码统一调用从 `.pptx` 提取出的样式库（如 `su_theme_ui.py`）。
  2. **Python 实算强绑定**：所有关键数值先由 Python/NumPy 计算，再同时约束代码图形与口播文本。
  3. **外接矩形框自检与轨迹积累**：运行后先用确定性程序检查重叠与出画（例如 `B(0.2,0)` 碰虚线），发现问题才回传给同一个 `VisualCodeAgent` 修改，并将“初稿 → 碰撞/报错 → 修复代码”保存为课程微调轨迹，用于后续训练轻量专职编程模型。
- **对照实验**：拉取 `showlab/Code2Video` 在同一批课程问题（`M-P模型`、`权重全零`、`AND/OR门`、`梯度下降`、`2×2矩阵乘法`）上对比“原版 `Code2Video`（3 智能体）”“单 `VisualCodeAgent`（无网格与自检）”与“单 `VisualCodeAgent` + 原课件风格约束 + 离散网格 + 实算绑定 + 外接框自检”三组，评估语法通过率、重叠框数、风格一致分、数值准确度和生成耗时。

### 10.3 支架式原画布增量答疑
- **教学依据**：支架式教学与对比学习。连续追问时保留原图、发出取消指令停止旧语音、只平滑改动被询问的单个参数（例如先 `θ: 1.0→0.4`、再 `w2: 0.5→0.2`），避免每轮清空重画打断学生的连续推理。

## 11. v7 更新（共用积木库、图约束调度与代码检查）

### 11.1 共用组件与排版自动检查（`su_theme_ui_v5.py`）
- 固定哈工大 `v4` 扁平样式的参数化组件：`section_block`、`mp_neuron_diagram`、`step_plot`、`matrix_mul_widget`（矩阵单元由 NumPy 计算 `C = A @ B`）。
- 下标字符统一通过 `norm_glyphs()` 规整，防止显示缺失方框；`render_and_assemble_v5.py` 的标题、小标题、表头和框标题也全部经过该函数处理，并按实际换行数计算纵坐标间距。
- `export_layout_report()` 同时检查顶层框、组内 `Text vs Text`、`Circle vs Circle`、`Text vs Line/Arrow/DashedLine`，以及 `kind == "step"` 时的 `["0", "0.5", "1"]` 刻度；非阶跃坐标轴只检查刻度非空且递增。外接框提取报错会写入 `check_errors` 并将 `passed` 置为 `false`。
- `step_plot()` 的 `θ` 标签靠近右侧时自动移到虚线左侧，防止超出坐标区。

### 11.2 图约束全局动态规划调度（`dag_dp_scheduler.py`）
- 在 `expand()` 中强制执行 `preserve_canvas` 约束：当上一段处于 Manim 画面（`M2/M3`）且当前段要求保留原画布时，只允许继续使用 `M2/M3`，避免清空原图。
- 移除未使用的 `starv_cnt` 临时计数，并将输出目录改为相对脚本路径，便于本地与远端同时运行。
- `run_v5_four_agents.py` 在 `use_v5_theme=True` 时直接调用 `su_theme_ui_v5.export_layout_report(self, None)`，不再退回旧版简化检查器；`dag_dp_scheduler` 异常退回时打印明确告警。

### 11.3 成品与暂停项
- `v7` 成品视频：`su_offline_suite/v5_four_agents/v7/su_v7_unified_1080p.mp4`（`1920×1080`，`24 FPS` 封装，`161.50s`，`10.61 MB`）；调度停顿 `t2_theta=1.2s`、`t3_w2=1.2s`、`s8p=0.6s`，求解 `7.52 ms`，出镜占比 `23.1%`，`4+/7+/8+` 省去 `59.8%` 重复绘制帧。
- 当前暂停/归档：实时麦克风连续采集、WebRTC 低延迟推送、激光笔指坐标。


