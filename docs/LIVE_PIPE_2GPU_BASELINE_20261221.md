# 双卡连续流数字人基线记录（`vidu_generate_pipe`，2026-12-21）

本文档固化智课工坊实时交互分支在密云 H100 上已实测通过的双卡连续流基线配置、启动参数、协议说明与核验指标。

## 1. 适用范围与性能判断
- **目标定位**：保持原生 `768×1344` 全身女讲师锐利画质（不使用 `NanoVSR` 放大），在同一常驻进程内实现“倾听 ↔ 讲解 ↔ 中途打断 ↔ 原位续接”，消除原版每轮重置导致的姿态跳变。
- **速度判断**：
  - 允许在句间或提问后穿插 `1–2s` 连续倾听/思考过渡的交互原型：当前 **`15.72 FPS`（`0.655×` 实时）** 可直接使用（较早期离线 `i4` 约 `0.15×` 提速约 `4.4` 倍，较单卡连续流 `8.78 FPS` 提速 `+79%`）。
  - 全程零缓冲连续播讲 `30–60s` 的严格实时场景：仍低于 `24 FPS`（连续 `10s` 画面约需 `15.3s` 生成）。
- **关于增加第 3 张显卡**：`locavatar` 源码中 `LOCAVATAR_PIPELINE_GPUS` 仅支持 `2` 或 `4`；且当前双卡两阶段耗时已基本均衡（`Backbone` `0.676s/块`、`Refiner` `0.540s/块`、`LightVAE` `0.069s/块`、`Feedback` `0.016s/块`）。只将 `LightVAE + Feedback`（合计 `0.085s`）迁出到第 3 张卡时，总体速度仍受 `Backbone`（`0.676s`）限制在约 `17.7 FPS`。

## 2. 密云持久化位置与产物（均留在原目录）
基础目录（下文简称 `$D`）：
`/lpai/volumes/base-vla-lx-my/mayongjia/base-vla-lx-my/code/MindWolrd/repos/mindworld/fh/smartcourse-digital-human-20261221`

- 原始仓库（未修改）：`$D/repos/locavatar`
- 原版程序（未修改）：`$D/build/build-sm90/bin/vidu_generate`
- 单卡连续流实验版：`$D/build/build-sm90/bin/vidu_generate_cont`
- **双卡连续流基线程序**：`$D/build/build-sm90/bin/vidu_generate_pipe`（`2.5 MB`）
- 补丁与源码：
  - `$D/outputs/live_pipe_test/build_pipe_cpp.py`
  - `$D/outputs/live_pipe_test/vidu_generate_pipe.cpp`
  - `$D/outputs/live_pipe_test/test_live_pipe_miyun.py`
- 权重目录：`$D/models/locraftapp/vidu-s3-avatar-mini-int4`
- 讲师母版图：`$D/assets/m4-avatar/studio_v3/hd_proto/teacher_a_vertical_hd.jpg`
- 临时目录：`$D/tmp`（禁止写入 `/tmp` 或 `/var/tmp`）

## 3. 核心改动要点（相对原版 `vidu_generate`）
1. **去掉轮间重置**：仅在会话第 1 块执行 `vidu_backbone_reset`、`vidu_refiner_reset`、`vidu_video_vae_reset` 与静态参考图 `prefill`；后续所有轮次（含打断后转为静音倾听）延续 `backbone` 隐状态、`refiner` 高分辨率反馈帧锚点、`lightvae` 解码器状态和递增时间位置 `refiner_start`，仅在“倾听 / 讲解”状态切换时传入新文本指令嵌入。
2. **双卡并行流水线**：
   - 逻辑卡 `0`（示例物理 `GPU 1`）：常驻 `Backbone BF16`，按 `0.5s` 块（`12` 帧 @ `24 fps`）持续生成低分辨率潜变量，开启 P2P 直传至逻辑卡 `1`。
   - 逻辑卡 `1`（示例物理 `GPU 3`）：常驻 `Refiner BF16 + LightVAE + Feedback Encoder`，并行完成精修、解码、更新高分辨率反馈帧，并打包 `RGB24` 与 `48 kHz` 立体声 `s16le PCM` 推送至异步输出线程。
3. **干净幕布提示词**：避免写入 `"lecture hall"` 等场景词，改用纯浅灰静态幕布提示词，消除边缘竖条纹伪影：
   `Full-body photorealistic female university lecturer standing in front of a plain solid light gray studio backdrop. Preserve the reference person's exact face, eyes, hair, navy blazer, white shirt and gray trousers. Fixed tripod camera, keep the plain background completely still.`

## 4. 标准启动命令与环境变量
```bash
D=/lpai/volumes/base-vla-lx-my/mayongjia/base-vla-lx-my/code/MindWolrd/repos/mindworld/fh/smartcourse-digital-human-20261221
CUDA_VISIBLE_DEVICES=1,3 \
LOCAVATAR_PIPELINE_GPUS=2 \
VIDU_LIVE_PIPE=1 \
TMPDIR="$D/tmp" TEMP="$D/tmp" TMP="$D/tmp" \
"$D/build/build-sm90/bin/vidu_generate_pipe" \
  --live-worker \
  --model-root "$D/models/locraftapp/vidu-s3-avatar-mini-int4" \
  --image "$D/assets/m4-avatar/studio_v3/hd_proto/teacher_a_vertical_hd.jpg" \
  --avatar-size 768 1344 \
  --prompt "Full-body photorealistic female university lecturer standing in front of a plain solid light gray studio backdrop. Preserve the reference person's exact face, eyes, hair, navy blazer, white shirt and gray trousers. Fixed tripod camera, keep the plain background completely still." \
  --sage-attention all \
  --cache-backbone-bf16 \
  --cache-refiner-bf16 \
  --output "$D/outputs/live_pipe_test/scratch/session"
```

## 5. 标准输入输出协议（换行分隔 JSON + 二进制媒体块）
- 启动完成（stdout）：`{"event":"ready","mode":"live_pipe","pipe_gpus":2,"p2p":true,"width":768,"height":1344,"fps":24,...}`
- 发送倾听轮（stdin）：`{"id":1,"seed":42,"duration":2.0,"quiet":true}`
- 发送讲解轮（stdin）：`{"id":2,"seed":42,"duration":3.0,"quiet":false,"audio":"/abs/path/to/wav"}`
- 接收视频块（stdout）：先一行 JSON `{"event":"frames","count":12,"rgb_bytes":...,"pcm_bytes":...}`，紧接原始 `RGB24`（`count×768×1344×3` 字节）与 `48 kHz` 立体声 `s16le PCM`（`count×8000` 字节）。
- 轮次结束（stdout）：`{"event":"done","id":2,"frames":72,"continuous":true,"refiner_start_after":31,"stages":{...}}`
- 中途打断（stdin）：`{"cancel":5}`，返回 `{"event":"cancelled","id":5,"frames":24,"continuous":true}`，不清空状态，随后发送下一轮 `quiet:true` 即可原位续接。

## 6. 实测指标对比（密云 H100）

| 版本 | 显卡 | 分辨率 | 讲解速度 | 峰值显存 | `2.0s` 接缝像素差 | `5.0s` 接缝像素差 | 讲解首块耗时 | 打断停止耗时 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 离线 `i4`（紧凑缓存） | 1 卡 | `768×1344` | 约 `3.6 FPS`（`0.15×`） | — | — | — | — | — |
| `LIVE 384×2 NanoVSR`（弃用） | 1 卡 | `384→768×1344` | `18.67 FPS`（`0.778×`） | `60.7 GiB` | — | — | `1.970s` | `0.088s` |
| 原版 `--live-worker` | 1 卡 | `544×960 BF16` | `20.37 FPS`（`0.849×`） | `75.9 GiB` | `3.577` | — | `2.036s` | — |
| 原版 `--live-worker` | 1 卡 | `768×1344 BF16` | `9.86 FPS`（`0.411×`） | `54.4 GiB` | `3.777` | — | `4.111s` | — |
| 单卡连续流 `vidu_generate_cont` | 1 卡 | `544×960 BF16` | `18.57 FPS`（`0.774×`） | `44.7 GiB` | `1.048` | `0.792` | `0.740s` | `0.611s` |
| 单卡连续流 `vidu_generate_cont` | 1 卡 | `768×1344 BF16` | `8.78 FPS`（`0.366×`） | `49.7 GiB` | `0.858` | `0.921` | `1.354s` | `1.425s` |
| **双卡连续流 `vidu_generate_pipe`** | **2 卡（`1,3`）** | **`768×1344 BF16`** | **`15.72 FPS`（`0.655×`）** | **`28.2 / 30.5 GiB`** | **`0.858`** | **`0.921`** | **`1.398s`（3s）/ `1.597s`（6s）** | **`0.793s`** |

注：`2.0s`（`f=47→48`）为讲师开始张嘴说话的第一帧，正常说话相邻帧差约为 `0.67–0.78`。

## 7. 本地核验产物
- 预览视频：`/Users/Apple/.gemini/antigravity/scratch/smartcourse_live_pipe_test/pipe_2gpu_768_bf16.mp4`
- 8 格接缝图：
  - `/Users/Apple/.gemini/antigravity/scratch/smartcourse_live_pipe_test/pipe_2gpu_768_bf16_seam_2s.jpg`
  - `/Users/Apple/.gemini/antigravity/scratch/smartcourse_live_pipe_test/pipe_2gpu_768_bf16_seam_5s.jpg`
- 原始指标：`/Users/Apple/.gemini/antigravity/scratch/smartcourse_live_pipe_test/pipe_results_2gpu.json`

## 8. 后续可选提速方向（未执行）
1. **双卡内降低 `Backbone` 单块开销**：当前双卡 `Backbone` 约 `0.676s/块`，高于此前单卡批量连续计算时的 `0.497s/块`；排查 `cudaStreamSynchronize` 与串行音频编码后，有空间向 `~20–22 FPS` 靠近。
2. **四卡张量并行**：若后续确实需要无缓冲 `≥ 24 FPS` 不断流，再单独排查 `LOCAVATAR_PIPELINE_GPUS=4` 在 `TP2` 跨卡同步处的卡住问题。
