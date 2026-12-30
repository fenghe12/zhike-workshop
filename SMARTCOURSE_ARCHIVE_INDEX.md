# SmartCourse（智课工坊）全路线最终成果与美化资产归档索引（2026-12-30）

本索引汇总截至 2026 年 12 月 30 日仓库内来自各个对话的全部已认可成果、美化路线与对应入口，便于统一查阅与播放。本次目录清理仅移除 `dev/sync_engine/` 内无引用的历史调试缓存；其余全部路线与美化产物均保持完整。

- **零拷贝统一总览网页（推荐入口）**：[SmartCourse_Final_Portal_20261230/index.html](file:///Users/Apple/Documents/New%20project/zhike-mooc-manim-20261125/SmartCourse_Final_Portal_20261230/index.html)（直接相对路径调用仓库内全部最新 1080p 成片与报告，零冗余拷贝）
- **12 月 29 日 70 视频打包快照网页**：[SmartCourse_Report_20261229/index.html](file:///Users/Apple/Documents/New%20project/zhike-mooc-manim-20261125/SmartCourse_Report_20261229/index.html)（另有便携压缩包 `SmartCourse_Report_20261229_Videos_and_HTML.zip`，其中原 PPT 路线为 12 月 28 日 100 页快照）

## 各模块与跨对话成果总览

| 模块目录 | 来源与职责定位 | 当前状态与核心资产 |
|---|---|---|
| `dev/sync_engine/` | 本对话 · **原 PPT 保真版面 5+1 教学同步引擎** | **已完成全量 395 页最终版**：8 校 **395 / 395 页**通过程序门禁（终态 SSIM ≥ `0.99942`，6 门课达 `1.00000`），累计 **54 / 54 段**独立音视频审核通过，8 支主成片共 **6857.63 秒 / 247.16 MB**；入口 [README.md](file:///Users/Apple/Documents/New%20project/zhike-mooc-manim-20261125/dev/sync_engine/README.md)、[ALL8_DELIVERY_REPORT.md](file:///Users/Apple/Documents/New%20project/zhike-mooc-manim-20261125/dev/sync_engine/outputs_all8/ALL8_DELIVERY_REPORT.md) |
| `smartcourse_film_proto/` | 并行美化对话 · **影视化重设计 · 版本 A（含新增 09/10）与三后端可互换抠像** | **10 门完整成片**（八校 395 页 + 新增 `09_astro_bbn`、`10_ai_nn`）：6 套学科主题、3D 倾斜曲面大屏、16 段定制科学机理动画、Vidu 32 手势数字人；新增统一可互换三后端抠像模块 `src/matting_backends.py`、`src/remote_vidu_worker.py` 与自动路由合成器 `src/teacher_compositor.py`；成片目录 `smartcourse_film_proto/videos_vidu_final/` |
| `dev/sync_film/` | 并行美化对话 · **影视化重设计 · 版本 B（Visual Cue v2）** | **8 校 395 页完整成片**（共 **4636.08 秒 / 542.28 MB**）：930 个分句同步项、25ms 音频停顿谷对齐、Skia 全页无缩放 5+1 视觉引导，16 / 16 段独立音视频审核通过；入口 [ALL8_SYNC_FILM_DELIVERY_REPORT.md](file:///Users/Apple/Documents/New%20project/zhike-mooc-manim-20261125/dev/sync_film/ALL8_SYNC_FILM_DELIVERY_REPORT.md) |
| `live_qa_proto/` | 并行美化对话 · **12 门课实时弹幕答疑 + 抠像对照实测** | `out_all12/` 已生成 **12 支完整 1080p24 成片**（含 `11_nankai_physics`、`12_grad_descent`，双栏全程数字人 + 19 段学科机理动画）；`matte_ab_proto_20261230/` 已完成火山 7 号卡 6 段 12 秒对比实测与三后端端到端互通验证，并同步接入 `generate_all12_remote_assets.py` |
| `zhiyan_platform/` | 并行平台对话 · **智演实时交互式微课 Web 平台** | 本地 `http://127.0.0.1:8890/`（FastAPI + SQLite + 五层缓存）：接入 Qwen4-35B、CosyVoice 3、SenseVoice 与 Vidu S3 实时口型/抠像，含 4 套课程自适应视图、教师工作台与 SCORM 1.2 导出；说明见 [DELIVERY_SUMMARY.md](file:///Users/Apple/Documents/New%20project/zhike-mooc-manim-20261125/zhiyan_platform/DELIVERY_SUMMARY.md) |
| `SmartCourse_Report_20261229/` | 并行美化对话 · **八校双路线 70 视频打包汇报快照** | 仿 `SmartCourse-20261226` 视觉样式，含 `prepare_assets.py`、`build_report.py`、`compress_and_pack_1gb.py`、`index.html` 与 1 GB 以内压缩包 |
| `smartcourse_sync_proto/` | 早期原型与外部参考图集 | `visual_cue_gallery/index.html`（外部参考实例与 B 站 StatQuest 实拍截图对照）及早期推镜原型 `output/visual_cue_showcase_1080p24.mp4` |
| `smartcourse/` | 离线核心架构与四智能体主干 | 导演、讲师、视觉编程与动作编排多智能体及五层缓存内核（当前有另一对话在网页端执行俄语 12 页与 38 页测试任务） |
| `fh/smartcourse/deliverables/` | 12 月 22–26 日早期基线成果 | 苏老师统一流程 V6 / V20、南开物理 24 页 V26、男女双演播室及五学科基线视频 |
| `backend/smartcourse/` & `vue-app/` | 智课工坊 Web 服务与前端界面 | 承接自 `feature/natural-interruption-20261220` 与主干分支 |

## 八校四套最新主成片路径速查

| 编号 | 高校与课程 | 原 PPT 保真 5+1（`dev/sync_engine` 最新 395 页） | 影视化版本 A（`smartcourse_film_proto`） | 影视化版本 B（`dev/sync_film`） | 实时弹幕答疑版（`live_qa_proto/out_all12`） |
|---:|---|---|---|---|---|
| 01 | 斯坦福 CS 106AX（13 页） | `01_stanford_interactive_graphics_master.mp4` (476.45s / 15.50 MB) | `01_stanax_tech_vidu_1080p24.mp4` (234.61s / 30.93 MB) | `01_stanax_tech_synced_vidu_1080p24.mp4` (234.61s / 24.72 MB) | `01_stanax_live_danmaku_qa_1080p24.mp4` (428.72s / 53.30 MB) |
| 02 | 华盛顿大学 CSE 312（61 页） | `02_uw_conditional_prob_ch1_master.mp4` (1014.75s / 35.18 MB) | `02_prob_obsidian_vidu_1080p24.mp4` (672.96s / 94.11 MB) | `02_prob_obsidian_synced_vidu_1080p24.mp4` (672.96s / 80.52 MB) | `02_prob_live_danmaku_qa_1080p24.mp4` (881.45s / 103.45 MB) |
| 03 | 伍斯特理工 DATA VIS（51 页） | `03_wpi_present_data_master.mp4` (1089.99s / 40.37 MB) | `03_wpi_editorial_vidu_1080p24.mp4` (591.79s / 82.63 MB) | `03_wpi_editorial_synced_vidu_1080p24.mp4` (591.79s / 67.66 MB) | `03_wpi_live_danmaku_qa_1080p24.mp4` (807.29s / 95.74 MB) |
| 04 | 伊利诺伊 UIUC CS 421（88 页） | `04_uiuc_type_systems_master.mp4` (1406.02s / 44.30 MB) | `04_ill_violet_vidu_1080p24.mp4` (1099.42s / 145.96 MB) | `04_ill_violet_synced_vidu_1080p24.mp4` (1099.42s / 117.61 MB) | `04_ill_live_danmaku_qa_1080p24.mp4` (1321.90s / 146.09 MB) |
| 05 | 俄勒冈大学 CIS 441（141 页） | `05_oregon_cis441_graphics_master.mp4` (1599.77s / 51.33 MB) | `05_oregon_tech_vidu_1080p24.mp4` (1281.17s / 198.03 MB) | `05_oregon_tech_synced_vidu_1080p24.mp4` (1281.17s / 161.80 MB) | `05_oregon_live_danmaku_qa_1080p24.mp4` (1516.72s / 189.39 MB) |
| 06 | 伯克利 ASTRO C228（9 页） | `06_berkeley_astro_cmb_master.mp4` (380.27s / 15.70 MB) | `06_astro_cosmos_vidu_1080p24.mp4` (181.61s / 30.49 MB) | `06_astro_cosmos_synced_vidu_1080p24.mp4` (181.61s / 23.16 MB) | `06_astro_live_danmaku_qa_1080p24.mp4` (355.20s / 48.72 MB) |
| 07 | 德州大学 AST 309N（29 页） | `07_texas_black_holes_master.mp4` (772.86s / 40.97 MB) | `07_texas_cosmos_vidu_1080p24.mp4` (503.29s / 73.60 MB) | `07_texas_cosmos_synced_vidu_1080p24.mp4` (503.29s / 58.42 MB) | `07_texas_live_danmaku_qa_1080p24.mp4` (756.29s / 92.59 MB) |
| 08 | 生态学 EEB 304（3 页） | `08_bio_grain_rselected_master.mp4` (117.52s / 3.81 MB) | `08_bio_emerald_vidu_1080p24.mp4` (71.23s / 10.67 MB) | `08_bio_emerald_synced_vidu_1080p24.mp4` (71.23s / 8.37 MB) | `08_bio_live_danmaku_qa_1080p24.mp4` (249.57s / 31.77 MB) |

新增扩展课程：`09_astro_bbn`（版本 A `78.50s / 12.50 MB`，弹幕答疑版 `271.30s / 35.48 MB`）、`10_ai_nn`（版本 A `537.32s / 62.58 MB`，弹幕答疑版 `780.00s / 89.84 MB`）、`11_nankai_physics`（弹幕答疑版 `684.66s / 45.18 MB`）、`12_grad_descent`（弹幕答疑版 `342.94s / 32.13 MB`）。

## 数字人三后端可互换抠像架构与对照实测（2026-12-30）

为兼顾生产速度与手指、发丝、耳垂边缘精度，数字人抠像已抽象为统一接口 `BaseVideoMattingBackend`（见 [matting_backends.py](file:///Users/Apple/Documents/New%20project/zhike-mooc-manim-20261125/smartcourse_film_proto/src/matting_backends.py)），提供三种可随时互换的后端实现，并贯通远端工作节点 [remote_vidu_worker.py](file:///Users/Apple/Documents/New%20project/zhike-mooc-manim-20261125/smartcourse_film_proto/src/remote_vidu_worker.py)、资产调度脚本 [generate_all12_remote_assets.py](file:///Users/Apple/Documents/New%20project/zhike-mooc-manim-20261125/live_qa_proto/generate_all12_remote_assets.py) 与本地演播室合成器 [teacher_compositor.py](file:///Users/Apple/Documents/New%20project/zhike-mooc-manim-20261125/smartcourse_film_proto/src/teacher_compositor.py)。本地合成器会自动读取素材同级 `_meta.json` 中的 `matte_backend` 与 `bbox` 字段，对 `576×1008` 与原生 `768×1344` 输出自动等比对齐至同一中景机位；`birefnet` / `birefnet_vitmatte` 走无损直出预乘，`rvm` 走 V6e 外沿清理路径。

### 三种可互换实现与火山 864 帧同片实测指标

在火山单张 H20 显卡上使用 3 组 12 秒真实问答音频（倾听抬手、大幅引介板书、双手交替对比，共 864 帧）完成同底片对照，并同步验证了纯绿幕 `#00B140` 方案：

| 后端标识 | 底图与输出分辨率 | 手部与上身清晰度均值（拉普拉斯方差） | 帧间边缘变化（越低越平滑） | 面部绿偏色（自然肤色约 `-11.0`） | 12 秒单卡耗时 | 适用场景与画面表现 |
|---|---|---:|---:|---:|---:|---|
| `rvm` | 浅灰底，`576×1008`（内部 `0.4×`） | `56.6` | `3.54` | `-9.9`（自然） | ~15 秒 | 速度最快、显存开销最低，兼容全部历史缓存素材；大幅伸手时虎口与耳垂外沿较糊，需搭配本地 V6e 清理 |
| `birefnet` | 浅灰底，原生 `768×1344` | `74.9`（+32%） | `3.47` | `-11.0`（自然） | ~81 秒 | 画质与速度平衡；清晰度大幅提升，虎口灰膜与指尖白边基本消除，发丝边缘略硬 |
| `birefnet_vitmatte`（推荐默认） | 浅灰底，原生 `768×1344` | **`75.6`（+34%，最高）** | **`3.46`（最低）** | **`-11.0`（自然）** | ~156 秒 | 综合质量最高；`BiRefNet-matting` 自动三分图叠加 `ViTMatte-Small` 精算，发丝、耳垂、指缝过渡自然且无闪烁，无偏色 |
| 对照实验：纯绿幕 `#00B140` + 控幅手势 | 绿幕底，原生 `768×1344` | `66.4`（+17%） | `1.95`（因手势放慢） | `-13.3`（略偏冷紫） | ~122 秒 | 控幅手势提示词显著减少挥手运动模糊；但 Vidu S3 在 4–5 秒后会将纯绿幕布漂移成竖纹墙、玻璃墙或灰窗帘，且绿光反射导致肤色与西装偏冷，故生产路线保留浅灰底图 |

- **最佳新生成配方**：保留浅灰演播室底图 + 控幅稳手势提示词（手势收在腰胸之间、放慢摆臂）+ `--matte-backend birefnet_vitmatte`（追求半耗时可选 `birefnet`，追求极速预览可选 `rvm`）。
- **常用切换命令**：
  ```bash
  # 生成素材时切换任意后端（rvm / birefnet / birefnet_vitmatte），加 --keep-raw 可保留原始 768x1344 视频供后续免重生成重抠
  python live_qa_proto/generate_all12_remote_assets.py --courses 02_prob --matte-backend birefnet_vitmatte --keep-raw

  # 对已保存的原始 Vidu 视频直接切换后端重抠（远端单卡）
  python smartcourse_film_proto/src/remote_vidu_worker.py --rematte-input raw.mp4 --matte-backend birefnet --gpu 7 --out-dir <out> --tmp-dir <tmp> --cache-dir <cache>
  ```
- **对照验证产物**：
  - 四列并排 1080p 对比视频：[ab_compare_t1_open_1080p24.mp4](file:///Users/Apple/Documents/New%20project/zhike-mooc-manim-20261125/live_qa_proto/matte_ab_proto_20261230/out/ab_compare_t1_open_1080p24.mp4)、[ab_compare_t2_wide_1080p24.mp4](file:///Users/Apple/Documents/New%20project/zhike-mooc-manim-20261125/live_qa_proto/matte_ab_proto_20261230/out/ab_compare_t2_wide_1080p24.mp4)、[ab_compare_t3_compare_1080p24.mp4](file:///Users/Apple/Documents/New%20project/zhike-mooc-manim-20261125/live_qa_proto/matte_ab_proto_20261230/out/ab_compare_t3_compare_1080p24.mp4)
  - 耳部与手部放大逐帧对照图：[ab_zoom_t1_open.jpg](file:///Users/Apple/Documents/New%20project/zhike-mooc-manim-20261125/live_qa_proto/matte_ab_proto_20261230/out/ab_zoom_t1_open.jpg)、[ab_zoom_t2_wide.jpg](file:///Users/Apple/Documents/New%20project/zhike-mooc-manim-20261125/live_qa_proto/matte_ab_proto_20261230/out/ab_zoom_t2_wide.jpg)、[ab_zoom_t3_compare.jpg](file:///Users/Apple/Documents/New%20project/zhike-mooc-manim-20261125/live_qa_proto/matte_ab_proto_20261230/out/ab_zoom_t3_compare.jpg)
  - 三后端同屏机位对齐冒烟图：[interchangeable_3backends_compositor_check.jpg](file:///Users/Apple/Documents/New%20project/zhike-mooc-manim-20261125/live_qa_proto/matte_ab_proto_20261230/smoke_3backends/interchangeable_3backends_compositor_check.jpg)
  - 实验汇总记录：[ab_summary.json](file:///Users/Apple/Documents/New%20project/zhike-mooc-manim-20261125/live_qa_proto/matte_ab_proto_20261230/out/ab_summary.json)

## 哈工大单卡离线部署环境（RTX 4090 48 GB，2026-12-30）

已在哈工大服务器 `10.70.29.46:30005` 的持久化独立目录 `/root/fh2/smartcourse/film_qa_v2/` 完成 `02_prob` V2 全套离线环境、代码与权重部署，保留原有 Web 服务与并发任务零干扰，无需外网或火山集群即可运行完整流程：

- **环境与入口**：`source /root/fh2/smartcourse/film_qa_v2/env.sh`（自动加载持久化 Python 扩展层 `py_overlay/`、`libEGL`/`libGL`、无头中文字体与数学字体、`ffmpeg` 7.0.2、`soffice`、`HF_HUB_OFFLINE=1` 与全部缓存/临时目录）。
- **已验证离线组件与权重**：
  - 原生 `sm_89` Vidu S3 可执行程序与 40 GB 权重 + `768×1344` 预热缓存（与 [hit_vidu_worker.py](file:///Users/Apple/Documents/New%20project/zhike-mooc-manim-20261125/smartcourse_film_proto/src/hit_vidu_worker.py) 对接，支持 `--pause-qwen` 显存安全让出与自动恢复）。
  - 本地 CosyVoice 3 权重（默认配置沉稳高校教授音色 `serious_female` / `serious_male`，并支持 `--teacher-voice-wav` + `--teacher-voice-text` 零样本克隆真实教师原声）。
  - 三套本地离线抠像权重：`rvm`（已有）、`BiRefNet-matting`（844 MB）与 `ViTMatte-Small`（99 MB），全部存放在 `/root/fh2/smartcourse/film_qa_v2/models/` 并支持离线切换。
  - 64 核 CPU Skia 渲染栈（[skia_primitives.py](file:///Users/Apple/Documents/New%20project/zhike-mooc-manim-20261125/smartcourse_film_proto/src/skia_primitives.py) 文件级无头字体加载 + [pptx_extractor.py](file:///Users/Apple/Documents/New%20project/zhike-mooc-manim-20261125/smartcourse_film_proto/src/pptx_extractor.py) PyMuPDF 转图 + [hit_offline_pipeline.py](file:///Users/Apple/Documents/New%20project/zhike-mooc-manim-20261125/live_qa_proto/hit_offline_pipeline.py) 端到端编排）。
- **离线一键自检与运行命令**：
  ```bash
  source /root/fh2/smartcourse/film_qa_v2/env.sh
  # 1) 纯 CPU 离线自检（不占用 GPU）
  CUDA_VISIBLE_DEVICES="" "$FILM_V2_PYTHON" "$FILM_V2_ROOT/repo/live_qa_proto/hit_offline_pipeline.py" --self-check
  # 2) 输入任意 .pptx 生成沉稳音色 + Vidu S3 + 精细抠像 1080p24 交互答疑成片（可加 --teacher-voice-wav 克隆教师原声）
  "$FILM_V2_PYTHON" "$FILM_V2_ROOT/repo/live_qa_proto/hit_offline_pipeline.py" \
    --pptx /path/to/course.pptx --work-dir "$FILM_V2_ROOT/work/my_course" \
    --voice-preset serious_female --matte-backend birefnet_vitmatte --pause-qwen --keep-raw
  ```
