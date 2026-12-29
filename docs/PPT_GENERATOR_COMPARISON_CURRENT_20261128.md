# 课件候选比较：当前实际状态

## 用户认可的视觉方向（2026-11-29）

用户指向原codex-ppt机器人导入图及Paper2Slides输出预测图，原话“这几个效果挺好的”。已按该方向完成第一讲10页图片课件，实际PPTX十页独立复核通过；第二张中的y→f错误箭头已使用实际图片编辑工具删除。页面使用同一蓝框、浅色板、大字与插图风格，原题、条件、金额单位和109句原备注均保留。

- 最新图解版：`/Users/Apple/Documents/New project/outputs/ppt-generator-comparison-20261128/results/codex-ppt/first-lecture-user-style/first-lecture-user-style.pptx`
- 实际PPTX渲染PDF：`/Users/Apple/Documents/New project/outputs/ppt-generator-comparison-20261128/results/codex-ppt/first-lecture-user-style/first-lecture-user-style.pdf`
- 真实十页渲染：`/Users/Apple/Documents/New project/outputs/ppt-generator-comparison-20261128/results/codex-ppt/first-lecture-user-style/actual-pptx-pages`
- 原生任务、派发与实际工具来源：`/Users/Apple/Documents/New project/outputs/ppt-generator-comparison-20261128/results/codex-ppt/first-lecture-user-style/slide_jobs.json`
- 原生组装及讲稿逐字检查：`/Users/Apple/Documents/New project/outputs/ppt-generator-comparison-20261128/results/codex-ppt/first-lecture-user-style/native-complete-check.json`

图片版正文不能逐项编辑。原221文本框可编辑版并存。此次用户明确确认的是视觉方向，完整音视频及八项产品验收尚未完成，线上默认引擎保持原样。


更新日期：2026-11-29，America/Chicago。

八个指定项目均已实际执行对应流程，页面质量分别记录，未全部通过。旧阶段报告中的“缺lightrag”“完整Web未部署”“仅一张图组件测试”等已经不适用于当前状态，失败历史仍保留。

完整结果和实际文件：`/Users/Apple/Documents/New project/outputs/ppt-generator-comparison-20261128/comparison.html`，结构化结果`comparison-results.json`。原生后台请求、当前Codex实际回答、真实图片调用、导出与修复记录均在本比较目录，不能将它们描述为外部Gemini或GPT-4o API。

| 项目 | 实际流程与产物 | 当前限制 |
|---|---|---|
| 花叔Design | 三方向各3页，原生脚本完整检查；另有10页、221文本框，109句原稿，独立逐页复核通过 | 静态候选；背景图片、母版未继承，未合成视频 |
| dom-to-pptx | 原CLI与exportToPptx实际转换；三页41文字段，原生备注保留 | 转换器，没有内容生成能力；和Guizang共用转换结果 |
| Guizang | 独立三页、原导航/总览/演讲者窗口、原验证器零错误；真实PPTX已逐页看图 | 原输出以HTML为主，PPTX配合dom-to-pptx |
| codex-ppt | 三个真实子代理、实际生图、两次局部图片编辑、官方任务状态记录及组装，原讲稿备注 | 全页图片，0可编辑正文框 |
| PPTAgent Skill | 三页完整host作者→review→build→review-deck→finalize | 三页功能样例，未生成十页正式首讲；本次未复现官方外部模型组合 |
| Presenton | 完整前后端、原模板上传/分析、原大纲与十页内容、实际配图、原更新与导出 | 20可编辑文字段，图示是图片；P2网格和P3语义仍有质量问题，未通过全部教学检查 |
| presentation-ai | 完整锁定依赖和PostgreSQL，原接口生成10页XML、原解析器/编辑器/导出 | 101可编辑文字段；已修正图片URL和背景，图像比例、蓝色样式及P2完整图示仍不满足教学目标 |
| Paper2Slides | 完整原依赖已修复，真实MinerU解析6页、26查询、整理、十页规划、实际生图和原生PDF组装 | 图片PDF，无原生可编辑正文；矩阵、标签关系及末页存在错误 |

awesome-ai-ppt是索引，已读取，未计为生成器。不同方案在相同原始教学内容上测试，但测试页数与工具角色不同，不作统一模型排行榜。

可审阅第一讲：`results/huashu-native-a/full-first-lecture/人工智能入门_第一讲_可编辑课件与完整讲稿.pptx`。原生成文件另存，备注副本使用应用既有写入器，并逐字检查原109句；所有页面、关系、媒体原字节保留。真实渲染、独立复核和来源映射同目录。

主要修复：Paper2Slides完整依赖和CJK字体；Presenton依赖、原生图片接口、备注容量4096及更新内容后UI同步；presentation-ai URL图片解析、页面背景、原生导出背景与缩放、同源素材；花叔原生导出图片URL中的空格解码。本地Office通过独立Fontconfig明确中文字体目录，不修改系统字体设置。

本机Office已经可用，比较bin/libreoffice使用真实本机程序。所有环境、缓存和临时目录持久化。没有使用Qwen写PPT，没有恢复旧9B，没有更改Clash、理想飞连或系统代理。

原八项完整产品功能仍0/8，完整成片0/8讲。下一步是主流程候选确认、数学动画与真实音频的对应、数字人和14–16分钟成片、F06真实媒体操作与完整交付检查。线上默认引擎尚未修改。
