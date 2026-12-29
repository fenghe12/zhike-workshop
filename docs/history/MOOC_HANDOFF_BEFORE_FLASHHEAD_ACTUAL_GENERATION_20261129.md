# 智课工坊当前交接与执行要求

## 最新主线执行要求（2026-11-29，优先于下方历史要求）

新增真实业务操作：F06独立验收版本 `task_c276c72e00d0` 将首句“欢迎来到”改为“欢迎进入”，实际仅1次TTS，新全文893.20秒。Root直接检查108句WAV/timing及9页WAV/raw-ASR的字节和mtime保持，完整PCM除新首句外与父版尾部完全相同，新109字幕及全局PCM页偏移正确。仅语音修改/复用分项通过，完整四类F06、头像复用及Q21未通过；主线仍选v5/892.96秒。实际S3入口已消费v5且不重录；实际S5入口明确拒绝缺失的10个头像与最终未选数学，无成片生成。全局30fps帧数26789是由真实PCM推导的生成预算，不能当最终视频实测。

当前实产物更新：第一讲唯一媒体选择已设为 `runtime/zh-CN/s3_output-classroom-v5-candidate`，24kHz、21,431,040帧、892.96秒，109句及109条SRT已获root独立语音分项检查；保留原字面ASR和显式受限发音比较规则。监督记录为 `reports/supervision-20261129/media-precheck/root-v5-actual-independent-audit.json` 与 `root-v5-independent-symbol-order.json`。旧756.74秒、v2/v3/v4版本不选用。数学最终仍需按v5词时与最终字体背景重新渲染及复查；U06 r7真实28帧中的价格数轴与不遮字强调已获root画面分项通过。U07字体微调实际20个可编辑run已由01独立检查通过，其余9页在实际修改和复核。数字人可见GPU仅余2000MiB，原模型+VAE的BF16张量下界3711.811MiB，实际峰值未测，已请求可用GPU窗口或明确占用归属；不处理未知进程。其他CPU工作持续，课程和Q21仍未通过。

用户后续补充：所有规划、生成、修订与审阅中的agent能力均可由当前Codex实际承担。作者与独立审阅分别执行，不能用作者自评分替代。PPT内容保留，只做轻量样式调整：英文Times New Roman，中文宋体或思源宋体，数学衬线字体；保留页面结构和蓝色主色，减少卡通装饰。新的AGENTS.md禁止静默降级、假成功、吞错误以及为成功新增轮数上限；已授权的临时课件和模型替代须显式记录、可禁用。

用户最新明确：截图认可的蓝色课件可先作为临时方案，其他功能同时继续。本地小模型反复未达预期时，当前Codex以实际API/agent输出替代其能力，不能让主线持续等待小模型。本次本地9B在U01连续出现素材路径错误及整页PIL绘图偏离，尚无正式PPTX通过；该任务已按完整进程身份检查后停止，失败原文和产物保留。

- 当前PPT采用已独立复核的第一讲10页蓝色图解版，明确标注 `user-approved-temporary-deck`，不标为官方9B生成。109句原讲稿保持。U02/U06以真实整页1920×1080图片对象绑定数学视口，仅数学对象区域变化，其他背景与现实人物/机器人静态。
- 当前Codex真实角色请求与响应按实保存，不能伪装外部API、9B调用或完整官方复现。后续课件设计可以参考SlideGen（arXiv:2512.04529v3）的内容、图像公式匹配、版式与整套复查数据流。
- 数学执行方继续U02/U06完整源码、1080p/30fps视频及多状态独立审阅。媒体执行方并行处理当前正式109句真实配音、实际ASR、词级对齐和SRT，之后按实测时间重新渲染数学动画。
- 临时课件通过范围、完整媒体检查及最终课程交付分别记录。完整功能与完整讲次仍为0/8，人工teacherAcceptance/Q21保持未执行。所有资源限制与真实检查标准继续执行。

## 前一条正式验收要求（已由上方最新执行要求调整模型与临时课件安排）

用户要求监督方逐项检查真实产物，未完成或未通过时持续要求执行方修订。正式目标为课程 `mooc_d16f2bb498f04238` 的全部8讲，每讲840–960秒；优先任务 `task_42c6a77deb47` 第一讲10单元、109句。

- 正式PPT研究、设计与生成辅助均使用官方 `official-deeppresenter-agentloop` 的 DeepPresenter-9B；此前候选课件不计入正式收货。用户认可的蓝框教学风格作为设计参考。
- 已实际检查 `/root/fh2` 可写ext4挂载。执行器129577、CPU作者服务129578正在工作；17815健康检查正常，三个角色配置均为DeepPresenter-9B。状态位于 `/root/fh2/smartcourse/reports/supervision-20261129/formal-ppt-execution-status.json`。进程编号仅记录本次检查结果，后续操作必须重新确认身份。
- 第一关尚未通过：正式 `s1/generated.pptx` 当前缺失，尚无正式十页1920×1080逐页画面检查与两个数学视口验收。
- 全单元文字复核已核对：原90022已退出，后续124999完成；当前joint-plan与已复核版本相同，run-028覆盖48项论述、109句与10单元，问题和不确定项均为0。仅此文字检查项通过。检查记录为 `/root/fh2/smartcourse/reports/supervision-20261129/text-review-live-check.json`。
- Manim仅用于L01-U02、L01-U06。实际音频对齐、1080p/30fps动画、最终关键帧绑定与多时刻独立画面复核仍待通过。
- 正式整讲音频、词级对齐、字幕、FlashHead数字人与最终MP4尚未生成；后续严格检查实际时长、逐句语音、数字顺序、十个预选同步点、唇形与SyncNet。
- `/Users/Apple/Downloads/智课工坊改进-1125.pdf` 当前缺失。已读取项目保存的同标题10页副本 `outputs/zhike-product-upgrade-20261125/function-report/source-requirements.pdf`，并在学校ext4目录渲染全部页面；不能据此声称与缺失文件字节相同。
- 保留生产8659、平台主命令、SSH及归属不明进程。禁止修改VPN、飞连、Clash、代理、DNS；所有正式运行环境、日志、缓存与临时目录使用 `/root/fh2`。人工teacherAcceptance/Q21仍为未执行。

完整功能0/8，完整课程0/8讲。先完成第一讲三关及全部既定验收，再推进L02–L08和整课交付。旧比较结果和审查原文保留，不修改其历史结论。

## 用户认可的视觉方向（2026-11-29）

用户指向原codex-ppt机器人导入图及Paper2Slides输出预测图，原话“这几个效果挺好的”。已按该方向完成第一讲10页图片课件，实际PPTX十页独立复核通过；第二张中的y→f错误箭头已使用实际图片编辑工具删除。页面使用同一蓝框、浅色板、大字与插图风格，原题、条件、金额单位和109句原备注均保留。

- 最新图解版：`/Users/Apple/Documents/New project/outputs/ppt-generator-comparison-20261128/results/codex-ppt/first-lecture-user-style/first-lecture-user-style.pptx`
- 实际PPTX渲染PDF：`/Users/Apple/Documents/New project/outputs/ppt-generator-comparison-20261128/results/codex-ppt/first-lecture-user-style/first-lecture-user-style.pdf`
- 真实十页渲染：`/Users/Apple/Documents/New project/outputs/ppt-generator-comparison-20261128/results/codex-ppt/first-lecture-user-style/actual-pptx-pages`
- 原生任务、派发与实际工具来源：`/Users/Apple/Documents/New project/outputs/ppt-generator-comparison-20261128/results/codex-ppt/first-lecture-user-style/slide_jobs.json`
- 原生组装及讲稿逐字检查：`/Users/Apple/Documents/New project/outputs/ppt-generator-comparison-20261128/results/codex-ppt/first-lecture-user-style/native-complete-check.json`

图片版正文不能逐项编辑。原221文本框可编辑版并存。此次用户明确确认的是视觉方向，完整音视频及八项产品验收尚未完成，线上默认引擎保持原样。


更新日期：2026-11-29（America/Chicago）。完整功能0/8，完整课程0/8讲。静态课件候选已经完成，不能折算完整成片通过。

## 当前用户要求与实际状态

此前已完成八个课件项目的比较测试。2026-11-29 最新用户指令重新明确：正式课件的 research_agent、design_agent、long_context_model 全部使用 DeepPresenter-9B 官方流程。当前 Codex 仅承担监督、检查与执行协调；其他候选只保留为比较资料。Qwen 仅承担独立审阅。

八个指定项目均已执行实际流程测试；不同项目的页数、输出类型及质量结果单独记录。dom-to-pptx负责转换，与Guizang组合结果共用，不能作为独立生成模型。Paper2Slides完整依赖已修复，原生六页解析、查询、整理、规划和十页PDF生成已经完成。Presenton与presentation-ai均已完整安装前后端并原生生成十页PPTX。部分项目内容或排版检查仍失败，不能写全部质量通过。

完整结果见 [课件候选比较当前交接](PPT_GENERATOR_COMPARISON_CURRENT_20261128.md)。本地可见报告为`/Users/Apple/Documents/New project/outputs/ppt-generator-comparison-20261128/comparison.html`，HTTP预览`http://127.0.0.1:52904/comparison.html`。

## 可审阅的第一讲静态课件

- 10页、221个原生文本框、109句原稿，原单元顺序保持。
- 当前Codex按花叔Design Skill完成三种三页候选，再完成十页候选。生成采用原生export_deck_pptx.mjs → html2pptx.js → PptxGenJS。
- 独立复核者未编写该十页课件，已打开实际PPTX渲染的全部10页，对照原稿、64个像素亮度、原三选项和全部金额；报告decision=pass，缺陷0。
- 1280×720坐标中字幕区y670高50、讲师区x1050/y520宽150高150均没有前景内容占用。
- 完整原讲稿由既有pptx_notes.write_speaker_notes写入单独副本，原始页面、关系与媒体字节保持。
- 课件：`/Users/Apple/Documents/New project/outputs/ppt-generator-comparison-20261128/results/huashu-native-a/full-first-lecture/人工智能入门_第一讲_可编辑课件与完整讲稿.pptx`
- 真实PPTX渲染PDF：`/Users/Apple/Documents/New project/outputs/ppt-generator-comparison-20261128/results/huashu-native-a/full-first-lecture/full-first-lecture-pptx-render.pdf`
- 十页PNG：`/Users/Apple/Documents/New project/outputs/ppt-generator-comparison-20261128/results/huashu-native-a/full-first-lecture/qa/pptx-final`
- 逐句原稿：`/Users/Apple/Documents/New project/outputs/ppt-generator-comparison-20261128/results/huashu-native-a/full-first-lecture/speech/sentences.json`
- 独立复核：`/Users/Apple/Documents/New project/outputs/ppt-generator-comparison-20261128/results/huashu-native-a/full-first-lecture/independent-review-b.json`
- 产物统计与限制：`/Users/Apple/Documents/New project/outputs/ppt-generator-comparison-20261128/results/huashu-native-a/full-first-lecture/candidate-result.json`

当前是静态候选，背景和独立插图为图片对象，正文和数字可编辑；原母版对象未继承。第二页8×8网格代表原256×256图像的64个均匀块，数值匹配原图；网格标签18px（13.5pt），普通标签通常≥24px。未执行真实配音、数字人或成片，没有用户页面确认记录，没有切换线上默认引擎。

## 八项功能的真实完成情况

| 功能 | 当前已有 | 待完成 |
|---|---|---|
| F01 整课规划 | 8讲目录，79份材料、1609页定位目录 | 八讲真实覆盖、实际前置内容与跨讲审查 |
| F02 课件 | 本次10页可编辑静态候选及独立逐页复核；全部指定候选的真实测试文件 | 主流程方案确认、Manim视口正式绑定、课程版本验收 |
| F03 数学动画 | U02/U06作者程序、1080p候选和关键帧 | 独立完整画面审阅、实际音频时间重渲染 |
| F04 逐句讲稿 | 10单元、109句、48项论述、27个对象；课件备注与原稿一致 | 真实配音、动画、成片的逐句对应 |
| F05 同步成片 | 配音、ASR、字幕、FlashHead和SyncNet相关代码 | 840–960秒真实音频和视频、同步测量及唇形验收 |
| F06 修改复用 | 代码与静态文本修改样例 | 四类真实媒体修改、未改页复用、跨讲更新 |
| F07 完整交付 | 静态课件、原稿、来源映射和候选资料 | 首讲与八讲完整音视频交付包及解压检查 |
| F08 统一审阅 | 原文字、来源记录，本次静态课件独立复核 | 全部动画、声音、成片和人工签收 |

完整功能0/8，完整课程0/8讲。八个课件项目已测试与八项产品功能是不同统计，不能混用。

## 数学分工及流程修改

仅U02（同图像素→向量）与U06（数量变化与金额刻度）保留Manim；其余8单元静态，机器人不制作运动动画。原10单元编号、原稿、来源和条件保持。

本地`backend/smartcourse/app/mooc_content.py`的generate_reviewed_content已经采用先生成PPTX、保留数学视口，再执行数学动画和insert_actual_keyframes的顺序。正式课程没有通过本次候选引擎替换默认流程；静态候选不能当作正式MANIM_VIEWPORT绑定已完成。

此前附件曾约定阶段1–3比较后再确认页面与方案。该历史附件在`/Users/Apple/.codex/attachments/36103588-ce89-47dd-ae00-2208d2ebc6e4/已粘贴的文本.txt`。当前执行以2026-11-29最新正式监督要求为准：按照指定DeepPresenter-9B流程逐关检查，未通过则持续要求执行方修订，人工签收保留给用户。

## 本地运行与持久化环境

比较根目录`/Users/Apple/Documents/New project/outputs/ppt-generator-comparison-20261128`。所有依赖、TMP/TEMP/TMPDIR、模型缓存、日志与恢复文件均位于该持久化目录。

- 本机真实LibreOffice：`/Users/Apple/Applications/LibreOffice.app/Contents/MacOS/soffice`，26.8.0.3。比较目录bin/libreoffice使用本机该程序和独立profile，FONTCONFIG_FILE=`runtime/local-office-fontconfig.xml`。不能再按旧记录依赖学校渲染。
- 已有Python3.12与Playwright：`outputs/zhike-product-upgrade-20261125/runtime/pptagent-skill-env/bin/python`；Chrome使用本机已有应用。
- Paper2Slides：`runtime/paper2slides-env`；完整原requirements已安装。
- Presenton：`runtime/presenton-env`，后端24480、前端24481；独立数据在runtime/presenton-full-app。
- presentation-ai：前端24482、私有PostgreSQL24483；数据库与用户仅属于本次本地比较。
- 原生模型请求传输：`host_agent_service_v2.py`，地址记录runtime/host-agent-service-v2.json。真实请求与当前Codex实际回答在runtime/host-agent-requests-v2。它不代表外部API，提供方明确为当前Codex。不得读取或复用OAuth凭据。

学校仍是`/root/fh2/smartcourse`、root@10.70.29.46:30005。其他维护会话已设置30秒SSH心跳，说明在`outputs/zhike-product-upgrade-20261125/ssh-heartbeat-20261129/说明与停止方法.txt`，维护归该会话；本任务不重复设置或停止。此前full socket认证失败只说明旧socket失效，不修改VPN。理想飞连、Clash、系统代理和DNS均不得修改。

原生产、平台主命令、管理Bash、SSH、未知GPU进程均保留；本次本地课件测试没有使用学校GPU。后续学校工作前重新检查实际资源和持久化挂载，不能按历史PID发信号。

## 历史入口

[详细持续工作记录](MOOC_IMPLEMENTATION_RECOVERY_20261125.md) · [原PDF需求对应](MOOC_REQUIREMENT_TRACE_20261125.md) · [首讲验收标准](FIRST_LECTURE_EXECUTION_20261126.md) · [本次更新前交接](history/MOOC_HANDOFF_CURRENT_20261128_BEFORE_NATIVE_WORKFLOW_UPDATE_20261129.md)。
