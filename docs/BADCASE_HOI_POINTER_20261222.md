# 讲师手持翻页激光笔精准指向：失败案例记录（2026-12-22）

本文件记录已验证但未达到精准指向要求的三类尝试，保留原始产物供后续复查与研究对照，不再重复投入同类路线。

## 一、失败案例清单

### 1. 二维简化假手与平面笔杆叠加版（早期原型）

- 相关文件：
  - `backend/smartcourse/app/hoi_pointer_aligner.py`
  - `backend/smartcourse/app/hoi_h3_bridge.py`（`generate_pointer_object_reference` 绘制的平面多边形翻页笔示意图）
  - `/Users/Apple/.gemini/antigravity/scratch/smartcourse_v6_extensions_showcase/functional_qa_assets/pointer_ref_rgb240.png`
- 存在问题：二维绘制的人手轮廓、笔杆材质与光照明显失真，缺少真实手指握持遮挡，无法用于正式课程画面。

### 2. MiniMax-H3（V6 / Ref2VA）纯动作路线（未启动推理）

- 相关文件：
  - `backend/smartcourse/app/hoi_h3_bridge.py`（第 726 行标注 `reference_audio_used: False`）
- 存在问题：
  - 当前控制包只输入三维骨架、物体轨迹和参考图，不支持按中文讲解配音生成准确嘴型。
  - 既有轨迹控制记录显示，严格位置跟随平均偏差为 33.225 像素（最大 99.070 像素），无法稳定瞄准单个公式框。

### 3. Vidu S3 持笔参考图 + 预设红点版（密云双卡实测）

- 产物目录：`/Users/Apple/.gemini/antigravity/scratch/smartcourse_vidu_pointer_proto/`
  - `vidu_pointer_proto_final_1080p.mp4`（1920×1080，24 fps，17.00s，408 帧）
  - `hand_zoom_8f.jpg`（8 时刻右手与激光笔放大条）
  - `stage_pointer_final_8f.jpg`（演播厅合成 8 格总览）
  - `check_final_q1.jpg`、`check_final_q3_code.jpg`、`check_final_q3_tbl.jpg`
  - `teacher_a_pointer_hd.jpg`、`run_vidu_pointer_proto_miyun.py`、`summary.json`
- 运行记录：密云 `GPU 7,6` 复用 `vidu_generate_pipe_v2` 的 `S2` 动作指令，启动 `21.85s`，Q1（6s）耗时 `10.48s`、Q3（11s）耗时 `18.06s`，总耗时 `90.5s`。
- 存在问题：
  - 左侧大屏红点按预设讲稿时间坐标移动，无法从三维笔尖角度反算得出，只能体现“朝左侧大屏大致方向举笔 + 红点按次序显示”。
  - `hand_zoom_8f.jpg` 第 `7.2s` 处因原 `S2` 指令含 `"open hand"`，手指短暂张开（笔身仍贴合手掌未掉落）。
  - `stage_pointer_final_8f.jpg` 第 `0.0s` 左侧大屏保留了 `v2` 源片 `30.0s` 处约 `0.4s` 的琥珀色缓冲卡片淡出尾巴。

## 二、后续保留方式

- 课程正式演示继续使用 `v2` 七动作连续双卡视频路线（全身大方向教学手势 + 准确中文嘴型 + 课件侧高亮与动效）。
- 上述手持激光笔原型文件和脚本保留在原地，作为失败案例记录，不再继续以纯文本提示词尝试像素级精准指向。
- 若后续开展相关研究，需要把“大屏目标二维/三维坐标或指向射线”作为显式输入条件与语音特征共同驱动模型，单纯依赖文字提示词无法达到像素级精准指向。
