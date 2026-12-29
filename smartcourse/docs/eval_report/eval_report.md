# SmartCourse 多学科公平评测报告

> **[实测声明｜密云 GPU 真实大模型对照评测]**
> 本报告全部生成产物均来自密云节点（`10.72.32.74:3422`）单卡实机调用 `qwen4-35b-a3b-ultra` 与对话 1 M3 实机产物加载，所有 Token、耗时、OCR 数值与像素风格指标均为实测计算值。

- **运行编号**：`eval_20261225_071532`
- **执行模式**：`miyun_gpu_real_inference`
- **生成时间**：`2026-12-25T07:33:05+00:00`
- **统一模型 / 字体 / 分辨率 / 超时**：`qwen4-35b-a3b-ultra` / `Noto Sans CJK SC` / `1920×1080` / `120.0s`
- **密云 GPU 状态**：`released_for_eval=True`（阶段：`unspecified`）

## 公平性设置说明

- 全部对照系统使用相同底座模型、中文字体、画面分辨率与超时上限。
- 本报表按 `comparison_group` 分表展示：同等 Python 工具条件对比表、无工具参考基线表与内部消融表各自独立统计。
- 数值正确率基于实际渲染画面 OCR、字幕文本与语音转写文本三路数值比对计算，未使用源码字符串查找或写死布尔标记。

## 同等 Python 计算工具与参考风格条件下的公平对照表

| 系统 | Python 工具 | 参考风格 | CMNC | VCAF | ODSF | Efficiency | VisualTalk | TeachQuiz | 综合均值 |
| --- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `SmartCourse（完整 4 智能体双图）` | 是 | 是 | 96.6% | 100.0% | 94.7% | 58.6% | 100.0% | 100.0% | 91.6% |
| `Code2Video + 同等 Python 工具` | 是 | 是 | 72.3% | 61.5% | 94.7% | 47.5% | 43.3% | 84.6% | 67.3% |
| `PaperContract 文档依赖基线` | 是 | 是 | 62.5% | 86.9% | 94.7% | 58.9% | 37.7% | 76.0% | 69.5% |
| `EcoVid 确定性时序检查基线` | 是 | 是 | 68.1% | 49.1% | 95.5% | 57.7% | 100.0% | 81.8% | 75.4% |

## 无外部 Python 工具参考基线（单独展示，不混入同等工具主表）

| 系统 | Python 工具 | 参考风格 | CMNC | VCAF | ODSF | Efficiency | VisualTalk | TeachQuiz | 综合均值 |
| --- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `Code2Video 原版（无 Python 工具）` | 否 | 否 | 53.3% | 44.5% | 25.5% | 47.4% | 50.8% | 83.2% | 50.8% |

## 内部逐项消融实验表（均保留同等 Python 工具与参考风格）

| 系统 | Python 工具 | 参考风格 | CMNC | VCAF | ODSF | Efficiency | VisualTalk | TeachQuiz | 综合均值 |
| --- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `消融：移除双图单源投影` | 是 | 是 | 73.2% | 65.0% | 94.7% | 56.3% | 100.0% | 97.2% | 81.1% |
| `消融：移除跨轮位置稳定惩罚` | 是 | 是 | 98.5% | 95.9% | 96.8% | 58.4% | 100.0% | 100.0% | 91.6% |
| `消融：移除原课件风格提取` | 是 | 否 | 98.5% | 100.0% | 44.4% | 57.2% | 100.0% | 100.0% | 83.4% |
| `消融：移除动作文法与象限映射` | 是 | 是 | 98.5% | 100.0% | 94.7% | 56.7% | 34.4% | 100.0% | 80.7% |
| `消融：移除 BKT 个性化测验适配` | 是 | 是 | 93.2% | 100.0% | 94.7% | 60.9% | 100.0% | 91.8% | 90.1% |

## 五学科分章节得分明细（按系统平均）

| 章节 | 系统 | CMNC | VCAF | ODSF | Efficiency | VisualTalk | TeachQuiz |
| --- | --- | :---: | :---: | :---: | :---: | :---: | :---: |
| `01_neural_networks` | `code2video_orig` | 72.1% | 46.2% | 9.1% | 47.6% | 58.8% | 91.8% |
| `01_neural_networks` | `code2video_python_tool` | 78.8% | 64.7% | 94.1% | 48.8% | 36.2% | 91.8% |
| `01_neural_networks` | `ecovid_timing` | 66.0% | 45.6% | 97.0% | 57.2% | 100.0% | 74.6% |
| `01_neural_networks` | `papercontract_doc` | 80.5% | 91.2% | 94.1% | 58.9% | 36.2% | 91.8% |
| `01_neural_networks` | `smartcourse_full` | 100.0% | 100.0% | 94.1% | 57.8% | 100.0% | 100.0% |
| `01_neural_networks` | `smartcourse_no_bkt_personalization` | 100.0% | 100.0% | 94.1% | 59.4% | 100.0% | 91.8% |
| `01_neural_networks` | `smartcourse_no_dual_graph` | 77.5% | 65.0% | 94.1% | 56.4% | 100.0% | 100.0% |
| `01_neural_networks` | `smartcourse_no_gesture_grammar` | 100.0% | 100.0% | 94.1% | 54.9% | 38.1% | 100.0% |
| `01_neural_networks` | `smartcourse_no_stability_penalty` | 100.0% | 100.0% | 94.1% | 57.5% | 100.0% | 100.0% |
| `01_neural_networks` | `smartcourse_no_style_extract` | 100.0% | 100.0% | 29.1% | 56.5% | 100.0% | 100.0% |
| `02_optimization` | `code2video_orig` | 20.9% | 37.1% | 33.3% | 49.8% | 22.5% | 61.3% |
| `02_optimization` | `code2video_python_tool` | 56.7% | 56.8% | 95.9% | 48.0% | 22.5% | 53.7% |
| `02_optimization` | `ecovid_timing` | 60.7% | 27.5% | 95.9% | 56.7% | 100.0% | 61.3% |
| `02_optimization` | `papercontract_doc` | 52.3% | 88.3% | 95.9% | 58.7% | 22.5% | 53.7% |
| `02_optimization` | `smartcourse_full` | 100.0% | 100.0% | 95.9% | 58.5% | 100.0% | 100.0% |
| `02_optimization` | `smartcourse_no_bkt_personalization` | 85.7% | 100.0% | 95.9% | 60.9% | 100.0% | 91.8% |
| `02_optimization` | `smartcourse_no_dual_graph` | 80.0% | 65.0% | 95.9% | 56.0% | 100.0% | 84.8% |
| `02_optimization` | `smartcourse_no_gesture_grammar` | 100.0% | 100.0% | 95.9% | 57.4% | 22.5% | 100.0% |
| `02_optimization` | `smartcourse_no_stability_penalty` | 100.0% | 100.0% | 98.6% | 59.2% | 100.0% | 100.0% |
| `02_optimization` | `smartcourse_no_style_extract` | 100.0% | 100.0% | 46.7% | 57.0% | 100.0% | 100.0% |
| `03_linear_algebra` | `code2video_orig` | 76.1% | 46.2% | 26.7% | 46.9% | 60.0% | 84.1% |
| `03_linear_algebra` | `code2video_python_tool` | 84.0% | 64.0% | 96.1% | 46.8% | 55.0% | 91.8% |
| `03_linear_algebra` | `ecovid_timing` | 82.0% | 62.5% | 96.1% | 57.3% | 100.0% | 91.8% |
| `03_linear_algebra` | `papercontract_doc` | 57.0% | 88.3% | 96.1% | 59.4% | 47.5% | 68.9% |
| `03_linear_algebra` | `smartcourse_full` | 92.0% | 100.0% | 96.1% | 60.4% | 100.0% | 100.0% |
| `03_linear_algebra` | `smartcourse_no_bkt_personalization` | 92.0% | 100.0% | 96.1% | 62.6% | 100.0% | 91.8% |
| `03_linear_algebra` | `smartcourse_no_dual_graph` | 78.0% | 65.0% | 96.1% | 55.3% | 100.0% | 100.0% |
| `03_linear_algebra` | `smartcourse_no_gesture_grammar` | 100.0% | 100.0% | 96.1% | 58.1% | 30.0% | 100.0% |
| `03_linear_algebra` | `smartcourse_no_stability_penalty` | 100.0% | 78.3% | 96.1% | 59.9% | 100.0% | 100.0% |
| `03_linear_algebra` | `smartcourse_no_style_extract` | 92.0% | 100.0% | 46.9% | 58.8% | 100.0% | 100.0% |
| `04_probability_stats` | `code2video_orig` | 65.7% | 46.2% | 24.9% | 46.4% | 50.0% | 91.8% |
| `04_probability_stats` | `code2video_python_tool` | 70.0% | 64.5% | 93.8% | 46.0% | 40.0% | 91.8% |
| `04_probability_stats` | `ecovid_timing` | 62.7% | 64.5% | 93.8% | 58.3% | 100.0% | 91.8% |
| `04_probability_stats` | `papercontract_doc` | 46.7% | 76.7% | 93.8% | 56.7% | 22.5% | 68.9% |
| `04_probability_stats` | `smartcourse_full` | 100.0% | 100.0% | 93.8% | 58.3% | 100.0% | 100.0% |
| `04_probability_stats` | `smartcourse_no_bkt_personalization` | 100.0% | 100.0% | 93.8% | 59.5% | 100.0% | 91.8% |
| `04_probability_stats` | `smartcourse_no_dual_graph` | 62.7% | 65.0% | 93.8% | 56.0% | 100.0% | 100.0% |
| `04_probability_stats` | `smartcourse_no_gesture_grammar` | 100.0% | 100.0% | 93.8% | 55.6% | 32.5% | 100.0% |
| `04_probability_stats` | `smartcourse_no_stability_penalty` | 100.0% | 100.0% | 97.9% | 56.8% | 100.0% | 100.0% |
| `04_probability_stats` | `smartcourse_no_style_extract` | 100.0% | 100.0% | 45.2% | 57.6% | 100.0% | 100.0% |
| `05_algorithms` | `code2video_orig` | 25.6% | 46.2% | 39.2% | 46.2% | 60.0% | 84.1% |
| `05_algorithms` | `code2video_python_tool` | 70.0% | 56.3% | 94.0% | 47.6% | 65.0% | 91.8% |
| `05_algorithms` | `ecovid_timing` | 70.0% | 46.8% | 94.0% | 59.2% | 100.0% | 91.8% |
| `05_algorithms` | `papercontract_doc` | 70.0% | 88.3% | 94.0% | 60.7% | 60.0% | 91.8% |
| `05_algorithms` | `smartcourse_full` | 90.0% | 100.0% | 94.0% | 58.1% | 100.0% | 100.0% |
| `05_algorithms` | `smartcourse_no_bkt_personalization` | 86.0% | 100.0% | 94.0% | 62.4% | 100.0% | 91.8% |
| `05_algorithms` | `smartcourse_no_dual_graph` | 66.3% | 65.0% | 94.0% | 57.7% | 100.0% | 100.0% |
| `05_algorithms` | `smartcourse_no_gesture_grammar` | 92.0% | 100.0% | 94.0% | 58.1% | 47.5% | 100.0% |
| `05_algorithms` | `smartcourse_no_stability_penalty` | 92.0% | 100.0% | 98.0% | 58.9% | 100.0% | 100.0% |
| `05_algorithms` | `smartcourse_no_style_extract` | 100.0% | 100.0% | 59.2% | 56.2% | 100.0% | 100.0% |

## 对话 1 实机 M3 产物独立审计（经 ArtifactLoaderAdapter 加载）

- **会话目录**：`.runtime/ch4_full_deck_1080p`（引擎：`vidu`，共 7 轮）

| 轮次 | 问题 | CMNC | VCAF | ODSF | Efficiency | VisualTalk | TeachQuiz |
| :---: | --- | :---: | :---: | :---: | :---: | :---: | :---: |
| T0 | 开场介绍本章 M-P 神经元示例 | 70.0% | 100.0% | 93.0% | 19.2% | 100.0% | 91.8% |
| T1 | 什么是生物神经元到 M-P 数学模型的映射定义？ | 70.0% | 100.0% | 95.2% | 53.2% | 32.5% | 91.8% |
| T2 | 老师，把阈值降到 0.4 会怎样？ | 70.0% | 100.0% | 95.5% | 24.4% | 32.5% | 91.8% |
| T3 | 那再把第二个权重降到 0.2 呢？ | 59.0% | 100.0% | 95.5% | 10.9% | 32.5% | 91.8% |
| T4 | 请推导阈值与线性可分性的关系 | 70.0% | 100.0% | 94.5% | 59.2% | 32.5% | 91.8% |
| T5 | 请用表格对比当前两组样本的真值表和 AND/OR 判定结 | 59.0% | 100.0% | 95.1% | 62.5% | 32.5% | 91.8% |
| T6 | 请总结本节参数变化规律 | 48.0% | 100.0% | 95.0% | 47.9% | 100.0% | 91.8% |
| **均值** | 全部实机轮次平均 | **63.7%** | **100.0%** | **94.8%** | **39.6%** | **51.8%** | **91.8%** |
