# 课件质检与反馈循环报告：02_uw_conditional_prob_ch1

- 成片路径：`/mnt/volumes/ad-base-vla-vol-ga/mayongjia/ad-base-vla-vol-ga/group/fh/smartcourse_qwen4_live_20261227/dev_sync_engine/runs/02_uw_conditional_prob_ch1/02_uw_conditional_prob_ch1_master.mp4`
- 总页数：**15** 页（首次直接通过 `11` / 自动修复后通过 `0` / 安全降级后通过 `2` / **未修复异常页 `2`**）

| 页码 | 标题 | 原生动画 | 步骤/Cue | 终态SSIM | 首次检出问题 | 自动修正动作 | 降级项 | 最终状态 |
|---:|---|:---:|:---:|---:|---|---|---|---:|
| 1 | Conditional Probability | 否 | 4/4 | 1.0000 | 无 | 无 | 无 | **passed** |
| 2 | Announcements | 否 | 1/2 | 1.0000 | 无 | 无 | 无 | **passed** |
| 3 | Where Are We? | 否 | 4/4 | 1.0000 | 无 | 无 | 无 | **passed** |
| 4 | Recap | 否 | 5/6 | 1.0000 | hard_gate_cue_non_target_ink_overlap:s04_c06:0.046>0.045 | retry1:s04_c06:tighten_pad_2px_opacity_0.40; retry2:s04_c06:downgrade_clean_underline_to_safe_bar | lo73_inline_omml_expanded:9; s04_c06:clean_underline->safe_bar | **degraded_passed** |
| 5 | Conditional Probabilities | 否 | 1/1 | 1.0000 | hard_gate_empty_reveal_steps:step_01 | retry1:s05_c01:conservative_tighten; retry2:s05_c01:downgrade_clean_underline_to_safe_bar | s05_c01:clean_underline->safe_bar | **unresolved_failed** |
| 6 | Conditioning | 否 | 4/4 | 1.0000 | 无 | 无 | lo73_inline_omml_expanded:2 | **passed** |
| 7 | Conditioning | 否 | 3/2 | 1.0000 | 无 | 无 | lo73_inline_omml_expanded:3 | **passed** |
| 8 | Conditioning | 否 | 3/3 | 1.0000 | 无 | 无 | lo73_inline_omml_expanded:3 | **passed** |
| 9 | Conditional Probability | 否 | 4/6 | 1.0000 | hard_gate_cue_non_target_ink_overlap:s09_c01:0.046>0.045; hard_gate_cue_non_target_ink_overlap:s09_c02:0.055>0.045 | retry1:s09_c01:tighten_pad_2px_opacity_0.40; retry1:s09_c02:tighten_pad_2px_opacity_0.40; retry2:s09_c01:downgrade_clean_underline_to_safe_bar; retry2:s09_c02:downgrade_clean_underline_to_safe_bar | lo73_inline_omml_expanded:10; s09_c01:clean_underline->safe_bar; s09_c02:clean_underline->safe_bar | **unresolved_failed** |
| 10 | Conditioning… | 否 | 7/5 | 1.0000 | 无 | 无 | lo73_inline_omml_expanded:3 | **passed** |
| 11 | Conditioning… | 否 | 4/4 | 1.0000 | 无 | 无 | lo73_inline_omml_expanded:4 | **passed** |
| 12 | Conditioning… | 否 | 6/3 | 1.0000 | 无 | 无 | lo73_inline_omml_expanded:7 | **passed** |
| 13 | Conditioning… | 否 | 4/2 | 1.0000 | 无 | 无 | lo73_inline_omml_expanded:4 | **passed** |
| 14 | Conditioning… | 否 | 5/5 | 1.0000 | 无 | 无 | lo73_inline_omml_expanded:7 | **passed** |
| 15 | Conditioning Practice | 否 | 5/4 | 1.0000 | hard_gate_cue_non_target_ink_overlap:s15_c04:0.083>0.045 | retry1:s15_c04:tighten_pad_2px_opacity_0.40; retry2:s15_c04:downgrade_hairline_frame_to_safe_bar | lo73_inline_omml_expanded:4; s15_c04:hairline_frame->safe_bar | **degraded_passed** |

## 未修复异常页明细（零隐瞒）
- **第 5 页**（Conditional Probabilities）：
  - 最终程序违规：`['hard_gate_empty_reveal_steps:step_01']`
  - 最终 VLM 缺陷：`[]`
  - VLM 说明：vlm_disabled_offline_unit_test
- **第 9 页**（Conditional Probability）：
  - 最终程序违规：`['hard_gate_cue_non_target_ink_overlap:s09_c01:0.048>0.045', 'hard_gate_cue_non_target_ink_overlap:s09_c02:0.057>0.045']`
  - 最终 VLM 缺陷：`[]`
  - VLM 说明：vlm_disabled_offline_unit_test