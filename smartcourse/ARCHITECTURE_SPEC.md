# SmartCourse 新版离线架构与双对话协作规格书

## 1. 项目定位与范围约定

- **项目名称**：`smartcourse`
- **代码根目录**：`/Users/Apple/Documents/New project/zhike-mooc-manim-20261125/smartcourse`（全新独立 Python 项目，与旧版 `backend/smartcourse/` 及 scratch 目录解耦，不导入旧版脚本）
- **核心产品与学术目标**：围绕**个性化教学 + 多轮追问自动生成 + 拟真全身数字人**三条主线，在严格继承教师已有 `.pptx` 风格与课程顺序的前提下，通过**双图可执行课堂契约**完成多轮反事实增量生成。
- **智能体数量严格约束**：严格保持 **4 个智能体**（`CourseDirectorAgent`、`PedagogyLecturerAgent`、`VisualCodeAgent`、`GestureEmbodimentAgent`），禁止增设第 5 个智能体。
- **明确暂停（ON HOLD）功能**：
  - 在线突发打断随机调度（Preemption-Aware Online Stochastic Control）
  - 实时麦克风连续收音与 WebRTC 低延迟推流
  - 数字人手持激光笔精准指向公式坐标

---

## 2. 环境、持久化存储与密云 GPU 规范

1. **密云远端计算节点**
   - SSH 命令：`ssh -p 3422 root@10.72.32.74`（Tmux 会话：`ssh_server`）
   - 共享持久化目录：启动前须检查容器内实际挂载路径（`/lpai/volumes/base-vla-lx-my/...` 或 `/mnt/volumes/base-vla-lx-my/...`），既有模型与环境基目录参考 `$D=/lpai/volumes/base-vla-lx-my/mayongjia/base-vla-lx-my/code/MindWolrd/repos/mindworld/fh/smartcourse-digital-human-20261221`
   - 已有核心服务与环境参考：
     - `Qwen4-35B-A3B-Ultra`（多模态文本+图像，OpenAI 兼容接口）
     - `CosyVoice 3`（`$D/envs/cosyvoice3/bin/python`）
     - `Manim 0.19.0`（`Noto Sans CJK SC` TTC `index=2`）
     - `Vidu S3` 全身演播厅数字人（原生 `1920×1080`）
2. **严格运行约束**
   - **单机单物理 GPU 排他**：密云机器上本项目所有进程合计同时最多使用 **1 张物理 GPU**；启动 GPU 任务前先用 `nvidia-smi` 及 `smartcourse/.runtime/miyun_gpu_status.json` 确认无其他 GPU 进程占用。
   - **禁止终止 LPAI 主命令链**：执行进程终止前必须用 `ps` 检查 PID、PPID 与完整命令，严禁向 `/lpai-running/wrapper.sh` 或其管理 Bash 发送任何终止信号。
   - **全流程持久化存储**：环境、依赖、模型缓存、日志、`TMPDIR`/`TEMP`/`TMP` 与中间产物必须写入工作区 `smartcourse/.runtime/` 或远端共享持久化数据卷，严禁写入 `/tmp` 或 `/var/tmp`。
   - **参考素材路径（只读参考，禁止修改原文件）**：
     - 苏老师第 4 章真实 `.pptx`：`/Users/Apple/Downloads/ch4-神经网络基础-前10页-中文翻译版.pptx`
     - 仓库既有示例 `.pptx`：`/Users/Apple/Documents/New project/zhike-mooc-manim-20261125/vue-app/public/examples/`
     - 渲染档位配置参考：`/Users/Apple/Documents/New project/zhike-mooc-manim-20261125/config/render_profile.json`
     - 历史原型逻辑参考：`/Users/Apple/.gemini/antigravity/scratch/smartcourse_live_stream/su_offline_suite/`
3. **术语与文本规范**
   - 所有代码注释、文档、HTML 报告、日志与对用户回复中禁止使用禁用词（包括 `诚实`/`边界`/`证据`/`口径`、`兜底`/`落盘`/`闭环`/`抽层`/`这轮`/`盘清`/`晃动`/`碰巧`/`拎出来`/`预算`/`事实`、`痛点`/`根因`/`心智模型`/`更硬`/`硬写`/`稳稳`/`压实`/`收口`/`收敛`/`锁住`、`切换`/`切回`/`接入`/`卡顿`/`核验`/`链路`/`墙钟`/`排重`/`双流`/`零重置`/`锚点`/`母版`/`潜码`/`潜空间`/`实拍`/`打满`/`余量`/`踩坑`/`弯路`/`抢跑`/`欠载`/`落地` 以及 `不是……而是……`）。
   - 除非用户明确要求，禁止计算或输出文件哈希、摘要或校验和。

---

## 3. 双对话职责与文件归属划分（严禁跨目录修改对方文件）

| 维度 | 对话 1：`SmartCourse 核心架构与四智能体引擎` | 对话 2：`SmartCourse 多学科公平评测与基线实验` |
| --- | --- | --- |
| **核心使命** | 搭建 `smartcourse` 全新工程包，实现双图可执行内核、两级约束排版、4 智能体、确定性控制层、多引擎渲染与密云端到端成片（M1–M3） | 构建 5 学科多轮反事实评测集、6 项全自动客观指标、公平对照基线适配器与消融实验报表（M4–M5） |
| **独占写入路径** | `smartcourse/pyproject.toml`<br>`smartcourse/README.md`<br>`smartcourse/configs/`<br>`smartcourse/src/smartcourse/__init__.py`<br>`smartcourse/src/smartcourse/schemas/`<br>`smartcourse/src/smartcourse/contracts/`<br>`smartcourse/src/smartcourse/agents/`<br>`smartcourse/src/smartcourse/runtime/`<br>`smartcourse/src/smartcourse/renderers/`<br>`smartcourse/src/smartcourse/scheduler/`<br>`smartcourse/src/smartcourse/cli.py`<br>`smartcourse/tests/unit/`<br>`smartcourse/tests/integration/` | `smartcourse/benchmarks/`<br>`smartcourse/src/smartcourse/eval/`<br>`smartcourse/tests/eval/`<br>`smartcourse/docs/eval_report/` |
| **禁止修改路径** | 不修改 `benchmarks/`、`src/smartcourse/eval/`、`tests/eval/`、`docs/eval_report/` | 不修改 `pyproject.toml`、`configs/`、`schemas/`、`contracts/`、`agents/`、`runtime/`、`renderers/`、`scheduler/`、`cli.py`、`tests/unit/`、`tests/integration/` |
| **密云 GPU 权限** | M1–M3 阶段优先持有密云单卡 GPU；运行前写入 `smartcourse/.runtime/miyun_gpu_status.json`，完成后清空释放 | 起步阶段严格仅执行本地 CPU 开发与 `pytest` 单元测试；待对话 1 完成 M3 并释放密云 GPU 后，再分批执行 GPU 对照评测 |

---

## 4. 五项核心技术架构要求

### 4.1 双图语义编译与可溯源反事实执行（$\mathcal{G}_{\mathrm{exec}} \bowtie \mathcal{G}_{\mathrm{vis}}$）
- **AST 白名单沙箱编译**：离线读取任意教师 `.pptx` 后，除提取配色、页眉/页脚遮罩与安全区 $R_{\mathrm{safe}}$ 外，将知识页编译为可执行状态模块 $\mathcal{M}_p = (\Theta, f, \Phi, B)$。沙箱经 Python AST 静态校验，仅放行 `math`、`numpy`、纯函数与有界循环，禁用文件/网络/系统调用。
- **编译期性质模糊验证**：在 $\Theta$ 合法区间内自动采样正常值与极端值，校验两点：① 无运行异常且结果均为有限实数；② 性质谓词 $\Phi(\mathcal{D})$ 至少能触发一次状态翻转。失败时将反例反馈给编译器自动修正。
- **双层语义差分与依赖闭包缓存（吸收 `PaperContract`）**：收到追问干预 $\Delta\Theta_t$ 后，在 5 ms 内计算 $\Theta_t = \Theta_{t-1} \oplus \Delta\Theta_t$ 并沿依赖图重算脏节点，产出：
  - 数值差异集 $\Delta\mathcal{D}_t = \{k \mid \|D_t[k] - D_{t-1}[k]\| > \epsilon_k\}$
  - 定性翻转集 $\Delta\mathcal{R}_t = \{p \mid \Phi_p(D_t) \neq \Phi_p(D_{t-1})\}$
  - 未受影响的视觉图元与音频片段直接复用缓存；视觉琥珀色重点标注与数字人指向目标由 $\Delta\mathcal{R}_t$ 与 $\Delta\mathcal{D}_t$ 联合决定。
- **单源四路确定性投影**：同一不可变计算快照 $\mathcal{D}_t$ 同时投影生成画面图元（$\pi_{\mathrm{vis}}$）、阿拉伯数字字幕（$\pi_{\mathrm{sub}}$）、经 `tts_normalize()` 转写的中文语音稿（$\pi_{\mathrm{tts}}$）与带标准答案的检验题（$\pi_{\mathrm{quiz}}$），强制满足：
  $$\pi_{\mathrm{vis}}(\mathcal{D}_t) \equiv \pi_{\mathrm{sub}}(\mathcal{D}_t) \equiv \pi_{\mathrm{tts}}(\mathcal{D}_t) \equiv \pi_{\mathrm{quiz}}(\mathcal{D}_t) \equiv f(\Theta_t)$$

### 4.2 两级约束视觉排版与 4 类跨学科通用原语
- **宏观级矩形约束求解**：在原 `.pptx` 安全区 $R_{\mathrm{safe}}$ 内为激活原语求解互不重叠矩形框 $b_i = (x_i, y_i, w_i, h_i)$，并引入跨轮位置稳定惩罚项 $\sum_{i \in U} \|b_i^{(t)} - b_i^{(t-1)}\|_2^2$，使未变图元在多轮追问间维持原坐标。
- **微观级字号解耦原语**：提供 4 类学科无关通用原语（均接收 `(w_i, h_i)`，强制维持 720p 换算正文 ≥ 13px、刻度 ≥ 10.5px，禁止整组等比压缩文字）：
  1. `DirectedComputeGraph`（神经元、反向传播、贝叶斯网、状态机、图路径）
  2. `Plane2DPlot`（阶跃曲线、梯度下降轨迹、微积分切线/面积、拟合误差曲线，内置参考旧虚线与 8 方向避碰标签排布）
  3. `StructuredTableMatrix`（矩阵乘法、真值表、动态规划表、混淆矩阵，支持差异行/列自动高亮）
  4. `StepTracePanel`（公式推导、代码步进、算法状态条）
- **原地平滑变形**：同一图元仅数值变化时保留浅灰旧状态残影并执行平滑位移过渡。

### 4.3 严格 4 智能体职责与个性化机制
1. **`CourseDirectorAgent`**：采用 `Slide2Lecture` 9 类细粒度教学行为（`define_concept`、`ask_question`、`guide_prediction`、`show_counterexample`、`derive_formula`、`modify_parameter`、`compare_results`、`check_understanding`、`resume_lecture`，外加 `opening`/`summary` 框架）；内置结构化学生状态 $\mathbf{m}_t = (\{c_j \mapsto p_j\}, \mathcal{E}_{\mathrm{misc}}, \ell_{\mathrm{math}})$ 并用轻量 BKT 公式更新；在触发 `show_counterexample` 时调用内核**最小扰动反例搜索** $\arg\min_{\Delta\Theta} \|\Delta\Theta\|_1$ 满足 $\Phi(f(\Theta_t \oplus \Delta\Theta)) \neq \Phi(f(\Theta_t))$。
2. **`PedagogyLecturerAgent`**：依据 $\mathbf{m}_t$ 调整讲解深浅，输出含 `{{D.key}}` 数值槽位与 `@beat[id=..., target=..., intent=...]` 符号时序标记的讲稿模板，由确定性渲染器拆分为字幕轨与语音朗读轨。
3. **`VisualCodeAgent`**：优先组合 4 类通用原语并绑定 $\mathcal{D}$；特殊场景支持自由 Manim 编程；受运行时几何反馈与 `Reels-RSI` 规则驱动自动修复，持续记录 `traces.jsonl`（供未来小模型微调）。
4. **`GestureEmbodimentAgent`**：基于演播厅固定空间方位（讲师站右侧、大屏在观众左侧/讲师右手边）映射 `focus_cell` 到左屏上/中/下区或面向镜头，按实测语音时长编排多短语动作文法（禁止相邻重复编号、单动作静止不超过 3.5 秒），直接交由 `Vidu S3` 执行。

### 4.4 确定性运行控制层与离线调度
- **符号化 TTS 时序绑定（`EcoVid`）**：按 `@beat` 分段由 `CosyVoice 3` 合成并测量精确时长向量 $\mathbf{\tau}$，同步驱动 Manim `run_time`、浏览器 HTML/CSS 关键帧与数字人动作分段；定性翻转节拍后自动加 0.8–1.4 秒消化停顿，普通句间保留 0.20–0.30 秒自然换气。
- **规则编译器（`Reels-RSI` $L_0 \to L_3$）**：日志配对失败/通过代码差异，编译为带成对必败与必过单元测试的 Python 检查规则，仅在全量回归零误报后晋升启用。
- **双端混排（`Code2LiveDeck`）**：静态页、逐行推导与表格支持导出浏览器端 HTML/CSS 零帧交互动画；连续参数变形走 Manim；开场/追问回应/总结走 `Vidu S3`。
- **离线全局调度器（`offline_dag_dp`）**：明确标注为离线最优参照（Offline Oracle），把内在认知负荷、外在分散惩罚与教学收益改写为与计算图复杂度和学生掌握度缺口 $(1 - p_{c_j})$ 挂钩的可校准参数模型。

---

## 5. 冻结的跨对话共享数据契约（JSON Schema 约定）

对话 1 在 `src/smartcourse/schemas/` 中严格按下列字段名实现 dataclass（带 `to_dict()` / `from_dict()`）；对话 2 在 `src/smartcourse/eval/` 中按同一字段名读取与评测：

1. **`StudentState`**：
   - `student_id: str`, `math_level: Literal["novice", "intermediate", "advanced"]`
   - `mastery: dict[str, float]`（各概念掌握概率 `[0.0, 1.0]`）
   - `misconceptions: list[str]`
   - `history_turns: list[dict[str, Any]]`
2. **`ExecutableStateModule`（$\mathcal{M}_p$）**：
   - `slide_id: str`, `domain: str`, `params_schema: dict[str, dict[str, Any]]`
   - `initial_theta: dict[str, Any]`, `kernel_source: str`, `predicates: list[str]`
   - `bindings: dict[str, str]`（视觉/讲稿槽位键 → $\mathcal{D}$ 或 $\mathcal{R}$ 键名）
3. **`TurnExecutionArtifact`（单轮生成完整产物，供评测直接读取）**：
   - `session_id: str`, `turn_idx: int`, `question: str`, `student_state_before: dict`, `student_state_after: dict`
   - `teaching_action: str`, `theta_before: dict`, `theta_after: dict`, `delta_theta: dict`
   - `derived_d: dict[str, Any]`, `regimes_r: dict[str, Any]`, `delta_d_keys: list[str]`, `delta_r_keys: list[str]`
   - `subtitle_text: str`, `spoken_text: str`, `beat_timings: list[dict[str, Any]]`
   - `engine: Literal["manim", "pillow_stepwise", "browser_html_css", "vidu"]`
   - `visual_bboxes: dict[str, list[float]]`（`element_id -> [x, y, w, h]` 归一化至 `[0, 1]`）
   - `highlighted_elements: list[str]`, `unchanged_elements: list[str]`
   - `focus_cell: str`, `gesture_clips: list[dict[str, Any]]`
   - `rendered_frame_paths: list[str]`, `rendered_video_path: str | None`, `audio_path: str | None`, `reference_slide_png: str`
   - `quiz_items: list[dict[str, Any]]`（含 `question`, `options`, `ground_truth_answer`, `category`）
   - `metrics_runtime: dict[str, float]`（`prompt_tokens`, `completion_tokens`, `wall_time_s`, `cache_hit_ratio`, `fallback_used`）
4. **六项全自动客观评测指标（禁止任何写死布尔值或仅查源码子串）**：
   - `cmnc_score`：跨模态数值一致率（比较实际渲染视觉数值、字幕数值、语音识别数值与 $f(\Theta_t)$）
   - `vcaf_score`：视觉连续性与关注点准确度（未变元素跨轮 IoU 与坐标漂移 + 变化元素高亮召回）
   - `odsf_score`：原课件风格保真度（CIELAB 色差 $\Delta E$、页眉页脚结构相似度 SSIM、安全区合规率）
   - `efficiency`：相对整页重生成的 Token 比例、耗时比例与缓存命中率
   - `visualtalk_score`：`Vidu S3` 关键帧躯干/手部/视线朝向与 `focus_cell` 象限一致率及防僵硬活度
   - `teachquiz_score`：按学生基础分层的概念理解、反事实预测与新题迁移测验得分
