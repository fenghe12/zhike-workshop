# 课件质检与反馈循环报告：07_texas_black_holes

- 成片路径：`/mnt/volumes/ad-base-vla-vol-ga/mayongjia/ad-base-vla-vol-ga/group/fh/smartcourse_qwen4_live_20261227/dev_sync_engine/runs/07_texas_black_holes/07_texas_black_holes_master.mp4`
- 总页数：**15** 页（首次直接通过 `10` / 自动修复后通过 `0` / 安全降级后通过 `3` / **未修复异常页 `2`**）

| 页码 | 标题 | 原生动画 | 步骤/Cue | 终态SSIM | 首次检出问题 | 自动修正动作 | 降级项 | 最终状态 |
|---:|---|:---:|:---:|---:|---|---|---|---:|
| 1 | Active Galactic Nuclei (AGNs) and Su | 否 | 1/2 | 1.0000 | 无 | 无 | 无 | **passed** |
| 2 | Active Galactic Nuclei (AGNs) and Su | 否 | 1/3 | 1.0000 | 无 | 无 | 无 | **passed** |
| 3 | The Discovery of Quasars | 否 | 7/6 | 1.0000 | hard_gate_cue_target_sharpness_drop:s03_c05:0.705<0.82 | retry1:s03_c05:switch_clean_underline_to_clean_underline; retry2:s03_c05:downgrade_clean_underline_to_safe_bar | s03_c05:clean_underline->safe_bar | **degraded_passed** |
| 4 | The Discovery of Quasars | 否 | 7/4 | 1.0000 | 无 | 无 | 无 | **passed** |
| 5 | Many radio galaxies and quasars have | 否 | 1/4 | 1.0000 | 无 | 无 | 无 | **passed** |
| 6 | Supermassive Black Holes as Quasar E | 否 | 4/7 | 1.0000 | hard_gate_cue_non_target_ink_overlap:s06_c04:0.061>0.045; hard_gate_cue_non_target_ink_overlap:s06_c05:0.076>0.045 | retry1:s06_c04:tighten_pad_2px_opacity_0.40; retry1:s06_c05:tighten_pad_2px_opacity_0.40; retry2:s06_c04:downgrade_multiply_highlight_to_safe_bar; retry2:s06_c05:downgrade_clean_underline_to_safe_bar | s06_c04:multiply_highlight->safe_bar; s06_c05:clean_underline->safe_bar | **unresolved_failed** |
| 7 | Why Jets Imply Black Holes — 1 | 否 | 4/4 | 1.0000 | hard_gate_cue_target_sharpness_drop:s07_c04:0.703<0.82 | retry1:s07_c04:reduce_highlight_opacity_to_0.38; retry2:s07_c04:downgrade_multiply_highlight_to_safe_bar | s07_c04:multiply_highlight->safe_bar | **degraded_passed** |
| 8 | Why Jets Imply Black Holes — 2 | 否 | 4/2 | 1.0000 | hard_gate_cue_target_sharpness_drop:s08_c02:0.693<0.82 | retry1:s08_c02:reduce_highlight_opacity_to_0.38; retry2:s08_c02:downgrade_multiply_highlight_to_safe_bar | s08_c02:multiply_highlight->safe_bar | **degraded_passed** |
| 9 | Why Jets Imply Black Holes — 2 | 是 | 1/5 | 1.0000 | hard_gate_empty_reveal_steps:step_01; hard_gate_cue_non_target_ink_overlap:s09_c05:0.067>0.045 | retry1:s09_c05:tighten_pad_2px_opacity_0.40; retry2:s09_c05:downgrade_clean_underline_to_safe_bar | unsupported_timing_tag:cmd->degraded_fade; s09_c05:clean_underline->safe_bar | **unresolved_failed** |
| 10 | Supermassive Black Holes as Quasar E | 是 | 1/3 | 1.0000 | 无 | 无 | unsupported_timing_tag:cmd->degraded_fade | **passed** |
| 11 | PROBLEM | 否 | 6/4 | 1.0000 | 无 | 无 | 无 | **passed** |
| 12 | The Quasar Era Was More Than 10 Bill | 否 | 3/6 | 1.0000 | 无 | 无 | 无 | **passed** |
| 13 | A black hole lights up as a quasarwh | 是 | 1/1 | 1.0000 | 无 | 无 | unsupported_timing_tag:cmd->degraded_fade | **passed** |
| 14 | Canada-France-Hawaii-Telescope | 否 | 1/0 | 1.0000 | 无 | 无 | 无 | **passed** |
| 15 | Slide 15 | 否 | 1/1 | 1.0000 | 无 | 无 | 无 | **passed** |

## 未修复异常页明细（零隐瞒）
- **第 6 页**（Supermassive Black Holes as Quasar Engines）：
  - 最终程序违规：`['hard_gate_cue_non_target_ink_overlap:s06_c04:0.062>0.045', 'hard_gate_cue_non_target_ink_overlap:s06_c05:0.074>0.045']`
  - 最终 VLM 缺陷：`[]`
  - VLM 说明：vlm_disabled_offline_unit_test
- **第 9 页**（Why Jets Imply Black Holes — 2）：
  - 最终程序违规：`['hard_gate_empty_reveal_steps:step_01', 'hard_gate_cue_non_target_ink_overlap:s09_c05:0.051>0.045']`
  - 最终 VLM 缺陷：`[]`
  - VLM 说明：vlm_disabled_offline_unit_test