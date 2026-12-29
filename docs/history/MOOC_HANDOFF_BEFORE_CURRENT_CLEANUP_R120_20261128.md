# 智课工坊当前交接与执行要求

更新日期：2026-11-28。本文为当前入口，历史开发与失败记录保留在原恢复文档。本文不表示课程已经完成。

## 当前执行：116391／r120，原DeepPresenter权重与实际历史继续

- 当前执行器116391，`resume_deeppresenter_after_decoding_recovery.py`，日志`r120-deeppresenter-decoding-recovery.log`，工作区仍为`runs/ecfebdf6f5bf`。原115681已退出；原Research、实际审阅、工具失败和页面源码全部保留。
- 上次真实修改输出达到4096 tokens，同一段SVG路径出现4次，工具参数缺少`old_string`，实际拒绝执行，页面没有被改写。记录`formal-eight/r120-actual-repeated-svg-failure.json`。已在完整身份核对后仅中断自有执行器，由既有管理器清理自有9B服务，原生产8659、90022、平台与SSH保留。
- **所有生成角色和原DeepPresenter-9B权重保持。** 将生成参数调整为temperature 0.7、top_p 0.8、presence_penalty 1.5，并显式关闭思考前缀；Design输出上限8192，模型上下文32768、整理触发24576及全部验收条件保持。DeepPresenter没有单列生成配置，此项依据模型卡声明的基础架构公开采样建议作调整，属于待实际页面验证的配置选择，不能称为已解决或通过。[DeepPresenter模型说明](https://huggingface.co/Forceless/DeepPresenter-9B)、[基础架构采样说明](https://huggingface.co/Qwen/Qwen3.5-9B#best-practices)。没有改为基础模型或其他模型生成PPT。
- r120实际已安装到学校：独立审阅使用接口支持的严格字段约束，明确将无需修改的成功说明放在观察字段，完整原文、实际图像及真实问题仍保留。教学上下文与本次HTML／CSS分成两个消息以复用上下文；没有删除教学输入或真实缺陷。完整审阅记录保存，工具返回减少重复路径元数据。
- 当前硬件控制器116489／r121，状态`formal-eight/first-lecture/vision-gpu-runtime/r121-native/state.json`。它仅管理原独立审阅图像编码的计算位置，原CPU审阅PID116285可能已由它替换，以状态和实际进程为准。PPT阶段结束必须确认自动恢复CPU后再开始媒体；不停止该控制器，不运行r109／r117／r119旧控制器。
- 90022仍暂停。第一页需继续按真实反馈修订，正式PPTX仍未完成，八项完整功能0/8、完整课程0/8讲。以下进程与恢复步骤均为历史记录。

## r118执行历史，115681已退出

- 当前执行器115681，脚本`resume_deeppresenter_after_font_recovery.py`，日志`r118-deeppresenter-font-recovery.log`，状态`ppt-comparison-20261128/native/execution-status.json`。原114777已退出。原Research和真实Design历史继续保留，课件研究、设计、生成辅助仍全部DeepPresenter-9B。
- 已实际定位空白页的运行原因：MCP环境遗漏原有`FONTCONFIG_FILE`和中文字体路径。浏览器节点有原文，但`innerText`为空、文字高度为0，字体命令报告缺少默认配置。已复用项目既有持久化`config/fonts.conf`，原HTML未修改；复测真实可见文字244字、标题高度61px，Root已打开修复后的实际截图。机器人符号仍缺字、CSS变量声明错误，尚不能通过。
- `native_ppt_tools.py`另修正实际几何读取：官方PDF方法会另开页面，原`converter.page`保持空白。现在明确导航到同一实际HTML再读取图像边界；独立审阅同时读取真实关联CSS，并保存原始模型回复。不编写或替代PPT版式。
- 上次独立审阅实际返回不完整JSON，没有通过。MCP现在使用项目既有`official-nonthinking`独立检查采样设置，模型及全部检查条件保持。此设置不用于DeepPresenter生成角色。
- 当前硬件控制器115782／r119，仅将原独立审阅模型的图像编码放在唯一可见B1卡，文字权重、Q8精度、65536上下文和线程保持。当前实际审阅服务115788，DeepPresenter仍在17815。原83132及恢复服务115487均已退出，不能继续引用它们为当前PID。状态`formal-eight/first-lecture/vision-gpu-runtime/r119-native/state.json`为准；控制器会在本次PPT阶段结束后恢复原CPU配置。不要停止控制器，不要运行r109／r117旧控制器。90022仍暂停，媒体开始前须确认本控制器已恢复CPU。
- 正式PPTX仍未生成，八项完整功能0/8，完整课程0/8讲。以下各节为历史记录，其中的旧进程与手动恢复步骤不得执行。

### 当前运行的新增实际记录

- DeepPresenter已实际修正`global.css`中变量声明的逗号错误，原模型的`edit_block`和再次`inspect_slide`记录均存在。Root已打开`run-0007`真实渲染图；中文与配色正常，机器人符号显示为缺字矩形。
- `page-001/runs/run-0007/review.json`已有有效独立结果，明确提出图形缺失、关系连线缺少等问题，仍未通过。Root的独立作者观察另存`formal-eight/r118-root-page-001-observations.json`，不替代独立验收。生成器已收到本次真实反馈，正在按原模型修订。
- **本地`native_ppt_tools.py`另有r120候选修改，尚未载入当前MCP，也尚未安装到学校源码。** 对应`mooc-run/r120-native-inspection-schema-prepared.json`。候选针对实际出现的`/issues`字段错误，以及把无需修改的检查说明放进问题数组：使用接口已有的严格字段约束，明确只列真实需处理缺陷，保留全部原文与原始输出，并把完整教学输入与当前HTML分为两个消息以复用上下文。不能将此候选写成当前已生效，也不要仅为预备修改反复中断正在生成的页面。

## r116执行历史，114777已退出

- 当前执行器114777，实际DeepPresenter模型子进程114778；启动记录`formal-eight/r116-native-ppt-worker.json`，日志`r116-deeppresenter-checkpoint-retry3.log`。原103397已退出，不再作为当前进程引用。工作区仍为`runs/ecfebdf6f5bf`。
- 原Research已实际读完完整原稿并成功finalize，记录`research-reading-complete.json`和真实Research历史。恢复时核对原稿与原副本直接一致、成功工具返回和全部原消息字段，不重新生成研究稿。继续官方Design循环，不替代生成模型，不编写课件页面。
- 首次实际页面转换已完成，但Root打开的第一页几乎空白，不能通过。独立画面检查原先因本机接口缺少占位配置失败，现仅为本机审阅接口补充非密钥占位值，未更换任何生成模型。当前正重新执行真实页面审阅；未生成正式PPTX。
- 恢复过程前两次启动在预检查阶段失败，未调用新模型生成；失败记录保留。第三次恢复的实际依据在`recovery-r116-attempt-2`，包括完整Research复用和Design历史继续记录。
- U06数学候选也已实际渲染第二版，修正细分数值晚于讲稿出现的问题。已作为明确署名Codex的作者输入保存，原文件有备份。与U02一样，没有创建`accepted-render.json`；独立审阅、真实音频同步和正式动画验收仍待执行。
- PPT研究、设计及生成辅助全部DeepPresenter-9B。Qwen原服务仅用于独立检查和原有非PPT任务，不生成课件。90022仍暂停，待正式课件完成实际检查后继续。完整功能仍0/8，完整课程仍0/8讲。

## r115执行历史，103397已退出

- 当前执行器103397，`formal-eight/r115-native-ppt-worker.json`，日志`r115-deeppresenter-provided-manuscript-execution.log`，工作区`runs/ecfebdf6f5bf`。研究、设计、生成辅助全部DeepPresenter-9B，原权重、32768模型上下文和全部验收要求保持，禁止Qwen生成PPT。
- 旧r113的Research实际生成`final_slides.md`，把原第7／8／9单元顺序改为分类比较／特征向量／预测比较，并遗漏U06的给定550万元比较和100元细分示例。已保存真实原稿及`formal-eight/r113-research-input-order-rejected.json`；核对自有进程后停止，未采用该稿生成正式课件。
- r115的Research只读已有完整`course-teaching.md`，工具只提供读取与finalize，不再抄写或生成摘要替代完整原稿。达到实际文件结尾之前不能finalize；完整读取位置另存`research-reading-complete.json`。模型仍为DeepPresenter-9B，后续Design继续官方自由版式和实际页面检查。
- 这一运行已启用r114的Design自动读取位置重置，**不再执行r113那次运行的手动位置重置要求**。90022仍暂停；待PPT实际生成并检查后，再核对身份SIGCONT完成剩余文字复核。
- 数学动画U02已有新的实际候选渲染：`mathematical-author-candidates/L01-U02/revision-02`。按同一8×8实际图像提取0／255并移动至相符向量位置，颜色按当前对象定义。第一版过渡文字交叠已实际修订并重新渲染；Root查看修订版中间两帧及末帧。已作为明确署名Codex的作者程序写入U02的`initial-scene.json`，原程序保存在`author-revisions/before-mathematical-revision-02`。**没有创建accepted-render.json；独立完整画面检查、真实配音同步和正式动画验收仍待执行。**
- 首讲完整功能仍0/8，正式PPTX、真实音频、数字人与完整成片尚未完成。原八讲范围保持，不在模型启动或候选渲染后结束任务。

## r113读取修正历史，90897已停止

- **当前这次研究结束后须重置一次读取位置供Design从头读取。** r114已让后续新Design自动保存Research读取位置并重新打开文件；当前90897已加载r113，未为此重启。看到本次日志`Research Agent finished with result:`后，在当前native目录调用`reset_source_cursors(native_dir/'native-read-state')`一次，保留原位置记录，不修改文件或模型。不能在Research尚未结束时重置。

- 当前生成器90897，`formal-eight/r113-native-ppt-worker.json`，日志`r113-deeppresenter-pagination-execution.log`。研究、设计、生成辅助仍全部DeepPresenter-9B，原权重与32768上下文保持，禁止Qwen生成PPT。
- r111真实工具记录连续多次读取同一文件且未传offset，旧工具每次都返回起始部分。新增`native_input_reader.py`，未提供offset时按实际读取位置继续；显式offset=0才重新从头读取。返回完整位置与EOF，源文件不修改，单次内容保持在工具长度限制内。
- 已用当前实际完整知识稿验证12个连续部分可逐字重建全文，原文完全未改变；验证未调用任何模型，不计课程验收。记录`native-input-reading-check-r113/result.json`。旧r111仅在核对身份后停止自有运行器90845，由其父90758清理自有9B服务；原83132、8659、平台和SSH保留。
- 独立文字复核90022仍暂停。旧Qwen课件目录继续保存在正式产物之外，不得恢复或复用；90627控制器已在未改动服务时停止，不再等待或执行它。

## 用户最新明确要求及r111修正记录

- r112已把旧`deeppresenter`入口也统一到同一个受校验的官方native流程，移除另一路旧生成分支。8项相关入口软件检查通过，当前90758生成器未重启；软件检查不计为课件完成。

- **用户明确否定将课件研究改为Qwen。r108的更改属于助手擅自更换指定生成模型，已停止，不能继续采用“框架仍为DeepPresenter”这一解释。** 课件研究、页面设计、生成辅助均固定为DeepPresenter-9B，禁止改用Qwen生成文稿、课件图片或PPT页面。
- 已停止旧native运行器90478及其父90391；等待中的90627控制器也已停止，未切换原模型服务或GPU。原Qwen服务83132、生产8659、平台、SSH和代理设置保留。
- 旧Qwen生成工作区已整体移出正式Task产物，保存在`rejected-ppt-generations/20261128-r108-qwen-rejected`；带`USER_REJECTED.json`，不得用于正式课件或交付。此前原路径`runs/073481664745`只作历史引用。
- **当前执行器90758／r111**，记录`formal-eight/r111-native-ppt-worker.json`，日志`r111-deeppresenter-only-execution.log`。配置research_agent、design_agent、long_context_model全部DeepPresenter-9B，全部指向17815的实际DeepPresenter权重服务。程序在启动前逐项强制校验，任何一个生成角色为Qwen即报错，不允许替代生成。
- Research只核对原始完整知识稿并交付Markdown；Design制作静态素材和HTML，再走官方导出及全部实际审阅。没有新的底层生成模型替换。r110通用中文字体支持保留，不复用被否定的Qwen图片和文稿。
- **90022独立文字复核仍暂停，P1–P4已有实际结果。待正式DeepPresenter PPT生成并检查后，核对其完整身份再SIGCONT继续。** 当前完整功能仍0/8，正式首讲PPTX仍未生成。

## 已被用户否定的r108历史，禁止继续采用

- **资产执行子进程已使用r110中文字体查找修正，生成器90391／native90478未重启。** 首张实际PNG原来使用不存在的Noto路径后退回默认字体，中文全部缺字。`runtime_fonts.py`新增持久化Pillow字体目录，按实际fontconfig记录提取现有Regular／Bold的SC字形，使用Pillow原有XDG查找；`execution_workspace.py`在资产执行前配置。没有修改模型绘图代码、文字或坐标。真实原路径失败已复现，修正后原调用实际解析到Noto Sans CJK SC Regular／Bold，同一条真实模型命令重新执行为0。
- 字体前后图片与记录在当前native工作区外层`font-correction/`。Root已实际打开两张；中文已正常，但两个装饰emoji仍缺字，右侧结果框与方法框交叠。记录`author-observations.json`，**不计独立审阅或PPT通过**，后续仍须原生成／独立画面流程修订。

- **看图阶段控制器90627／r109已启动等待，权威状态为`formal-eight/first-lecture/vision-gpu-runtime/r109-native/state.json`。** 它只有在官方Research实际结束且17813接口空闲后，才暂停已核对的native运行器90478，将本项目原Qwen的图像编码部分放在当前B1卡；文字权重、精度、65536上下文、16／32线程不变。PPT阶段结束或本任务分配失败时恢复原CPU配置。CPU／GPU切换后模型PID会变化，必须读取该状态文件和实际进程，不能继续假定83132有效。任何媒体生成或恢复90022之前，先确认控制器已恢复CPU且接口健康。生产8659、平台、SSH、未知占用与VPN／系统代理不修改。

- 当前正式课件执行器90391，记录`formal-eight/r108-native-ppt-worker.json`；工作区`runs/073481664745`；日志`r108-native-ppt-execution.log`。仍为官方DeepPresenter AgentLoop、Research、Design及导出流程，未由当前助手编写HTML或固定PPT版式。
- 已实际发现原研究角色再次写出`manim_page_02.py`，不符合当前只制作PPT的阶段要求。核对身份后只INT自有执行器90196，由既有管理器清理其自有模型90197；二者已退出，全部旧程序与历史保留。记录`formal-eight/r107-stop-for-research-phase-violation.json`。
- 该项解释已被用户明确否定。研究角色现使用项目既有Qwen3.6-35B-A3B服务83132，实际服务上下文65536，角色预算49152；页面设计继续DeepPresenter-9B、32768服务上下文、24576整理触发值。权重、原数字人模型、全部验收阈值保持。该历史安排已废止，必须遵守r111和用户指定的DeepPresenter生成模型。
- `native_ppt_runtime.py`只给Research追加完整实际知识稿，不把大稿重复加入Design输入。实际`native-research-input.json`已逐句检查保留109/109句，论述、条件和来源原文保留。Design继续按每页完整画面文件制作自由版式。两个角色仍调用官方原循环，整理时保存原指令、近期消息和全部历史文件，避免反复保留早期大段工具返回。
- 新输入与角色配置的相关软件检查已在学校通过。正式课件仍须实际生成并审阅全部10页，八项完整功能仍0/8。
- **独立文字复核90022仍为SIGSTOP暂停状态，P1–P4已实际通过。PPT实际生成并检查后，核对PID／PPID／完整命令，再SIGCONT继续剩余全部单元。** 不重复启动该复核任务。原生产8659、Qwen83132、平台与SSH保留；VPN、理想飞连和Clash代理配置不修改。

## r107恢复历史：90196已受控停止

- **独立文字复核90022现已用SIGSTOP暂缓后续请求**，优先让正式课件计算。已通过P1–P4；当前既有Qwen请求可正常结束，83132未停止。PPT实际生成并检查后，必须先核对90022的PID／PPID／完整命令，再SIGCONT继续至全部10单元。实际记录`formal-eight/r107-independent-review-scheduling.json`。不要将暂停的复核进程当作退出，也不能遗漏剩余6页。

- 90071恢复时，SDK把已保存的可选空字段当作显式字段发送，模型接口返回真实500错误，该运行已自然退出，失败记录保留为`formal-eight/r106-actual-null-serialization-failure.json`。
- 已用真实19条历史消息和实际SDK序列化复现：修改前11条消息带空`tool_call_id`，修改后为0；恢复后的每条消息全部原字段仍与原文件一致，未调用模型进行该检查。仅将可选空默认字段恢复为“未显式设置”，不删除讲稿或工具结果。
- 当前正式执行器90196，记录`formal-eight/r107-native-ppt-worker.json`及`r107-launch.json`，日志`r107-native-continuation.log`。实际模型已接受恢复后的请求并继续推理，原工作区与所有历史继续保留，不重复启动。
- 独立讲稿复核90022已实际完成P1、P2，问题列表均为空；其余页仍在检查，不计PPT或课程验收。

## r106上下文修复与恢复历史

- 原应用配置在10000 tokens触发上下文整理，实际已连续保存`Research-00`至`Research-05`，导致反复读取已有内容。原模型服务32768上下文、原权重及Research／Design模型均未更改；仅将应用的整理触发值调整为24576，仍保留4096输出预算和全部实际页面审阅要求。
- 已核对PID、PPID与完整命令，只向原native子进程89956发送INT；由其父89869完成既有模型清理。两者已退出，原83132、生产8659、讲稿复核90022、平台和SSH保留。记录`formal-eight/r103-stop-for-context-window.json`。
- 当前正式课件执行器为90071，`resume_native_ppt_first.py`继续原工作区`runs/77b96c623bcf`和官方保存的`Research-05-history.jsonl`。19条原消息全部字段、真实工具调用及返回完整保留，工具调用／返回配对检查通过；没有添加虚构工具结果，没有编写PPT页面或切换生成项目。当前仅新增实际运行说明，明确继续第10页、当前不制作Manim、素材须实际存在。
- 当前状态仍为`ppt-comparison-20261128/native/execution-status.json`，恢复日志`r106-native-continuation.log`；实际工具记录仍追加到原`native-events.jsonl`。生成器继续官方AgentLoop及Research／Design原循环。
- 最新应用源码为r105：`mooc_content.py`统一向DeepPresenter传入共同教学记录的完整81条来源，避免后续主流程误用4条入口记录而重复生成。同一真实课件请求及完整分镜已逐项比较一致，相关顺序与保存检查在学校通过。
- 原89869／r103及以下记录均为历史，不重复启动。正式PPT仍待生成、逐页检查及后续媒体验收，八项完整功能仍0/8。

## r104安装历史

- 已删除直接调用其他模型并套用固定版式的PPT生成分支，默认入口为`DeepPresenter-native`。当前正式任务的Research与Design均为原DeepPresenter-9B。
- 已修正真实修改操作的页面选择：静态数值对照页P8可以执行参数修改，静态分类页P5可以执行讲稿修改；布局修改仍选择数学动画页。四类实际媒体修改及原有复用条件保持。
- 学校66项相关软件检查通过。完整319个Python源文件与`full-user-spec-source-r104-deeppresenter-only.tar.gz`逐文件直接比较一致；检查和源码比较不计入八项功能验收。
- `frontend-r104-mathematical-scope.tar.gz`已保存学校，含更新后的“Manim数学动画”界面构建，尚未发布。
- r104未重启正在生成的正式课件任务。当前仍读取`ppt-comparison-20261128/native/execution-status.json`和`runs/77b96c623bcf`的实际结果；不得重复启动。

## 最新实际执行：DeepPresenter唯一正式入口，89869／r103

- **当前正式课件执行器89869／r103**，记录`formal-eight/r103-native-ppt-worker.json`。R102实际仍在第一单元的大量重复标注中翻页，并尝试读取不存在的`manim_animations.py`。已保存原工作区和全部工具记录，核对PID／PPID／完整命令后仅向其自有native子进程89813发送INT，由原运行器89726执行既有模型清理；83132、8659、平台与SSH保留。
- r103只调整给DeepPresenter读取的输入形式和阶段说明，不编写PPT版式、不更换模型。新增`app/native_teaching_input.py`，从真实记录写出完整逐句讲稿、论述、条件、引用原文和逐页完整画面阅读文件；重复状态和引用各保留一次并用编号关联，全部JSON和材料原件仍保留并受保护。
- 实际输入校验：10页、109句、48项论述、27个对象、11个数学动作、21份去重后的引用记录均保留。完整知识阅读文件实测20,057个原DeepPresenter tokenizer token。源JSON单元文件总计317,380字节，知识阅读文件62,775字节；每句及每项论述原文逐项校验存在。其余对象、动作与对应关系在逐页完整阅读文件中保留。
- Research与Design仍均使用原DeepPresenter-9B。Research先核对完整知识稿，Design逐页核对全部画面记录；明确当前不查找或生成Manim动画源码，动画仍在PPT后单独进行。原32768上下文、模型权重和所有验收条件保持。

- 用户最新明确：正式PPT只使用DeepPresenter官方生成流程，停止其他PPT项目及当前助手编写HTML课件的替代试验。此前允许比较替代方案的安排已被本条覆盖。旧试验保留历史，不进入正式课程或验收。
- 学校SSH已重新连通，原容器及`/root/fh2`持久化ext4挂载、后端8659与原CPU模型83132均已实际确认。未终止这些进程。
- r101已部署317个Python源文件，57项相关软件检查在学校通过。`mooc_content.py`已先调用官方DeepPresenter生成完整PPT并保存实际页面，之后才制作数学动画；`mooc_joint_plan.py`与`mooc_outline_review.py`已加入数学可视化用途约束。
- 第一讲已从学校当前实际joint-plan重新调整为8个静态单元、2个数学动画单元（U02、U06）。109句编号、48项论述与来源引用保留。U01停止机器人动画，U04、U05、U08采用静态关系图或数值对照。
- 第一轮正式DeepPresenter进程89625因材料目录的相对路径解析失败退出，未生成课件。原始工作区保留在`artifacts/tasks/task_42c6a77deb47/s1/deeppresenter-native/runs/e92b53368e05`，未改写失败记录。
- r102只修正`app/native_ppt_runtime.py`的工作目录：先将命令行输入路径转换为绝对路径，再进入分配的持久化生成工作区。已用第一轮真实输入复现旧错误，并验证10个实际单元在正确工作区均能解析材料目录。
- 状态文件`ppt-comparison-20261128/native/execution-status.json`；总日志`native-ppt-first-execution.log`。目录名中的comparison保留旧命名，当前运行引擎只有DeepPresenter-native。不要重复启动89625、89726或89869，不执行r95–r100旧恢复脚本。
- 原DeepPresenter-9B Q4_K_M权重、32768上下文、16线程与CPU配置保留；原Qwen模型保持原配置。当前容器限制50GiB内存，启动前实测约42.4GB占用，需继续读取实际内存及任务日志。唯一可见GPU B1仍约2000MiB可用，不操作归属不明的显存或其他卡。
- 本机只新增`/etc/resolver/ivpn.hit.edu.cn`，校园域名解析和入口HTTPS已实际通过。修复前后系统代理直接比较一致，理想飞连、Clash及其代理、其他域名DNS均未修改。恢复记录在`outputs/zhike-product-upgrade-20261125/vpn-repair/domain-only-20261128-044447`。不保存或传播管理员凭据。
- 课件仍须实际生成、打开全部10页并检查，之后继续独立数学动画、真实配音、数字人、成片、四类修改、完整交付及八项验收。当前八项完整验收仍0/8，不能将软件检查或已启动进程计为完成。

## 1. 用户最新确认的工作分配

- 网络约束：禁止修改或关闭理想飞连、Clash及其代理配置，包括它们管理的系统HTTP／HTTPS代理。校园连接修复只能采用独立且范围明确的处理，不覆盖企业域名解析、其他VPN或全局代理设置。系统写入前说明具体范围；管理员验证由用户在本机完成。
- 课件优先使用DeepPresenter生成，随后检查实际PPTX与页面。不能用自行编写的固定版式替代指定生成流程。
- Manim用于适合数学可视化的内容，例如函数曲线、公式推导、参数变化、向量与矩阵、几何关系及有教学作用的数值变化。
- 停止使用Manim制作机器人走路、人物动作或复杂现实场景。机器人走路可以作为课程中的文字或静态图示案例，不能继续作为Manim动画制作任务。
- 根据具体教学内容选择静态课件或数学动画，不把整页课件与装饰性画面都交给Manim，也不将数学动画限制为四种固定程序模板。
- 正式课件统一使用DeepPresenter官方流程。此前替代项目查询及试验仅作历史记录，不再继续测试或切换正式引擎。
- 原八讲、每讲14–16分钟、真实配音、既定数字人、实际同步测量、局部修改与完整交付要求继续保留。第一讲优先完整交付。

## 2. 原详细文档

| 文档 | 用途 |
| --- | --- |
| [持续工作与恢复记录](MOOC_IMPLEMENTATION_RECOVERY_20261125.md) | 真实执行、失败原因、历史进程、已保存产物和恢复限制 |
| [原始PDF要求对应](MOOC_REQUIREMENT_TRACE_20261125.md) | 七项功能、Q01–Q21与实际通过条件 |
| [第一讲完整验收](FIRST_LECTURE_EXECUTION_20261126.md) | 第一讲八项功能、实测值、四类修改及交付文件 |
| [功能规格](MOOC_MANIM_FUNCTION_SPEC_20261125.md) | 功能设计，旧状态表仅作历史记录 |
| [实施与部署记录](MOOC_MANIM_EXECUTION_20261125.md) | 早期开发、部署及样例记录，不作为正式八讲完成依据 |

用户原始文件：`/Users/Apple/Downloads/智课工坊改进-1125.pdf`。用户本次明确调整的工具分工优先于旧PDF中已被替代的具体画面方案。

## 3. 已确认的实际状态

| 项目 | 当前完成部分 | 未完成部分 |
| --- | --- | --- |
| F01整课规划 | 八讲目录、79份材料及1,609页定位目录 | 八讲实际前置内容、目标覆盖及跨讲验收 |
| F02课件 | 官方DeepPresenter-native入口与既有环境 | 正式第一讲PPTX尚未生成 |
| F03数学动画 | 已有作者程序和实际片段 | 尚无通过独立审阅的正式动画；旧机器人动画停止采用 |
| F04逐句讲稿 | 第一讲10单元、109句、48项论述与27个视觉对象 | 与最终课件、数学动画及真实配音的全部对应检查 |
| F05同步成片 | 配音、词级时间、字幕、数字人和检查代码已集成 | 正式整讲真实配音、数字人成片及最终同步实测 |
| F06修改与复用 | 具体引用、版本与复用代码已集成 | 正式首讲四类实际操作及跨讲更新验收 |
| F07完整交付 | 导出和文件检查代码已集成 | 正式首讲及八讲完整交付包 |
| F08统一审查 | 有生成前文字审查、实际修改和画面审查记录 | 全部实际课件、动画、声音、成片检查与人工签收 |

完整功能验收为0/8，完整课程交付为0/8讲。软件检查数量不折算为功能完成数量。

此前按用户画面反馈单独重做的开场片段已实际渲染，时长103.867秒，仍使用内部分镜时间，没有真实配音，也未通过独立审阅。用户随后明确限制Manim用途，因此不继续将这个机器人片段作为正式方案推进。保留其源码、渲染和原审查记录，不删除历史文件。

## 4. 当前流程中的实际问题与调整顺序

此前`backend/smartcourse/app/mooc_content.py`中的`generate_reviewed_content`先遍历所有Manim单元、渲染并等待独立审阅，之后才调用`generate_native`。该顺序已在r101调整为先保存正式PPT，再制作数学动画。

后续实现按以下顺序进行：

1. 依据用户最新分工重新确认第一讲静态课件与数学动画的安排。开场机器人案例采用课件中的清楚图示；函数、数值、向量等动态解释按教学需要保留。
2. 优先使用DeepPresenter生成第一讲完整PPTX，实际打开并检查全部页面。生成课件不再等待全部动画先通过。
3. 对适用知识点单独生成数学动画，检查数学条件、数值、曲线、对象及实际过程。保留源码和必要素材。
4. 将通过检查的数学动画与对应课件关联，再使用实际配音时间渲染和合成。
5. 继续完整成片、四类修改与复用、文件交付及八项验收。先生成PPT不表示省略后续动画或成片检查。

上述顺序已在r101完成代码调整并部署到学校候选源码。当前仅正式课件阶段已实际启动，后续动画及成片仍待执行验收。

## 5. 2026-11-28官方方案查询

本节保留此前查询历史。用户随后指定只使用DeepPresenter，其他方案已停止推进，不作为正式课程的替代入口。

| 方案 | 查询到的事实 | 本项目安排 |
| --- | --- | --- |
| 现有DeepPresenter-native | 官方保留`v1.1.38`作为DeepPresenter论文复现版本；官方模型集合仍列出DeepPresenter-9B与GGUF | 保留为课件优先生成入口，复用已有运行条件 |
| 官方新版PPTAgent Skill | 当前开发分支提供面向Codex等编码助手的生成、修改、视觉审阅及可编辑PPTX转换流程；由当前助手编写页面 | 优先比较的官方更新方案，不能直接覆盖现有生成环境 |
| Presenton | 官方开源仓库提供可编辑PPTX、生成API、自部署及多个模型接入方式 | 可作为后续产品化候选；尚未完成本项目中文课程样例比较 |

来源：

- [PPTAgent当前官方说明](https://github.com/icip-cas/PPTAgent)
- [DeepPresenter复现版本说明](https://github.com/icip-cas/PPTAgent/tree/v1.1.38)
- [官方PPTAgent Skill说明](https://github.com/icip-cas/PPTAgent/blob/main/skills/pptagent/SKILL.md)
- [DeepPresenter官方模型集合](https://huggingface.co/collections/ICIP/deeppresenter)
- [Presenton官方仓库](https://github.com/presenton/presenton)

没有完成同一份课程内容的实际比较前，不填写“替代方案质量更高”或“升级已经完成”。

## 6. 目录与恢复限制

- 本地源码：`/Users/Apple/Documents/New project/zhike-mooc-manim-20261125`。
- 本地实际运行资料：`/Users/Apple/Documents/New project/outputs/zhike-product-upgrade-20261125/mooc-run`。
- 当前HTML进度报告：`/Users/Apple/Documents/New project/outputs/zhike-product-upgrade-20261125/function-report/index.html`。旧报告中的机器人重做说明需要按本次工具分工更新。
- 学校项目：`/root/fh2/smartcourse`；原SSH入口`10.70.29.46:30005`，网页入口`http://10.70.29.46:20005/#/mooc`。
- 正式课程：`mooc_d16f2bb498f04238`；第一讲任务：`task_42c6a77deb47`。
- 学校候选源码：`reports/mooc-20261125/source`；应用数据：`reports/mooc-20261125/app-data`；产物：`reports/mooc-20261125/artifacts`。
- 第一讲主执行器83274已在核对PID、PPID和完整命令后停止，不能沿用其运行状态。启动前重新读取实际进程与状态文件。
- 上次确认项目位于`/root/fh2`的持久化ext4卷；再次启动前检查实际挂载、可写性、解释器、配置、模型与输入材料。
- 环境、模型、缓存、临时文件与日志使用持久化目录。项目同时只使用一张物理GPU，保留平台主命令、SSH及归属不明的进程。
- 用户此前明确不登录算力平台；其他四张GPU的状态未知。不得把设备存在或不能查询解释为空闲。
- 不打印账号凭据，不将认证配置放入交付包，不重复执行r95–r100旧恢复脚本。
