# 课件质检与反馈循环报告：01_stanford_interactive_graphics

- 成片路径：`/mnt/volumes/ad-base-vla-vol-ga/mayongjia/ad-base-vla-vol-ga/group/fh/smartcourse_qwen4_live_20261227/dev_sync_engine/runs/01_stanford_interactive_graphics/01_stanford_interactive_graphics_master.mp4`
- 总页数：**13** 页（首次直接通过 `10` / 自动修复后通过 `0` / 安全降级后通过 `2` / **未修复异常页 `1`**）

| 页码 | 标题 | 原生动画 | 步骤/Cue | 终态SSIM | 首次检出问题 | 自动修正动作 | 降级项 | 最终状态 |
|---:|---|:---:|:---:|---:|---|---|---|---:|
| 1 | Interactive Graphics | 否 | 4/1 | 1.0000 | 无 | 无 | 无 | **passed** |
| 2 | Additional Methods for GLine | 是 | 6/6 | 1.0000 | hard_gate_cue_non_target_ink_overlap:s02_c06:0.085>0.045 | retry1:s02_c06:tighten_pad_2px_opacity_0.40; retry2:s02_c06:downgrade_hairline_frame_to_safe_bar | s02_c06:hairline_frame->safe_bar | **degraded_passed** |
| 3 | The JavaScript Event Model | 是 | 3/4 | 1.0000 | hard_gate_cue_non_target_ink_overlap:s03_c04:0.076>0.045 | retry1:s03_c04:tighten_pad_2px_opacity_0.40; retry2:s03_c04:downgrade_multiply_highlight_to_safe_bar | s03_c04:multiply_highlight->safe_bar | **unresolved_failed** |
| 4 | First-Class Functions | 是 | 3/4 | 1.0000 | 无 | 无 | 无 | **passed** |
| 5 | Declaring Functions using Assignment | 否 | 5/3 | 1.0000 | hard_gate_cue_non_target_ink_overlap:s05_c01:0.126>0.045; hard_gate_cue_non_target_ink_overlap:s05_c02:0.110>0.045 | retry1:s05_c01:tighten_pad_2px_opacity_0.40; retry1:s05_c02:tighten_pad_2px_opacity_0.40; retry2:s05_c01:downgrade_hairline_frame_to_safe_bar; retry2:s05_c02:downgrade_hairline_frame_to_safe_bar | s05_c01:hairline_frame->safe_bar; s05_c02:hairline_frame->safe_bar | **degraded_passed** |
| 6 | Closures | 是 | 3/3 | 1.0000 | 无 | 无 | 无 | **passed** |
| 7 | A Simple Interactive Example | 是 | 2/5 | 1.0000 | 无 | 无 | 无 | **passed** |
| 8 | Registering an Event Listener | 是 | 1/4 | 1.0000 | 无 | 无 | 无 | **passed** |
| 9 | Callback Functions | 是 | 2/4 | 1.0000 | 无 | 无 | 无 | **passed** |
| 10 | Mouse Events | 是 | 2/5 | 1.0000 | 无 | 无 | 无 | **passed** |
| 11 | A Simple Line-Drawing Program | 是 | 5/3 | 1.0000 | 无 | 无 | 无 | **passed** |
| 12 | Simulating the DrawLines Program | 是 | 6/4 | 1.0000 | 无 | 无 | animMotion_simplified_to_fly_entrance | **passed** |
| 13 | The End | 否 | 0/0 | 1.0000 | 无 | 无 | 无 | **passed** |

## 未修复异常页明细（零隐瞒）
- **第 3 页**（The JavaScript Event Model）：
  - 最终程序违规：`['hard_gate_cue_non_target_ink_overlap:s03_c04:0.076>0.045']`
  - 最终 VLM 缺陷：`[]`
  - VLM 说明：vlm_disabled_offline_unit_test