# 智课工坊当前交接与执行要求

更新日期：2026-11-28。本文为当前入口，历史开发与失败记录保留在原恢复文档。本文不表示课程已经完成。

官方版本说明：[DeepPresenter固定源码v1.1.38](https://github.com/icip-cas/PPTAgent/tree/v1.1.38)。2026-11-28已读取官方仓库确认其仍指向该固定版本；本次没有迁移到其他生成项目。

## 当前执行：120909／r147，完成十页初稿后统一审阅实际PPTX

- 当前执行器120909，`continue_deeppresenter_complete_draft.py`，日志`r147-deeppresenter-complete-draft.log`，工作区仍为`runs/ecfebdf6f5bf`。原118849已退出，全部真实历史与文件保留；研究、设计、生成辅助仍是原DeepPresenter-9B，不更换权重或项目。
- 当前任务指令先完成剩余2–10页初稿，原第1页保留，再检查全部实际导出页并修订真实问题，不能把草稿称为通过。目录和逐页完整资料、U02／U06实际数学候选预览及同一数字7数据图均已提供，不生成机器人动作。
- r145工具已在当前MCP加载：每页先由官方转换器导出真正PPTX，再用已有backend环境渲染1920图像并读取实际文字与图片位置，审阅不再只看HTML。同一独立审阅权重使用低随机性配置（实际验证temperature 0.1、presence 0、关闭思考），可选美化建议单列，不把无依据偏好当原规格。
- r133完整代码读取围栏及16000字符传输继续有效。r142备注仅更新已有备注包部件；其余原始条目直接比较保留。r143渲染保留全部项目字体，r144转换器将原DOM中的独立emoji图标保存为PNG；真实PPTX已打开确认两个图标显示、其他文字仍可编辑。单页草稿仍未批准。
- 当前父执行器启动时已导入新的备注函数；完整PPTX渲染已改用已有backend解释器，避免native环境缺少pymupdf的问题，不新建环境。
- 当前硬件控制器124044／r153，实际独立审阅服务124060，状态`formal-eight/first-lecture/vision-gpu-runtime/r153-bounded-memory/state.json`。原Q8文字权重仍在CPU，只有图像编码使用B1，细节下限2048，上下文65536和线程保持。实际逻辑批量512、物理批量128，附加RAM提示缓存0，完整请求与教学内容保留。PPT结束自动恢复带同一内存限制的CPU服务；先读实际状态和PID，不能运行旧控制脚本。
- r146临时CPU暂停已经实际自动恢复：`resumeRequired=false`，旧118850已随旧父进程退出；不再向该旧PID发信号。当前没有该暂停遗留。
- 90022已于21:36:16 UTC按r151继续同一进程，使用同一服务的CPU文字模型审查原讲稿；生产8659、平台、SSH、代理保持。正式首讲PPTX仍未完成，完整功能0/8、完整课程0/8讲。当前原始资料和Root素材／审阅说明元数据直接比较均保留。

### 当前初稿进度

r147已在2026-11-28 21:05:30 UTC写出全部10页HTML初稿。第2、6页保留实际数学候选图和正确视口标记。初稿第7页的裸文字格式已经由DeepPresenter实际修订，正在审阅真实PPTX。独立只读快照r149经官方转换器逐页检查：第1、2、3、7、9、10页能够导出并渲染；第4、5、6、8页因裸文字或手工列表符号不能转换。Codex逐项对照原始完整单元发现第8、9、10页内容错位，第8页缺少120平方米、4间、预测540万元与参考550万元的原定比较，第10页仅有结束语。所有初稿和真实失败保存于`draft-only/r149-complete-actual-deeppresenter-draft`，没有修改模型页面，没有批准正式课件。完整功能和完整课程仍各为0/8。

历史硬件控制器、旧父进程、字体与转换器修改的完整记录已保存于[整理前全文](history/MOOC_HANDOFF_BEFORE_R149_HISTORY_CLEANUP_20261128.md)，不能执行其中历史命令。

## r149实际画面记录与输入注释分离

- Codex已打开只读快照的真实PPTX第1、2、3、7、9、10页。实际观察写入`draft-only/r149-complete-actual-deeppresenter-draft/actual-root-draft-observations.json`；已作为明确注明版本范围的Root说明提供给后续实际审阅，全部原教学字段直接比较保持一致。没有修改PPT HTML、没有清除模型意见、没有批准任何页。
- 原r147恢复器将Root辅助说明暂存于`course-input.json`，而Native最终检查使用原输入的逐字比较。123369仅等待全部10页当前实际PPTX审阅通过后，将辅助说明完整另存，并恢复与原请求按原规则转换后完全相同的输入。脚本`restore_original_input_after_actual_ppt_reviews.py`；状态`recovery-r149-actual-draft-observations/input-restoration-status.json`，日志`r149-original-input-restoration.log`。该工作进程不生成课件、不批准页面，也不修改教学内容。如原执行器先结束，应查看该状态和真正的失败，再恢复必要后处理，不能重新生成已通过的整套页面。
- 完整八讲执行器已允许从真实`first_lecture_ready`状态继续，修复首讲通过后原启动脚本直接拒绝该状态的问题。尚未启动八讲执行器；仍先完成第一讲。

## r150现有图像素材与源文件交付

- 已按Keras官方说明取得MNIST数据，在持久化`data/datasets/mnist/mnist.npz`保存原文件。仅将每类首个训练样本无损转换为28×28 PNG，原像素逐项相同；未执行分类模型。`workspace/assets/mnist-reference`含0–9图片、样本索引、来源及CC BY-SA 3.0许可。只供U05／U09的静态输入示意，不替换U02原8×8数值矩阵，不把教材假设预测3称为实际推理。
- Lucide官方`house.svg`已取得，ISC许可及来源同目录保留，只供静态房屋图。第5、7、9单元已增加明确区分的辅助素材说明，全部原教学字段直接比较保留。相应MD原文完整保留并追加素材段，旧MD保存于`recovery-r150-reference-assets`。PPT HTML没有由Codex修改，页面没有因此获批。
- `mooc_delivery.py`已增加当前DeepPresenter HTML／CSS、静态图像、来源、许可及真实生成记录的交付；只取当前生成目录，研究／设计／辅助模型必须均为DeepPresenter-9B，不收集模型配置或历史会话。最终数学关键帧替换位置与原HTML生成阶段分别说明。
- 已使用实际当前源码及素材制作仅供格式验证的小型草稿源码包，真正解压、逐字节比较并打开全部文件；记录`draft-only/r150-actual-draft-source-archive-check/actual-source-archive-inspection.json`。此检查不含完整讲稿配音或成片，`formalDeliveryAllowed=false`，不计F07通过。完整交付仍待后续真实媒体、完整ZIP和全部文件检查。
- 候选应用源码现为r150；主课件执行器仍为120909／r147，不重复启动，不因新素材重做已有效的原教学计划。

## r152–r153实际内存问题及当前恢复

- 21:36继续90022后，实际内存达到53687091200字节容器上限。独立审阅服务在完整文字请求中以约3.34 tokens/s读取首2048 tokens，主要时间等待文件页，OOM记录为0，属于真实内存压力；没有删减来源或缩短上下文。
- r152限定逻辑批量512、物理批量128、附加RAM提示缓存0。原审阅服务SIGTERM后长期清理未结束，经完整命令和自有进程核对，仅终止该项目审阅服务121003，平台／SSH／生产8659保持。首次GPU启动因旧CUDA占用尚未完全释放而失败，自动恢复有相同内存限制的CPU服务123913，全部API客户端实际继续；CPU完整输入读取恢复到约70 tokens/s。
- r153在终止已核对的CPU审阅服务后，等待真实显存释放至2000MiB才启动图像编码，124060于21:53:41 UTC健康检查通过。124044为当前控制器，120909、121107和90022均已确认恢复运行，当前没有本次暂停遗留。当时DeepPresenter模型服务为120910；随后r154在实际空闲边界保留同一权重与上下文更换为124179，PPT作者始终为DeepPresenter-9B。
- 当前控制脚本`manage_bounded_review_memory_r153.py`、日志`r153-bounded-review-memory.log`、状态`vision-gpu-runtime/r153-bounded-memory/state.json`。原r148已退出并标明被替代，r152已结束并完成CPU恢复，不能按其旧PID或状态重复操作。
- 当前控制器仍使用原自有服务的正常退出等待。若PPT结束时审阅服务仍在清理，应先核对真实PID、PPID、完整命令、当前状态及原配置，再处理该自有模型；不能操作平台、SSH、未知GPU进程。任何状态切换后必须确认120909、121107、90022没有遗留暂停。

## r154当前DeepPresenter模型与资源回收

- 实查原9B服务匿名内存约8.97GB，包含可选的重复提示缓存。已确认作者API空闲后，由124175控制器仅暂停原120909客户端，正常停止自有旧模型120910，使用同一原DeepPresenter-9B GGUF、32768上下文、16线程和CPU配置重新启动124179，只增加`--cache-ram 0`。124179于21:57:54 UTC健康检查通过，120909已实际继续，`ownerResumeRequired=false`。
- 当前作者模型124179由124175负责生命期；原120909父进程内的旧Popen对象对应已退出的120910，**不能以原父对象仍持有旧PID为由再次创建作者服务**。124175在120909结束后核对并停止124179，防止模型和17815端口遗留。PPT结束后启动正常主流程前，确认该控制器结束且17815空闲，或读取其明确错误后处理。
- 状态`formal-eight/r154-deeppresenter-memory/state.json`、日志`r154-deeppresenter-memory.log`、作者实际日志`formal-eight/r154-deeppresenter-memory/actual-model.log`。原客户端全部聊天记录在120909中保留，未改变PPT作者、教学输入或模型精度。
- 仅在既有`config/mooc-native-20261125.env`中给原作者启动命令增加`--cache-ram 0`，其余行保留；原文存于r154目录的0600私有备份，不进入交付。后续新作者进程继续同样限制，正常managed_model仍负责它自己创建的进程。
- 当前实际服务：作者124179／17815；独立审阅124060／17813。当前有效控制器为124175（作者）和124044（图像编码）；90022继续原讲稿审查。旧120910、121003、123913均非当前服务。生产8659和网络代理保持。

## 用户已经确认的要求

- 课件仅使用官方DeepPresenter，研究、设计和生成辅助均为DeepPresenter-9B。不能用Qwen或其他模型生成PPT，不能由当前Codex手工编写固定课件布局替代。旧Qwen课件已移出正式Task，保存在学校`rejected-ppt-generations/20261128-r108-qwen-rejected`，禁止复用。
- Manim只制作适合数学解释的动画，例如向量、数值变化、公式和函数。机器人步行只作为静态课程案例；不制作机器人或人物动作动画。第一讲U02、U06为数学动画，其他八单元为静态课件。
- 原八讲范围保持，每讲真实音频和视频各840–960秒。先完成第一讲，再继续其余七讲；首讲完成不等于整课完成。
- 禁止修改理想飞连、Clash及其代理，包括系统HTTP／HTTPS代理。当前校园连接可用，不再进行网络修改。
- 所有环境、缓存、临时文件、日志、模型、数据和恢复资料使用确认的持久化目录。学校项目位于`/root/fh2`持久化ext4挂载。不能终止平台主命令、管理Bash或SSH，不操作归属不明的GPU进程；同时只使用当前唯一可见B1卡。
- 不计算或输出文件校验摘要，不打印、复制到交付物或传播认证信息。

可用静态素材：当前工作区`assets/lucide-reference/bot.svg`，从Lucide官方原文件取得，`LICENSE`和`source.json`同目录保留。DeepPresenter已在第1页实际采用其机器人图形；不能因此认定页面已经通过。

## 八项功能的实际状态

| 项目 | 当前已有部分 | 尚未完成 |
| --- | --- | --- |
| F01 整课规划 | 八讲目录、79份材料、1609页定位目录 | 八讲实际前置内容、目标覆盖及跨讲验收 |
| F02 课件 | DeepPresenter-9B已写出10页初稿；6页可实际导出渲染；保留真实失败与审阅 | 4页转换错误、实际内容遗漏、错位与全页审查；正式PPTX |
| F03 数学动画 | U02、U06作者程序第二版均已真正渲染 | 完整独立审阅、真实配音时间重渲染及验收 |
| F04 逐句讲稿 | 首讲10单元、109句、48项论述、27个对象 | 与实际课件、动画及音频全部对应检查 |
| F05 同步成片 | 配音、独立ASR、字幕、FlashHead与SyncNet集成 | 本讲真实整段音频、数字人、成片与同步测量 |
| F06 修改复用 | 讲稿、参数、布局、定义修改及复用代码 | 四类实际媒体修改和跨讲更新验收 |
| F07 完整交付 | 导出与文件检查代码 | 首讲及八讲完整ZIP的解压与逐文件打开 |
| F08 统一审查 | 真实文字、来源、图像及自动修改记录 | 全部实际页面、动画、声音、成片检查；人工签收另记 |

完整功能0/8，完整课程0/8讲。软件检查、模型启动、候选渲染及文件存在不能折算为完整验收。

## 数学候选与暂停的文字审阅

U02候选为`mathematical-author-candidates/L01-U02/revision-02`。使用同一8×8数字7图像，黑0、白255，选中像素数值移动到相应向量分量；第一版文字交叠已经实际修订并渲染。

U06候选为`mathematical-author-candidates/L01-U06/revision-02`。明确保留两组教学假设：100平方米、3间对应500万元；120平方米、3间对应550万元。保留4999900元与5000000元相差100元，以及500／501.5万元量值标尺，不添加未知的面积到价格函数。第二版提前显示讲稿先提到的细分金额。

两份作者程序明确署名Codex，已写入对应`animations/L01-U02`和`animations/L01-U06`的正常作者输入，原文件在各自`author-revisions/before-mathematical-revision-02`。没有创建`accepted-render.json`。当前采用暂定分镜时间，没有真实配音，不能称为同步或独立通过。

独立文字审阅90022已于2026-11-28 21:36:16 UTC继续，原PID、PPID90021和完整命令已核对；未新建审阅进程。此前P1–P4完成，继续处理P5及剩余单元。调整先后顺序是因为十页初稿已经全部保存，应在正式PPT验收前尽早查明讲稿是否需改，避免之后重复修订课件。同一独立文字模型仍仅用CPU；没有新增模型权重或GPU任务，r147课件作者保持。记录`formal-eight/r151-existing-text-review-resumed.json`。不得重复启动或再次按历史暂停状态发送信号。结果为`s1/mooc/mathematical-scope-reviewed-plan.json`，应核对`teachingChanged`和具体修改后再与当前课程输入协调，不能直接忽略或覆盖。

## 继续执行的顺序

1. 读取当前120909的实际状态、日志、工作区和最新审阅。继续DeepPresenter修订，实际生成全部10页及正式PPTX，不重复启动同一任务，不切换生成模型。
2. 打开实际导出的全部页面，核对全部原始语句、条件、图形与来源。U02、U06的实际动画图像区域须与最终PPT图像位置匹配。保留真实失败，不自行清空问题或更改通过条件。
3. 跟踪已经继续的原90022文字审阅，核对是否改变实际教学内容。PPT阶段结束后核对r153控制器已恢复CPU，媒体阶段不能保留该图像编码占用。如有真实修改，按当前来源和新版内容进行必要课件修改与复查。
4. 在确认没有其他主执行器之后，使用`execute_first_lecture.py`继续正常应用流程：数学作者程序、独立实际画面检查、真实配音、逐句ASR与时长、真实配音时间重渲染、既定FlashHead、字幕、最终成片及完整测量。不能仅启动后结束任务。当前r153只管理PPT阶段；主流程S1的实际数学画面审阅可使用已验证的同权重图像编码GPU方案，但须依据当时真实PID与资源互斥管理，并在S3语音或数字人之前释放该编码占用，不能直接运行旧控制脚本。
5. 实际执行讲稿、参数、布局、定义四类修改，检查原请求与媒体复用，再导出、解压并打开全部交付文件。首讲八项通过后继续其余七讲及跨讲验收，不能将首讲报告当作整课报告。
6. 正式发布时保留原生产数据和用户任务。生产8659目前仍为原版本，不能使用早期`deploy_campus_mooc.py`：它只包含早期部分文件列表；其中旧生成配置已改为DeepPresenter-native，但仍不能作为完整新版发布器。先制作完整、可检查的新版发布结果和恢复方案，再进行实际页面检查。

关键标准保持：最终1920×1080、30fps；音频和视频各14–16分钟；独立ASR覆盖≥0.97、识别精度≥0.95、每句覆盖≥0.95，全部数字顺序一致；首讲成片前预选10个不同实际动作，对最终成片逐点独立测量，每点误差及不确定范围之和≤0.3秒；SyncNet各窗口偏移≤0.3秒且置信度≥3。没有人工签收时如实记录待签收。FlashHead Lite原512、25fps、BF16 CPU层卸载已做过实际双页推理，不能仅因显卡余量小而宣称无法运行。

## 路径与连接

| 内容 | 位置 |
| --- | --- |
| 本地源码 | `/Users/Apple/Documents/New project/zhike-mooc-manim-20261125` |
| 本地运行资料 | `/Users/Apple/Documents/New project/outputs/zhike-product-upgrade-20261125/mooc-run` |
| 本地状态报告 | `/Users/Apple/Documents/New project/outputs/zhike-product-upgrade-20261125/function-report/index.html` |
| 学校项目 | `/root/fh2/smartcourse` |
| 运行根目录 | `/root/fh2/smartcourse/reports/mooc-20261125` |
| 候选后端源码 | `source/backend/smartcourse`，当前r150，执行器r147 |
| 候选应用数据 | `app-data/state.json` |
| 第一讲Task | `artifacts/tasks/task_42c6a77deb47` |
| 当前DeepPresenter | `s1/deeppresenter-native/runs/ecfebdf6f5bf`，相对于该Task |
| 共同教学记录 | `s1/mooc/joint-plan.json`与`joint-override.json` |
| 当前课件状态 | `ppt-comparison-20261128/native/execution-status.json` |
| DeepPresenter配置 | `/root/fh2/smartcourse/config/mooc-native-20261125.yaml` |
| 原DeepPresenter权重 | `/root/fh2/smartcourse/models/deeppresenter-9b-gguf/DeepPresenter-9B-GGUF-Q4_K_M.gguf` |
| SSH | `root@10.70.29.46:30005` |
| 现有SSH socket | `/Users/Apple/.ssh/zhike-mooc-full-20261128.sock` |
| 学校页面 | `http://10.70.29.46:20005/#/mooc`，仍为旧生产版本 |
| 正式课程 | `mooc_d16f2bb498f04238` |

启动正常主执行器前，载入`campus-app.env`和`mooc-native-20261125.env`，使用候选`PYTHONPATH`，并将`SMARTCOURSE_DATA_ROOT`、`SMARTCOURSE_ARTIFACT_ROOT`和`SMARTCOURSE_WORKSPACE_ROOT`指向本次候选目录。所有TMP变量和缓存继续使用持久化目录。不要打印私有执行账号或环境中的认证值。

## 原详细文档与历史

- [完整持续工作与恢复记录](MOOC_IMPLEMENTATION_RECOVERY_20261125.md)：历次实际失败、修改与运行资料，旧进程均以本当前文档为准。
- [原PDF要求对应](MOOC_REQUIREMENT_TRACE_20261125.md)：七项原功能、Q01–Q21和实际通过条件。
- [第一讲完整验收](FIRST_LECTURE_EXECUTION_20261126.md)：首讲八项、数值要求、真实修改和完整交付。
- [r149历史整理前全文](history/MOOC_HANDOFF_BEFORE_R149_HISTORY_CLEANUP_20261128.md)：保留历次实际修改和旧进程记录。
- [本次整理前的全部交接原文](history/MOOC_HANDOFF_BEFORE_CURRENT_CLEANUP_R120_20261128.md)：保留原文，仅作历史，不执行其中旧恢复命令。
- 原始文件：`/Users/Apple/Downloads/智课工坊改进-1125.pdf`。

不运行旧r95–r100恢复器、不恢复已拒绝的Qwen课件、不运行旧硬件控制器、不将历史运行中的“当前”当作现存进程。继续前读取实际状态和完整命令。
