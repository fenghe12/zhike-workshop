# 当前两讲源码整合

## 已应用到原项目（2026-11-30）

已将下方通过检查的60个文件改动实际应用到本地原项目，213个后端Python源码与审阅后的独立工作树逐字节相同。原文件按修改前字节和时间保存在 `outputs/zhike-product-upgrade-20261125/mooc-local-source-integration-20261130/original-before-actual-writeback`，实际应用记录为同级 `actual-original-project-writeback.json`。本次没有重启学校生产服务，也没有启动GPU或后台恢复。下方隔离整合与检查描述保留为应用前记录。

这份工作树包含学校当前实际执行的后端源码，并保留本地未提交的前端、后端、测试和文档。原项目目录没有覆盖。当前用户范围为 L01、L02，其他讲次保持历史状态。

## 当前内容

学校重建快照的 383 个条目中，213 个是 Python 源码，170 个是 AppleDouble 元数据旁文件。旁文件保留在原交付快照中，没有加入执行源码。最新的 `selected_template_math.py` 和 `selected_native_components.py` 已使用最终修订，包含 U06 version02 的真实 `video`、`states` 字段读取。

207 个源码与学校当前文件逐字节相同。6 个文件加入本机持久目录配置，保留原有的文件存在、数据来源、独立审阅和版本检查。学校默认目录仍为 `/root/fh2`。本机可显式设置 `SMARTCOURSE_PERSISTENT_ROOT`，临时目录、相对路径、不存在或不可写目录会直接报错。

3 个没有共同修改前副本的本地文件保留完整原件，并在这份工作树按已查看的精确差异整合：`mooc_acceptance.py`、`mooc_course_checks.py`、`mooc_lecture_acceptance.py`。差异涉及明确的两讲范围和人工 Q21 状态。自动聚合不会将人工签收写为通过。

## 已执行的检查

213 个 Python 源码通过语法解析。现有 103 个单元检查通过。本地原目录中 118 项未提交文件与保存副本的字节、修改时间相同。完整变更已通过 `git apply --check`，尚未应用到原目录。

最初失败日志保留。4 处错误来自第一次选择的解释器缺少 SymPy，随后采用本机已有且包含 SymPy 的 Python。另 2 个旧测试样例分别使用旧审阅身份和旧默认配音目录；仅在这份工作树更新样例，明确声明单元测试范围，没有降低实际审阅或媒体选择条件。

## 本地运行配置

`scripts/local-two-lecture-source-env.sh` 只配置环境，不启动应用、后台恢复、GPU或模型。使用前显式指定已经存在的持久目录：

```bash
export SMARTCOURSE_PERSISTENT_ROOT='/absolute/persistent/root'
export SMARTCOURSE_ROOT='/absolute/persistent/root/smartcourse-runtime'
source scripts/local-two-lecture-source-env.sh
```

作者与独立审阅的真实请求传输脚本位于 `scripts/current-codex-role-transports`。它们来自学校实际源码，本机适配将启动移入 `main()`，导入不创建队列、不启动服务。它们等待真实当前代理回答，不包含模型推理或自动回答功能。端口 17816、17817 只说明既定角色配置；本次没有启动这些服务。

无后台恢复的独立操作使用真实构造参数 `SmartCourseApplication(settings, start_background_services=False)`。正常启动默认行为保留；本次整合没有实例化正式应用。

## 真实素材与运行条件

交付目录 `source-materials/current-two-lecture-components/files/L01`、`L02` 包含原始来源、媒体选择、数学源码、真实音频及审查记录。各讲 `rendering-environment.json` 的 `originalPathToArchivePath` 保存学校绝对路径到包内路径的实际映射。复制到新目录后，须在独立副本中明确转换路径，保留原始记录；源码不会自动猜测文件位置或选择旧版语音。

配音选用为 L01 v5、L02 v4。已有音轨、ASR、词时、字幕均沿用原始实际记录。本次没有重新识别或生成音轨。L02 原 6 处 ASR 差异保留。用户已知悉口形未达到原标准，允许两讲继续交付；原测量、阈值和未通过状态保持。

完整媒体重生成没有在本机执行。模型权重、原音色与照片、官方工具环境、FFmpeg/FFprobe、真实代理回答入口仍须按原来源配置。模型代码隔离使用 Linux 内核功能，macOS 上会明确拒绝该执行入口。这些运行条件不能由单元检查替代。

课程最终同步、完整功能验收与人工 Q21 签收依各自实际记录判断，本文不将其标为通过。
