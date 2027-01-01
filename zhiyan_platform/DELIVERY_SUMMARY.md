# 智演（ZhiYan）实时交互式微课平台交付说明

## 1. 在线访问与运行架构

- 平台地址：`http://127.0.0.1:8890/`（FastAPI 常驻运行，支持 HTTP 206 视频流拖拽）
- 远端单卡算力引擎：`NVIDIA H20`（严格仅占用 1 张物理显卡 GPU 0，通过自动重连 SSH 隧道常驻承载 4 个真实模型）：
  - `127.0.0.1:18101`：`Fun-CosyVoice3-0.5B-2512`（中/英/日等多语种同声线语音合成，24 kHz 无损 FLAC 压缩传输）、`SenseVoice-Small-INT8-ONNX`（16 kHz 无损 FLAC 预处理与多语种语音识别）及 `Vidu S3 INT4 + RVM` 实时音频驱动口型同步与抠像前景渲染
  - `127.0.0.1:18102`：`Qwen4-35B-A3B-Ultra`（通过 Strata 引擎常驻部署，约 102 tok/s，提供基于沙箱数值约束的开放式实时答疑、任意主题微课大纲生成与动态测验出题）
- 权限与账号：
  - 学生账号（林思远，人设：聪敏、知识基础一般、勤奋一般、记忆一般）：`20240101` / `hit2027`（登录后仅展示学生学习与复测模块，调用教师端接口返回 HTTP 403）
  - 教师账号（苏统华教授）：`teacher_su` / `hit2027`（通过 `Authorization: Bearer` 令牌校验访问教师工作台与算力负载控制）
  - 用户密码在 SQLite 数据库中采用加盐 PBKDF2-SHA256 哈希保存；按要求未包含管理员运维监控模块。

## 2. 独立开发目录与持久化存储结构

全部源码、虚拟环境、数据库、音视频、缓存、临时文件与日志均位于独立持久化目录 `/Users/Apple/Documents/New project/zhike-mooc-manim-20261125/zhiyan_platform/`，未写入 `/tmp` 或 `/var/tmp`：

- 后端服务：`backend/app.py`、`backend/db.py`、`backend/mp_sandbox.py`、`backend/course_sandboxes.py`、`backend/llm_client.py`、`backend/diagnosis_engine.py`、`backend/gpu_scheduler.py`、`backend/audio_splice.py`、`backend/course_builder.py`、`backend/analytics_review.py`
- 前端界面：`frontend/index.html`、`frontend/styles.css`、`frontend/app.js`
- 视频与音频制作脚本：`media_pipeline/storyboard_ch04.json`、`media_pipeline/mp_p04_bio_neuron.py`、`media_pipeline/build_ch04_assets.py`、`media_pipeline/render_ch04_skia.py`、`media_pipeline/prewarm_l4_audio.py`
- 远端常驻 GPU 服务：`remote_worker/gpu_realtime_svc.py`
- 压力测试脚本：`tests/stress_test.py`
- 持久化数据库：`data/db/zhiyan.db`（SQLite WAL 模式，11 张业务表全量写入）
- 持久化五层缓存（全五层已实际写入并复用）：
  - `data/cache/l1_theme`（1 套 1080p 演播厅主题背景 PNG 与元数据）
  - `data/cache/l2_kernel`（89 条沙箱数值计算快照）
  - `data/cache/l3_script`（14 条 Qwen4 生成讲稿与答疑缓存）
  - `data/cache/l4_audio`（115 条 CosyVoice 3 合成语音文件）
  - `data/cache/l5_video`（3 条 Vidu S3 口型同步视频）

## 3. 核心功能实现与实测结果

### 3.1 学生在线主链路与实时大语言模型答疑
- **演播厅主课视频**：对齐参考片视觉风格的 1080p24 成片 `data/courses/ai_ch04_mp_neuron/video/ai_ch04_mp_neuron_master_1080p24.mp4`（`206.17 s`，`1920×1080`，`24 fps`，`H.264 / AAC 48 kHz`），融合真实 Vidu S3 + RVM 抠像数字人教师、9 页原版 PPTX 同步定位与生物神经元自绘动画。
- **开放式大语言模型实时答疑（Qwen4-35B-A3B-Ultra）**：实时调用远端 `Qwen4-35B-A3B-Ultra`，数值严格绑定 Python 沙箱精确结果并缓存至 L3，界面显示 `Qwen4-35B 实时生成` 标识。
- **随时语音/文字打断与快慢双通道**：已通过 Chrome 虚拟麦克风设备驱动真实浏览器 `MediaRecorder` 录制 `mic_interrupt.webm` 并上传 SenseVoice 识别（中英文领域词汇与数值完全一致，`把阈值`/`权重`/`样本B` 全部准确命中）；快通道先导短句即时播报并后台续播完整语音；慢通道提供 `/api/qa/turn/{turn_id}/lipsync` 实时生成 640×960 Vidu S3 音画同步视频（`data/cache/l5_video/e4d50bdb3a6d9c3c1209668f.mp4`）并在界面一键切换。
- **四套课程自适应交互视图**：按课程自动切换 M-P 神经元参数沙箱、梯度下降学习率与发散轨迹沙箱、激活函数对比沙箱，以及面向任意新学科的通用概念推演视图（`generic_concept`，自动隐藏无关滑块并展示当前页知识图谱节点与 Qwen4 动态测验）。
- **防直接套答案与先修知识图谱回溯**：对直接索要答案触发苏格拉底式预测门控并遮罩沙箱演算输出；对宽泛提问沿先修知识图谱定位最弱前置概念并完成 10 秒快测。
- **随堂诊断测验与四类认知错因分叉**：覆盖知识点遗忘、概念混淆、推导步骤错误、知识迁移不足四类辅导分支，全部支持后台完整辅导语音无缝续播（`/api/qa/quiz/{quiz_id}/audio`），复测通过后精准回到主课暂停时间点。

### 3.2 后台算力调度与教师工作台（教师角色鉴权保护）
- **教师端 RBAC 鉴权与角色界面隔离**：`/api/teacher/*` 与 `/api/gpu/simulate-load` 全部校验 `Authorization: Bearer` 令牌及 `teacher` 角色（匿名请求返回 401，学生令牌返回 403，教师令牌返回 200）；前端登录学生账号时隐藏“教师工作台”导航栏。
- **PPTX 上传成课与专题微课（含首页 Vidu S3 数字人出镜）**：教师上传原版中文 `.pptx` 后自动标准化 CJK 字体、导出高清中文幻灯片，调用远端 GPU 0 实时生成首页音频驱动 Vidu S3 抠像前景与透明度通道，经 L1 主题缓存合成 1080p24 成片（已实测生成带真实数字人出镜的 `upload_01678e40`，`20.24 s`，抽帧见 `tmp/verify_7_gaps/uploaded_pptx_slide1_vidu_teacher.png`）；按任意主题由 Qwen4 自动编排生成专题微课（已实测生成 `topic_0dd781c9`《反向传播链式法则与梯度消失》，`47.88 s`）。
- **按字改读音与主课成片音轨热替换**：展示文本与字幕保持不变，单句重合成后经 SenseVoice 校验字符错误率（CER），并由 `backend/audio_splice.py` 以 `-c:v copy` 无损视频流方式拼接回主课 MP4 对应句段（已实测精准替换 `140.87–151.07 s`）。
- **班级疑难热力图与共性错题微课**：自动排除压测流量，汇总逐页打断热度与四类错因分布，一键生成 1080p24 班级共性错题强化微课（`hm_mc_5fd3aef0_1080p24.mp4`，`26.58 s`）。
- **SCORM 1.2 标准包导出**：支持全部 4 类课程视图（含通用概念视图），导出包含 `imsmanifest.xml`、`imscp_rootv1p1p2.xsd`、`adlcp_rootv1p2.xsd`、`scorm_api.js`、匹配课程的交互播放器 `index.html`、`course_master.mp4` 与时间线的标准 `.zip` 课件包。

### 3.3 周期性后台遗忘调度、多语种与百人级并发压测
- **后台遗忘曲线定时调度器与跨课专属复测**：服务启动时常驻后台扫描线程（每 60 秒按真实经过天数叠加模拟天数重算 `保持度 = 掌握度 × exp(-Δd / 30)` 并记录调度状态，界面实时展示运行次数与上次扫描时间）；新上传课程自动按知识图谱初始化掌握度并生成匹配该学科的专属延迟复测题（梯度下降课程出梯度下降题，反向传播课程由 Qwen4 出反向传播题）。
- **考前个人薄弱点串讲微课与重测持久化**：按先修知识图谱拓扑序合成 1080p24 专属微课（`examrev_20240101_183b230f_1080p24.mp4`，`74.63 s`），重测作答写入 `quiz_records` 与 `learner_states`。
- **中/英/日三语种同声线完整支持**：完整覆盖中文、English、日本語同主讲教师声线答疑、日语测验与四类日语辅导分支、日语预热音频及原生 Vidu S3 日语教师循环视频（`qa_open_warm_ja.mp4`）。
- **百人级高并发、多路语音与 15 秒持续混压实测（`logs/stress_test_report.json` 全项通过）**：
  - RBAC 角色拦截校验：匿名 `401`、学生 `403`、教师 `200`。
  - 120 并发滑块计算：`120/120` 成功，`0` 错误，`216.6 QPS`，`P50=380.32 ms`，`P95=460.56 ms`，`P99=499.95 ms`。
  - 100 并发实时答疑：`100/100` 成功，`0` 错误，`91` 次自动触发高负载轻量降级，`P50=654.26 ms`，`P95=1256.21 ms`，最长 `1350.31 ms`。
  - 高负载显式开关：`10.94 ms` 返回轻量降级响应。
  - 高优先级语音识别抢占低优先级队列：`status=200`，准确识别“老师把阈值从1.0降到0.4，样本B的输出会变吗？”。
  - 6 路并发真实 WAV 语音上传识别（中/英混合）：`6/6` 全部 `200 OK`，总耗时 `6144.7 ms`，全部词汇准确识别。
  - 15 秒持续混合并发压测（连续滑块 + 答疑 + 后台调度状态轮询）：`37` 轮共 `481/481` 成功，`0` 错误，`P50=86.75 ms`，`P95=228.89 ms`，`P99=329.95 ms`。

## 4. 验收产物与持久化数据库状态

- 模拟学生端到端测试产物：`tmp/dummy_student_run/e2e_report.json`
- 独立严格验收审计产物：`tmp/qa_inspector_run/qa_audit_report.md`
- 深度增强与缺口修复验证截图：`tmp/verify_7_gaps/uploaded_pptx_slide1_vidu_teacher.png`、`tmp/verify_7_gaps/chrome_generic_concept.png`、`tmp/verify_7_gaps/chrome_forgetting_scheduler.png`、`tmp/verify_9_upgrades/browser_gd_sandbox_llm_full.png`、`tmp/verify_9_upgrades/vidu_lipsync_frame.png`
- 持久化数据库当前实测记录数（`data/db/zhiyan.db`）：`users=2`、`auth_sessions=27`、`courses=5`、`learner_states=11`、`interaction_logs=2201`、`qa_turns=763`、`quiz_records=771`、`pronunciation_rules=4`、`gpu_jobs=1045`、`exam_reviews=1`、`heatmap_microcourses=1`。
