# 智课工坊里程碑固化记录（2026-12-22）

本文件固化截至 2026-12-22 已完成并验证的全部原型、脚本、数据记录与失败案例，作为下一阶段“纯流式 5 分钟语音对话 + 浏览器实时逐行板书 + 智能体统一调度”开发的固定起点。

## 一、已完成的核心阶段与验收结果

| 阶段 | 本地路径 | 核心规格与实测结果 |
|---|---|---|
| 1. 动态课件与连续音频插问版 | `/Users/Apple/.gemini/antigravity/scratch/smartcourse_natural_interruption/index.html` | `1920×1080`、`30fps`、`221.87s`；句间停顿插问、教室底噪、16 秒循环背景乐自动压低、`python-pptx` 原生可编辑课件。 |
| 2. 离线 5 题全身数字人里程碑 | `/Users/Apple/.gemini/antigravity/scratch/smartcourse_landmark_5q/index.html` | `1920×1080`、`30fps`、`282.23s`；逐停顿帧对齐人物坐标加 8 帧余弦混合，5 处入场 `teacher_MAD` 全部下降（如 Q3 `5.31 → 0.063`）；修复 Q3 代码框底部绿色条与缩进。 |
| 3. 46 秒双卡提前送字原型 | `/Users/Apple/.gemini/antigravity/scratch/smartcourse_live_ack_proto/index.html` | `1920×1080`、`24fps`、`46.00s`；双卡连续生成（`GPU 4,3`，`p2p=True`），验证 8 段同音色不重复预定义回应池；定位 3 处提示卡片单帧消失问题。 |
| 4. v1 279 秒双卡双指令原型 | `/Users/Apple/.gemini/antigravity/scratch/smartcourse_live_5m_proto/index.html` | `1920×1080`、`24fps`、`279.00s`；演播厅 `151.50s`（54.3%）+ 全屏课件 `127.50s`（45.7%）；生成 `241.70s`（`RTF = 0.866`）；修复琥珀色卡片消失问题，左侧大屏最大相邻帧差降至 `5.51`（`30/38 ≤ 0.08`）。 |
| 5. v2 279 秒双卡七动作原型（当前视觉基线） | `/Users/Apple/.gemini/antigravity/scratch/smartcourse_live_5m_v2_gestures/index.html` | `1920×1080`、`24fps`、`279.00s`（6696 帧）；预编码 7 条全身教学动作指令（`S0–S6`，编码 `0.530s`），运行中按 JSON `"style"` 选择且不清空历史状态；启动 `38.86s`，总生成 `235.60s`（`RTF = 0.844`，单段峰值 `16.53 FPS`，片尾提前 `+43.43s`）；讲师每秒平均变化量从 `0.614` 升至 `0.828`（`S2` 抬右手指向左侧 `2.00` 倍）；修复放大时旧字幕叠底与孤立句号换行；附 521 点 1 Hz 硬件监测（合成阶段）与 279 秒成片曲线。 |
| 6. 五阶段 + 失败案例单文件合集 | `/Users/Apple/.gemini/antigravity/scratch/smartcourse_all5_singlefile/智课工坊_五阶段完整合集_单文件内嵌版.html` | `152.24 MB`（`159,632,020` 字节）；去重内嵌 45 份唯一资源（7 段 MP4、29 张图、8 段 WAV、1 份 PPTX），往返解码 `45/45` 一致，按标签页惰性解码为 `Blob` 地址播放。 |
| 7. 5 秒内开口渐进生成与帧率对比 | `/Users/Apple/.gemini/antigravity/scratch/smartcourse_realtime_5s_proto/index.html` | 模拟学生刚说完话（无提前文字，模拟 `0.70s` 识别与首句生成，随后真实密云 `GPU 1,2` 计时）：模式 A 纯连续 16s 讲师在等 5s 后仍停顿 `7.70s`；模式 B（`4s` 露脸 + `12s` 渐进课件 + `6s` 露脸 + `12s` 渐进课件 + `6s` 露脸）在 **`3.69s` 起播**，全程 `40s` **`0.00s` 停顿**（`b1 +0.20s`、`b2 +1.85s`、`b3 +9.58s`）。附 `24/20/18/15 FPS` 同步 2×2 对比视频与帧差数据。 |

## 二、失败案例归档（不再沿原路线重复尝试）

详见 [BADCASE_HOI_POINTER_20261222.md](BADCASE_HOI_POINTER_20261222.md)：

1. 早期二维简化骨架与平面翻页笔叠加版（`h3_teaching_control_audit.jpg`、`pointer_ref_rgb240.png`、`caseA_hoi_pointer_stage_1080p.mp4`）。
2. `MiniMax-H3`（V6 / Ref2VA）纯动作路线（`hoi_h3_bridge.py` 第 726 行 `reference_audio_used: False`，无中文对口型，既有轨迹记录偏差 33–99 像素）。
3. `Vidu S3` 持笔参考图 + 预设红点版（`vidu_pointer_proto_final_1080p.mp4`，红点来自预设坐标无法从三维笔尖反算，`7.2s` 因 `"open hand"` 手指短暂张开）。

## 三、持久化路径与核心执行程序

- 密云基础目录 `$D`：`/lpai/volumes/base-vla-lx-my/mayongjia/base-vla-lx-my/code/MindWolrd/repos/mindworld/fh/smartcourse-digital-human-20261221`
- 双卡七动作推理程序：`$D/build/build-sm90/bin/vidu_generate_pipe_v2`（`2.5 MB`，源码副本 `$D/outputs/live_pipe_test/vidu_generate_pipe_v2.cpp`，原仓库 `repos/locavatar` 未改动）
- 核心输出目录：
  - `$D/outputs/live_5m_v2_gestures/`（`24 MB`）
  - `$D/outputs/realtime_5s_proto/`
  - `$D/outputs/vidu_pointer_proto/`（失败案例留档，`3.0 MB`）
- 临时目录约束：统一使用 `$D/tmp`，禁止写入 `/tmp` 或 `/var/tmp`。
- 学校服务器配音环境：`/root/fh2/smartcourse/envs/backend/bin/python`（CosyVoice 3 CPU）。

## 四、重要限制记录

1. `vidu_generate_pipe_v2.cpp` 第 39 行固定 `constexpr int fps = 24;`（每 `0.5s` 音频固定输出 `12` 帧）。只在播放端降低帧率到 `20 / 18 / 15 FPS` 可以减少传输帧数 `16.7%–37.5%`，不能直接缩短模型自身推理耗时；若要真正提速，需改造/蒸馏时间步长或减少采样步数。
2. 4 卡并行开启 `--sage-attention all` 会在 `repos/locavatar/engines/nvidia/vidu-s3/src/cuda/flash_attention.cu` 第 `60`、`309` 行因共用 `thread_local` 临时缓存发生非法显存访问；当前稳定基线保持双卡 `p2p=True`。
3. 硬件 1 秒采样 `compose_telemetry_1hz.csv`（521 点）来自 `v2` 合成与审计阶段；生成阶段时间来自 `pipe_v2.stderr.log` 与 `build_v2.log`（23 段记录）。
4. `modeB_realtime_40s_1080p.mp4` 中因密云字体库缺少上下标字形，`x₁²` 显示为方框；浏览器直接渲染 HTML 正常显示。

## 五、下一阶段目标（苏老师 2026-12-22 指导方向）

- 转向**无预设 PPT、纯流式 5 分钟现场语音对话**：
  - 现场语音识别与实时大模型输出**声明式板书动作流（JSON/NDJSON）**，由浏览器以 60 FPS 直接逐行打字、逐步绘曲线、逐行弹表格（零显卡耗时、替代激光笔）。
  - 讲师数字人改为**偶尔露脸**（关键开场、转折强调、总结），并引入**统一调度智能体**同时协调：镜头出镜比例、动作编号 `S0–S6`、板书展开节奏、即时回应音频池、二次打断取消、多轮上下文复用以及算力降级策略。
  - 会话结束后可将同一份板书动作流导出为原生可编辑 `.pptx`。
