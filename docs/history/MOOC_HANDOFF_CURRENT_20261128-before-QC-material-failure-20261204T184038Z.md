# 智课工坊当前交接

更新时间：2026-12-04T13:18:25.379994+00:00。课程 mooc_d16f2bb498f04238。当前仅制作《人工智能入门》L01/L02，各14–16分钟；L03–L08停止扩展。本文按当前实际产物整理，旧文全文保存在 /Users/Apple/Documents/New project/zhike-mooc-manim-20261125/docs/history/before-current-formal-final-QA-20261204T131825Z。

## 两讲已检查的成片基线

| 内容 | L01 | L02 |
| --- | --- | --- |
| 任务 | task_dbe9b55dd528 | task_4a5fd29a78b0 |
| 课件／讲稿 | 10页／109句 | 10页／123句 |
| 完整WAV | 893.20秒 | 932.36秒 |
| 完整MP4 | 893.20秒、26796帧、38244742字节 | 932.366667秒、27971帧、41732127字节 |
| 原同步点 | 10点通过，含观察范围最大0.2533958333秒 | 10点通过，含观察范围最大0.2567291667秒 |
| 字幕实际显示 | 起、中、末327格已查看 | 起、中、末369格已查看 |
| 单讲最终门槛 | 实际返回成功，保留用户口形例外 | 实际返回成功，保留用户口形例外 |

两片均1920×1080、30fps。105/106是真实Root同版本四项审阅，经正常review-records接口HTTP200导入；107是当前L02的11项上游审阅。原识别差异、失败结果及原媒体全部保留。

数字人为真实FlashHead Lite音频驱动。用户只允许口形未达原标准时标注限制继续交付。原179窗口形失败不改写，当前视频口形未重新测量。人工Q21／teacherAcceptance仅由用户执行，目前未签收。正式export已实际HTTP400，原因Q18/Q19/Q21待处理；不修改该门槛。

## 当前正式改稿739的实际进度

当前课程选定L01为 task_43e748f5105b，L02仍为task_4a5fd29a78b0。operation739ac48e2170由原正常账户HTTP创建，直属已检查的dbe9基线，before范围为actual_accepted_current_scope_artifacts。

唯一正文改动为第一句“欢迎学习人工智能入门课程。”改成“欢迎开始学习人工智能入门课程。”。S1/S2/S3/S4实际完成，S5已生成完整新成片；当前最终QA与正式操作验证尚未结束，不能称task.completed或F06完整通过。

- 当前10页109句已完整读取；真实Root回答108–131中已完成请求及原121/122/126断连历史分别保留。
- 新完整WAV893.38秒，第一句2.58秒。仅1次新TTS、1次P1实际识别。新句覆盖／精度1.0；P1覆盖／精度0.9956616052060737，自动中文概率0.9984662532806396。其余108句PCM与原基线相应完整尾部逐字节相同。
- 新PPTX18182529字节、10页；与原当前PPT相比仅notesSlide1.xml改变，10页备注均对应当前共同稿。正文为图片，备注可编辑。
- FlashHead Lite使用GPU0实际生成新P1人物，进程自然完成；9页人物精确复用。没有重复TTS、ASR或人物模型调用。
- 新MP4为38082906字节、1920×1080、30fps、26801帧。视频893.366667秒，音轨893.367秒，与原完整WAV相差不足一帧。
- Root已实际打开15组同步组件图，10个原同步点均在0.3秒内，含观察范围最大0.2400625秒。第8点原整框早单行变化的0.5600625仍原样保留；实际文字出现范围另行检查与记录。
- 109字幕起、中、末327格已由独立01实际查看。Root另实际打开6张最终完整画面；其余普通教学与数学状态由独立01继续按本次真实目标查看，不宣称所有额外图逐张查看。
- Root独立读取学校活文件，25个Q12来源版本／25组副本逐字节及修改时间一致；11动作均核对实际raw词索引、整数PCM位置及原renderer事件帧。没有把该检查称为新的渲染执行。
- 当前人物区域全部26801帧实际解码，沿原黑屏与2秒停滞阈值未检出问题；225×225区域先RGB再裁剪，位置互不遮挡。当前口形未测，原限制单独保留。
- 109完整句已在本次实际解码音轨作NCC定位，最低相关0.9991367804697125；99句新相关、10句同片同WAV结果复用。Root实际读取280个来源版本，109句PCM拼接等于10页及完整893.38秒WAV。107句沿已检查的同PCM原全页ASR范围；39/109保留原完整句工程观察与原识别差异，再按新片实际位置映射。NCC采样间隔不能称总声学误差。统一当前Q14记录仍待最终提交。

本次新成片缓存：/Users/Apple/Documents/New project/outputs/zhike-product-upgrade-20261125/F06-new-async-edit-test-20261202/first-formal-script-run-001/actual-first-new-formal-final-source-cache/actual-local-current-formal-final-cache.json。

Root本次同步、Q12、Q14和人物观察记录：/Users/Apple/Documents/New project/outputs/zhike-product-upgrade-20261125/F06-new-async-edit-test-20261202/normal-script-final-QA-preparation-20261204。全部结论需经真实Root请求、正常review-records导入、原worker完成和739正式operation验证后才能进入正式功能记录。

## 继续执行的顺序

1. 完成当前43e教学图示查看与同版本Q12/Q13/Q14/Q15，正常导入并恢复原stage5消费真实检查，随后完成739正式验证。保留原7f未完成操作与全部错误。
2. 参数／布局／定义三种正式测试尚未提交执行。14模块通用实现已完成Root代码集成审阅和01独立代码检查，冻结文件位于 /Users/Apple/Documents/New project/outputs/zhike-product-upgrade-20261125/F06-new-async-edit-test-20261202/normal-formal-operation-preparation-20261203/frozen-complete-qualified-local-v6。当前未部署，代码审阅不代表功能通过。
3. 739真实完成后，按已审精确同owner版本选择事务，保留43e全部完成历史，选回原739 before的dbe9/4a作为三个独立测试的基线。当前MOOC没有HTTP恢复版本入口，事务不能被称为浏览器恢复操作。正常账户GET及正式before快照必须再次实际核对。
4. 参数场景只把第一假设500改为510，对应550−510=40。其他独立标签、500到501.5、100元案例和L02独立500目标保留；按真实引用更新，不虚构跨讲金额关联。布局场景把价格轴及四刻度整体上移24像素，声音／数值／动作时间保持。定义场景更新两讲实际引用关系。三个测试与开场句测试分别保留，不宣称累计成同一修改。
5. 更新最终应用源码快照、两讲与修改产物包、八项状态表和当前文档。用户Q21保留未执行。

## 八项功能状态

F01实际两讲规划与来源、F02二十页课件、F03四数学单元、F04两讲语音字幕、F05两讲成片已用于真实产物并完成上述限定技术检查。F06当前正式改稿最终检查及其他三场景继续。F07已有材料目录，最终源码快照与包待更新。F08独立审阅已进入主流程，正式修改和整课交付记录继续。课程Q01/Q13/Q17已通过，Q18/Q19/Q20/Q21待处理。不能称八项全部正式收货。

## 文件与环境

当前两讲基线目录：/Users/Apple/Documents/New project/outputs/zhike-product-upgrade-20261125/deliverables/两讲课程_当前修正版_20261203。148媒体与数学源复制文件294397527字节已直接比较一致；24份讲稿／备注导出与20页PPT备注一致。385份旧应用源快照保留，最终需更新到真实最终源码。旧2.70GB、3098成员包为历史，不称最新。

完整八项状态：/Users/Apple/Documents/New project/outputs/zhike-product-upgrade-20261125/function-report/current-state.json；网页：/Users/Apple/Documents/New project/outputs/zhike-product-upgrade-20261125/function-report/index.html。当前实际34模块源码索引：/Users/Apple/Documents/New project/outputs/zhike-product-upgrade-20261125/F06-new-async-edit-test-20261202/source-freeze-cumulative-thirtyfour-v7-normal-owned-S5-maintenance-20261204/actual-current-cumulative-thirtyfour-source-index.json。最近自有API观察值3077714；任何终止前重新核对PID、PPID和完整命令。

预览：http://127.0.0.1:18776/#/mooc。正常鉴权HTTP与范围读取已实际调用；浏览器编辑按钮尚未实际提交，不能写成浏览器测试通过。

当前Codex提供规划、研究、设计和独立审阅能力，固定DeepPresenter-9B限制已由用户取消。PPT使用已选苏统华蓝色教学模板、严肃中文衬线及Times风格，内置image_gen图稿组装；精确图像模型未公开。SlideGen只参考设计与数据流，未宣称完整复现。Manim仅用于L01-U02/U06、L02-U04/U06数学可视化，L02-U06原3177帧renderer和当前3192帧末态派生分别保留。

学校原SSH入口已恢复，使用现有控制连接。所有远端环境、模型、依赖、缓存、临时目录与日志均在已确认ext4的/root/fh2；每台机器本项目合计最多一张物理GPU，学校使用0。保留8659、99、100、平台主命令、SSH及未知进程；不修改VPN、飞连、Clash、代理或DNS，不登录算力平台，不执行旧r95–r100恢复脚本，不输出凭据，不计算文件哈希。
