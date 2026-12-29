# SmartCourse 离线架构包

`smartcourse` 是独立的 Python 工程包，聚焦个性化教学、多轮追问增量生成与拟真全身演播厅数字人三条主线。

## 模块结构

- `src/smartcourse/schemas/`：跨模块共享数据契约（`StudentState`、`ExecutableStateModule`、`TurnExecutionArtifact`）。
- `src/smartcourse/contracts/`：`.pptx` 主题与安全区提取、AST 白名单沙箱编译、编译期性质模糊验证、双层语义差分（ΔD/ΔR）与依赖闭包缓存、最小扰动反例搜索、4 类跨学科通用原语、单源四路确定性投影。
- `src/smartcourse/runtime/`：两级约束视觉排版引擎、符号化 TTS 时序绑定、`Reels-RSI`（L0→L3）规则编译器、持久化上下文缓存。
- `src/smartcourse/agents/`：严格 4 个智能体（`CourseDirectorAgent`、`PedagogyLecturerAgent`、`VisualCodeAgent`、`GestureEmbodimentAgent`）与独立人设提示词。
- `src/smartcourse/scheduler/`：可校准离线全局参照调度器（`offline_dag_dp`）。
- `src/smartcourse/renderers/`：Manim 0.19.0、Pillow 自适应帧率逐层动画、浏览器 HTML/CSS 交互导出、CosyVoice 3、Vidu S3、离线 ASR 与 1080p 视频合成器。
- `src/smartcourse/cli.py`：命令行入口。

## 暂停功能

在线突发打断随机调度、实时麦克风连续收音、WebRTC 低延迟推流以及数字人手持激光笔坐标指向当前均处于暂停（ON HOLD）状态。

## 持久化目录约定

本地缓存、日志、规则库、轨迹与临时文件统一保存在 `smartcourse/.runtime/` 下，不向 `/tmp` 或 `/var/tmp` 写入任何运行产物。
