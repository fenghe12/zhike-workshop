# SmartCourse 新版架构设计、标准输出格式与双对话验收文档

## 1. 文档说明

本文档整理 `smartcourse/` 全新重构仓库的整体模块架构、各阶段标准输出目录与 JSON/HTML/视频格式规范，以及对两个专职重构对话的独立监工验收结果（覆盖代码质量、测试结果、实际画面检查与密云容器环境限制）。

---

## 2. 仓库目录与模块架构

代码根目录：`/Users/Apple/Documents/New project/zhike-mooc-manim-20261125/smartcourse`

```text
smartcourse/
├── pyproject.toml                         # 独立 Python 项目配置
├── ARCHITECTURE_SPEC.md                   # 双对话协作与接口规格书
├── configs/
│   ├── default_config.json                # 持久化路径与远端模型配置
│   └── render_profile.json                # 渲染档位配置（offline_hd / realtime_low_latency）
├── src/smartcourse/
│   ├── schemas/models.py                  # 冻结数据结构（StudentState / ExecutableStateModule / TurnExecutionArtifact）
│   ├── contracts/                         # 双图可执行契约层
│   │   ├── pptx_theme.py                  # .pptx 配色、页眉页脚与安全区 R_safe 提取
│   │   ├── ast_sandbox.py                 # Python AST 白名单沙箱与变量依赖解析
│   │   ├── property_fuzzer.py             # 编译期性质模糊验证
│   │   ├── dual_graph.py                  # 双层差分（ΔD/ΔR）、缓存复用与最小 L1 反例搜索
│   │   ├── domain_modules.py              # 多学科内置内核模块（神经网络/梯度下降/矩阵/物理/贝叶斯）
│   │   ├── primitives.py                  # 4 类跨学科通用数学图元原语
│   │   └── projector.py                   # 单源四路投影（画面/字幕/语音转写/测验题）
│   ├── agents/                            # 严格 4 智能体（拒绝注册第 5 个）
│   │   ├── base.py                        # 注册表、LLMClient、文本清洗工具
│   │   ├── prompts.py                     # 4 智能体人设提示词
│   │   ├── course_director.py             # 1号：9 类教学行为 + BKT 学生掌握度 + 反例搜索
│   │   ├── pedagogy_lecturer.py           # 2号：分层槽位讲稿 + @beat 符号时序标记
│   │   ├── visual_code.py                 # 3号：原语组合与自由 Manim 代码生成 + 自修
│   │   └── gesture_embodiment.py          # 4号：演播厅象限映射与防僵硬动作文法
│   ├── runtime/                           # 确定性控制层
│   │   ├── layout_engine.py               # 两级约束排版、跨轮位置稳定惩罚、8 方向标签避碰
│   │   ├── timing_binder.py               # 符号化 TTS 时序绑定（EcoVid 机制）
│   │   ├── rule_engine.py                 # L0→L3 规则编译与必过/必败单测注册表（Reels-RSI 机制）
│   │   └── context_cache.py               # 持久化节点缓存
│   ├── renderers/                         # 多引擎渲染与合成层
│   │   ├── manim_renderer.py              # Manim 0.19.0 渲染器
│   │   ├── pillow_renderer.py             # 自适应帧率 Pillow 步进渲染器
│   │   ├── browser_renderer.py            # 浏览器端零帧 HTML/CSS 交互课件导出器
│   │   ├── tts_cosyvoice.py               # CosyVoice 3 合成与分拍时长测量
│   │   ├── avatar_vidu.py                 # Vidu S3 全身演播厅渲染客户端
│   │   ├── asr_offline.py                 # 离线语音识别与课程术语纠错
│   │   └── composer.py                    # 统一离线视频合成器
│   ├── scheduler/offline_dag_dp.py        # 离线全局图约束调度器（离线最优参照；在线调度暂停）
│   ├── eval/                              # 多学科公平评测套件
│   │   ├── protocol.py                    # 评测数据契约与公平性拦截校验
│   │   ├── metrics.py                     # 6 项客观指标（CMNC/VCAF/ODSF/Efficiency/VisualTalk/TeachQuiz）
│   │   ├── baselines.py                   # 10 组系统与消融配置 + 产物读取与远端挂接适配器
│   │   ├── runner.py                      # 批量评测执行器
│   │   └── report_builder.py              # Markdown 与 HTML 报表生成器
│   └── cli.py                             # 统一命令行入口
├── benchmarks/                            # 5 个 STEM 学科多轮参数干预评测集（16 轮追问、15 份学生画像）
├── tests/                                 # unit（18）/ integration（2）/ eval（10）
└── docs/                                  # 架构说明、输出格式与评测报告
```

---

## 3. 标准输出目录与文件格式规范

### 3.1 单次授课会话输出目录（`smartcourse/.runtime/sessions/<session_id>/`）

```text
<session_id>/
├── reference_slide.png                    # 从原 .pptx 导出的参考页面图像
├── schedule_oracle.json                   # 离线全局调度方案与数字人占比统计
├── session_summary.json                   # 整场会话汇总（时长、帧率、缓存命中、智能体列表）
├── interactive_deck.html                  # 浏览器端零帧交互演示课件（含 @beat 时间轴）
├── final_lecture.mp4                      # 最终合成离线讲课视频（H.264 + AAC）
└── turn_00/ ... turn_0N/
    ├── artifact.json                      # 该轮完整结构化输出（供评测直接读取）
    ├── slide_final.png                    # 该轮最终板书定格图
    ├── step_final.png                     # 分步中间图（Pillow 步进引擎）
    └── audio/
        ├── beat_b1.wav ... beat_bK.wav    # 按 @beat 分段合成的实测语音
        └── merged_turn.wav                # 含自然换气（0.25s）与翻转停顿（0.8–1.4s）的整轮音轨
```

### 3.2 `session_summary.json` 标准格式

```json
{
  "session_id": "ch4_miyun_gpu4_e2e",
  "agents": [
    "CourseDirectorAgent",
    "PedagogyLecturerAgent",
    "VisualCodeAgent",
    "GestureEmbodimentAgent"
  ],
  "turn_count": 4,
  "artifacts_dir": "<persistent_path>/sessions/<session_id>",
  "interactive_html": "<persistent_path>/interactive_deck.html",
  "final_mp4": {
    "mp4_path": "<persistent_path>/final_lecture.mp4",
    "resolution": [1920, 1080],
    "fps": 24,
    "total_frames": 1648,
    "duration_s": 68.67,
    "audio_duration_s": 68.69
  },
  "fuzz_passed": true,
  "cache_hits": 2,
  "cache_misses": 2
}
```

### 3.3 `turn_XX/artifact.json`（`TurnExecutionArtifact`）标准格式

| 字段名 | 类型 | 含义与格式约定 |
| --- | --- | --- |
| `session_id` / `turn_idx` / `question` | `str` / `int` / `str` | 会话标识、轮次序号与学生提问文本 |
| `student_state_before` / `student_state_after` | `object` | 问答前后学生掌握度向量（`math_level`、`mastery`、`misconceptions`、`history_turns`） |
| `teaching_action` | `str` | 9 类教学行为或 `opening` / `summary` |
| `theta_before` / `theta_after` / `delta_theta` | `object` | 参数变更前状态、变更后状态与本次干预增量 |
| `derived_d` / `regimes_r` | `object` | 沙箱算出的全部派生量 $\mathcal{D}$ 与性质谓词 $\mathcal{R}$ |
| `delta_d_keys` / `delta_r_keys` | `list[str]` | 本次发生数值变化或定性翻转的键名列表 |
| `subtitle_text` / `spoken_text` | `str` | 由同一 $\mathcal{D}$ 投影出的阿拉伯数字字幕与中文读法语音文本 |
| `beat_timings` | `list[object]` | 每个 `@beat` 的 `raw_template`、`subtitle_text`、`tts_text`、`audio_dur_s`、`pause_after_s`、`start_s`、`end_s`、`manim_run_time_s`、`html_keyframe` |
| `engine` | `str` | 实际执行引擎：`manim`、`pillow_stepwise`、`browser_html_css` 或 `vidu` |
| `visual_bboxes` | `dict[str, float[4]]` | 各视觉图元归一化外接框 `[x, y, w, h]`（范围 `[0, 1]`） |
| `highlighted_elements` / `unchanged_elements` | `list[str]` | 重点高亮图元列表与未变图元列表（两者互斥） |
| `focus_cell` / `gesture_clips` | `str` / `list[object]` | 6×6 目标关注格与 `Vidu S3` 动作短语序列 |
| `rendered_frame_paths` / `rendered_video_path` / `audio_path` | `list[str]` / `str?` / `str?` | 持久化渲染产物路径 |
| `quiz_items` | `list[object]` | 自动生成的随堂检验题（含 `question`、`options`、`ground_truth_answer`、`category`、`difficulty`） |
| `metrics_runtime` | `object` | `prompt_tokens`、`completion_tokens`、`wall_time_s`、`cache_hit_ratio`、`fallback_used` |

### 3.4 多学科公平评测输出目录与格式（`smartcourse/docs/eval_report/`）

- `eval_report.md`：Markdown 格式公平对比报表，包含执行模式声明（严格区分 `synthetic_pipeline_check` 与 `real_gpu_eval`）、统一模型/字体/分辨率/超时配置、3 张独立分组表（同等 Python 工具对比表、无工具参考基线表、内部单项消融表）及 5 学科分章节明细。
- `eval_report.html`：同源可视 HTML 报表（内联 SVG 柱状图与禁用词自检结果）。
- `smartcourse/.runtime/eval/runs/<run_id>/summary.json`：完整机器可读 JSON 汇总，包含每轮 6 项指标明细（`cmnc`、`vcaf`、`odsf`、`efficiency`、`visualtalk`、`teachquiz`）。

---

## 4. 最终实机端到端验收结果汇总（2026-12-24，单卡 GPU 7）

### 4.1 核心系统实机全流程验收（`ch4_full_real_1080p_v3` — 全部通过）

在密云单卡 GPU 7（`10.72.32.74:3422`，严格单机单物理 GPU）上完成了全部 4 项环境修复与真实端到端 4 轮多智能体成片验证：

1. **四项密云 Ubuntu 22.04 环境修复（全部保存在持久化目录）**
   - `Noto Sans CJK SC` 字体：`$D/assets/fonts/NotoSansCJK-Regular.ttc` 与 `$D/assets/fonts/fonts.conf`
   - `Manim 0.19.0`：`$D/envs/manim-u22-overlay`（针对 `libcairo 1.16` 原生编译 `pycairo 1.27.0`）与封装入口 `$D/scripts/manim_python_u22.sh`
   - `Qwen4-35B-A3B-Ultra`：`$D/envs/cuda-compat-12-9/`（NVIDIA 官方 `libcuda.so.575.57.08` + `libnvidia-ptxjitcompiler.so.575.57.08`），已在 GPU 7 端口 `127.0.0.1:17900` 常驻在线
   - 单卡 `Vidu S3`：在 Ubuntu 22.04（`GLIBC 2.35` + `CUDA 12.3` `sm_90`）从源码重编译 `$D/build/build-sm90-u22/bin/vidu_generate_pipe_v4`，由 `avatar_vidu.py` 以 `--no-pipeline` 模式在同卡 GPU 7 执行多短语生成与 RVM 演播厅合成

2. **实机成片与交互交付物**
   - `1920×1080` 成片视频：`.runtime/miyun_real_1080p_v3/final_lecture.mp4`（`24 FPS`、`1827` 帧、视频 `76.12s` / 音轨 `76.14s`、`5.9 MB`）
   - 浏览器端零帧交互课件：`.runtime/miyun_real_1080p_v3/interactive_deck.html`
   - 数字人动作连续条：`.runtime/miyun_real_1080p_v3/turn_03/vidu_avatar_motion_strip.jpg`（`motion_score: mean_diff=2.82, max_diff=5.30`）

3. **逐轮实测记录（全部 4 轮零回退，`fallback_used = 0.0`）**

| 轮次 | 教学行为 | 实际引擎 | `Qwen4` 真实消耗（输入 / 输出 Token） | 局部缓存命中 | 实际画面与文案验收 |
| --- | --- | --- | --- | :---: | --- |
| `turn_00` | `opening` | `manim` (`1080p24`) | `4629 / 4804` | `0.0` | 原哈工大蓝灰页眉与页脚完整，`Noto Sans CJK SC` 清晰，标签无重叠 |
| `turn_01` | `modify_parameter`（`θ=0.4`） | `manim` (`1080p24`) | `1953 / 2491` | `0.5` | 仅高亮变化的 `step_curve` 与 `compare_table`，保留旧 `θ=1.0` 灰虚线残影 |
| `turn_02` | `modify_parameter`（`w2=0.2`） | `manim` (`1080p24`) | `1991 / 2500` | `0.0` | 文案准确叙述“将第二个权重从 0.5 调至 0.2”，整数与小数中文读法全部正确 |
| `turn_03` | `summary` | `vidu` (`1080p24` 单卡) | `1822 / 926` | `1.0` | 全身拟真女讲师立于右侧、右手与视线自然朝向左屏目标区 `D4`，7 段防僵硬动作自然过渡至结尾正视镜头微笑 |

### 4.2 升级版 6 轮完整课堂实机成片验收（`ch4_full_real_1080p_v5` — 全部引擎在线）

在 `v3` 基础上补齐了开场全身数字人、开场专用问候与点亮大屏手势、演播厅左侧大屏 PPT 开机唤醒动画（待机屏 → 亮蓝扫描光束 → 纵向开启 → 原课件渐入）、低音男声学生追问卡片、`Manim 0.19.0` 逐拍平滑滑动动画（`Transform` 阈值线与散点轨迹滑动、`Circumscribe` 外框高亮与 `Flash` 翻转闪烁）、以及全片逐拍同步单句字幕（演播厅大屏保持无字幕纯净板书，底部字幕随节拍实时更新）：

- **`1920×1080` 完整成片**：`.runtime/miyun_real_1080p_v5/final_lecture.mp4`（`24 FPS`、`2507` 帧、视频 `104.46s` / 音轨 `104.50s`、`9.7 MB`）
- **浏览器端交互课件**：`.runtime/miyun_real_1080p_v5/interactive_deck.html`
- **开场 / 收尾全身数字人动作连续条**：`.runtime/miyun_real_1080p_v5/turn_00_motion_strip.jpg` 与 `.runtime/miyun_real_1080p_v5/turn_05_motion_strip.jpg`
- **真实大模型总消耗**：`Qwen4-35B-A3B-Ultra` 输入 `15,357` Token / 输出 `11,648` Token（严格 4 个智能体，单卡 GPU 7 顺序执行，全程无任何错误日志）

| 时间段 | 内容与教学行为 | 实际引擎 | 画面与声音验收 |
| --- | --- | --- | --- |
| `0.00–3.00s` | 章节片头动画 | `composer` (`1080p24`) | 哈工大蓝徽标、标题、分割线与双侧顶栏丝带渐入 |
| `3.33–17.71s` | `turn_00` `opening`（开场问候与开启课件） | `vidu` (`1080p24` 单卡) | 讲师在右侧问候并抬右手朝向左屏，左侧大屏同步从待机屏亮起蓝光光束展开至清晰原课件，底部同步更新字幕 |
| `18.04–37.39s` | `turn_01` `define_concept`（定义讲解） | `pillow_stepwise` (`12fps` 自适应) | 隐藏头像避免注意力分散，按 12 帧逐块展开概念板书与逐拍字幕 |
| `37.39–40.34s` | 学生追问 1（阈值降至 0.4） | `cosyvoice3` 男声 + 追问卡片 | 保留当前板书为底图，弹出哈工大蓝追问框并播报低音男声提问 |
| `40.34–57.15s` | `turn_02` `modify_parameter`（`θ=0.4`） | `manim` (`1080p24` 逐拍滑动) | 阈值虚线与阶跃线从 `1.0` 平滑左移至 `0.4`，`B(0.5,0)` 平滑升至琥珀色 `B(0.5,1)`，表格高亮 B 组输出，标签无重叠 |
| `57.15–61.62s` | 学生追问 2（权重 `w2` 降至 0.2） | `cosyvoice3` 男声 + 追问卡片 | 保留 `θ=0.4` 板书为底图，播报第二轮低音男声连续追问 |
| `61.62–78.23s` | `turn_03` `modify_parameter`（`w2=0.2`） | `manim` (`1080p24` 逐拍滑动) | 保持 `θ=0.4` 不清空，`w2=0.2` 外框高亮，`B` 从 `(0.5,1)` 滑落至 `(0.2,0)` 且完全避开纵轴与 `θ=0.4` 虚线 |
| `78.23–91.02s` | `turn_04` `compare_results`（真值对照表） | `pillow_stepwise` (`12fps` 自适应) | 隐藏头像，逐拍呈现最终两组输入输出对照表 |
| `91.02–104.16s` | `turn_05` `summary`（结课总结） | `vidu` (`1080p24` 单卡) | 全身女讲师重返演播厅自然手势引导左屏 `D4` 并总结收尾，底部逐拍同步字幕 |

4. **代码质量与最新四项升级实机验收（2026-12-25，密云单卡 GPU 7）**

### 4.3 结构性反漂移升级、跨学科实机成片与整份多页长视频验收

在 `v5` 基础上完成四项系统升级，全部在密云单卡 GPU 7 上完成真实端到端验证并保存到持久化目录：

1. **三层防风格漂移与视线稳定性控制（任务 1）**
   - **唯一风格约束契约（`StyleContract`）**：`contracts/pptx_theme.py` 自动检查 `.pptx` 形状填充，识别无卡片开放画布（`open_canvas`，如哈工大第四章课件）与带卡片面板（`card_panels`，如最优化课程模板），统一管控 `Pillow`、`Manim`、`Composer` 与浏览器渲染器。
   - **数字人物理动作约束层与渲染后眼神像素检查**：`runtime/embodiment_guard.py` 与 `runtime/visual_gate.py` 强制限制主视线正视镜头、动作短语不超过 4 段并给出清晰手势方向，渲染完成后按 4 Hz 采样统计头部水平偏移标准差（`head_x_std_px`）与眼区帧间差分（`eye_band_diff_p95`、`eye_band_peak_spike`）。对照实测：`v5` 开场 `eye_p95=12.54, peak=20.30` 降至 `v6` 开场 `eye_p95=9.49 (-24%), peak=11.01 (-46%)`。
   - **5 秒渲染前静态关键帧预检（`VisualGate`）**：进入耗时视频渲染前检查真实 1080p 画面底色占比、非法白底卡片、字幕条样式、纯橙色文字遮挡及动作脚本合规性。
   - **修复后哈工大第四章 6 轮成片（`v6`）**：`.runtime/miyun_real_1080p_v6/final_lecture.mp4`（`1920×1080`、`24 FPS`、`2766` 帧、视频 `115.25s` / 音轨 `115.22s`、`9.9 MB`，全 6 轮零回退，所有预检与眼神检查通过）。

2. **跨学科泛化与新模板真实 1080p 成片（任务 2）**
   - 泛化 `Plane2DPlot` 坐标刻度、`CourseDirectorAgent` 数值参数解析及四类跨学科图元原语（支持神经网络、梯度下降最优化、线性代数、概率统计贝叶斯推断与动态规划）。
   - 直接读取新模板 `benchmarks/02_optimization/source_deck.pptx`（青灰底色 `#F4F7F6` + 深青顶栏 `#0F4C5C` + `card_panels` 卡片布局），在密云单卡 GPU 7 生成全新学科 6 轮真实成片：`.runtime/opt_grad_descent_1080p/final_lecture.mp4`（`1920×1080`、`24 FPS`、`3041` 帧、视频 `126.71s` / 音轨 `126.72s`、`12 MB`，开场 `head_x_std=0.39 px, eye_p95=9.98`，收尾 `head_x_std=0.36 px, eye_p95=10.85`）与交互课件 `.runtime/opt_grad_descent_1080p/interactive_deck.html`。

3. **苏老师第四章整份多页长视频成片（任务 3）**
   - 自动穿插原始第四章第 4、5、7、8 页与动态问答页（`4+` / `5+` 三拍连续追问含两名男声提问 / `7+` / `8+`）以及片头徽标、演播厅开场（含大屏开机动画）与收尾数字人：`.runtime/ch4_full_deck_1080p/final_lecture.mp4`（`1920×1080`、`24 FPS`、`2947` 帧、视频 `122.79s` / 音轨 `122.76s`、`9.7 MB`）与 `.runtime/ch4_full_deck_1080p/interactive_deck.html`。
   - 全部 7 轮渲染前预检、2 轮 `Manim` 渲染后检查以及 2 轮 `Vidu S3` 眼神像素检查全部通过（开场 `head_x_std=0.39 px, eye_p95=10.30, peak=12.55`；收尾 `head_x_std=0.28 px, eye_p95=7.44, peak=10.24`）。

4. **5 学科 10 系统真实模型公平评测与数据驱动调度参数校准（任务 4）**
   - 在密云单卡 GPU 7 上对全部 5 学科（16 轮参数干预追问）与 10 套系统执行真实 `Qwen4-35B-A3B-Ultra` 推理评测（运行编号 `eval_20261225_071532`），报表输出至 `docs/eval_report/eval_report.md` 与 `docs/eval_report/eval_report.html`：
     - **同等 Python 工具与参考风格主表**：`SmartCourse（完整 4 智能体双图）` 综合均值 **91.7%**（`CMNC 96.6%` / `VCAF 100.0%` / `ODSF 94.7%` / `Efficiency 58.6%` / `VisualTalk 100.0%` / `TeachQuiz 100.0%`），显著高于 `EcoVid`（**75.4%**）、`PaperContract`（**69.5%**）与 `Code2Video + Python 工具`（**67.3%**）。
     - **无工具参考基线（单独展示）**：`Code2Video 原版` 综合均值 **50.8%**。
     - **五项单组件消融**：移除双图投影后 `CMNC` 下降 `23.4%`、`VCAF` 下降 `35.0%`；移除跨轮稳定惩罚后 `VCAF` 下降 `4.1%`；移除风格提取后 `ODSF` 下降 `50.3%`；移除动作文法后 `VisualTalk` 下降 `65.6%`；移除 BKT 个性化后 `TeachQuiz` 下降 `8.2%`。
   - **数据驱动调度参数校准**：`scheduler/calibrator.py` 基于上述真实评测与实机会话耗时拟合生成 `configs/calibrated_scheduler.json`（`mastery_gap_weight=1.247`、`graph_complexity_weight=0.453`、`beta_transition=3.169`、`alpha_gpu=0.10`、`l_decay=0.50`），在 5 学科标准测试序列上实现 `0` 认知过载、数字人占比 `21.3%`、全局求解耗时 `1.78 ms`。
   - **代码与测试状态**：`pytest tests/unit tests/integration tests/eval` 共 **36/36 全部通过**，源码与文档零明文禁用术语（`banned_hits = 0`），无 `/tmp` 或 `/var/tmp` 写入，严格 4 个智能体。
