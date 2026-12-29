# 智课工坊当前交接与执行要求

## 2026-12-03第2／第3项真实测试最新状态

用户已要求实际测试新增修改流程及剩余七点。原两讲与五个修改成片保留；本次正式HTTP请求创建修订task_dbe9b55dd528，只把首句改为“欢迎学习人工智能入门课程。”。同一后台任务已完成S1、S2及真实S3：新句2.40秒，全轨893.20秒，一次新TTS、一次P1实际识别，另108句与9页复用。01已独立读取271文件，检查109备注/讲稿/SRT及原PCM对应，S3文件/关联分项通过，未声称听音或完整成片验收。

新S4人物和新版完整MP4尚未生成。学校原控制socket已消失，心跳重连失败；最后确认API2863458，当前远端进程及八源部署状态尚未读回，禁止据旧PID操作。恢复问题已发用户，待回复。新八源及S5草稿均在本地，原控制恢复后先比较before／前次传输／当前文件和服务身份，再通过正式HTTP继续同一dbe9。已完成的新音频不重复生成，不改VPN、飞连、Clash、代理或DNS。

第3项七点已完成新的全轨波形定位、声谱图和对象ROI逐帧测试。七点指定短语首声及声学不确定范围仍未独立确认，新增严格通过0个；原三点和原失败保留，不填入猜测偏差。人工Q21未签。

完整测试记录：`outputs/zhike-product-upgrade-20261125/function-report/current-item2-item3-tests-20261202.json`。恢复说明：`outputs/zhike-product-upgrade-20261125/F06-new-async-edit-test-20261202/RESTORE_AND_CONTINUE_SAME_HTTP_TASK.md`。后文两讲主片表及2.70GB候选包为测试前交付基线，保持原件；不能作为本次新完整视频的生成记录。

当前范围为《人工智能入门》第一、第二讲，各10页，目标14–16分钟。L03–L08停止制作。当前课程mooc_d16f2bb498f04238；主L01任务task_42c6a77deb47，主L02任务task_4a5fd29a78b0。

## 当前实际产物

交付根目录：`outputs/zhike-product-upgrade-20261125/deliverables/first-two-lectures`。当前使用文件见其中“首先打开这些文件.txt”和“当前两讲及修改版本文件索引.json”。

| 版本 | 当前文件 | 实际视频长度 |
| --- | --- | --- |
| 主L01 | L01/L01-math-v03-glyph-fixed-original-business-output.mp4 | 892.966667秒，26789帧 |
| 主L02 | L02/L02-clarity-two-sentences-complete.mp4 | 932.366667秒，27971帧 |
| 定义L02 | 修改版本/definition-L02-letter-name/complete.mp4 | 940.166667秒，28205帧 |

全部视频1920×1080、30fps。主课件各10页、完整109/123句讲稿备注；当前主L02课件为L02-clarity-two-sentences-course.pptx。五个修改成片覆盖讲稿、布局、参数、两讲共享定义，当前定义L02任务为task_ba853f19b8fa；旧ae/79/7e及其媒体全部保留历史。当前源、正文、PPT、WAV、字幕、词时、人物和数学时间均按同一版本关联。

第二讲原六处识别问题：四句完整原音独立识别通过，另两句保留教学含义后重新配音并识别。定义版另修订一处小写y的读法。实际新短人物及完整成片已生成，当前主L02与定义L02的123句自动语音条件均满足。汇总保留每句真实PCM与识别来源，不属于一次全音轨识别，不代表人工试听；原失败与失败候选不改写。完整来源映射位于`outputs/zhike-product-upgrade-20261125/L02-definition-letter-name-integration-20261202/actual-current-two-main-and-five-edit-final-local-delivery-manifest.json`。

## 当前用户要求与流程

用户已允许当前Codex承担规划、研究、设计、生成辅助及审阅。课件流程不限定DeepPresenter-9B。课件采用已选图解图片组装真实PPTX，使用苏统华教学模板、严肃中文衬线和西文Times风格；正文图解为图片，讲稿备注可编辑。图片实际由内置image_gen生成，工具未暴露精确模型名称。

Manim仅用于四个数学单元L01-U02/U06、L02-U04/U06。当前四单元源码、实际渲染视频和关键帧齐备。布局版轴心及四刻度上移24像素；参数版仅更新特定假设预测500→510、差50→40，独立标签和其他案例保留。

已读取用户提供[SlideGen论文官方v3](https://arxiv.org/html/2512.04529v3)，参照大纲、图表公式对应、布局、整套样式修订与备注的数据流。未执行其官方代码、原生可编辑图形生成或GAD指标，未标记为完整复现。

## 尚未完成的验收

主L01长混排字幕、ŷ字形和三处数学淡入已实际修订。三个原预选点偏差范围上界为0.213396、0.156729、0.101729秒；另外七点的声音起点仍缺少满足严格0.3秒标准的量化记录。实际完整句ASR、波形定位、中文CTC输出保留，不能将其估计值直接标为通过。用户随后已明确要求执行测试；新七点实测已完成，声学短语首声范围仍未确认，保持未通过。

用户允许数字人口形未达原标准时标记为已知限制交付；原失败分数保留。FlashHead Pro提案取消。teacherAcceptance/Q21由用户本人执行，当前未签。完整课程自动验收保持未通过。

四类候选编辑与媒体复用的正常操作检查已完成；新clone精确来源、生命周期、待审引用和未改媒体保留有实际记录。尚未再次提交全新的完整异步编辑生成，不能描述为已测试。

最新完整材料包为outputs/zhike-product-upgrade-20261125/deliverables/两讲与修改版本_20261202_最终收货候选.zip，2695967922字节。3098成员已全部独立解压读取，与实际来源直接字节比较相同；44必需项缺0。七份当前课件、视频、音频、字幕和讲稿及15份源、Vue均完成格式/来源读取，无异常。详细检查位于outputs/zhike-product-upgrade-20261125/delivery-final-current-candidate-inspection-20261202。此前3041项和1437项包保留历史。本次仅材料分项通过，整课与人工签收状态保持。包内状态和交接为打包时快照；打包后材料读取记录在上述独立目录。

## 当前源码、运行与限制

本地项目：`/Users/Apple/Documents/New project/zhike-mooc-manim-20261125`。当前15份共享Python源与学校执行源、冻结副本直接字节相同；冻结索引为`outputs/zhike-product-upgrade-20261125/F06-independent-edits-20261201/source-freeze-cumulative-fifteen-latest-20261202/actual-latest-fifteen-source-index.json`。交付源码位于source-materials/current-app-source-20261202，保留Vue及依赖说明。60文件初次整合与103项单元检查均保留历史，不能代替当前课程验收。

学校源：`/root/fh2/smartcourse/reports/mooc-20261125/source/backend/smartcourse`。当前新API2855743、adapter2842307、前端2842308，独立预览[两讲工作区](http://127.0.0.1:18776/#/mooc)。当前普通账户可读两主任务和五个修改版本，状态generated_pending_review；新定义ba的课件、视频、WAV及全部文字/结构文件已正常读取。准确运行索引为`outputs/zhike-product-upgrade-20261125/api-preview-preparation-20261130/actual-latest-running-preview-integration-20261202.json`。PID为观察记录，任何操作前再次核对PID、PPID和完整命令。

学校SSH已恢复，使用现有有效控制连接。保留原生产8659、100、99、平台主命令、SSH及未知进程。每台机器本项目同时最多使用一张物理GPU；FlashHead Lite沿用GPU0/BF16/CPU卸载，作者与识别CPU，不因预览启动模型。远端环境、依赖、数据、缓存、日志与TMPDIR/TEMP/TMP均在确认持久化的ext4目录/root/fh2。本地使用持久化工作区。不修改VPN、飞连、Clash、代理、DNS，不登录算力平台，不运行r95–r100旧恢复脚本，不输出账号凭据。

本次整理前完整交接和早期八讲要求保存于docs/history/BEFORE_FINAL_CURRENT_L02_VOICE_20261202_*。当前原始PDF保留于outputs/zhike-product-upgrade-20261125/function-report/source-requirements.pdf。机器可读当前状态为同目录current-state.json。
