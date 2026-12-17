# 进行中工作恢复记录

## 当前恢复入口：r13 正在恢复第一单元的实际标注

任务仍未完成，完整课程通过数为 0。课程 `mooc_d16f2bb498f04238`、L01 任务 `task_42c6a77deb47` 保持不变。

- **当前唯一正式执行器 PID 20305，源码包 full-user-spec-source-r13.tar.gz。** 实际状态 `formal-eight/execution-status.json`，PID 文件 `formal-eight/executor-pid.json`。不要重复启动。
- r9 的 19508、r10 的 19950 已在检查 PID/PPID/完整命令后，仅停止自己的执行程序并从保存的实际返回恢复；没有停止 CPU 模型、平台主命令或 SSH。r11 的 20063 随实际校验失败自然退出。
- r11 已实际生成第一单元 **408 字**连续口述正文，文件 `s1/mooc/script-drafts/L01-U01/spoken-script.json`。这是长度初检，独立教学内容/成片审查仍待执行。随后逐句标注已生成 15 条语句、9 项论述和 5 个对象，但 S02/S03/S04 缺少实际对象关联，尚未通过。
- r11 标注修改还发生协议错误：模型复制示例中的 previousReferences 路径，省略 before 值，并把同页语句当成前置讲次。旧错误随后覆盖了真正需要处理的对象关联错误，造成反复修改错误字段。r13 已分别保存原始内容错误与修改协议错误，聚合所有引用问题并提供精确字段路径和原值。
- `agent_request.py` 现在为局部修订使用 anyOf 明确两种结构：替换必须有 path/before/after，追加必须有 operation=append/beforeLength/after。示例使用占位路径，禁止复制示例修改无关字段。
- 第一单元正文被程序划分成固定语句和编号。模型只填写逐句标注，程序写回原始正文并检查逐字一致，防止再把完整讲解缩成几句话。
- `recorded_page_value` 已实际恢复 r11 保存的完整标注，`page-001-requests/runs/run-4/initial-recorded-value.json` 存在。r13 当前正在修订这些实际字段，没有重新生成整份正文与标注。
- **最新实际进展：run-4 第一次字段修订已通过。** 第 1 / 10 个教学单元已保存，`joint-progress.json` 变为 generatedUnits=1、currentPage=2；任务正继续第 2 单元。这个结果只表示内容结构与关联字段通过，独立科学内容、实际课件、配音和视频仍未验收。
- `modelProposedSeconds` 在重新校验时改变导致错误丢弃相同输入的问题已修正；来源、正文、对象、目标时长仍严格比较，只有计算说明字段不参与恢复判定。重复概念别名也规范为同一概念。
- **56 项学校环境固定输入/HTTP 检查通过**，记录 `backend-checks-r12.log`、`backend-checks-r13.log`；均不计课程教学验收。前端最新 TypeScript/Vite 构建通过，包含配音试听/下载、版本链接、实际修改/复用记录和单独人工复核状态。尚未部署到生产入口。

### r12/r13 已集成、仍需真实整课验证的内容

- `mooc_operation_checks.py`：只允许使用八讲全部通过单讲最终检查的实际媒体进行操作验收。记录修改前后真实文件、直接逐字节比较音频/数字人/动画复用，验证讲稿、数值、实际布局、页面绝对时间及全部前置引用；同时记录文件版本，之后文件改变不能复用旧通过状态。
- 页面修改与全课定义保存会在已有完整媒体时自动保存原版本记录，后续生成完成后执行实际操作检查。Q18/Q19 需要讲稿、参数、布局、全课定义四类真实操作，并至少包含一个后续讲次实际引用的参数案例。**现在没有八讲实际媒体，故这些操作检查还未执行，Q18/Q19 不得填写通过。** 仍需编写/执行实际四类操作驱动程序。
- 最终媒体阶段逐讲读取已通过的真实成片对象位置；如果改变了后续实际引用，创建独立版本并重新审查、配音、预选同步点与生成媒体。原通过版本保留。
- `mooc_history.py` 优先记录最终实际动画执行状态、实际 PPT 图片和动作前后状态；初步内容渲染明确标记实际配音时间尚未完成。`mooc_review.py` 对位置、标签、颜色的前置引用查看实际前置 PPT 图片，保留输入副本并检测版本变化。
- `read_report` 对不同范围或版本的报告返回待处理，避免保存全课定义后继承旧版本通过状态。旧整课检查报告在方案修改时归档。

### 运行参数与实际测量

- 原 CPU Qwen 进程仍为 **14216**，端口 17813，64K 上下文和同一 Q8 权重。实际完整命令确认原有 `--reasoning off`，没有修改其模型/进程配置。
- 查阅 Qwen 官方模型卡后，r13 的本地 Qwen 请求采用官方 non-thinking 参数：temperature=.7/top_p=.8/top_k=20/min_p=0/presence_penalty=1.5/repeat_penalty=1。只在显式环境变量 `SMARTCOURSE_QWEN_SAMPLING_PROFILE=official-nonthinking` 时启用，其他模型配置不变。来源 https://huggingface.co/Qwen/Qwen3.6-35B-A3B 。实际请求参数写入返回记录。
- 新字段结构已经使用学校真实 Qwen 服务验证：`actual-field-repair-protocol-check/result.json` 从实际 condition=2 返回含 before=2、after=3 的字段修改并成功应用，其他文字未变。范围明确为协议工具检查，不计课程验收。
- 部分 GPU 文字模型试验全部结束且未采用。20 层在 KV 分配时显存不足；10 层在约 407 MiB 计算缓冲区分配时显存不足；5 层可启动 64K，但长输入预处理仅约 10.3 token/s，原 CPU 约 118 token/s。5 层自己的候选进程 19807 在核实所有权后先 TERM，未退出后再次检查身份并 KILL；没有处理任何未知占用。原 CPU 服务继续工作。候选已不存在，当前 GPU 又为原占用 46511 MiB、可用 2000 MiB。17817 不再有本次候选服务。

### 必须继续检查的已知教学问题

- 第一单元实际正文包含“人工智能的任务主要分为两类：分类和回归。”这把本课选取的典型预测任务扩展成整个 AI 的分类，表述范围不正确。正式 Q06/Q05/Q08 审查必须处理；应限定为本讲采用的典型预测任务，并保留 AI 与其子领域的区别。**不能仅因该正文满足字数或标注完成便通过。**
- 第一单元标注的 O04 描述含 `w^T x` 内部计算暗示，但“权重”等被保留给后续讲次。需要按实际图片检查是否提前展示未解释的公式，并由自动修订流程处理。
- 继续观察 `s1/mooc/joint-progress.json` 和 run-4 字段修订，然后完成全部 10 个教学单元、通用 Manim、官方 DeepPresenter-native、独立内容审查、真实配音和 14–16 分钟检查。尚无正式整讲 PPTX 或完整成片。
- 静态课件最终布局、非时间类字幕问题和数字人异常的自动修订仍需进一步完善；现有最终修订可处理通用 Manim 程序与实际字幕边界，未处理类型保留失败。
- 全部八讲、十点最终同步、实际修改操作、完整交付包、生产数据合并及桌面/手机浏览器检查均未完成。生产原 8 个账号和 48 条任务仍保留；新修正尚未部署，禁止报告新版已运行或整课已完成。

## 当前最优先恢复入口：r9 第一讲逐句内容生成中

正式任务仍未交付，整讲通过数为 0。课程 `mooc_d16f2bb498f04238`，第一讲任务 `task_42c6a77deb47`。

- r8 的 18614 已自然失败并退出。已恢复同一课程至 **PID 19508，源码包 full-user-spec-source-r9.tar.gz**。实时状态仍为 `formal-eight/execution-status.json`，当前唯一正式执行器就是该 PID；不要重复启动。
- 新大纲实际字段修订在 `recorded-outline-repair/model-requests/runs/run-2` **第一次通过**。现在 `joint-outline.json` 是 10 个教学单元、合计 900 秒，含手写数字识别、房价预测两个案例。逐句内容正在生成第 1 / 10 页。`joint-progress.json` 已记录计划单元数、实际生成数和当前页。大纲通过仅为结构检查，不能计教学质量或成片验收。
- 新修订要求提前教学页面同时更新标题、目的、概念、视觉安排、材料查询，明确禁止将“权重”改名为“重要性系数”便视为范围正确。全讲 Q05 语义审查仍是必须执行的条件。
- r9 **47 项后端固定输入/HTTP 检查在学校通过**：`backend-checks-r9.log`。最新前端构建此前通过；本地之后增加了逐讲实际音频试听/下载，尚需下一次正式构建。

### r9 新增与后续本地更改

- `mooc_final_repair.py` 已编写并接入 `mooc_media.compose_mooc`：从实际最终视频的独立问题定位 Manim 代码，保留实际问题画面给修订模型；字幕时间修订使用最终音轨实测位置并严格保留原文。每次修订重新合成、测量、审阅，最多 4 次，原失败视频和修订记录保留。**此路径尚未在正式视频执行；静态课件布局、非时间类字幕问题和数字人异常目前会保持未通过，需要继续完善相应生成器的自动修订。**
- `mooc_final_review.py` 保存正在测量的预选点与实际视频版本，最终点记录实际视频路径/版本；课程汇总验证全部记录确实对应当前八讲视频。
- `mooc_acceptance.check_record` 记录实际文件大小与修改时间，`require_checks` 拒绝文件已改变或缺少版本记录的旧通过状态。未计算文件哈希。
- `mooc_revision.clone_task` 对新版本文件逐字节或仅工作目录路径替换进行比较，重新对应版本记录；不同内容保持待审查。`mooc_reference_review` 先写当前实际共同内容再审查，避免记录到旧输入。
- Q11 的实际配音动画审阅包含当前 Python 程序、运行时、场景、时间、主题及素材版本。Q03–Q09 的内容审阅包含实际来源文件与页面图片，后续文件改变需要重新检查。
- 字幕修订新增 3 项固定输入检查在本地通过，范围仅时间修订不变更原文、旧版本不可修改当前字幕、错字不可用改时间代替；不计课程验收。
- **r9 打包后本地修改**：同一讲此前论述的重复书本引文在模型请求中改为来源编号和位置，原论述、条件、数学关系以及实际原文存储均保留；避免随页数增加重复膨胀。前端增加实际配音试听与下载。新增 `test_mooc_final_repair.py`。后续同步需检查当前文件与候选差异，不能误报已部署。

### 正在测量同模型部分 GPU 执行

- 原 CPU Qwen 服务继续工作，未停止或修改其权重、线程、上下文。当前 18K 输入下生成约 4.3 token/s。
- 新运行工具检查：会话 **92983**，脚本 `reports/mooc-20261125/benchmark_qwen_partial_offload.py`，结果 `qwen-partial-offload-check/result.json`，日志该目录 `execution.log` 和外层 `qwen-partial-offload-launch.log`。
- 使用同一权重、64K 上下文、F16 缓存；仅将最多 20 层非 MoE 运算置于本容器当前唯一 GPU，专家仍在 CPU，视觉投影仍在 CPU；端口 **17817**，只是独立测量，不用于正式课程。原服务仍为 17813。
- 启动工具会在测量结束后，核实自建候选 PID、PPID 和完整命令再停止自己的候选进程。命令记录在 `qwen-partial-offload-check/owned-command.private.json`，不可输出。
- 当前硬件实际是 2 路各 16 物理核心，共 64 逻辑 CPU；模型驻留页面约 N0 3968956、N1 4933190，容器没有 CPU 配额。没有修改 CPU 绑定。
- 此工具可能因仅约 2 GB 可用显存而初始化失败；失败只影响自己的候选服务。原正式 CPU 模型与八讲任务应继续执行。观察结果后再决定，不能提前报告提速或替换服务。

## 最新继续入口（2026-11-26，本地约 05:30 之后）

本任务仍未完成。正式课程和第一讲任务保持为 `mooc_d16f2bb498f04238`、`task_42c6a77deb47`，实际通过整讲数仍为 0。

- SSH 主连接曾自然失效，已用既有凭据重新建立同一个控制连接路径 `~/.ssh/zhike-mooc-fresh-20261125.sock`。学校 TCP、SSH 与网页可访问，未修改本机 DNS/VPN/系统设置。
- r5 执行器 16229 自然失败；r6 执行器 17230 也自然失败，均已退出。错误来自实际大纲只有 5–10 个单元、总预算 180–810 秒，以及提前解释后续的权重。旧全量重试没有带回实际前次响应，导致重复。
- **当前唯一正式执行器为 PID 18614，源码包 `full-user-spec-source-r8.tar.gz`。** 已在相同候选 `reports/mooc-20261125/source` 恢复。实时状态仍为 `formal-eight/execution-status.json`，日志仍为 `logs/mooc-formal-eight-execution-20261125.log`。不要重复启动。
- 新 `recover_recorded_outline` 从相同实际课程要求的保存响应中恢复，定位字段修订及增加具体教学单元，保留全部案例。时间由相对教学分配计算至 900 秒，预估讲稿约 4050 字；只表示计划，真实配音与视频仍必须分别 14–16 分钟。初始容量规划至少 10 个具体单元、允许单个至 120 秒，分配不再要求每页相同。新版还会识别括号符号别名中的保留概念。
- 最新观察：r8 的 `s1/mooc/recorded-outline-repair/model-requests/runs/run-1` 第一次响应仍提前解释“权重”，实际校验失败后正在自动重试。模型有把权重改称“重要性系数”的倾向；这种语义泄露必须在完整 Q05 中拒绝，不能仅删除名词便批准。尚未生成一整讲内容。
- 当前 r8 已加载模块不会自动采用之后的本地修改。后续本地新增：聚合所有提前教学问题、共同内容进度记录及前端显示、FlashHead 确认实际逐段写入的检查。需要在实际阶段边界或自然失败后同步，不中断平台主命令。最新本地源码尚未重新打包成 r9。

### 本次已经实现并检查的改动

- `gateway.py` 支持字符串图片路径，空图片列表允许 None；此前视觉调用会在读取图片前异常。真实字幕画面盲转写现已执行成功：`actual-caption-render-check/result.json` 三张实际画面均正确读到“输入二和三，输出为负零点五。”，范围明确为工具检查，不计正式课程。
- `agent_request.py` 每次重试保存实际输入，并在长度可容纳时把前次实际响应交给修订请求。
- `native_ppt_inspections.py`、`native_ppt_tools.py` 保留逐页每次真实检查，选同一页最新检查；不允许旧通过结果覆盖新的失败，也不丢弃失败历史。素材改变后禁止复用。`native_ppt_runtime.py` 提供完整每页 teaching-units 输入与课程目录，保留官方 Research/Design/AgentLoop，输入受完整性检查。页数及全页实际审阅仍为必经条件。
- `mooc_context.py` 传递明确引用的前置句子、对象和论述，即使概念名称不同。`mooc_reference_review.py` 合并实际材料、采用更新后的全课约定，审查后保留有效内容；`save_plan` 保留既有讲次版本用于引用复核，未直接删除全部已有产物。
- `mooc_content.py` 合并修订版本实际使用的来源，避免仅保留核心概念材料而丢掉逐页出处；返回实际媒体修改范围。
- `mooc_delivery.py` 已实现真实解压、直接逐字节比较原文件、逐文件打开及媒体读取，检查课件备注与口述讲稿、页面数量、当前任务和内容版本。只收集当前实际 Manim 代码、运行时和必要素材、来源目录、审查及修订记录。此正式交付尚未执行。
- `mooc_media_native.py` 的最终媒体清单增加任务与内容版本。
- 学校环境 **46 项后端固定输入/HTTP 检查通过**（`backend-checks-r8.log`），最新前端 TypeScript/Vite 构建通过。它们均不计教学内容验收。
- 原模型两页逐段写入推理已完成，张量峰值仍为 1072.08 MiB、保留 1130 MiB。两次分别推理的视频像素并非完全相同，不能用其声称确定性推理一致。另做了**相同实际帧输入**的原写入函数与逐段写入比较，50 帧解码像素全部一致：`flashhead-frame-writer-check/result.json`。这只确认写入方式，不代替数字人质量与唇形检查。
- 新检查脚本本地 `outputs/zhike-product-upgrade-20261125/mooc-run/check_flashhead_frame_writer.py`，学校同名；会话 75797 已成功结束。字幕检查会话 92995 也已成功结束。没有活动 GPU 工具检查进程。

### 继续优先事项

1. 继续跟踪唯一执行器 18614 和实际大纲字段修订，不把大纲或模型重试算整讲交付。等待第一讲完整共同内容、任意 Manim、官方原生 PPT 和实际配音。
2. 正在准备最终成片失败后的自动修订：按实际对应点/实际画面问题定位 Manim 代码，字幕采用最终音轨测量重新检查边界，修改后重新生成并复核。`mooc_final_repair.py` 此时尚未写入，不能声称该路由已实现。
3. Q18/Q19 仍没有在八讲实际媒体中执行；需完整实现操作记录与真实修改/复用验收。Q20 尚没有实际交付包，Q21 仍没有完整材料复核。
4. 不重复启动、不终止平台进程、不改用预设动画或简化 PPT，不以接口检查/运行片段替代八讲真实交付。

## 最新状态入口：正式八讲已开始生成（2026-11-26 09:20 UTC 附近）

本任务继续执行，不能以本记录代替交付。正式课程仍是 `mooc_d16f2bb498f04238`。

- 八讲方案、八讲实际来源支持已全部通过。已下载并完整索引 79 份公开教材、原论文和大学材料。`source-material/L01-source-coverage.json` 至 `L08-source-coverage.json` 均为原文编号选择与独立语义审阅，`reviewProtocolVersion=2`。来源位置在 `artifacts/mooc/<cid>/source-material/`。
- Qwen 原 16K 运行长度导致材料请求超过长度。已在没有处理请求、没有生产执行任务时，仅重启检查过 PID/PPID/完整命令的本项目 CPU llama-server，保持相同 Q8 权重、视觉投影、CPU 设备及线程。现实际上下文为 **65536**，健康检查通过。PID 仍读取 `reports/qwen-campus.pid`。私密完整命令记录 `reports/mooc-20261125/qwen-context-change.private.json`，不能输出其内容。日志 `logs/qwen-context-65536-20261126.log`。
- 首次正式内容执行在 L01 大纲处失败，原因是把“人工智能的定义”之类课程导入概念错误地限制为计划核心三项追踪标签。最新代码把核心概念与补充解释概念分别记录，仍对全部实际论述执行来源/范围/整讲审阅，不删除教学内容。每页检索现在从该课程完整材料索引中执行，不仅限于初始核心概念支持段落。补充概念也进入实际内容引用与覆盖记录。
- 主正式程序 `reports/mooc-20261125/execute_formal_eight.py` 已以独立会话、持久化日志启动，允许 SSH 连接关闭后继续执行。首次 PID 16064 已自然失败并退出，没有杀进程。最新同一任务已使用 **full-user-spec-source-r5.tar.gz** 恢复。实际新 PID 读取 `formal-eight/executor-pid.json`。不要重复启动。执行状态 `formal-eight/execution-status.json`，日志 `logs/mooc-formal-eight-execution-20261125.log`。
- 当前代码全部在本地工作树和学校隔离候选 `reports/mooc-20261125/source`；没有部署当前修正到生产入口，不能说新版已交付。

### 最新实现与真实验证

- 新增 `mooc_history.py`：保存真实前置讲次的逐页讲稿、论述、图形对象、来源与版本，选择相关原文及传递实际已生成的内容，不能再只传摘要。
- `mooc_joint_plan.py` 支持稳定 ID、实际前置 claim/object/sentence 引用及引用方面（定义、数值、标签、颜色、位置）；推导可引用真实前置论述。源引用选材料别名与原文段编号，由程序提取原文，避免模型编造引文。
- 新增 `mooc_dependencies.py`、`mooc_reference_review.py`：按实际使用的引用属性比较，对现有实际课件与讲稿重新检查；不相关讲次保留结果，相关问题只修改定位页面。`mooc_revision.py` 新 schema2 编辑创建独立版本并保留原任务，复制时排除旧最终视频及旧完成标记。
- 需继续验证 schema2 编辑、跨讲具体更新与真实媒体复用；尚没有正式课程媒体可执行这三类操作，不得提前填写 Q18/Q19 通过。
- 新增 `mooc_spoken.py`：中文数词/数字/负号/小数/百分数/分数与实际语音识别对应，数值及顺序必须一致，不能把 2.3 当成 23 或忽略负号。`mooc_alignment.py` 保存原文字符与实际词级区间对应；`s3_tts_agent.py` 记录实际音频版本，并为 MOOC 独立自动识别语种。正式配音使用原速 1.0；长度不足只修订教学容量，不调整速率凑时长。
- 新增 `mooc_subtitles.py`、`mooc_caption_review.py`：按实际词级位置分段、明确 1080p ASS 字体布局；检查真实最终字幕画面 OCR、独立音轨词句时间和页面边界，OCR不一致时采用不给预期文字的独立图片转写。
- 新增 `mooc_video_frames.py`、`mooc_final_checks.py`：完整解码成片教学区域，按明确最大像素差分组并独立检查全部组；最终字幕、人物黑帧/说话时停帧、全部时间窗 SyncNet 和实际布局检查已接入 S5，之后强制单讲最终验收。
- 新增 `mooc_course_checks.py`：实际 Q01、十点独立同步汇总、实际问题返工记录及全部材料复核范围汇总。Q18/Q19 操作验证还需实现实际报告；未执行时保持待处理。
- **PDF 第 9 页原文仅要求自动检查与人工复核分开记录，没有要求 AI 代替真人验收或把真人审批作为自动检查的前置条件。** 已纠正之前 Q21 仅允许 human 的错误限制。Q21 允许独立 agent 在完整实际课件、讲稿和全部最终动画/视频阅读范围齐全后记录自动复核。真人状态始终单独保留；没有实际人名和验收记录时不填写人工通过。
- `agent_request.checked_json` 现在把每次调用写在独立 `runs/run-N`，保留完整输入和各次返回，避免覆盖失败记录。
- Manim 原数学公式实际 1080p30 运行已通过。新隔离运行原先无法读取持久化中文字体，已加 `runtime_fonts.py`，只允许读取实际字体目录，并为各工作目录配置持久化字体缓存。
- 最新中文字体真实执行检查通过：`generic-manim-runtime-check-v3-cjk/actual-font-reading.json`，实际 OCR 读到“输入二和三”。这只是字体/运行验证，不计课程验收。
- SyncNet 官方示例工具检查通过：原始官方例子偏移 3 帧 = 0.12 秒，置信度约 10.081。路径 `syncnet-tool-check/lip-sync-review.json`，scope 为工具示例，绝不计本课程 Q15。
- 同一 FlashHead 原配置 CPU/GPU 逐层加载实际成功，连续两页也成功，GPU 张量峰值 1072.08 MiB，保留峰值 1130 MiB。批量生成源码 `repos/flashhead-mooc-memory-20261125/flash_head`。正式配置已启用 `flashhead_batch_worker.py` 一次加载逐页执行，保持原 512×512/25fps/权重与精度。尚未执行整讲长时或正式唇形验收。
- 42 项当前后端固定输入/HTTP 检查在学校环境通过，前端构建通过；不计作课程验收。新引用/原文完整性固定输入检查 4 项本地通过。实际课程尚无已通过的整讲产物。

### 继续工作的优先事项

1. 检查唯一正式生成器的实时状态和 L01 `s1/mooc` 下每页恢复记录。以真实输入/报错修复，不再另建小样课程。确认 r5 补充概念与全材料检索解决初始大纲问题。
2. 尽快完成一整讲的共同讲稿、通用 Manim、官方 DeepPresenter-native、独立审查及真实配音/实际 14–16 分钟验证；随后继续同一程序完成 8 讲。生成进程正在工作时，不应反复重启模型或重复启动任务。
3. 后续如需改已导入的主流程代码，应在自然失败或阶段边界恢复同一个课程，保留已完成页面/程序/审阅记录。对未导入的辅助模块可原子同步，防止写入中被导入。
4. 检查 Native 实际生成的页面是否有 Manim 图像文字过小、转换器或 MCP API 问题。必要时根据真实图片反馈实现课件与动画布局协同修订；不得恢复固定排版或四类场景。
5. 完善最终检查失败的自动定位修订路由、严格语音检查失败的恢复，以及 Q18/Q19 三类真实修改/复用与全课引用更新操作报告。
6. 需用真实数据验证包中的 PPTX、讲稿、音频、字幕、视频、Manim 程序/运行时/素材，并限制交付清单为实际课程源文件、来源定位与检查结果，避免把不相关内部缓存及整本教材副本混入下载包。
7. 全部生成和自动检查通过后，再同步正式服务、原有账号任务及浏览器实际操作。不要现在宣称新版运行或完成。

## 最新恢复入口（2026-11-26 05:20 UTC 前后）

任务仍在执行，尚未交付八讲整课，不得结束为已完成。当前正式任务仍是 `mooc_d16f2bb498f04238`，没有创建第二份正式课程。

- 主流程已经修改：`FullPipelineRunner._run_s1` 的 MOOC 分支直接调用新增 `mooc_content.generate_reviewed_content`，在 PPT 前共同规划全部教学单元、来源、逐句讲稿、对象及动作，然后通用 Manim 代码生成与实际画面审阅，再调用官方 DeepPresenter-native。拒绝旧四类动画正式合成路径。
- `mooc_content.py` 已集成实际 PPT 视口对应、只更新绑定的关键帧、Q02–Q09 独立来源/数学/整讲/实际 PPT 审阅、具体 JSON 字段修订及重新生成；Q11 实际动画审阅记录通过后才释放前置内容。此新流程尚未实际生成合格整讲。
- `mooc_joint_plan.py` 新增共同内容修订与基于实测配音时长的教学容量修订；全部子页面可恢复。句子与动作双向引用及动作语句顺序已校验。仍需检查实测语速明显偏离估计时的版本恢复细节。
- `mooc_alignment.py` 新增真实词级时间、完整讲稿覆盖、逐句遗漏、语种和实际语速检查。`s3_tts_agent.py` 保存 `.words.json`。需要继续增加音频版本对应保护，以及完整八讲真实配音验证。
- `mooc_media_native.py` 新增实际 PPT 位置中的任意 Manim 动画及真实词级时间渲染，不删除整页课件。正式 Q12 与 Q11 记录基于真实配音重新渲染。尚未执行正式成片。
- `mooc_final_review.py` 已编写十点提前选择、从最终音轨重新识别语音、实际视频像素变化测量、动作语义独立复核；已在 S5 接入。还需要整课 Q13 汇总、字幕 OCR、完整成片视觉检查、SyncNet 唇形和对应自动修订。
- `MoocCourses._work` 已将正式 all 模式调整为每讲内容审查后生成真实配音、自动修订不足或过长的讲解，再将实际修订内容传给后续讲。媒体阶段先完成全部配音，再处理 GPU 数字人。`_prepare_lecture_speech` 是新辅助方法。
- 页面统计已改为实际审查通过的讲数，显示 Q01–Q21。前端 `npm run build` 已通过，尚未部署新修正。
- 旧 `edit_page` 仍主要是旧 schema1 路径。下一步必须实现 schema2 共同内容的局部修改、实际引用关系更新、保留原任务、真实媒体复用验证；不能继续只改讲稿或固定参数。

### 新的实际运行结果

1. 官方 DeepPresenter MCP 工具连接与工作目录隔离检查通过，但尚无实际官方生成的合格整讲 PPTX。
2. 通用 Manim 公式执行检查已通过：`reports/mooc-20261125/generic-manim-runtime-check-v2.log` 与 `generic-manim-runtime-check-v2/result.json`；实际 1080p30 输出，范围为明确标记的运行检查，绝不计作课程验收。
3. LaTeX/dvisvgm 已完整配置到持久化目录。`envs/manim` 为 Manim 0.22.1 与 TeX Live 2026 程序；`software/texlive/usr/share/texlive/texmf-dist` 和 `software/texlive/usr/share/texmf` 为实际模板、字体包；`software/texlive/infra-2026` 为 TeX 管理模块；`software/texlive/formats/latex.fmt` 是实际生成并成功加载的格式文件；`software/dvisvgm` 为真实 dvisvgm 2.13.1 及依赖。运行环境在 `mooc_animation.py` 配置，各类临时目录和缓存均在每个持久化工作目录。
4. 同一 FlashHead Lite 权重、原始 512×512/25fps 配置的 CPU/GPU 按层加载试验实际成功。记录：`reports/mooc-20261125/flashhead-memory-trial/memory-result.json`，GPU 张量峰值 1072.08 MiB，保留峰值 1128 MiB，开始时可用显存约 1607 MiB（CUDA 初始化后）。实际模型视频与一个画面已检查；尚未执行整讲长时或唇形验收。原先“2 GB 下完全不能推理”的状态已改变，不能再把它写成当前确定阻塞。
5. 独立试验源码位于 `repos/flashhead-mooc-memory-20261125/flash_head`，保留原源码。准备脚本 `reports/mooc-20261125/prepare_flashhead_memory_trial.py`，试验脚本 `run_flashhead_memory_trial.py`。修改只涉及 CPU 参数逐层加载、CPU 语音特征、VAE 归一化张量的设备位置和关闭编译；不改模型、权重精度、尺寸、25fps、步数。
6. 新增 `app/flashhead_batch_worker.py`、`flashhead_batch_adapter.py`，`agents/flashhead_agent.py` 可通过 `SMARTCOURSE_FLASHHEAD_BATCH_PYTHON` 和 `SMARTCOURSE_FLASHHEAD_BATCH_SOURCE` 启用一次加载后逐页生成，已编写逐页原始视频检查与输入恢复记录。正式使用前需要完成正在执行的连续两页检查。
7. 22 项旧 HTTP/协议检查在学校实际环境通过。来源获取与打包检查使用显式隔离的固定输入，不计课程验收。新增无审阅前置不得传递的检查；打包检查新增音频。另有 6 项验收条件、4 项规划修订、4 项词级时间固定输入检查已通过（不计整课验收）。

### 当前活动会话与位置

- 八讲来源爬取原进程 11572，统一 exec 会话 29638（旧会话可能已关闭，直接读实际状态）。最近已处理 62 个文档，成功索引 56 份，尚有 24 个候选在队列；持续进展，不能重复启动。路径实际为 `artifacts/mooc/<cid>/source-material/`，不在 planning 子目录。完整八讲结构已通过，来源覆盖还未完成。
- 连续两页 FlashHead 执行会话 **11300**，日志 `reports/mooc-20261125/flashhead-batch-runtime-check/execution.log`，进度 `jobs.progress.json`。第一次因实验 shell 未导出 SMARTCOURSE_ROOT 立即退出，已修正 shell 并重新启动；不能重复启动。
- SyncNet 依赖安装会话 **24178**，日志 `logs/syncnet-dependency-20261125.log`。使用持久化 `software/bin/uv` 安装 `python_speech_features` 到已有 `envs/flashhead`；该环境没有 pip 模块。其他 cv2/torch/scipy 均存在。
- SyncNet 官方源码已从 `joonson/syncnet_python` 下载到 `repos/syncnet_python-master`，官方模型在 `models/syncnet/syncnet_v2.model`。源码调用支持 `SyncNetInstance(device='cpu')`。还需实现最终视频面部裁剪、连续时间窗度量及实际复核。
- SyncNet 官方示例下载会话 **25251**，本地 `outputs/zhike-product-upgrade-20261125/vendor/syncnet-example.avi`；需等下载完成再复制到持久化学校目录做工具验证，不能把示例结果当作课程检查。
- 新正式执行程序本地 outputs 下 `mooc-run/execute_formal_eight.py`，已经复制到学校对应 reports 根。尚未启动。它等待同一个课程规划通过，然后 launch phase=all，写 `formal-eight/execution-status.json`。先完成连续两页 FlashHead 验证，确认候选源码同步最新，再为其配置两个 batch 环境变量后启动；不要创建新正式课程。
- 最新源代码包 `reports/mooc-20261125/joint-main-flow-source.tar.gz` 已复制并解压到候选源码；之后又新增了动作实际执行中间帧检查、SyncNet 汇总部分等本地变化，需要下一次同步。打包用 `COPYFILE_DISABLE=1 tar --no-xattrs`，避免 Mac 扩展属性噪声。

### 仍需完成

- 完整正式官方 PPT、自由 Manim、来源/数学/整讲审阅以及自动修改的真实执行。
- schema2 局部修改与逐对象/论述/概念引用关系、实际媒体复用与全课关联更新。
- 最终字幕 OCR、唇形同步、画面异常与布局、十点课程汇总，Q17–Q21 的真实操作及复核。
- 八讲每讲真实 14–16 分钟的全部产物、完整交付包和学校正式入口验证。
- 不得把固定输入检查、运行检查、内存试验或服务启动报告为整课交付。

本文件用于继续同一任务，不表示课程通过验收。用户已授权按《智课工坊改进-1125.pdf》实施全部七项功能，要求每一步对照实际要求。不得把小样、代码测试或服务启动报告为整课交付。正式范围为 8 讲，每讲目标 15 分钟，真实配音和最终视频均为 14–16 分钟。

## 必须继续遵守

- 用户源 PDF：`/Users/Apple/Downloads/智课工坊改进-1125.pdf`，10 页，已提取全部文字并查看图片表格页 1、4、6、8、9。第 8 页完全是图片表格，单靠文本提取会漏掉 21 类检查。
- PDF 文本与页面图：`/Users/Apple/Documents/New project/outputs/zhike-product-upgrade-20261125/requirements-pdf/`。
- 逐项要求记录：`docs/MOOC_REQUIREMENT_TRACE_20261125.md`，包括 F01–F07、Q01–Q21。
- 使用持久化目录；不使用 `/tmp`、`/var/tmp` 或容器非持久化目录创建环境、缓存、日志及临时文件。设置各第三方程序临时与缓存目录。
- 不计算或展示文件哈希。内容复用可直接比较字节及已记录版本。
- 不停止平台主命令、管理 Bash、SSH 或归属不明任务。停止自己的进程前检查 PID、PPID、完整命令。
- 同时只使用一张物理 GPU。当前任务文字模型、配音试验与 Cairo 使用 CPU。
- 不再向用户重复询问原容器地址或 GPU 平台地址；用户已经拒绝提供新的平台信息。继续有权限的工作，无法读取的 GPU 状态保持未知，不填写为空闲。
- 不使用协作子代理工具；用户所要求的多 agent 是产品内部流程。

## 本地与学校位置

- 当前代码工作树：`/Users/Apple/Documents/New project/zhike-mooc-manim-20261125`。
- 原目录 `zhike-workshop-recovery` 的旧教学管理功能不属于本次交付，保持独立。
- 本地实际运行记录：`/Users/Apple/Documents/New project/outputs/zhike-product-upgrade-20261125`。
- 学校 SSH：`root@10.70.29.46:30005`。
- 当前 SSH 控制连接：`/Users/Apple/.ssh/zhike-mooc-fresh-20261125.sock`。连接失效时可用原私密交接文档中的既有凭据重新建立连接，不能输出密码。文档：`outputs/server-inspection-10-70-29-46-20261027/校园服务器环境与模型交接.md`，密码行格式为 `登录密码：` 后的行内代码。
- aTrust 可能需要通过原校园浏览器认证续期；界面左侧曾在实际可连接时仍显示未登录，因此以实际连接测试为准。不得使用受保护的 SecurityAgent 或 Terminal 绕过限制。
- 项目：`/root/fh2/smartcourse`，确认挂载为 `/dev/sda[/docker/fh] ext4`。
- 生产源码：项目下 `source/`；当前修正只写入本地及隔离候选源码，尚未部署这些修正。
- 隔离候选源码：`/root/fh2/smartcourse/reports/mooc-20261125/source`。
- 隔离应用数据：`reports/mooc-20261125/app-data`，产物 `reports/mooc-20261125/artifacts`。
- 生产原 8 个账号、48 条课程任务记录保持原位置。当前没有生产执行任务。

## 正式八讲规划任务正在执行

- 正式课程编号：`mooc_d16f2bb498f04238`。
- 任务程序：本地 outputs 下 `mooc-run/plan_formal_eight.py`；远端 `reports/mooc-20261125/plan_formal_eight.py`。
- 启动程序对应 unified exec 会话 `31695`，可能仍在运行。禁止重复启动。
- 实时记录：`reports/mooc-20261125/formal-eight/planning-status.json`、`course-id.json`。
- 日志：`logs/mooc-formal-eight-planning-20261125.log`。
- 本次请求为大一、无编程基础、8 讲中文人工智能入门，每讲目标 15 分钟，页数自动规划，含完整解释、案例、必要推导、理解检查及解答。
- 实际产物和全部验收尚未通过。当前程序仅规划和检索材料，不自动启动内容或媒体阶段。
- 最新观察：第一次真实模型已返回 8 讲，全部 15 分钟，但校验因可选术语符号为 null 报“符号为空或超出长度限制”。正在进行第二次模型请求。第一次输出还存在 L08 沿用“模型评估”，但此前未明确列入 introduces 的问题，需要自动规划修订，不可绕过检查。
- 原始规划回复及校验：`artifacts/mooc/mooc_d16f2bb498f04238/planning/`。
- 当前规划进程导入的是启动当时的源码；后续本地变化不会自动更新其已导入模块。需要等待当前请求结束再按保存的原始输出修订或恢复，避免重复生成整份八讲方案。

## GPU 及模型服务

- 整机 PCI 可以枚举到 5 个 NVIDIA GPU 设备，当前容器只开放 B1:00.0，内部 GPU 0、设备节点 nvidia2。
- B1:00.0：RTX 4090，显存已用 46511 MiB，可用 2000 MiB。占用进程在当前命名空间没有显示，归属未知，不得释放。
- 另外四个地址：89:00.0、1B:00.0、DA:00.0、B2:00.0。使用标准 nvidia-smi 指定各地址查询均返回未找到设备。没有宿主机 Docker socket、containerd socket 或宿主机进程入口，不能报告其占用、空闲或归属。
- 当前 FlashHead 模型与 VAE 的 F32 权重总计约 7.25 GiB，按当前 bfloat16 加载约 3.63 GiB，尚不含语音特征模型和推理开销。当前空闲显存不足。未测完整推理峰值。
- Qwen 模型服务：127.0.0.1:17813，别名 Qwen3.6-35B-A3B，Q8 模型和视觉 mmproj，CPU 运行。PID 读取 `reports/qwen-campus.pid`。
- 已检查旧 PID 541 为本项目 CPU llama-server，无执行任务后，仅停止该进程并以 32 CPU 线程、批处理 32 线程重启。配置与旧命令记录在 `reports/mooc-20261125/qwen-cpu-*-thread-update*.json`。
- 当前 cpuset 0–63，无 CPU 配额，容器内存上限 50 GiB。32 线程实测生成约 4.2 token/s，比早先 8 线程约 5.3 token/s 慢。不要在正式规划模型请求中途重启；空闲后可考虑恢复生成线程 8、保留批处理配置。不要声称已提速。
- DeepPresenter-9B 既有 GGUF：`models/deeppresenter-9b-gguf/DeepPresenter-9B-GGUF-Q4_K_M.gguf`。

## 官方 DeepPresenter 运行环境

- 已从官方 `icip-cas/PPTAgent` 下载 tag v1.1.38，保留 Research/Design/MCP/真实页面审阅/PPTX 导出流程。
- 本地官方源码：outputs 下 `vendor/PPTAgent-1.1.38`，源码包 `pptagent-v1.1.38.tar.gz`。
- 已阅读其 AGENTS.md，主产品是 deeppresenter，README 部分路径过时，以真实代码为准。
- 远端官方源码：`repos/PPTAgent-1.1.38`，`repos/PPTAgent` 为同持久化目录内符号链接。
- 独立 Python 环境：`envs/pptagent-native`，从官方项目安装，已转为 editable 安装，真实官方模块导入成功。
- 最初默认包源下载缓慢，仅停止检查过的本项目 uv 安装进程 PID 9704，改用可连接的清华 PyPI 镜像。安装日志 `logs/pptagent-install-mirror-20261125.log` 已出现包安装列表。
- Node.js 22 环境：`envs/pptagent-tools`；官方 html2pptx npm 依赖已安装，Node Playwright 为 1.57.0。
- Python Playwright 固定 1.57.0，Chromium 已下载至持久化 `software/pptagent-browsers`。日志 `logs/pptagent-browser-20261125.log`。
- 新配置脚本：outputs 下 `mooc-run/configure_native_runtime.py`，远端同名脚本已执行。
- 配置：`config/mooc-native-20261125.yaml`、`config/mooc-native-20261125.mcp.json`、`config/mooc-native-20261125.env`，权限 0600。
- 运行候选内容任务前加载原 `campus-app.env`，再加载新的 `mooc-native-20261125.env`；随后按需将应用数据指向隔离路径。
- 新配置指定 DeepPresenter-9B 为研究和课件设计模型，Qwen3.6 负责独立视觉审阅及长上下文；官方递归多 agent 开启、模型并发 1；课件模型 CPU 服务端口 17815，由现有 managed_model 按需启动、退出后停止自己的模型。
- 不请求任何外部付费模型或新账号，不更换用户指定的生成器。

## 已编写、仍需集成与实际验证的代码

- `mooc_acceptance.py`：用户 PDF 的 Q01–Q21 检查记录、待处理/阻塞/旧版本禁止通过、实际文件要求、人工状态分离、14–16 分钟实际时长、10 点独立同步条件。新增 6 个明确标记为文件固定测试的检查已在本地通过；不算课程验收。
- `mooc_courses.py`：强制 MOOC 使用 deeppresenter-native，默认页数改为自动；规划加入真实来源发现及覆盖；明确要求每讲分钟数；前置内容、最终媒体和导出必须通过审查；导出加入真实音频。
- 这些新增门槛目前会阻止旧的未审查小样继续作为合格课程，符合用户要求。必须继续完成真实审查生成器，不能伪造通过记录。
- `deeppresenter_native.py`：已删除逐页 JSON 加固定排版，改调用 `native_ppt_runtime.py`；需配置上述新环境。目前还没有实际官方生成的合格课件。
- `native_ppt_runtime.py`：调用官方 AgentLoop；在既有校园容器内连接 MCP，保留官方研究、设计、导出，检查全部页面视觉审阅记录及输入快照。当前运行目录机制还需检查并改为每次生成单独的 runs 子目录，避免旧失败检查混入。
- `native_ppt_tools.py`：当前工作目录文件读写、资产程序、实际 HTML 页面渲染及独立 Qwen 视觉审阅、来源下载、公开检索、完整材料索引和实际 PDF 页面视觉读取。检查记录写在模型可写目录之外。需跑真实 MCP 初始化及页面检查。
- `execution_workspace.py`：Linux Landlock ABI 8 可用，模型代码仅能写当前工作目录，限制 TCP 和对外部进程信号。实际学校子进程检查验证了目录内读写成功、目录外读取拒绝、网络拒绝。没有修改宿主机权限或停止平台服务。
- `mooc_sources.py`：完整 PDF/PPTX/DOCX/HTML/TXT 索引，实际公开 URL 下载、引用原句检查、材料检索和逐讲覆盖。候选链接不算来源通过。需要验证真实八讲来源、扫描页视觉读取及完整来源语义审阅。
- `mooc_joint_plan.py`：课件生成前的联合教学单元、逐句讲稿、视觉对象、动作、论述和来源编号。页数按教学内容规划，秒数总预算等于目标，讲稿容量按对应预算而非固定每页字数；仍必须用真实配音修订。尚未接入 FullPipelineRunner._run_s1。
- `mooc_animation.py`：通用分镜生成完整 Manim Python 源码，不选择四类模板。可移植 `CourseScene` 只提供对象及动作时间跟踪，不预设教学图形。编译、内核限制运行、真实视频与多时刻画面提取已写。尚未接入原 mooc_manim、讲稿和合成流程，也没有执行真实通用新分镜渲染。
- `full_pipeline.py`：新增拒绝 MOOC 简化生成器、真实配音下限及最终视频实际时长/尺寸/音轨检查。缺少自动时长修订、完整内容/视觉审查与独立成片检查。
- `MoocStudio.vue`：默认页数为空，由规划安排。尚未显示完整 21 项审查状态。

## 接下来优先工作

1. 继续跟踪唯一正式八讲规划任务，不重复启动。修复可选 null 符号及统一概念标注处理；对真实规划错误做自动局部修订，并重新通过全部结构及来源检查，不能跳过“模型评估”前置声明问题。
2. 验证官方运行环境、MCP 工具连接和独立画面审阅；接入联合教学计划到 DeepPresenter-native；严格检查新生成 PPTX 与实际页面，不把运行环境导入或单页测试算作正式交付。
3. 将通用 Manim 程序、实际渲染、多模态审阅和自动修订接入主流程，退出四类预设动画路径。需要检查并安装持久化 LaTeX/dvisvgm（如果缺失），以支持实际数学公式。
4. 实现 Q02–Q12 的真实来源/数学/整讲/逐句/视觉审阅及对应自动返工，再允许前置内容进入后续讲次。
5. 实现配音过短/过长的教学内容修订、词级实际对齐、最终视频独立对应点测量、字幕、唇形、画面异常审查。
6. 为 8 讲先执行可运行的内容与配音阶段，再执行数字人与合成；当前 GPU 不足时明确记录受阻塞，继续独立可运行阶段，不以缺少数字人的片段替代成片。
7. 实现逐对象/概念/案例的实际引用更新、PPT 正文同步和真实媒体复用验证；所有文件及审查通过后才允许正式导出，人工状态真实填写。
8. 更新现有单元测试：旧测试中无审查记录直接导出、无审查前置传递的预期应改变；文件打包版本测试可明确 mock 验收函数，仅测试打包行为，同时另测无真实审查必须被拒绝。所有固定测试不能计作课程验收。

## 不能遗漏的实现细节

- Native runtime 输入快照、真实检查与日志应在生成模型可写工作目录之外；最终路径必须属于当前工作目录。
- 官方 Design 模型是文本 DeepPresenter-9B，实际图片由独立 Qwen 视觉工具审阅，不能把官方非多模态分支的“slide valid”当成视觉通过。
- 原官方运行环境会要求 Docker；本容器没有 Docker 管理接口，使用保留完整 AgentLoop 的既有容器 MCP 适配。不能恢复固定模板来绕过。
- 官方 html2pptx 失败可能返回 PDF；包装器必须拒绝用 PDF 代替要求的 PPTX。
- 泛用 Manim 源码随附可移植教学 runtime，交付不依赖学校 app 包；不可仅交付参数和依赖内部模块的文件。
- 语音 SRT 的句级位置不能假装词级通过；从真实音频重做词级对齐；十个对应点必须从最终成片独立测量，不能使用程序计划时间证明自己。
