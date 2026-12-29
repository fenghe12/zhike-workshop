# SmartCourse（智课工坊）双路线全量代码归档索引

本归档分支集中整理了截至 2026 年 12 月 29 日的智课工坊双路线教学视频生成与语音同步视觉引导核心代码、分镜脚本、评测报告与汇报网页生成工具（大体积视频、音频与中间渲染缓存已由 `.gitignore` 排除）。

## 模块结构总览

| 模块目录 | 职责定位 | 核心脚本与产物说明 |
|---|---|---|
| `smartcourse/` | 中心多智能体编排与五层缓存内核 | `src/smartcourse/agents/`（导演、讲师、视觉编程、动作编排）、`contracts/`、`renderers/`（CosyVoice 3、Vidu S3、Manim）、`runtime/`、`scheduler/`、`benchmarks/` |
| `smartcourse_film_proto/` | 动漫化 / 影视化重设计 · 版本 A（基座生产） | `src/pptx_extractor.py`（OOXML 编组与公式还原）、`src/themes.py`（6 学科主题）、`src/skia_primitives.py`、`src/vidu_bridge.py`（32 手势动作同步与跨块末帧接力）、`src/teacher_compositor.py`（大腿中景去灰边合成）、`animations/`（16 段无降级学科机理动画） |
| `dev/sync_film/` | 动漫化 / 影视化重设计 · 版本 B + Visual Cue 版本 2 | `speech_subbeat_aligner.py`（25ms RMS 停顿谷分句对齐）、`skia_visual_cues.py`（Skia 零裁剪 5+1 视觉引导）、`sync_film_renderer.py`、`ALL8_SYNC_FILM_DELIVERY_REPORT.md`、`reports/` |
| `dev/sync_engine/` | Visual Cue 版本 1（原 PPT 保真版面 5+1 同步） | `pptx_analyzer.py`（OOXML 状态拆解，终态 SSIM ≥ 0.9994）、`voice_aligner.py`（SenseVoice CTC 词对齐）、`cue_renderer.py`、`feedback_loop.py`、`pipeline.py`、`outputs_all8/ALL8_DELIVERY_REPORT.md` |
| `smartcourse_sync_proto/` | 早期整页推镜与多基元视觉引导原型 | `visual_cue_engine.py`、`render_sync_v2.py`、`universal_ground_and_repair.py` |
| `SmartCourse_Report_20261229/` | 八校双路线汇报网页与便携压缩包构建器 | `prepare_assets.py`、`build_report.py`、`compress_and_pack_1gb.py`、`README_视频清单.md` |
| `backend/smartcourse/` & `vue-app/` | 智课工坊 Web 服务、自然打断问答与前端界面 | 承接自 `feature/natural-interruption-20261220` 与 `main` 主干 |
