# 智课工坊当前交接与执行要求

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

用户要求核对本对话历史队列，先发送尚未处理清单，再继续工作。清单已在本对话发送。当前作者为当前Codex；旧本地DeepPresenter-9B保持停止，Qwen不参与PPT编写。用户最新要求测试八个项目并采用苏统华教学模板，覆盖旧的仅限DeepPresenter项目限制。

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

用户附件列明阶段1–3完成并汇报真实对比后，页面与方案确认再进入阶段4。该附件在`/Users/Apple/.codex/attachments/36103588-ce89-47dd-ae00-2208d2ebc6e4/已粘贴的文本.txt`。当前仍有可以独立推进的资料和检查，不把等待页面确认表述为课程完成。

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
