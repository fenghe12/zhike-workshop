# 智课工坊当前交接与执行要求

更新日期：2026-11-28（America/Chicago）。完整功能0/8、完整课程0/8讲；当前没有正式首讲交付。下文开头记录最新更正；旧恢复命令只能作为历史。

最新候选测试、真实PPTX、当前进程与下一步见 [课件候选比较当前交接](PPT_GENERATOR_COMPARISON_CURRENT_20261128.md)。

## 用户最新任务：测试全部候选并使用苏统华教学模板

用户已明确授权测试huashu-design、dom-to-pptx、guizang-ppt-skill、codex-ppt-skill、官方新版PPTAgent Skill、Presenton、presentation-ai和Paper2Slides；awesome-ai-ppt按索引记录。该新要求覆盖此前仅限DeepPresenter项目的限制。由当前Codex直接承担Skill作者与看图工作，不再等待外部模型API后才开始。本地9B课件任务继续保持停止。

当前对比工作区为`outputs/ppt-generator-comparison-20261128`，8个生成方案及索引的真实最新源码均已下载并解压。共同功能样例采用原第一讲第1、7、8页，先实际测试正文、图示、选择题、数值条件、可编辑性及修改导出，再生成完整10页首讲。全部旧课堂要求和最终八讲目标仍保留。

实际苏统华教学模板已找到：`/Users/Apple/Downloads/1.3人工智能系统全栈架构.pptx`，16页，16:9，原PPT封面署名苏统华，已在学校既有LibreOffice实际渲染全部16页。`PPT版本-1/ch1 人工智能概述-英文.pptx`另有38页、约180MB的真实原件。小型同名副本无法用zipfile读取，不能作为已经检查通过的模板。模板、原输入、下载状态及当前执行状态均保存于新对比目录。

本机`soffice`只是指向缺失LibreOffice.app的旧启动器，不能以which存在当作渲染可用。使用学校现有完整字体与LibreOffice运行环境，不重新搭建课件模型环境。学校目录`/root/fh2/smartcourse/reports/ppt-generator-comparison-20261128`。新仓库下载使用codeload，不修改Clash或任何系统代理。Git既有配置指向未运行的7890，GitHub API返回403；均未修改设置。

## 前次更正：停止本地小模型课件生成

- 用户连续拒绝当前P7的画面和持续两天的处理方式。用户指定的是DeepPresenter项目，助手此前把这个要求额外解释为所有生成角色必须使用本地DeepPresenter-9B，这项解释已撤销。不得再把自定义集成称为完整复现官方默认效果。
- 已核对PID、PPID和完整命令，只向自有作者执行器126853发送SIGINT。126853、126854、126939、126941均已实际退出；原生产服务及其他任务未处理。全部原稿、历史、草稿和失败记录保留，不能恢复旧9B继续脚本。
- 当前P7 run-0013只放大了黑色房屋图标，单位仍然异常换行，左侧面板与标题区域相接。Root实际打开了导出PNG，仍未通过。run-0010、0012对应用户明确拒绝的旧截图，同样不通过。
- 官方v1.1.38确实有Design生成HTML/CSS并转换为PPTX的流程。官方示例的研究模型为Claude、设计模型为Gemini、长上下文模型为GLM；本地9B Q4配置与该示例不同。不得把格式事实用作低质量画面的理由。
- 保留官方DeepPresenter项目，不使用Qwen直接生成PPT，不采用其他课件项目替代。后续采用可用的模型API配置；缺少配置时明确等待输入，不再次启动本地小模型。
- 当前环境只检查到一个Kimi API环境变量，其官方models接口返回401。项目未找到可用的Gemini、Claude或OpenAI API配置。已向用户请求现有可用模型接口的配置文件路径，或服务地址、模型名及API Key所在文件路径；不得输出凭据。
- 已移除源码中“所有DeepPresenter生成角色必须等于DeepPresenter-9B”的错误限制，保留Qwen生成禁令。API模式下不会创建本地模型进程。相关12项软件检查通过，不能折算任何PPT或课程验收。
- 原完整文字与来源审阅仍然有效：10单元、109句、48项论述、27个视觉对象、11个数学动作，内容未变。Manim仍只做U02与U06的数学内容。
- 最新停止记录：学校`formal-eight/r160-stopped-after-user-model-feedback.json`。本地API准备说明：`outputs/zhike-product-upgrade-20261125/mooc-run/deeppresenter-api-required-20261128.json`。

## 已停止的r160运行，仅作历史定位

- 课件执行器 **126853**，`continue_deeppresenter_consistent_review_r160.py`，日志`r160-deeppresenter-consistent-review.log`。作者模型 **126854／17815**，原DeepPresenter-9B GGUF、CPU、32768上下文、16线程、RAM提示缓存0，由正常managed_model创建和回收。
- 当前MCP **126939**，实际运行已安装r160来源意见一致性校验。当前Task为`task_42c6a77deb47`，Native工作区仍为`s1/deeppresenter-native/runs/ecfebdf6f5bf/workspace`。
- 独立审阅服务 **126294／17813**，原Qwen3.6-35B-A3B Q8，纯CPU，65536上下文、图像下限2048、逻辑批量2048、物理批量512、RAM提示缓存0。它只审阅，不生成PPT。实际日志`formal-eight/first-lecture/vision-gpu-runtime/r158-native/cpu-restored.log`。
- 原125020在实际图像编码时CUDA显存不足而退出，125266已经自动恢复上述CPU服务，`clientsResumeRequired=false`；该控制器已经结束。不要恢复旧GPU控制脚本或处理未知GPU进程。当前作者和MCP均已继续，没有上次资源切换的暂停遗留。
- 当前没有独立GPU审阅控制器。CPU审阅已实际完成图像编码并返回模型结果，继续沿用当前请求，不为了优化重新建立环境。
- 原124669、124690、125265、125267及其旧MCP均已结束。原90022和后续124999文字执行器已完成／结束；旧排程125000已经继续过原客户端后结束。不得按历史PID重启或继续旧任务。

## 完整原稿审阅已经完成

`formal-eight/r104-mathematical-scope-review.json`为`reviewed`、`teachingChanged=false`。已实际比较当前`joint-plan.json`、`mathematical-scope-reviewed-plan.json`和Native输入joint-plan，完整JSON完全相同。全部10单元原稿与来源检查完成；第5单元无效“No correction needed as ...”被新校验拒绝后，确实进行了新的独立判断与来源复核，未手动清空问题。第8单元来源复核确认原conditions字段已有教学假设，不修改原稿。

原稿仍是10单元、109句、48项论述、27个视觉对象、11个数学动作。Manim仅U02／U06，其他8单元静态。该结论只适用于文字和计划，不能折算实际PPT、动画、声音或成片通过。

## 当前P7真实结果与r160修改

- DeepPresenter已经恢复原B选项`['Large','3']`、原C标量价格500万元，加入真实Lucide房屋图与A浅绿色高亮。正文画布已由DeepPresenter修正为实际1280×720，官方转换器成功导出PPTX。
- 真正P7 PPTX在`native-inspections/page-007/runs/run-0010/actual-slide.pptx`，真实1920渲染已由Root打开，本地在`outputs/zhike-product-upgrade-20261125/deeppresenter-page-review/r158-page07`。房屋图实际36×36px，偏小；当前仍仅单页草稿，未批准。
- 旧独立VLM错误要求把原C干扰项改成向量、声称实际A没有高亮，并把普通房屋图标当成原题未要求的照片。后续来源复核的解释已经确认A和C满足，但verdict仍写actual_defect，属于实际格式／标签矛盾。原输出全部保留在run-0010，没有按它改题或手动清空意见。
- r160让复核先解释实际事实再给出判断，检查同一对象不能同时“已满足”和“实际缺陷”；矛盾结果保留为草稿并重新独立判断，最多3次。禁止把已给定的标量干扰项改为向量，禁止凭空增加照片风格要求；真实不清楚或太小的图形仍保留问题。对象说明仍完整提供，避免重复扁平意见增加推理负担。
- 当前执行器使用新的当前原生Design系统与任务，不重放旧Design对话；真实已完成Research复用，所有旧消息和文件保留。明确顺序模式，不分派子任务；实际13个工具清单与当前系统在`recovery-r160/actual-current-design-tools.json`。旧Design-config文件不能当实时工具清单。
- 新任务先检查当前P7，再推进其他9页，不重建已能转换的global.css；每页写入前强制完整读取原单元MD到fullyRead=true，按实际字符区间与当前文件版本校验。
- 受保护原输入、目录、单元MD／JSON保持原文，Root说明与可用素材单列`course-review-annotations.json`。已实际逐字节确认原课程输入及5／7／9单元没有Root追加内容。当前P7观察已更新为run-0010真实版本，仅事实说明、不是批准。
- r159只增强官方JS转换器的实际body尺寸与默认边距诊断、文本运行兼容说明，未修改PPT HTML或降低检查阈值；备份在`runtime-versions/before-r159`，本地修改版在`mooc-run/vendor-patches/r159`。
- r160前页面和旧评语位于`Native/before-r160-consistent-source-review`；更早快照仍保留，不能恢复被拒绝的Qwen课件或旧机器人动画。

## 其余页面已知问题

已有10页DeepPresenter HTML。P1关系箭头方向与目标未连通；P3缺x、真实标签7及监督关系；P5缺原手写样本与类别3图示。P4／5／6仍须检查真实转换格式及原对象。

P8必须恢复120平方米、4间、预测540万元、参考550万元、差10万元及教学假设；P9是类别与数量比较、500／501.5万元差1.5万元、4999900元=499.99万元和原问答；P10是完整概念总结，不能用谢谢观看替代。所有页以最新实际文件和完整单元为准，不按旧截图或文件数量认定通过。

## 用户已经确认的要求

- PPT只用官方DeepPresenter项目，不再限制为本地9B模型。不得恢复Qwen直接生成PPT、固定课件版式或PPTAgent Skill替代。官方固定版本为[v1.1.38](https://github.com/icip-cas/PPTAgent/tree/v1.1.38)。旧r108 Qwen产物位于学校`rejected-ppt-generations/20261128-r108-qwen-rejected`，禁止复用。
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
- 124999结果为`s1/mooc/mathematical-scope-reviewed-plan.json`。完整原稿审阅已经完成且`teachingChanged=false`，不重复运行。不得忽略真实修改，也不得仅因元数据不同就重新生成整课。

## 继续顺序

1. 等待用户提供可用模型接口的配置位置，完成认证与图像输入检查后，使用官方DeepPresenter生成。126853及其子进程已经退出，禁止恢复旧9B任务或把旧草稿作为正式课件。检查真实PPTX及全部页面，不手动清除问题。
2. 打开最终实际导出的全部10页，核对原讲稿、对象、条件、数值、来源和全部视觉内容。U02／U06最终图像位置与实际Manim区域一致，必须保存真实绑定。
3. 原稿审阅已完成且内容未变，不重复执行。当前审阅已为CPU；确认作者managed_model已退出且17815无遗留服务，再启动`execute_first_lecture.py`。原旧r149／r153／r154控制脚本均不能重启。
4. 正常主流程完成数学程序与全部实际画面审阅、真实配音、独立ASR及14–16分钟时长、真实词句时间重渲染、原FlashHead、字幕、最终视频和全部测量。旧PPT控制器均不得恢复；后续阶段按实际资源使用情况顺序执行。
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
| 候选源码 | `source/backend/smartcourse`，当前r160 |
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
- [r160当前整理前全部交接](history/MOOC_HANDOFF_BEFORE_R160_CURRENT_CLEANUP_20261128.md)
- [r155整理前完整交接](history/MOOC_HANDOFF_BEFORE_R155_PROTOCOL_CONTINUATION_20261128.md)
- [r149整理前完整交接](history/MOOC_HANDOFF_BEFORE_R149_HISTORY_CLEANUP_20261128.md)
- 原文件：`/Users/Apple/Downloads/智课工坊改进-1125.pdf`。

历史文件中的“当前”与旧PID不能当作现存状态；任何信号或恢复动作前都先核对真实PID、PPID和完整命令。
