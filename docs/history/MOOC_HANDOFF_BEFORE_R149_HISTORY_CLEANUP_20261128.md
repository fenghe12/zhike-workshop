# 智课工坊当前交接与执行要求

更新日期：2026-11-28。本文为当前入口，历史开发与失败记录保留在原恢复文档。本文不表示课程已经完成。

## 当前执行：120909／r147，完成十页初稿后统一审阅实际PPTX

- 当前执行器120909，`continue_deeppresenter_complete_draft.py`，日志`r147-deeppresenter-complete-draft.log`，工作区仍为`runs/ecfebdf6f5bf`。原118849已退出，全部真实历史与文件保留；研究、设计、生成辅助仍是原DeepPresenter-9B，不更换权重或项目。
- 当前任务指令先完成剩余2–10页初稿，原第1页保留，再检查全部实际导出页并修订真实问题，不能把草稿称为通过。目录和逐页完整资料、U02／U06实际数学候选预览及同一数字7数据图均已提供，不生成机器人动作。
- r145工具已在当前MCP加载：每页先由官方转换器导出真正PPTX，再用已有backend环境渲染1920图像并读取实际文字与图片位置，审阅不再只看HTML。同一独立审阅权重使用低随机性配置（实际验证temperature 0.1、presence 0、关闭思考），可选美化建议单列，不把无依据偏好当原规格。
- r133完整代码读取围栏及16000字符传输继续有效。r142备注仅更新已有备注包部件；其余原始条目直接比较保留。r143渲染保留全部项目字体，r144转换器将原DOM中的独立emoji图标保存为PNG；真实PPTX已打开确认两个图标显示、其他文字仍可编辑。单页草稿仍未批准。
- 当前父执行器启动时已导入新的备注函数；完整PPTX渲染已改用已有backend解释器，避免native环境缺少pymupdf的问题，不新建环境。
- 当前硬件控制器120997／r148，实际独立审阅服务121003，状态`formal-eight/first-lecture/vision-gpu-runtime/r148-native/state.json`。仅原图像编码使用B1，细节下限2048，权重／Q8／65536上下文／线程保持。PPT结束自动恢复CPU，必须读取实际状态和PID，不能使用旧控制脚本。
- r146临时CPU暂停已经实际自动恢复：`resumeRequired=false`，旧118850已随旧父进程退出；不再向该旧PID发信号。当前没有该暂停遗留。
- 90022仍暂停；生产8659、平台、SSH、代理保持。正式首讲PPTX仍未完成，完整功能0/8、完整课程0/8讲。当前原始资料和Root素材／审阅说明元数据直接比较均保留。

### 当前初稿进度

r147已在2026-11-28 21:05:30 UTC写出全部10页HTML初稿。第2、6页保留实际数学候选图和正确视口标记。初稿第7页的裸文字格式已经由DeepPresenter实际修订，正在审阅真实PPTX。独立只读快照r149经官方转换器逐页检查：第1、2、3、7、9、10页能够导出并渲染；第4、5、6、8页因裸文字或手工列表符号不能转换。Codex逐项对照原始完整单元发现第8、9、10页内容错位，第8页缺少120平方米、4间、预测540万元与参考550万元的原定比较，第10页仅有结束语。所有初稿和真实失败保存于`draft-only/r149-complete-actual-deeppresenter-draft`，没有修改模型页面，没有批准正式课件。完整功能和完整课程仍各为0/8。

### 已结束的r146 CPU排程历史

r146守护进程120785只暂停了自有DeepPresenter模型子进程118850，以优先完成真实PPTX审阅候选120538；父执行器118849不变。最长420秒，结果出现或候选结束后自动SIGCONT恢复同一模型。状态`formal-eight/r146-sequential-cpu-review.json`的`resumeRequired`为准；不能在模型仍暂停时结束工作。严禁按历史PID发送信号，先核对实际PID、PPID和完整命令。

### r141–r145实际PPTX导出与新审阅候选

- 官方DeepPresenter转换器已将模型真实页面导出为单页草稿。r141实际PPTX中两个emoji消失，虽HTML正常；r144已在转换器内将原DOM的独立emoji截取为实际图像，保留其余文本编辑能力。Codex已打开真实PPTX的1920渲染，三个图片均存在，两个符号显示。当前单页可编辑草稿在本地`outputs/zhike-product-upgrade-20261125/deeppresenter-first-page-draft/r144/DeepPresenter-L01-page01-DRAFT.pptx`，仅1页，未验收，不是正式首讲。
- r142备注写入改为只替换已有备注包部件，其余全部原页面、关系和媒体逐字节保留。实际原逐句讲稿已回读一致。r143真实PPTX渲染优先保留原字体配置中的全部目录，避免丢失新符号字体。PPTX渲染使用已有backend环境；native环境没有pymupdf，不新建环境。
- **当前118849父执行器早已导入旧备注函数，且旧后处理在native环境渲染会缺少pymupdf。** 正式10页生成后，若仅在这些后处理失败，应使用已有backend执行最新备注、结构、实际PPTX渲染和绑定恢复；不能因此重新生成整套已通过页面，也不能把该失败当完整通过。
- r145新审阅工具仍为候选，尚未载入当前MCP。候选120538对真实模型草稿执行官方PPTX导出、backend的1920渲染，并读取实际PPTX文字／图片对象，使用同一审阅模型的低随机性配置，把可选美化建议单列，避免原审阅把“数字图标令新生畏难”等无依据说法当作硬性要求。当前backend的gateway支持该可选审阅配置，主MCP旧对象不受影响；原始批注全保留，不直接批准页。候选目录`r145-actual-export-review-check`。

### r136–r139当前审阅状态

- 只读模型范围核对已实际返回：步行姿态要求为`unsupported_or_conflicting`，页内脚注为`optional_preference`。原始模型输出在`r136-actual-requirement-scope-verification/actual-result.json`，已作为独立的范围说明提供，未删除任何旧评语，也未批准页面；真实学习到任务的连接仍需修改。
- Codex已打开run-0020实际图：两个案例图标均可见；当前箭头仍在右侧框内指向右方，没有连接回左侧任务。该实际观察及原描述的空间方向已记录`formal-eight/r139-actual-run0020-observation.json`，只针对该版本图像。
- 图像审阅服务的旧细节量低于其启动提示建议；已在空闲边界让r135正常恢复原CPU配置，再启动r138控制器。当前控制器119586、实际审阅119592，状态`vision-gpu-runtime/r138-native/state.json`，实际命令包含`--image-min-tokens 2048`。PPT作者118849未重启，审阅文字权重、Q8精度、65536上下文和线程保持，只有图像细节下限提高；是否减少误读以实际新结果为准。
- r135及此前控制器均已结束，不再以旧PID为当前。媒体前确认当前r138恢复CPU。当前仍仅第一页在修订，正式PPTX和完整八项均未完成。

### r140可用数字素材

`assets/manim-previews/digit7-input.png`已从实际U02 Manim程序中的同一8×8矩阵导出，黑0／白255，放大仅用最近邻；回读像素与程序矩阵逐项相同。它是已有教学数值的图像格式转换，不是新模型生成的手写样本，也不是PPT布局。来源记录`formal-eight/r140-existing-math-digit-asset.json`和同名`.source.json`保留，已加入当前可用素材列表。不能当作MNIST真实样本或正式动画通过。

### r131最新实际图像

Codex已打开正式Native `page-001/runs/run-0016`图片。与字体重载前run-0015的HTML直接比较相同，但数字输入和房屋符号已经显示，机器人SVG也正常，确认长期浏览器字体缓存问题已实际解决。完整课件尚未完成；关系箭头未连接回任务框、主文字较小仍待最新独立审阅与DeepPresenter修订。记录`formal-eight/r131-native-font-renderer-observation.json`。不能把字体修复记为整页或八项功能通过。

### 已保留的实际修改与失败

- r120调整采样和输出上限没有解决此前循环SVG：8192 tokens里同一片段重复10次，edit_block原文不匹配，原页面没改。原记录`formal-eight/r123-actual-repeated-svg-after-decoding.json`保持失败。采样temperature 0.7、top_p 0.8、presence_penalty 1.5及Design预算8192仍保持；模型上下文32768，整理触发24576。
- 研究实际完整读取63KB原稿，原Research和所有Design历史均保留。当前Design对10页、109句、48项论述、27个对象及原数值的要求保持，不由Codex手工编写PPT布局。U02、U06实际Manim候选关键帧作为未批准的排版素材提供；不能算正式动画。
- r128已修正官方html2pptx转换器对SVG类名的类型处理：SVGAnimatedString读取为实际class属性后再进行字符串检查。旧源码完整保存在`runtime-versions/before-r128`；本地原文与修改版在`mooc-run/vendor-patches/r128`。实际旧模型SVG页面复测不再出现类型错误，但仍有真实内容出界，未计通过，边距标准未改。该JS由每次转换新进程读取，不需另外重启模型。

### r125–r127实际补充

- 当前原输入和静态素材记录均保留。r125只在本次native工作区的审阅上下文中增加原始完整历史意见和范围说明：P1的concepts为空，分类／回归的实际讲解在P5／P6，整讲目标没有删除。原始字段直接比较保持一致，正式joint-plan未修改。记录`formal-eight/r125-actual-review-scope-context.json`。
- 字体实查发现机器人、数字输入和房屋三个字符在已安装字体中均不存在。已从Google Noto Emoji官方2D字体目录取得NotoColorEmoji.ttf及SIL OFL 1.1许可，放入既有字体配置涵盖的持久化`/root/fh2/smartcourse/data/fonts/noto-emoji`；实际cmap三项均存在，fc-cache及fc-match通过，没有修改PPT源代码或生成模型。记录`formal-eight/r126-actual-emoji-font-support.json`。
- Codex已打开`font-glyph-check-r126/actual-browser.png`：DeepPresenter已使用实际机器人SVG图标，两个案例符号在新浏览器渲染中也正常显示；关系连线仍缺少。这是新浏览器实际渲染检查，不是正式Native页面通过或完整PPT验收。r127将新旧观察范围分开保留，原课程字段不改。
- 当前MCP可能仍在返回字体更新前开始的审阅。应以实际最新Native图片为准；必要时重新检查，不能把新字体存在等同于整页通过。第一页预览下方边距此前出现0.33／0.43／0.48英寸的真实转换错误，均由DeepPresenter继续修订，最低0.5英寸没有降低。

## 用户已经确认的要求

- 课件仅使用官方DeepPresenter，研究、设计和生成辅助均为DeepPresenter-9B。不能用Qwen或其他模型生成PPT，不能由当前Codex手工编写固定课件布局替代。旧Qwen课件已移出正式Task，保存在学校`rejected-ppt-generations/20261128-r108-qwen-rejected`，禁止复用。
- Manim只制作适合数学解释的动画，例如向量、数值变化、公式和函数。机器人步行只作为静态课程案例；不制作机器人或人物动作动画。第一讲U02、U06为数学动画，其他八单元为静态课件。
- 原八讲范围保持，每讲真实音频和视频各840–960秒。先完成第一讲，再继续其余七讲；首讲完成不等于整课完成。
- 禁止修改理想飞连、Clash及其代理，包括系统HTTP／HTTPS代理。当前校园连接可用，不再进行网络修改。
- 所有环境、缓存、临时文件、日志、模型、数据和恢复资料使用确认的持久化目录。学校项目位于`/root/fh2`持久化ext4挂载。不能终止平台主命令、管理Bash或SSH，不操作归属不明的GPU进程；同时只使用当前唯一可见B1卡。
- 不计算或输出文件校验摘要，不打印、复制到交付物或传播认证信息。

可用静态素材：当前工作区`assets/lucide-reference/bot.svg`，从Lucide官方原文件取得，`LICENSE`和`source.json`同目录保留。它仅是可选的已有静态素材，当前尚未由DeepPresenter插入课件，不能计作页面修复。

## 八项功能的实际状态

| 项目 | 当前已有部分 | 尚未完成 |
| --- | --- | --- |
| F01 整课规划 | 八讲目录、79份材料、1609页定位目录 | 八讲实际前置内容、目标覆盖及跨讲验收 |
| F02 课件 | 官方DeepPresenter入口；实际第一页及修订、失败与审阅记录 | 全部10页、正式PPTX与全页检查 |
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

独立文字审阅90022仍以SIGSTOP暂停，已完成P1–P4，P5请求曾已发出；不得重复启动。PPT生成并实际检查后，先确认r148硬件控制器已经恢复CPU，再核对90022的PID、PPID和完整命令，使用SIGCONT继续全部单元。结果为`s1/mooc/mathematical-scope-reviewed-plan.json`，应核对`teachingChanged`和具体修改后再与当前课程输入协调，不能直接忽略或覆盖。

## 继续执行的顺序

1. 读取当前120909的实际状态、日志、工作区和最新审阅。继续DeepPresenter修订，实际生成全部10页及正式PPTX，不重复启动同一任务，不切换生成模型。
2. 打开实际导出的全部页面，核对全部原始语句、条件、图形与来源。U02、U06的实际动画图像区域须与最终PPT图像位置匹配。保留真实失败，不自行清空问题或更改通过条件。
3. 等待r148控制器恢复CPU；继续原90022文字审阅，核对是否改变实际教学内容。如有真实修改，按当前来源和新版内容进行必要课件修改与复查。
4. 在确认没有其他主执行器之后，使用`execute_first_lecture.py`继续正常应用流程：数学作者程序、独立实际画面检查、真实配音、逐句ASR与时长、真实配音时间重渲染、既定FlashHead、字幕、最终成片及完整测量。不能仅启动后结束任务。当前r148只管理PPT阶段；主流程S1的实际数学画面审阅可使用已验证的同权重图像编码GPU方案，但须依据当时真实PID与资源互斥管理，并在S3语音或数字人之前释放该编码占用，不能直接运行旧控制脚本。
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
| 候选后端源码 | `source/backend/smartcourse`，当前r145，执行器r147 |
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
- [本次整理前的全部交接原文](history/MOOC_HANDOFF_BEFORE_CURRENT_CLEANUP_R120_20261128.md)：保留原文，仅作历史，不执行其中旧恢复命令。
- 原始文件：`/Users/Apple/Downloads/智课工坊改进-1125.pdf`。

不运行旧r95–r100恢复器、不恢复已拒绝的Qwen课件、不运行旧硬件控制器、不将历史运行中的“当前”当作现存进程。继续前读取实际状态和完整命令。
