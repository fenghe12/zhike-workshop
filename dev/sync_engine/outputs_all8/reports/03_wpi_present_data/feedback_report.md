# 课件质检与反馈循环报告：03_wpi_present_data

- 成片路径：`/mnt/volumes/ad-base-vla-vol-ga/mayongjia/ad-base-vla-vol-ga/group/fh/smartcourse_qwen4_live_20261227/dev_sync_engine/runs/03_wpi_present_data/03_wpi_present_data_master.mp4`
- 总页数：**15** 页（首次直接通过 `9` / 自动修复后通过 `0` / 安全降级后通过 `1` / **未修复异常页 `5`**）

| 页码 | 标题 | 原生动画 | 步骤/Cue | 终态SSIM | 首次检出问题 | 自动修正动作 | 降级项 | 最终状态 |
|---:|---|:---:|:---:|---:|---|---|---|---:|
| 1 | Presenting Data | 否 | 2/2 | 1.0000 | 无 | 无 | 无 | **passed** |
| 2 | Outline | 否 | 3/3 | 1.0000 | 无 | 无 | 无 | **passed** |
| 3 | “Right” Chart Depends on Variable Ty | 否 | 5/7 | 0.9998 | 无 | 无 | 无 | **passed** |
| 4 | Categorical: Bar Chart | 否 | 3/6 | 1.0000 | hard_gate_cue_non_target_ink_overlap:s04_c06:0.055>0.045 | retry1:s04_c06:tighten_pad_2px_opacity_0.40; retry2:s04_c06:downgrade_clean_underline_to_safe_bar | s04_c06:clean_underline->safe_bar | **degraded_passed** |
| 5 | Categorical: Pareto Chart | 否 | 5/7 | 1.0000 | 无 | 无 | 无 | **passed** |
| 6 | Categorical: Pie Chart | 否 | 7/7 | 1.0000 | hard_gate_cue_non_target_ink_overlap:s06_c04:0.142>0.045 | retry1:s06_c04:tighten_pad_2px_opacity_0.40; retry2:s06_c04:downgrade_hairline_frame_to_safe_bar | s06_c04:hairline_frame->safe_bar | **unresolved_failed** |
| 7 | Categorical: Cross-Classification Ta | 否 | 4/5 | 1.0000 | 无 | 无 | 无 | **passed** |
| 8 | Numeric: Frequency Distribution | 否 | 5/6 | 1.0000 | hard_gate_cue_non_target_ink_overlap:s08_c06:0.051>0.045 | retry1:s08_c06:tighten_pad_2px_opacity_0.40; retry2:s08_c06:downgrade_clean_underline_to_safe_bar | s08_c06:clean_underline->safe_bar | **unresolved_failed** |
| 9 | Cumulative Distribution | 否 | 5/5 | 1.0000 | hard_gate_cue_non_target_ink_overlap:s09_c04:0.056>0.045 | retry1:s09_c04:tighten_pad_2px_opacity_0.40; retry2:s09_c04:downgrade_multiply_highlight_to_safe_bar | s09_c04:multiply_highlight->safe_bar | **unresolved_failed** |
| 10 | Histogram | 否 | 5/6 | 1.0000 | hard_gate_cue_non_target_ink_overlap:s10_c04:0.078>0.045 | retry1:s10_c04:tighten_pad_2px_opacity_0.40; retry2:s10_c04:downgrade_hairline_frame_to_safe_bar | s10_c04:hairline_frame->safe_bar | **unresolved_failed** |
| 11 | Stem and Leaf Display | 否 | 5/5 | 0.9997 | 无 | 无 | 无 | **passed** |
| 12 | Time Series Plot | 否 | 7/7 | 1.0000 | hard_gate_cue_non_target_ink_overlap:s12_c06:0.114>0.045 | retry1:s12_c06:tighten_pad_2px_opacity_0.40; retry2:s12_c06:downgrade_hairline_frame_to_safe_bar | s12_c06:hairline_frame->safe_bar | **unresolved_failed** |
| 13 | Scatter Plot | 否 | 4/6 | 1.0000 | 无 | 无 | 无 | **passed** |
| 14 | Radar Plot | 否 | 6/7 | 0.9996 | 无 | 无 | 无 | **passed** |
| 15 | Many More Charts! | 否 | 5/6 | 1.0000 | 无 | 无 | 无 | **passed** |

## 未修复异常页明细（零隐瞒）
- **第 6 页**（Categorical: Pie Chart）：
  - 最终程序违规：`['hard_gate_cue_non_target_ink_overlap:s06_c04:0.058>0.045']`
  - 最终 VLM 缺陷：`[]`
  - VLM 说明：vlm_disabled_offline_unit_test
- **第 8 页**（Numeric: Frequency Distribution）：
  - 最终程序违规：`['hard_gate_cue_non_target_ink_overlap:s08_c06:0.051>0.045']`
  - 最终 VLM 缺陷：`[]`
  - VLM 说明：vlm_disabled_offline_unit_test
- **第 9 页**（Cumulative Distribution）：
  - 最终程序违规：`['hard_gate_cue_non_target_ink_overlap:s09_c04:0.056>0.045']`
  - 最终 VLM 缺陷：`[]`
  - VLM 说明：vlm_disabled_offline_unit_test
- **第 10 页**（Histogram）：
  - 最终程序违规：`['hard_gate_cue_non_target_ink_overlap:s10_c04:0.071>0.045']`
  - 最终 VLM 缺陷：`[]`
  - VLM 说明：vlm_disabled_offline_unit_test
- **第 12 页**（Time Series Plot）：
  - 最终程序违规：`['hard_gate_cue_non_target_ink_overlap:s12_c06:0.047>0.045']`
  - 最终 VLM 缺陷：`[]`
  - VLM 说明：vlm_disabled_offline_unit_test