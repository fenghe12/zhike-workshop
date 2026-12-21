# 课中自然插问答疑流水线（2026-12-20）

本文件记录课中随时提问打断答疑功能的当前实现、运行方法、验证结果和未完成项。服务器副本位于 `/root/fh2/smartcourse/reports/mooc-20261125/source/docs/`，与本文件内容一致。

## 一、功能概述

学习者在主课播放中提问，系统在主课原本的句间静音处暂停，用男声播放学生提问，再由与主课同一音色的女讲师分四步回答，答疑页为动态课件，答疑结束后回到主课下一句。整条成片是一条连续的 1080p 视频，总时长不超过 300 秒。

| 要素 | 当前做法 |
|---|---|
| 停顿点 | 在主课字幕句间静音处选点，不在半句话中间中断。当前样例为 15.65 秒、47.98 秒、65.65 秒，分别位于第 1、2、3 页。 |
| 学生提问 | 男声，CosyVoice 3 CPU 合成，提问前播放 0.26 秒轻柔提示音，顶部提问条带随音量跳动的声波。 |
| 讲师回答 | 与主课同一女声，分 4 个语音节拍合成（引入、对比、展开、回扣主课），动画时间按每个节拍的实际时长对齐。 |
| 音频衔接 | 全程铺设教室底噪和 16 秒循环的低音量 MOOC 背景音，有人说话时背景音自动压低约 18 dB，停顿和过渡处回升约 4 dB，避免完全无声的断层。 |
| 画面衔接 | 主课与答疑页之间用 14 帧（约 0.47 秒）缩放加滑动过渡，返回时回到同一张暂停画面。 |
| 答疑课件 | 与主课同配色的动态 HTML 页面，由项目自带无头 Chromium 工具逐帧录制为 30 fps。 |
| 可编辑课件 | 使用 python-pptx 生成原生 PPTX：标题、公式标签、提问栏、代码框、指标卡为文本框和形状，第 2 页含原生 6×4 表格，第 1、3 页图表框内放独立曲线图。每页备注栏保存完整问答讲稿。 |

## 二、代码位置

| 文件 | 作用 |
|---|---|
| `backend/smartcourse/app/interruption.py` | 提问上下文校验，新增 `MAX_OFFLINE_INTERRUPTION_SEC = 300.0` 与 `validate_interruption_duration`。 |
| `backend/smartcourse/app/interruption_jobs.py` | 答疑任务执行。`SMARTCOURSE_INTERRUPTION_AVATAR_MODE=fullbody_stage` 时直接走 300 秒以内的离线流程，不再启动整套子课程任务，并返回 `slideImageUrl`、`pptUrl`、`seamlessEpisodeUrl`、`transitionSec`、`pointerTargets`。 |
| `backend/smartcourse/app/offline_interruption_stage.py` | 停顿点选择、答疑课件与 PPTX 生成、全身讲师无重影往返渲染。 |
| `backend/smartcourse/app/hoi_pointer_aligner.py` | 课件激光点、公式扫描、视线微转向（默认不画假手持笔杆）。 |
| `backend/smartcourse/app/hoi_h3_bridge.py` | 生成 MiniMax-H3 V6/Ref2VA 控制包（1344×768、24 fps、124 帧、50 步），仅 CPU，不提交显卡任务。 |
| `backend/smartcourse/app/temporal_video_matting.py`、`stage_relighting.py`、`code_demo_capture.py` | 上述模块依赖的抠像、舞台打光、代码沙箱，从服务器源码目录同步到本仓库。 |
| `vue-app/src/CourseQuestion.vue` | 前端提问面板：250 毫秒音量渐变、0.55 秒画面淡入、答疑片段与往返回放切换。 |
| `backend/smartcourse/tests/test_interruption_jobs.py` | 新增 `fullbody_stage` 与超过 300 秒的失败用例。 |
| `backend/smartcourse/tools/natural_interruption/build_natural_lecture_audio_v1.py` | 第一步：合成 15 条配音，拼装完整音轨（底噪、背景音、人声避让），导出 6 段过渡试听音频。 |
| `backend/smartcourse/tools/natural_interruption/build_natural_lecture_html_pptx_v2.py` | 第二步：生成 3 个动态 HTML 并录制，生成原生 PPTX，渲染 LibreOffice 预览，合成整条 MP4 与 9 格检查图。 |
| `backend/smartcourse/tools/natural_interruption/showcase_index.html` | 极简展示页模板（单播放器、跳转按钮、PPTX 下载、两张检查图）。 |

## 三、运行方法（服务器 CPU）

两个脚本均写死服务器路径，运行前确认 `CUDA_VISIBLE_DEVICES=""`。

```bash
cd /root/fh2/smartcourse/v2-runtime/v6_extensions/offline_interruption_proto
CUDA_VISIBLE_DEVICES="" /root/fh2/smartcourse/envs/backend/bin/python -u build_natural_ppt_audio_lecture.py      # 第一步（对应仓库内 build_natural_lecture_audio_v1.py）
CUDA_VISIBLE_DEVICES="" /root/fh2/smartcourse/envs/backend/bin/python -u build_v2_html_and_native_pptx.py        # 第二步（对应仓库内 build_natural_lecture_html_pptx_v2.py）
```

- 第一步输出目录：`/root/fh2/smartcourse/v2-runtime/v6_extensions/natural_ppt_lecture/`，其中 `tts_cache/` 保存 15 条配音，重复运行会复用。
- 第二步输出目录：`/root/fh2/smartcourse/v2-runtime/v6_extensions/natural_ppt_lecture_v2/`，复用第一步的 `full_lecture_24k.wav` 与 `tts_cache/`。
- 第二步调用 `app.dynamic_slide_capture.capture_dynamic_slide`，必须设置以下环境变量（脚本已内置），缺少 `SMARTCOURSE_CHROMIUM` 会报“Explicit FFmpeg and Chromium executables are required”：
  - `SMARTCOURSE_M3_RUNTIME=/root/fh2/smartcourse/v2-runtime/m3-dynamic-capture`
  - `SMARTCOURSE_CHROMIUM=$SMARTCOURSE_M3_RUNTIME/browsers/chromium_headless_shell-1200/chrome-headless-shell-linux64/chrome-headless-shell`
  - `SMARTCOURSE_NODE`、`SMARTCOURSE_FFMPEG`、`SMARTCOURSE_FFPROBE`、`FONTCONFIG_FILE`、`TMPDIR/TEMP/TMP`（均在 M3 运行目录内）、`PLAYWRIGHT_BROWSERS_PATH`
- LibreOffice 渲染预览时把 `HOME` 指向持久目录，避免写入 `/tmp`。
- 完整录制约 30 分钟（3 段 HTML 共 3546 帧，加上整片合成）。SSH 连接可能中途断开，建议后台运行并轮询输出目录。

## 四、已验证结果

- 最终成片：1920×1080、30 fps、221.87 秒（6656 帧），音频与视频时长差 0.0003 秒，低于 300 秒上限。
- 3 次插问：成片 15.67–61.20 秒、93.53–152.17 秒、169.83–213.53 秒，对应主课停顿点 15.65 秒、47.98 秒、65.65 秒。
- 6 段过渡音频（每次进入与返回）已逐段试听，无杂音、无音量跳变、无半句截断。
- PPTX 检查：3 页；可编辑文本形状分别为 7、10、6 个；第 2 页含 1 个 6×4 原生表格且第 5 行为 `698.84 万元`；单张图片占页面面积最大 44.5%。LibreOffice 渲染三页无文字缺失与重叠。
- 单元测试：`tests/test_interruption.py` 与 `tests/test_interruption_jobs.py` 在服务器上 13 项全部通过。
- 文案与检查：所有对话文案与 HTML 经过禁用词扫描，命中 0 处。

## 五、未完成项

1. 成片中没有全身讲师画面。服务器 RTX 4090 空闲显存仅约 2.6 GiB（已用 46511 MiB，共 49140 MiB），全身对口型模型 `vidu_generate` 需要约 20 GiB，显存释放后再用整条答疑音轨生成讲师画面并叠回舞台右侧。不使用主课视频循环来冒充答疑画面，因为嘴型与新语音不匹配。
2. 手持激光翻页笔与抬臂指向：`hoi_h3_bridge.py` 已能生成 MiniMax-H3 控制包（样例 `hoi_h3_bridge_proto/teach_pointer_01`），尚未提交到 H3 显卡节点生成视频。
3. 英语、法语、日语 768×1344 全身对口型脚本已备好，等待显存释放后逐语种渲染。
4. PPTX 第 1、3 页的曲线图为独立图片，数据修改需重新生成图片。
5. 对话文案由规划阶段的高能力模型直接写定并放进脚本，尚未接入课程内容自动生成接口。
6. 本仓库未提交 MP4、PPTX 等媒体成品（`.gitignore` 已忽略 `*.mp4`），成品保存在服务器输出目录和本机 `scratch/smartcourse_natural_interruption/`。
7. `live_board_annotation.py`、`desktop_xvfb_capture.py`、`embedded_media_mixer.py` 仍只存在于服务器源码目录，尚未同步到本仓库。
