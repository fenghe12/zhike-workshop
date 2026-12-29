# 智课工坊当前交接与执行要求

更新日期：2026-11-28（America/Chicago）。这是当前入口；完整历史在本文末尾。完整功能0/8、完整课程0/8讲，尚未交付正式首讲。

## 最新实际画面：P7已导出，审阅自动恢复CPU

- r158确实完整读取第7单元，已由DeepPresenter恢复原`Large`选项、加入真实Lucide房屋图和正确A高亮，解决裸行内边距与实际body尺寸后，真正导出PPTX。当前检查目录`native-inspections/page-007/runs/run-0010`，实际1920图像已由Root打开；房屋图偏小、存在大面积空白，等待独立对象与来源审阅，未批准。
- 实际PPTX与图像已复制本地`outputs/zhike-product-upgrade-20261125/deeppresenter-page-review/r158-page07`，仅单页草稿，不是整讲正式交付。
- 独立审阅125020在编码图像时实际CUDA显存不足而退出，125266已自动恢复**126294**同一原Qwen Q8的CPU审阅（65536上下文、图像下限2048、逻辑2048／物理512、RAM缓存0）。状态`vision-gpu-runtime/r158-native/state.json`为`original_cpu_restored`、`clientsResumeRequired=false`，作者125265和新MCP125352已实际继续。原125020不再当前。
- 当前CPU审阅日志在`vision-gpu-runtime/r158-native/cpu-restored.log`。不要按旧GPU活跃描述重启模型或操作未知GPU进程；先让当前实际请求及自动重试完成。当前PPT作者仍125267／17815，权重与工具保持DeepPresenter。
- r159只增强官方转换器错误信息，显示实际body尺寸、默认边距与所需画布，并说明span文本运行的限制；没有修改PPT HTML、没有降低边界或尺寸标准。旧转换器在`runtime-versions/before-r159`，本地修改版在`mooc-run/vendor-patches/r159`。

## 当前实际执行：r158全新原生Design上下文，保留全部现有页面

- 当前作者执行器 **125265**，`continue_deeppresenter_fresh_design_r158.py`，日志`r158-deeppresenter-fresh-design.log`。当前作者模型 **125267**，原DeepPresenter-9B GGUF、CPU、32768上下文、16线程、RAM提示缓存0，由正常managed_model回收。
- 原r155在恢复后再次反复读取同一HTML，未实际修改页面。现保留全部原文件及历史，复用真实已完成Research，但**不重放旧Design消息与旧系统提示**。使用当前官方Design构造的原生系统、新当前任务，先修复第7页，再逐页推进。
- 原工具配置文件不能当作实时工具清单。已实际记录新上下文的13个工具，去重并明确采用顺序模式、不分派子任务；真实工具及当前系统保存在`Native/recovery-r158/actual-current-design-tools.json`。此前“工具不存在”的推断已向用户更正；不能把该推断当成已经确认的问题源头。
- 当前独立审阅监督器 **125266**，`adopt_existing_review_service_r158.py 125265 125020`，状态`vision-gpu-runtime/r158-native/state.json`。继续同一 **125020** 审阅服务，模型没有重启；实际GPU日志仍为`r157-review-gpu-server.log`。原Qwen Q8仅独立审阅，65536上下文、逻辑2048／物理512、RAM缓存0、图像下限2048。
- 原124669、124690、124776、124778、125124均已结束。原稿审阅已经完成，原90022、124999与排程125000不再是当前工作进程，不能重启或继续旧PID。当前没有等待文字审查的暂停。
- Root说明、可用素材目录从现有`course-review-annotations.json`实际保留；原始输入、目录、单元MD／JSON没有增加Root字段。新Design从新游标读取完整单元，不恢复旧代码EOF位置，不采用旧重复读取上下文。所有HTML仍由DeepPresenter编辑。
- r158前的10页及素材在`Native/before-r158-fresh-design`，原稿内容与已完成审阅计划保持完全相同。当前仍无正式首讲PPTX和完整功能通过。

下方r155／r156／r157段落保留过程说明；当前运行以本段及真实状态为准。

## 最新进展：完整原稿已审阅，内容没有变化

124999已完成全部10单元文字与来源审阅，状态`reviewed`、`teachingChanged=false`。已实际比较`mathematical-scope-reviewed-plan.json`、当前`joint-plan.json`及Native原输入joint-plan，三者完整JSON完全相同。第5单元的新真实来源复核已返回无未处理问题；原NoCorrectionNeeded格式保留于历史，新结果没有由Root手工清空。当前所有原文条件、数值及分工保留。

125000已实际恢复124690作者模型和124669客户端，状态为`original_native_client_continued`、`nativeResumeRequired=false`。当前应读取`formal-eight/r156-review-scheduling.json`：若仍为`finishing_retained_author_response_before_client_continuation`，先等其处理原响应，不能重复启动。原稿审阅完成仅适用于文字与计划，实际PPT／动画／声音／成片和完整8项仍未通过。

下列排程段落保留过程说明，当前完成状态以本段及真实JSON为准。

## 当前排程：先完成完整讲稿审查，再恢复页面审阅

- 当前90022继续原文字审阅。为避免同一审阅模型反复在完整讲稿与逐页图像之间重新读取大段资料，124819负责排程，状态`formal-eight/r155-review-scheduling.json`。**124669作者客户端与124690作者模型目前按此排程暂停，属于明确暂缓，不能按一般故障直接继续。** 全部原状态保留。
- 实际P5文字意见写明“No correction needed as ...”却列在issues中。旧校验仅识别该短语后接标点，漏掉空格解释。r156已增加空格分隔识别：拒绝该矛盾格式，要求新的真实独立判断，不手动删去问题。实际旧P5输出已验证被拒绝，实际P4有效输出保持可用；原审阅文件没有修改。
- 124836负责等原90022完成当前全部单元文件（或明确结束／失败），再保留完成记录、结束旧排程和旧文字执行器，启动`continue_mathematical_scope_review_r156.py`及`sequence_existing_text_review_r156.py`。状态`formal-eight/r156-text-review-continuation.json`、日志`r156-text-review-continuation.log`。**当前不得另建文字执行器。** 新流程复用真实输入完全相同的有效单元，只有无效格式重新独立审阅；原模型124060持续使用，不重启。
- 新文字执行器和排程PID届时写入上述状态；实际文字总状态仍使用`formal-eight/r104-mathematical-scope-review.json`。不要假定文字PID始终90022。
- 若新文字审阅`teachingChanged=false`，排程自动先恢复作者模型，待保留响应完成后恢复作者客户端。若`teachingChanged=true`，r156排程保留暂停并列出实际审阅计划，Root必须逐项协调真实教学变化；处理后写入内部协调记录`formal-eight/r156-native-teaching-reconciled.json`或按需要恢复新的正确课件输入，不能盲目继续旧版本。
- r155恢复游标中，代码文件曾停在EOF并造成空读循环；当前实际代码读取位置已重置，完整代码已重新返回。仅调整读取位置，未修改PPT HTML或教学阅读覆盖。新恢复器已经保留此处理。

## r156续作已经启动，r157为当前审阅服务

- 原90022的run-027已真实完成全部10份单元记录。第1–4、6–10单元无未处理问题；第8单元的假设标注意见经真实来源复核确认原conditions字段已经声明，原条件保留。第五单元的矛盾“No correction needed as ...”记录仍保留，未手动清除。
- 124836已结束旧90022与旧124819排程，启动新的文字审阅 **124999** 与排程 **125000**。当前总状态仍为`formal-eight/r104-mathematical-scope-review.json`；排程状态改读`formal-eight/r156-review-scheduling.json`。新流程已开始复用真实匹配记录，并对无效第五单元独立重新判断。**不得重新启动90022，也不得直接继续暂停的124669／124690。**
- 目前作者客户端124669和作者模型124690按125000排程保持暂停。新文字审查通过且teachingChanged=false时，自动先完成保留的作者响应、再继续客户端；有真实教学变化时仍由Root先协调。
- 两侧重复RAM缓存已禁用后，实际内存容量允许恢复审阅器原逻辑批量2048／物理批量512。当前独立审阅模型为 **125020**，监督器 **125124**，脚本`adopt_existing_review_service_r157.py 124669 125020`，状态`vision-gpu-runtime/r157-normal-batch/state.json`，实际GPU日志`r157-review-gpu-server.log`。原Qwen Q8、65536上下文、线程、细节2048与角色保持，RAM提示缓存0。原124060、124670已结束，不再当作当前服务。
- r157切换时保留并恢复了124999当前完整原请求，没有减少资料或更换PPT作者；切换状态`formal-eight/r157-review-batch-transition.json`中`reviewResumeRequired=false`。源代码版本仍为r156，资源监督器为r157。

## 当前运行：r155，DeepPresenter继续十页初稿

- 当前课件执行器 **124669**，`continue_deeppresenter_verified_objects_r155.py`，日志`r155-deeppresenter-verified-objects.log`。当前作者模型 **124690**，由执行器的正常`managed_model`创建和回收，原DeepPresenter-9B GGUF、32768上下文、16线程、CPU，附加RAM提示缓存0。不能重复启动作者服务。
- 工作区仍是当前Task的`s1/deeppresenter-native/runs/ecfebdf6f5bf/workspace`。原10页HTML、全部素材、真实历史、失败和审阅保留。r155前快照在同一Native目录`before-r155-actual-draft-and-inputs`。
- 原Research完整读取记录及其DeepPresenter-9B历史复用，不重新研究或使用Qwen研究稿。Design从实际较短检查点`Design-10-history.jsonl`继续，原任务保留为新运行指令前缀，新的原条件与完整阅读要求在上下文整理后仍保留。全部后续真实消息仍在原历史和`native-events.jsonl`，没有编造工具返回。
- 当前独立审阅控制器 **125124**，`adopt_existing_review_service_r157.py 124669 125020`，状态`formal-eight/first-lecture/vision-gpu-runtime/r157-normal-batch/state.json`，日志`r157-review-service-adoption.log`。实际服务为 **125020／17813**，GPU审阅日志`r157-review-gpu-server.log`。当前运行细节以本文开头r156／r157记录为准。
- 125020使用原Qwen3.6-35B-A3B Q8独立审阅，文字在CPU，只有图像编码使用B1；上下文65536、细节下限2048、逻辑批量2048、物理批量512、附加RAM提示缓存0。它不生成PPT。PPT执行器结束后，125124自动恢复带相同内存限制与细节设置的CPU服务，并继续必要客户端。必须读真实状态确认图像编码已经释放，才能进入媒体阶段。
- 当前文字审阅为 **124999**，原90022已经结束，不能按历史PID重新启动或发送信号。状态`formal-eight/r104-mathematical-scope-review.json`中的旧`pptProducerKept=89869`仅为历史字段；实际进程和本文件为准。
- 原120909、121107、121109已结束。原r153控制器124044已经结束并标明被r155替代。r154控制器124175已确认停止其自有替换作者124179，状态`finished_no_author_model_left_running`。旧r149输入恢复守护不再用于当前执行。

## r155为何修改实际审查

旧实际审阅漏查了原房屋图，却把原题选项`Large`列为语言问题。原DeepPresenter随后把它改成“一般”，并在同一次修改中删除了`.circle/.correct`样式。当前页面不能因此通过，必须由DeepPresenter恢复原数据和必要视觉对象。

r155已安装以下改动，模型和教学条件保持：

1. 生成或修改每一页前，必须读完该页完整MD。读取记录按实际字符区间累计，并检查当前文件版本，只有`fullyRead=true`才允许HTML写入。每页正文、来源、对象和条件全部保留；未读完整时不修改页面。
2. 独立审阅逐项返回原`visualObject`编号及满足、缺失、冲突、不确定状态，不能只列出当前可见文字。实际PPTX的文字、图形颜色、位置及实际PDF文字行同时读取。
3. 有问题时，再使用同一独立审阅模型对实际图像、原题条件和实际导出信息进行来源复查。每项判断选择真实原记录和实际导出记录；可选偏好与真正缺陷分别保存。原始意见、复查决定和未处理问题全部保留，不由Codex手动清空意见或评分。
4. Root辅助说明移至`course-review-annotations.json`；原`course-input.json`、目录、完整单元MD／JSON和完整知识稿严格保持生成时原文。此前r147修改了这些受保护输入，r150追加MD也会触发最终输入检查；当前不再修改它们，不再依赖旧r149恢复脚本。
5. 真实旧P7 PPTX已重新打开：实际绿色图形与原`Large`文字均可从导出内容读取。实际完整P7 MD已分段读取并逐字比较一致。记录在`r155-actual-tool-check`。这些是实际适配检查，未批准任何课件页。

当前候选源码版本r156，课件对象审查流程仍为r155。当前原条件仍是10单元、109句、48项论述、27个视觉对象；Manim仅U02和U06。首讲正式PPTX仍未完成。

## 十页初稿的已知问题

- 全部10页HTML已经由DeepPresenter-9B写出。r149只读快照中，第1、2、3、7、9、10页能够实际导出渲染；4、5、6、8页当时有裸文字或手工列表符号错误。部分格式已经修改，后续须检查最新文件，不能复用旧通过说法。
- P1学习箭头方向与“指向左侧任务”文字相反，未真正连接到任务目标。
- P3缺少原定输入x、真实类别7及监督关系图。
- P5缺少原定手写样本、类别3及模型到预测的图示；已有真实MNIST静态素材可用。
- P7当前`一般`应恢复为原`Large`，仍缺少房屋图；需检查实际正确答案高亮、金额换行和全部三个对象。不能按照语言偏好替换原选项。
- P8仍需原120平方米、4间，蓝色预测540万元、绿色参考550万元、差10万元及教学假设说明，不能用分类回归概览代替。
- P9原稿被错误写成U10总结；应恢复类别与数量比较、500／501.5万元差1.5万元、4999900元=499.99万元及原理解问答。
- P10仅结束语不能代替原完整x→f→预测及独立y参考图、分类／回归目标与540／550万元案例总结。

实际逐页观察保存于`draft-only/r149-complete-actual-deeppresenter-draft/actual-root-draft-observations.json`，仅适用于对应快照，不是当前页批准。继续看真正最新工具调用参数、审阅页码和图片，不根据相邻旧错误推断当前页。

## 用户已经确认的要求

- PPT只用官方DeepPresenter，研究、设计和生成辅助全部DeepPresenter-9B。不得恢复Qwen直接生成PPT、固定课件版式或PPTAgent Skill替代。官方固定版本为[v1.1.38](https://github.com/icip-cas/PPTAgent/tree/v1.1.38)。旧r108 Qwen产物位于学校`rejected-ppt-generations/20261128-r108-qwen-rejected`，禁止复用。
- Manim只制作适合数学解释的函数、向量、公式、数值变化等。机器人步行是静态案例，不生成机器人或人物运动。
- 原8讲范围保持，每讲真实音频和视频各840–960秒。第一讲优先，随后完成其余7讲与整课检查。
- 禁止修改理想飞连、Clash及其代理，包括系统HTTP／HTTPS代理。学校连接可用，不再进行网络修改。不得打印或传播认证信息。
- 所有环境、模型、数据、缓存、临时文件、日志和恢复记录使用确认的持久化目录。学校`/root/fh2`为已确认ext4持久化挂载。只用当前唯一可见B1卡，阶段间顺序使用；平台主命令、管理Bash、SSH和归属不明进程保持。
- 不计算或输出文件校验摘要。原生产8659、原8用户48任务保持，当前尚未发布新版。

## 八项功能状态

| 项目 | 实际已有部分 | 尚未完成 |
| --- | --- | --- |
| F01 整课规划 | 8讲目录、79份材料、1609页定位目录 | 实际前置内容、8讲覆盖与跨讲检查 |
| F02 课件 | DeepPresenter-9B十页HTML初稿及真实导出、审阅、失败记录 | 所有原对象、原条件、全页审查与正式PPTX |
| F03 数学动画 | U02／U06第二版作者程序、真实1080p候选 | 完整独立画面审阅及真实配音时间重渲染 |
| F04 逐句讲稿 | 10单元、109句、48项论述、27个对象 | 全部实际课件、动画、配音对应 |
| F05 同步成片 | 配音、ASR、字幕、FlashHead与SyncNet集成 | 本讲真实整段配音、数字人、成片及同步测量 |
| F06 修改复用 | 讲稿、参数、布局、定义修改及复用代码 | 四类真实媒体操作与跨讲更新 |
| F07 完整交付 | 源文件、图片、许可及交付代码；32文件草稿源码包实际解压比较打开 | 首讲和八讲完整ZIP及全部媒体文件检查 |
| F08 统一审阅 | 真实文字、来源、图像及修订记录；r155逐对象与来源复查代码 | 全部真实页面、声音、动画、成片及人工签收 |

完整功能0/8、完整课程0/8讲。程序启动、软件检查、候选渲染或单页存在均不能折算通过。

## 数学候选、静态素材与完整讲稿审阅

- U02第二版：同一8×8数字7，黑0、白255，选中像素移动至对应向量分量。U06第二版：100平方米、3间→假设500万元；120平方米、3间→假设550万元；4999900元与5000000元差100元；500／501.5万元数量刻度，不添加未知价格函数。
- 两份程序在`mathematical-author-candidates/L01-U02/revision-02`及U06对应目录；正常作者输入在当前Task的`animations/L01-U02`和U06，真实署名Codex，没有伪造Gateway响应，没有`accepted-render.json`。候选使用暂定时间，没有真实配音，未正式通过。
- `workspace/assets/manim-previews`有实际候选关键帧及同一数字7矩阵格式转换图。仅为排版候选，不等于动画通过。
- `assets/mnist-reference`为Keras官方数据源的每类首个实际训练样本，28×28原像素无损PNG，0–9共10张，保存索引、来源及CC BY-SA 3.0许可。只供U05／U09静态输入示意，未执行分类模型，不替换U02矩阵；假设预测3仍是原教学假设。
- `assets/lucide-reference/bot.svg`和`house.svg`为官方既有静态图，ISC许可和来源保留。由DeepPresenter自行安排页面，不由Codex编写课件版式。
- 124999结果为`s1/mooc/mathematical-scope-reviewed-plan.json`。当前审阅仍继续；完成后逐项比较`teachingChanged`和具体字段。不得忽略真实修改，也不得仅因元数据不同就重新生成整课。

## 继续顺序

1. 跟踪124669与新MCP实际完整阅读、对象审阅及来源复查；完成10页真正PPTX。不要重复启动同一作者或切换模型。检查当前文件及完整模型原始结果，不手动清除问题。
2. 打开最终实际导出的全部10页，核对原讲稿、对象、条件、数值、来源和全部视觉内容。U02／U06最终图像位置与实际Manim区域一致，必须保存真实绑定。
3. 读取124999完整结果并协调真实变化。确认125124已恢复CPU、作者managed_model已退出且17815无遗留服务，再启动`execute_first_lecture.py`。原旧r149／r153／r154控制脚本均不能重启。
4. 正常主流程完成数学程序与全部实际画面审阅、真实配音、独立ASR及14–16分钟时长、真实词句时间重渲染、原FlashHead、字幕、最终视频和全部测量。当前r155控制器只管理PPT阶段；主S1如需图像编码GPU，应按当时真实任务与资源互斥管理，并在语音／数字人前释放。
5. 实际执行讲稿、参数、布局、定义4类修改，检查版本和未变媒体复用；导出、解压并打开全部必需文件。首讲8项自动检查通过后，用已允许`first_lecture_ready`状态的`execute_formal_eight.py`继续原其余7讲、跨讲更新和整课交付。
6. 正式发布使用完整当前源码与前端，保留原生产数据、用户和任务，完成实际浏览器检查。不要运行早期`deploy_campus_mooc.py`，其文件列表不完整。

关键标准：最终1920×1080、30fps；独立ASR覆盖≥0.97、精度≥0.95、每句覆盖≥0.95、全部口述数字顺序一致、中文2.5–6.5字/秒。首讲成片前预选10个不同实际动作，对最终视频独立测量，各点误差加不确定范围≤0.3秒；SyncNet各窗口偏移≤0.3秒且置信度≥3。原FlashHead Lite 512、25fps、BF16 CPU层卸载曾真正完成双页推理，不能仅因显卡余量小就宣称不能运行。人工签收另记，未签收不能填通过。

## 路径与连接

| 内容 | 位置 |
| --- | --- |
| 本地项目 | `/Users/Apple/Documents/New project/zhike-mooc-manim-20261125` |
| 本地运行资料 | `/Users/Apple/Documents/New project/outputs/zhike-product-upgrade-20261125/mooc-run` |
| 本地状态报告 | `/Users/Apple/Documents/New project/outputs/zhike-product-upgrade-20261125/function-report/index.html` |
| 学校项目 | `/root/fh2/smartcourse` |
| 学校运行根目录 | `/root/fh2/smartcourse/reports/mooc-20261125` |
| 候选源码 | `source/backend/smartcourse`，当前r156 |
| 候选数据 | `app-data/state.json` |
| 第一讲Task | `artifacts/tasks/task_42c6a77deb47` |
| 课件状态 | `ppt-comparison-20261128/native/execution-status.json` |
| DeepPresenter配置 | `/root/fh2/smartcourse/config/mooc-native-20261125.yaml` |
| 原DeepPresenter权重 | `/root/fh2/smartcourse/models/deeppresenter-9b-gguf/DeepPresenter-9B-GGUF-Q4_K_M.gguf` |
| SSH | `root@10.70.29.46:30005` |
| SSH socket | `/Users/Apple/.ssh/zhike-mooc-full-20261128.sock` |
| 学校页面 | `http://10.70.29.46:20005/#/mooc`，仍为旧生产版 |
| 正式课程 | `mooc_d16f2bb498f04238` |

正常应用启动载入`campus-app.env`和`mooc-native-20261125.env`，候选PYTHONPATH、DATA_ROOT、ARTIFACT_ROOT、WORKSPACE_ROOT分别指向本次源码、app-data、artifacts、artifacts/tasks；全部TMP变量继续使用`/root/fh2/smartcourse/tmp`及持久化缓存目录。不得打印执行账号或配置中的认证信息。

## 详细原文与历史

- [完整持续工作与恢复记录](MOOC_IMPLEMENTATION_RECOVERY_20261125.md)
- [原PDF要求对应](MOOC_REQUIREMENT_TRACE_20261125.md)
- [首讲完整验收标准](FIRST_LECTURE_EXECUTION_20261126.md)
- [r155整理前完整交接](history/MOOC_HANDOFF_BEFORE_R155_PROTOCOL_CONTINUATION_20261128.md)
- [r149整理前完整交接](history/MOOC_HANDOFF_BEFORE_R149_HISTORY_CLEANUP_20261128.md)
- 原文件：`/Users/Apple/Downloads/智课工坊改进-1125.pdf`。

历史文件中的“当前”与旧PID不能当作现存状态；任何信号或恢复动作前都先核对真实PID、PPID和完整命令。
