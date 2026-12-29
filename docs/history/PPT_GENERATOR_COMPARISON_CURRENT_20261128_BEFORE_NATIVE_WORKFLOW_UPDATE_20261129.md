# 课件候选比较：当前实际状态

日期2026-11-28，America/Chicago。用户最新要求是测试8个生成方案，允许当前Codex直接承担agent作者与看图，优先保证功能，统一使用苏统华教学PPT模板。它覆盖此前仅限DeepPresenter项目的限制。本地9B作者仍禁止恢复，Qwen没有用于本次PPT作者。

## 用户最新更正：必须完成真实生成流程

用户明确否定仅测试导出模块，并要求修复Paper2Slides缺lightrag后继续。此前组件结果只能作为阶段记录，不能称全部候选完整测试完成。当前正在本比较目录runtime/paper2slides-env安装其原requirements.txt全部依赖，安装日志logs/paper2slides-full-install.log。不得再以缺少低级依赖结束测试。

已增加host_agent_service.py：由原项目的真实OpenAI兼容客户端发出请求，当前Codex读取runtime/host-agent-requests的实际请求并亲自生成回答或调用真实image_gen，再写host-answer.json，由服务返回。实际提供方明确记录current Codex host agent，不伪装Gemini、GPT-4o或其他供应商。它是当前agent作为模型服务的任务传输，未生成的回答不能预写成成功结果。地址在runtime/host-agent-service.json。本地服务只监听127.0.0.1，所有请求、输出、临时目录均持久化。接下来要用它完成Paper2Slides材料→处理→计划→真实生图→原课件输出，并继续其余完整生成工作流。

## 工作目录与原输入

本地比较目录：`/Users/Apple/Documents/New project/outputs/ppt-generator-comparison-20261128`。学校比较目录：`/root/fh2/smartcourse/reports/ppt-generator-comparison-20261128`。源码位于本地`repos`，9个仓库均已实际下载，其中awesome-ai-ppt是索引。使用codeload下载，Git既有7890代理与GitHub API不可用；没有更改任何代理或DNS。

实际模板为`/Users/Apple/Downloads/1.3人工智能系统全栈架构.pptx`，16页，16:9，封面原署名苏统华。学校现有LibreOffice已渲染16页，源页面在`input/teacher-reference-render`。真正原背景从第3页background关系提取，保存在`input/teacher-body.png`。背景本来是图片，所有新正文仍是独立原生文字，不能称为整页截图课件。

比较共同输入为原第一讲P1、P7、P8，完整原计划未改，保存在`input/joint-plan-unchanged.json`，原单元子集在`input/functional-comparison-cases.json`。当前Codex亲自按Skill编写的共同页面在`input/functional-samples`，作者脚本`author_functional_samples.py`。执行作者脚本会重新写SVG引用；随后已进行浏览器SVG到PNG的无损标准化，当前HTML引用PNG，原SVG保留。不要执行作者脚本后漏掉该标准化。

## 已实际生成的文件

- `results/huashu-functional.pptx`：花叔原模板继承导出脚本，3页，39个正文框，2个母版和11个版式。首次img引用SVG失败，保留了错误；统一PNG后成功。`huashu-functional-with-notes.pptx`用应用既有notes写入器添加原完整讲稿，未改图形媒体。3页实际学校LibreOffice画面已查看，数值、选项、高亮和路径正确。
- `results/dom-to-pptx-functional.pptx`：真实2.1.2上游CLI，3页，36个正文框。原生没有备注；`-with-notes`为应用添加备注的版本。实际P1页脚意外多换一行，已记录，不得填全部视觉通过。
- `results/pptagent/answer.pptx`：当前Codex按官方新版PPTAgent Skill作者流程，实际review-slides、record-slide-review、build、review-deck、record-deck-review与finalize已执行。finalize为complete=true。实际P7初次向量与标量价格换行，已记录fail并保留`qa/before-explicit-answer-width`，只给P7选项设置明确宽度后重建；Root已看过实际修订P7，保持原B字符串和原C标量500万元，三个选项单行。P1与P8实际画面也已看过。备注仍需在应用层检查或写入。该完成仅指3页比较样例，非10页正式首讲或全课验收。
- `results/presentation-ai-functional.pptx`：运行了该项目未修改的原生DOM扫描walkSlideContent、extractPresentationStyles和exportPresentationToPptx。输入由当前Codex写的真实页面和匹配编辑器节点组成。3页，36个正文框，无原生备注。全Web应用未部署。驱动为`run_presentation_ai_component.cjs`，浏览器bundle入口为`runtime/presentation-ai-entry.ts`。实际导出画面待查看。
- `results/presenton-functional.pptx`：真正Presenton export-core 1.0.51开源版和原runner的export任务。输入为`input/presenton-samples.html`，保留原模板URL和data-speaker-note。3页，36个正文框，2母版11版式，原生备注474/332/530字。任务与响应在`results/presenton`。实际画面待查看。完整FastAPI/NextJS服务未部署，不能称为全应用通过。
- `results/guizang-functional.pptx`：使用真实Guizang template.html导航、演讲者运行时和3个原单元，按用户要求覆盖视觉为苏统华原模板，配合dom-to-pptx真实CLI导出3页。HTML`results/guizang/index.html`。导航实际从0到1，标题对应理解检查页，3页备注匹配。记录`navigation-result.json`。实际PPTX结构、备注和画面待查。
- `results/codex-ppt/codex-ppt-functional.pptx`：内置image_gen实际生成一页P7图，然后执行上游assemble_ppt.py中的create_presentation函数，1图片、0原生正文框，332字原讲稿备注。只做生图与组装组件测试，未运行完整Skill流程或子agent派发，不伪造用户样张批准。图在`origin_image/slide_01.png`，原图在`.codex/generated_images`，提示词和真实后端记录已保存。具体图像模型未由工具公开，不声称GPT-Image具体型号。
- Paper2Slides：原生成模块实际导入因缺lightrag失败，原完整链未执行。没有用其他生成器伪装它的产物。`results/paper2slides/startup-result.json`记录失败。源码生成流程以图片拼PDF，未发现原生PPTX导出；可编辑教学课件不因此通过。

## 渲染与已有依赖

本机`/opt/homebrew/bin/soffice`只指向已不存在的LibreOffice.app，不能使用。比较目录`bin/libreoffice`是项目专用Python命令，将实际PPTX经SSH送往学校，载入既有runtime.env、真实LibreOffice和字体导PDF，再取回原调用目录。没有新建全局Office环境，没有更改系统网络。官方Skill本机doctor全部检查已真实通过，实际review-deck确实使用学校LibreOffice。

所有Python任务继续使用既有`outputs/zhike-product-upgrade-20261125/runtime/pptagent-skill-env/bin/python`，本机现有Python3.12、Playwright1.62、PPTAgent和Pillow/PyMuPDF已经齐全。所有TMP/TEMP/TMPDIR都设为比较目录tmp。Node依赖在比较目录runtime，已安装dom-to-pptx2.1.2、esbuild、platejs53.0.3、html-to-image1.11.13。使用系统Chrome，无新浏览器下载。

Presenton原同步器子npm出现DNS ENOTFOUND并等待8分钟，已核对30987/30999完整命令和父子关系，只中断自有npm30999。通过直接npm命令使用共同持久化缓存安装72个实际依赖，随后复制原run-presentation-export.mjs与export-permissions.cjs；没有修改原导出代码。开源包真实下载自官方release，保存在cache。原自动同步器状态不能当成功；真正runTask已实际执行并产生PPTX，结构已打开验证。

学校SSH：root@10.70.29.46:30005，socket `/Users/Apple/.ssh/zhike-mooc-full-20261128.sock`。服务器原生产、平台和SSH进程均保留。独立Qwen CPU审阅服务仍可后续使用，禁止恢复GPU审阅或更改未知GPU进程。

## 活动任务与下一步

- 本地比较HTTP服务仍由当前工具会话启动，地址`http://127.0.0.1:52904`，只服务本比较目录。统一执行会话10251。用于真实浏览器组件与页面测试，未启用系统代理。
- 先等待统一执行会话41811完成两个API候选PPTX的学校复制，再载入学校runtime.env并用原`app.pptx_render.render_pptx`真实渲染presentation-ai和presenton，取回查看全部3页。不要把结构读取当视觉通过。
- Guizang的PPTX已生成，应同样读取原生文本、备注并实际渲染。PPTAgent的notes应检查，应用添加原讲稿的文件与上游原answer分别保存。
- 按实际PPTX进行复制修改测试：例如P7给定面积及选项A一起修改为120，原正式输入不变，保存独立测试文件并真实重渲染。不要将该试验写成全F06媒体更新通过。
- 共同输入素材已从学校真实复制至`input/manim-previews`与`input/mnist-reference`。后者含真实0–9训练样本、许可与来源；前者U02/U06候选关键帧和同一8×8数字7。源单位和条件已读，见原joint-plan。下一步用效果与功能较完整的方案写出完整10页第一讲，保留109句原备注、27个原对象、全部数值条件和U02/U06实际数学区域，查看全部真正PPTX页面。
- 原8项功能和8讲完整视频目标仍未完成。比较样例、组件测试、结构完整和工具finalize不自动折算正式课程通过。禁止填写人工已签收。

## 沟通与限制

中文客观短句，禁止用户列出的对比套话和词汇。不得计算或主动输出文件校验字符串；官方CLI可能在stdout打印内部值，后续一律通过subprocess捕获，仅打印ok、pages、complete等选定字段。不要再直接打印review-deck或final-report完整JSON。

用户已允许当前Codex自身作为作者，API等待问题不再阻塞Skill方案。不恢复旧9B作者，不使用Qwen写PPT，不抽取任何OAuth会话凭据，不修改理想飞连、Clash、系统HTTP/HTTPS代理或DNS。不创建新聊天、自动化或后台目标；不擅自分派子agent。
