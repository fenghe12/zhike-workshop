"""PedagogyLecturerAgent: mastery-adaptive @beat scripts bound to {{D.key}} slots."""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from typing import Any

from smartcourse.agents.base import BaseAgent, LLMClient, clean_zh_text, extract_json_object
from smartcourse.agents.prompts import SYS_PEDAGOGY_LECTURER
from smartcourse.contracts.dual_graph import TurnDiffResult
from smartcourse.contracts.projector import format_slot_value, project_four_ways
from smartcourse.runtime.timing_binder import BeatSegment, bind_beat_timings
from smartcourse.schemas.models import ExecutableStateModule, StudentState


@dataclass
class LecturerOutput:
    slide_title: str
    script_template: str
    bullets: list[str]
    subtitle_text: str
    spoken_text: str
    beats: list[BeatSegment] = field(default_factory=list)
    quiz_items: list[dict[str, Any]] = field(default_factory=list)
    consistent: bool = True
    prompt_tokens: int = 0
    completion_tokens: int = 0
    wall_time_s: float = 0.0
    fallback_used: bool = False

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["beats"] = [b.to_dict() for b in self.beats]
        return d


def _build_adaptive_template(
    teaching_action: str,
    module: ExecutableStateModule,
    diff: TurnDiffResult,
    student_state: StudentState,
    *,
    derived_before: dict[str, Any] | None = None,
    semantic_report: Any | None = None,
) -> tuple[str, str, list[str]]:
    level = student_state.math_level
    avg_mastery = (
        sum(student_state.mastery.values()) / len(student_state.mastery)
        if student_state.mastery
        else 0.35
    )
    need_scaffolding = (level == "novice") or (avg_mastery < 0.45)

    if module.domain == "neural_networks" and "sample_a.z" in diff.derived_d:
        a_z = "{{D.sample_a.z}}"
        b_z = "{{D.sample_b.z}}"
        th = "{{D.activate_b.th}}"
        a_y = "{{D.activate_a.y}}"
        b_y = "{{D.activate_b.y}}"
        flip_target = diff.delta_r_keys[0] if diff.delta_r_keys else "b_activated"

        if teaching_action == "opening":
            title = "M-P 神经元参数演练"
            tmpl = (
                f"@beat[id=b1, target=neuron_graph, intent=explain] 欢迎来到第四章，本节观察 M-P 神经元怎样把输入加权求和并与阈值 {th} 比较。"
                f"@beat[id=b2, target=compare_table, intent=explain] 当前 A组加权和为 {a_z}、输出为 {a_y}，B组加权和为 {b_z}、输出为 {b_y}。"
            )
            bullets = [f"A组：z={a_z} → y={a_y}", f"B组：z={b_z} → y={b_y}", f"阈值 θ={th}"]
            return title, tmpl, bullets

        if teaching_action == "define_concept":
            title = "M-P 神经元加权求和与阈值定义"
            tmpl = (
                f"@beat[id=b1, target=summary_panel, intent=explain] M-P 神经元先对每个输入乘以对应权重并求和，得到加权和 z。"
                f"@beat[id=b2, target=step_curve, intent=explain] 接着把加权和与阈值 {th} 比较，达到或超过阈值输出 1，低于阈值输出 0。"
                f"@beat[id=b3, target=compare_table, intent=explain] 初始状态下 A组加权和为 {a_z} 输出 {a_y}，B组加权和为 {b_z} 输出 {b_y}。"
            )
            bullets = ["步骤一：计算加权和 z = Σ w_i x_i", f"步骤二：与阈值 θ={th} 比较触发阶跃输出", f"初始对照：A组({a_z}→{a_y})，B组({b_z}→{b_y})"]
            return title, tmpl, bullets

        if teaching_action == "compare_results":
            title = "当前两组输入真值与判定对照"
            tmpl = (
                f"@beat[id=b1, target=compare_table, intent=explain] 把当前参数下的两组样本放进对照表，便于直接查看阈值 {th} 的划分效果。"
                f"@beat[id=b2, target=compare_table, intent=explain] A组加权和为 {a_z} 得到输出 {a_y}，B组加权和为 {b_z} 得到输出 {b_y}。"
                f"@beat[id=b3, target=step_curve, intent=explain] 可以看到调低阈值会放宽激活条件，调低关键权重则会拉低加权和。"
            )
            bullets = [f"阈值位置：θ={th}", f"A组：z={a_z} → y={a_y}", f"B组：z={b_z} → y={b_y}"]
            return title, tmpl, bullets

        if teaching_action == "summary":
            title = "参数敏感性小结"
            tmpl = (
                f"@beat[id=b1, target=step_curve, intent=explain] 回顾今天演示，阈值 {th} 控制分界线左右移动，权重改变样本加权和大小。"
                f"@beat[id=b2, target=compare_table, intent=explain] 最终 A组加权和 {a_z} 输出 {a_y}，B组加权和 {b_z} 输出 {b_y}，下节继续推导感知机学习律。"
            )
            bullets = [f"A组结果：z={a_z}，y={a_y}", f"B组结果：z={b_z}，y={b_y}", "单一参数变更可直接改变激活状态"]
            return title, tmpl, bullets

        if diff.delta_r_keys:
            w_changed = "w" in diff.delta_theta
            th_changed = "theta" in diff.delta_theta
            changed_w_desc = ""
            if w_changed:
                wb = list(diff.theta_before.get("w", []))
                wa = list(diff.theta_after.get("w", []))
                zh_ord = ["第一", "第二", "第三", "第四"]
                diffs = [
                    f"{zh_ord[i] if i < len(zh_ord) else f'第{i+1}'}个权重调到 {format_slot_value(wa[i])}"
                    for i in range(min(len(wb), len(wa)))
                    if abs(float(wa[i]) - float(wb[i])) > 1e-6
                ]
                changed_w_desc = "、".join(diffs) if diffs else f"权重改为 {wa}"

            if w_changed and not th_changed:
                title = "权重调整引起输出翻转"
                if need_scaffolding:
                    tmpl = (
                        f"@beat[id=b1, target=neuron_graph, intent=explain] 把{changed_w_desc}，阈值仍保持 {th}，A组加权和变为 {a_z}。"
                        f"@beat[id=b2, target={flip_target}, intent=flip] B组加权和降到 {b_z}，跨越阈值 {th}，输出变为 {b_y}。"
                        f"@beat[id=b3, target=compare_table, intent=explain] 表格中A组输出 {a_y}、B组输出 {b_y}，单权重变更改变了激活状态。"
                    )
                else:
                    tmpl = (
                        f"@beat[id=b1, target=neuron_graph, intent=explain] 将{changed_w_desc}且阈值保持 {th}，A组加权和为 {a_z}、输出为 {a_y}。"
                        f"@beat[id=b2, target={flip_target}, intent=flip] B组加权和变为 {b_z}，跨越阈值后输出翻转为 {b_y}。"
                    )
                bullets = [f"{changed_w_desc}，θ={th}", f"A组：z={a_z} → y={a_y}", f"B组：z={b_z} → y={b_y}（状态翻转）"]
                return title, tmpl, bullets

            if th_changed and not w_changed:
                title = "阈值降低引起输出翻转"
                if need_scaffolding:
                    tmpl = (
                        f"@beat[id=b1, target=step_curve, intent=explain] 阈值调到 {th} 后，A组加权和仍为 {a_z}，输出保持 {a_y}。"
                        f"@beat[id=b2, target={flip_target}, intent=flip] 右图虚线左移后，B组加权和 {b_z} 跨越阈值，输出变为 {b_y}。"
                        f"@beat[id=b3, target=compare_table, intent=explain] 对比表格里A组输出 {a_y}，B组输出 {b_y}，阈值位置决定了激活结果。"
                    )
                else:
                    tmpl = (
                        f"@beat[id=b1, target=step_curve, intent=explain] 阈值调至 {th}，A组加权和 {a_z} 维持输出 {a_y}。"
                        f"@beat[id=b2, target={flip_target}, intent=flip] B组加权和 {b_z} 与阈值差值变号，输出更新为 {b_y}。"
                    )
                bullets = [f"阈值调至 θ={th}", f"A组：z={a_z} → y={a_y}", f"B组：z={b_z} → y={b_y}（状态翻转）"]
                return title, tmpl, bullets

            title = "参数变化引起输出翻转"
            if need_scaffolding:
                tmpl = (
                    f"@beat[id=b1, target=neuron_graph, intent=explain] 当前参数更新后，阈值 {th}，A组加权和为 {a_z}、输出为 {a_y}。"
                    f"@beat[id=b2, target={flip_target}, intent=flip] 对照右图阶跃线，B组加权和 {b_z} 跨越阈值，输出变为 {b_y}。"
                    f"@beat[id=b3, target=compare_table, intent=explain] 表格中A组输出 {a_y}，B组输出 {b_y}。"
                )
            else:
                tmpl = (
                    f"@beat[id=b1, target=step_curve, intent=explain] 参数更新后阈值 {th}，A组加权和 {a_z} 维持输出 {a_y}。"
                    f"@beat[id=b2, target={flip_target}, intent=flip] B组加权和 {b_z} 触发定性翻转，输出更新为 {b_y}。"
                )
            bullets = [f"阈值 θ={th}", f"A组：z={a_z} → y={a_y}", f"B组：z={b_z} → y={b_y}（状态变化）"]
            return title, tmpl, bullets

        title = "M-P 模型数值对照"
        tmpl = (
            f"@beat[id=b1, target=neuron_graph, intent=explain] 当前阈值保持 {th}，A组加权和为 {a_z}，输出为 {a_y}。"
            f"@beat[id=b2, target=compare_table, intent=explain] B组加权和为 {b_z}，输出为 {b_y}。"
        )
        bullets = [f"阈值 θ={th}", f"A组：z={a_z} → y={a_y}", f"B组：z={b_z} → y={b_y}"]
        return title, tmpl, bullets

    if module.domain == "neural_networks_optimization" and "trajectory.final_w" in diff.derived_d:
        fw = "{{D.trajectory.final_w}}"
        fl = "{{D.trajectory.final_loss}}"
        cf = "{{D.stability.contraction}}"
        sf = "{{D.stability.signed_factor}}"
        lr_val = format_slot_value(diff.theta_after.get("lr", 0.15))
        w0_val = format_slot_value(diff.theta_after.get("w0", 1.8))
        steps_n = int(diff.theta_after.get("steps", 6))
        signed_num = float(diff.derived_d.get("stability.signed_factor", 1.0 - 2.0 * float(diff.theta_after.get("lr", 0.15))))
        fw_exact = float(diff.derived_d.get("trajectory.final_w_exact", diff.derived_d.get("trajectory.final_w", 0.0)))
        one_step_zero = abs(signed_num) < 1e-12
        near_zero_nz = (not one_step_zero) and (abs(fw_exact) >= 1e-12) and (abs(fw_exact) < 1e-2)
        stable = bool(diff.regimes_r.get("stable_decay", True))
        osc = bool(diff.regimes_r.get("oscillating", False))
        if teaching_action == "opening":
            title = "梯度下降学习率演练"
            tmpl = (
                f"@beat[id=b1, target=loss_plot, intent=explain] 同学们好，本节通过二次函数演示学习率如何决定梯度下降趋稳快慢。"
                f"@beat[id=b2, target=iter_table, intent=explain] 初始参数 w0={w0_val}、学习率 η={lr_val} 时，带符号因子为 {sf}，幅值比为 {cf}，终点参数为 {fw}。"
            )
            bullets = [f"学习率 η={lr_val}", f"带符号因子 1-2η={sf}，幅值比 |1-2η|={cf}", f"第 {steps_n} 步参数 w={fw}，损失 L={fl}"]
            return title, tmpl, bullets
        if teaching_action == "summary":
            title = "学习率稳定性小结"
            tmpl = (
                f"@beat[id=b1, target=loss_plot, intent=explain] 回顾本节，幅值比 |1-2η|={cf} 小于 1 才会稳定趋近极小值 w*=0，超过 1 就会发散。"
                f"@beat[id=b2, target=iter_table, intent=explain] 当前第 {steps_n} 步参数为 {fw}，损失为 {fl}，选好步长是优化的核心。"
            )
            bullets = ["稳定条件：|1-2η| < 1", f"带符号因子 {sf}，幅值比 {cf}", f"最终参数 {fw}，损失 {fl}"]
            return title, tmpl, bullets
        if one_step_zero:
            title = "最优步长一步精确到达极小值"
            tmpl = (
                f"@beat[id=b1, target=update_graph, intent=explain] 初始参数 w0={w0_val}，将学习率 η 设为 {lr_val}，带符号因子 1-2η={sf}，幅值比 |1-2η|={cf}。"
                f"@beat[id=b2, target=loss_plot, intent=flip] 更新公式给出第一步参数直接等于 0，损失精确降为 0，一步即精确到达极小值 w*=0。"
                f"@beat[id=b3, target=iter_table, intent=explain] 这是二次函数下唯一能一步精确归零的步长，后续各步均保持在 0。"
            )
            bullets = [f"学习率 η={lr_val}（一步精确归零）", f"带符号因子 1-2η={sf}，幅值比 |1-2η|={cf}", "第 1 步即精确到达 w*=0"]
            return title, tmpl, bullets
        if not stable:
            title = "学习率过大引发发散"
            tmpl = (
                f"@beat[id=b1, target=update_graph, intent=explain] 学习率 η 调到 {lr_val} 后，带符号因子为 {sf}，幅值比 |1-2η| 升至 {cf} 大于 1。"
                f"@beat[id=b2, target=loss_plot, intent=flip] 迭代轨迹在抛物线两侧越跳越远，第 {steps_n} 步参数到达 {fw}，损失放大到 {fl}。"
                f"@beat[id=b3, target=iter_table, intent=explain] 对照迭代步数值表可以看到，超过临界步长后优化彻底发散。"
            )
            bullets = [f"学习率 η={lr_val}（超临界）", f"带符号因子 {sf}，幅值比 {cf} > 1", f"第 {steps_n} 步参数 {fw}，损失放大至 {fl}"]
            return title, tmpl, bullets
        if osc:
            title = "学习率偏大引发震荡趋稳"
            if near_zero_nz:
                tmpl = (
                    f"@beat[id=b1, target=update_graph, intent=explain] 初始参数 w0={w0_val}、学习率 η={lr_val} 时，带符号因子 1-2η={sf}，幅值比 |1-2η|={cf} 小于 1。"
                    f"@beat[id=b2, target=loss_plot, intent=flip] 带符号因子为负使迭代在极小值 w*=0 两侧正负交替震荡，并稳定趋近零。"
                    f"@beat[id=b3, target=iter_table, intent=explain] 经 {steps_n} 步后精确结果为 {fw}，非常接近零但尚未精确归零，区别于学习率 0.5 时一步精确为零。"
                )
                bullets = [f"学习率 η={lr_val}（震荡趋稳）", f"带符号因子 1-2η={sf}，幅值比 |1-2η|={cf}", f"第 {steps_n} 步精确值 {fw}（接近零，区别于 η=0.5 一步归零）"]
            else:
                tmpl = (
                    f"@beat[id=b1, target=update_graph, intent=explain] 学习率 η 调到 {lr_val} 后，带符号因子 1-2η={sf} 为负，幅值比 |1-2η|={cf} 仍小于 1。"
                    f"@beat[id=b2, target=loss_plot, intent=flip] 参数在极小值 w*=0 两侧正负交替震荡并逐步趋稳，第 {steps_n} 步到达 {fw}。"
                    f"@beat[id=b3, target=iter_table, intent=explain] 最终损失降为 {fl}，整体仍稳定趋近极小值。"
                )
                bullets = [f"学习率 η={lr_val}（震荡区）", f"带符号因子 {sf}，幅值比 {cf} < 1", f"第 {steps_n} 步 w={fw}，损失 {fl}"]
            return title, tmpl, bullets
        title = "学习率平稳下降分析"
        tmpl = (
            f"@beat[id=b1, target=update_graph, intent=explain] 当前学习率 η={lr_val} 位于单调稳定区间，带符号因子 1-2η={sf}，幅值比 |1-2η|={cf}。"
            f"@beat[id=b2, target=loss_plot, intent=explain] 迭代点沿抛物线单侧平稳下降，第 {steps_n} 步参数为 {fw}，损失为 {fl}。"
            f"@beat[id=b3, target=iter_table, intent=explain] 步长适中时参数不会跨过极小值点震荡，能够平稳逼近 w*=0。"
        )
        bullets = [f"学习率 η={lr_val}", f"带符号因子 {sf}，幅值比 {cf}", f"终点 w={fw}，L={fl}"]
        return title, tmpl, bullets

    if module.domain == "linear_algebra" and "det_a.det" in diff.derived_d:
        det_a = float(diff.derived_d["det_a.det"])
        area_a = float(diff.derived_d.get("det_a.area_scale", abs(det_a)))
        db = derived_before or {}
        det_b = float(db["det_a.det"]) if isinstance(db.get("det_a.det"), (int, float)) else None
        area_b = abs(det_b) if det_b is not None else None
        inv_ok = abs(det_a) > 1e-6
        tr_slot = "{{D.product.trace}}"
        det_slot = "{{D.det_a.det}}"
        area_slot = "{{D.det_a.area_scale}}"
        if teaching_action == "opening":
            title = "二维矩阵线性变换与行列式"
            tmpl = (
                f"@beat[id=b1, target=geom_plot, intent=explain] 同学们好，本节观察二维矩阵 A 如何拉伸、旋转或翻转单位正方形。"
                f"@beat[id=b2, target=matrix_table, intent=explain] 当前 det(A)={det_slot}，面积缩放倍数 |det(A)|={area_slot}，矩阵可逆。"
            )
            bullets = [f"det(A)={det_slot}", f"面积缩放倍数 |det(A)|={area_slot}", f"乘积矩阵迹 tr(AB)={tr_slot}"]
            return title, tmpl, bullets
        if det_b is not None and det_b > 0 and det_a < 0:
            title = "行列式变号引起定向翻转与面积放大" if (area_b is not None and area_a > area_b + 1e-6) else "行列式变号引起定向翻转"
            area_dir = (
                f"面积缩放倍数 |det(A)| 从 {format_slot_value(area_b)} 增大至 {area_slot}"
                if (area_b is not None and area_a > area_b + 1e-6)
                else (
                    f"面积缩放倍数 |det(A)| 从 {format_slot_value(area_b)} 减小至 {area_slot}"
                    if (area_b is not None and area_a < area_b - 1e-6)
                    else f"面积缩放倍数 |det(A)| 保持为 {area_slot}"
                )
            )
            inv_desc = "由于行列式非零，矩阵 A 依然可逆" if inv_ok else "行列式为零，矩阵 A 退化为奇异矩阵"
            tmpl = (
                f"@beat[id=b1, target=geom_plot, intent=flip] 参数更新后，det(A) 从 {format_slot_value(det_b)} 变为 {det_slot}，符号由正变负，二维变换发生定向翻转。"
                f"@beat[id=b2, target=matrix_graph, intent=explain] 同时{area_dir}，{inv_desc}。"
                f"@beat[id=b3, target=matrix_table, intent=explain] 而 tr(AB) 变为 {tr_slot}，迹只反映对角元素之和，不能用来判断面积缩放或整体拉伸强弱。"
            )
            bullets = [
                f"det(A)：{format_slot_value(det_b)} → {det_slot}（定向翻转，仍可逆）" if inv_ok else f"det(A)：{format_slot_value(det_b)} → {det_slot}（奇异）",
                area_dir,
                f"tr(AB)={tr_slot}（仅对角元素和，不代表面积缩放）",
            ]
            return title, tmpl, bullets
        title = "矩阵变换与行列式几何意义"
        tmpl = (
            f"@beat[id=b1, target=geom_plot, intent=explain] 当前矩阵的行列式 det(A)={det_slot}，面积缩放倍数 |det(A)|={area_slot}。"
            f"@beat[id=b2, target=matrix_table, intent=explain] 乘积矩阵的迹为 {tr_slot}，矩阵 {'可逆' if inv_ok else '不可逆'}。"
        )
        bullets = [f"det(A)={det_slot}", f"面积缩放倍数 |det(A)|={area_slot}", f"矩阵判定：{'可逆' if inv_ok else '奇异'}"]
        return title, tmpl, bullets

    # General finite-difference & derivative target evaluation template (any kinematics/calculus slide with Δt)
    rep_d = semantic_report.to_dict() if (semantic_report is not None and hasattr(semantic_report, "to_dict")) else (semantic_report if isinstance(semantic_report, dict) else None)
    if rep_d and rep_d.get("target_evaluations"):
        tes = list(rep_d["target_evaluations"])
        avg_tes = [te for te in tes if "平均" in str(te.get("label", ""))]
        inst_tes = [te for te in tes if "瞬时" in str(te.get("label", ""))]
        if avg_tes and inst_tes:
            inst0 = inst_tes[0]
            u_v = f" {inst0.get('unit')}" if inst0.get("unit") else ""
            t_val = format_slot_value(inst0.get("inputs", {}).get("t", diff.theta_after.get("t", 2.0)))
            avg_clauses = []
            avg_bullets = []
            for te in avg_tes[:3]:
                dt_v = format_slot_value(te.get("inputs", {}).get("delta_t", 1.0))
                val_s = str(te.get("display_value"))
                avg_clauses.append(f"取 Δt={dt_v} 时平均速度为 {val_s}{u_v}")
                avg_bullets.append(f"t={t_val}, Δt={dt_v}：v̄ = {val_s}{u_v}")
            title = "有限时间间隔平均速度与瞬时速度对比"
            tmpl = (
                f"@beat[id=b1, target=board, intent=explain] 在 t={t_val} 时，变速运动在有限时间间隔 Δt 内速度持续变化，所以平均速度表达式仍显式依赖 Δt。"
                f"@beat[id=b2, target=state_table, intent=flip] 代入具体间隔实算：{'；'.join(avg_clauses)}，间隔越短结果越贴近瞬时值。"
                f"@beat[id=b3, target=board, intent=explain] 令 Δt 趋近于 0 求导，得到 t={t_val} 时刻确定的瞬时速度为 {inst0.get('display_value')}{u_v}。"
            )
            bullets = avg_bullets + [f"t={t_val} 瞬时速度：v = {inst0.get('display_value')}{u_v}"]
            return title, tmpl, bullets

    # Domain-agnostic template generator for any other STEM module
    from smartcourse.runtime.validation_pipeline import humanize_math_key

    num_keys = [
        k for k, v in diff.derived_d.items()
        if isinstance(v, (int, float)) and not isinstance(v, bool)
    ]
    focus_keys = (diff.delta_d_keys[:2] or num_keys[:2])
    clean_focus = [k for k in focus_keys if k in diff.derived_d and isinstance(diff.derived_d[k], (int, float)) and not isinstance(diff.derived_d[k], bool)]
    if not clean_focus:
        clean_focus = num_keys[:2]
    slots_desc = "，".join(f"{humanize_math_key(k)} 为 {{{{D.{k}}}}}" for k in clean_focus)
    intent2 = "flip" if diff.delta_r_keys else "explain"
    target2 = diff.delta_r_keys[0] if diff.delta_r_keys else (clean_focus[0] if clean_focus else "board")
    if need_scaffolding:
        tmpl = (
            f"@beat[id=b1, target=board, intent=explain] 先看本次参数调整后各指标的变化：{slots_desc}。"
            f"@beat[id=b2, target={target2}, intent={intent2}] 对照图中的分界条件，确认当前输出是否发生状态改变。"
        )
    else:
        tmpl = (
            f"@beat[id=b1, target=board, intent=explain] 当前状态数值为：{slots_desc}。"
            f"@beat[id=b2, target={target2}, intent={intent2}] 相关物理量与判定状态已随公式同步更新。"
        )
    bullets = [f"{humanize_math_key(k)} = {format_slot_value(diff.derived_d[k])}" for k in clean_focus]
    return "核心公式与状态更新", tmpl, bullets


def _format_state_delta_summary(
    theta_before: dict[str, Any],
    theta_after: dict[str, Any],
    derived_before: dict[str, Any] | None,
    derived_after: dict[str, Any],
    regimes_before: dict[str, bool] | None,
    regimes_after: dict[str, bool],
) -> str:
    """Summarize exact before->after direction & comparison facts for LLM grounding."""
    db = derived_before or {}
    rb = regimes_before or {}
    lines: list[str] = []
    for k in sorted(derived_after.keys()):
        va = derived_after[k]
        if isinstance(va, (int, float)) and not isinstance(va, bool):
            vb = db.get(k)
            if isinstance(vb, (int, float)) and not isinstance(vb, bool):
                if va > vb + 1e-6:
                    dir_s = f"增大（从 {format_slot_value(vb)} 升至 {format_slot_value(va)}）"
                elif va < vb - 1e-6:
                    dir_s = f"减小（从 {format_slot_value(vb)} 降至 {format_slot_value(va)}）"
                else:
                    dir_s = f"保持不变（{format_slot_value(va)}）"
                lines.append(f"- {k}: {dir_s}")
            else:
                lines.append(f"- {k}: {format_slot_value(va)}")
    if "sample_a.z" in derived_after and "activate_a.th" in derived_after:
        za, th_a = float(derived_after["sample_a.z"]), float(derived_after["activate_a.th"])
        cmp_a = "≥（激活, y=1）" if za >= th_a else "<（不激活, y=0）"
        lines.append(f"- 样本A判定：{format_slot_value(za)} {cmp_a} 阈值 {format_slot_value(th_a)}")
    if "sample_b.z" in derived_after and "activate_b.th" in derived_after:
        zb, th_b = float(derived_after["sample_b.z"]), float(derived_after["activate_b.th"])
        cmp_b = "≥（激活, y=1）" if zb >= th_b else "<（不激活, y=0）"
        lines.append(f"- 样本B判定：{format_slot_value(zb)} {cmp_b} 阈值 {format_slot_value(th_b)}")
    for rk in sorted(regimes_after.keys()):
        if rk in rb and rb[rk] != regimes_after[rk]:
            lines.append(f"- 谓词 {rk}: {rb[rk]} -> {regimes_after[rk]}（发生翻转）")
        else:
            lines.append(f"- 谓词 {rk}: {regimes_after[rk]}")
    return "\n".join(lines)


def _build_composite_template(
    module: ExecutableStateModule,
    evaluated_scenarios: list[dict[str, Any]],
    semantic_report: Any | None = None,
) -> tuple[str, str, list[str]]:
    """Build domain-agnostic multi-scenario comparison script covering EVERY evaluated scenario."""
    from smartcourse.runtime.validation_pipeline import humanize_math_key

    beats: list[str] = []
    bullets: list[str] = []
    # Prefer semantic_report.target_evaluations when present (e.g. kinematics multi-interval average + instantaneous velocity)
    def _ev_get(obj: Any, key: str, default: Any = "") -> Any:
        return obj.get(key, default) if isinstance(obj, dict) else getattr(obj, key, default)

    target_evals = list(getattr(semantic_report, "target_evaluations", None) or [])
    if target_evals and any(
        ("avg_rate" in str(_ev_get(ev, "label", "")) or "平均速度" in str(_ev_get(ev, "label", "")) or "瞬时速度" in str(_ev_get(ev, "label", "")))
        for ev in target_evals
    ):
        for idx, ev in enumerate(target_evals, start=1):
            lbl = str(_ev_get(ev, "label", f"目标{idx}"))
            raw_val = _ev_get(ev, "display_value", "")
            val_s = str(raw_val) if str(raw_val).strip() else format_slot_value(_ev_get(ev, "exact_value", _ev_get(ev, "value", "")))
            unit_s = str(_ev_get(ev, "unit", "") or "").strip()
            unit_part = f" {unit_s}" if unit_s else ""
            expr_s = str(_ev_get(ev, "formula_expr", _ev_get(ev, "formula", "")) or "").strip()
            expr_pretty = re.sub(r"\*\*2\b", "²", expr_s)
            expr_pretty = re.sub(r"\*\*3\b", "³", expr_pretty)
            expr_pretty = re.sub(r"\*", "", expr_pretty)
            expr_part = f"（由 {expr_pretty} 实算）" if expr_pretty and len(expr_pretty) <= 28 and "dx/dt" not in expr_pretty else ("（由导数实算）" if "dx/dt" in expr_pretty else "")
            txt = f"代入计算得 {lbl} 为 {val_s}{unit_part}{expr_part}。"
            bullets.append(f"{lbl} = {val_s}{unit_part}")
            beats.append(f"@beat[id=b{idx}, target=compare_table, intent=explain] {txt}")
        beats.append(
            f"@beat[id=b{len(target_evals) + 1}, target=compare_table, intent=flip] "
            "随着时间间隔缩小，平均速度逐步逼近该时刻的瞬时速度，两者概念与数值需严格区分。"
        )
        return "多时间间隔平均速度与瞬时速度实算对照", " ".join(beats), bullets[:4]

    for idx, sc in enumerate(evaluated_scenarios, start=1):
        th_a = sc.get("theta_after") or {}
        d_a = sc.get("derived_d") or {}
        p_desc = "、".join(f"{humanize_math_key(k)}={format_slot_value(v)}" for k, v in (sc.get("patch") or th_a).items())
        if "sample_a.z" in d_a and "sample_b.z" in d_a:
            za, ya = format_slot_value(d_a["sample_a.z"]), int(d_a.get("activate_a.y", 0))
            zb, yb = format_slot_value(d_a["sample_b.z"]), int(d_a.get("activate_b.y", 0))
            th_v = format_slot_value(d_a.get("activate_b.th", th_a.get("theta", 1.0)))
            cmp_a = "达到" if ya == 1 else "低于"
            cmp_b = "达到" if yb == 1 else "低于"
            txt = f"情形{idx}（{p_desc}）：样本A加权和为 {za}（{cmp_a}阈值 {th_v}，输出 {ya}），样本B加权和为 {zb}（{cmp_b}阈值 {th_v}，输出 {yb}）。"
            bullets.append(f"情形{idx}({p_desc})：A({za}→y={ya})，B({zb}→y={yb})")
        else:
            sc_items = [
                f"{humanize_math_key(k)}={format_slot_value(v)}"
                for k, v in sorted(d_a.items())
                if isinstance(v, (int, float)) and not isinstance(v, bool)
            ][:4]
            txt = f"情形{idx}（{p_desc}）：计算结果为 {'，'.join(sc_items)}。"
            bullets.append(f"情形{idx}({p_desc})：{'，'.join(sc_items)}")
        beats.append(f"@beat[id=b{idx}, target=compare_table, intent=explain] {txt}")
    beats.append(
        f"@beat[id=b{len(evaluated_scenarios) + 1}, target=compare_table, intent=flip] "
        f"对比全部 {len(evaluated_scenarios)} 组参数可见，关键参数变化直接决定输出结果。"
    )
    return "多情形参数实算对照", " ".join(beats), bullets[:4]


class PedagogyLecturerAgent(BaseAgent):
    name = "PedagogyLecturerAgent"
    system_prompt = SYS_PEDAGOGY_LECTURER

    def __init__(self, llm: LLMClient | None = None) -> None:
        super().__init__(llm=llm)

    def compose(
        self,
        teaching_action: str,
        module: ExecutableStateModule,
        diff: TurnDiffResult,
        student_state: StudentState,
        measured_durations: dict[str, float] | None = None,
        *,
        question: str = "",
        extra_computed_facts: dict[str, Any] | None = None,
        derived_before: dict[str, Any] | None = None,
        regimes_before: dict[str, bool] | None = None,
        requested_interventions: list[dict[str, Any]] | None = None,
        evaluated_scenarios: list[dict[str, Any]] | None = None,
        slide_equations: list[str] | None = None,
        slide_body_texts: list[str] | None = None,
        slide_title_orig: str = "",
        max_spoken_chars: int = 165,
        strict_live_llm: bool = False,
        semantic_report: Any | None = None,
    ) -> LecturerOutput:
        if semantic_report is None:
            from smartcourse.contracts.math_semantics import build_semantic_math_report

            semantic_report = build_semantic_math_report(
                question=question,
                domain=module.domain,
                theta_before=diff.theta_before,
                theta_after=diff.theta_after,
                derived_before=derived_before,
                derived_after=diff.derived_d,
                regimes_before=regimes_before,
                regimes_after=diff.regimes_r,
                slide_equations=slide_equations,
                slide_body_texts=slide_body_texts,
                module_bindings=module.bindings,
            )
        if evaluated_scenarios and len(evaluated_scenarios) >= 2:
            title, tmpl, bullets = _build_composite_template(module, evaluated_scenarios, semantic_report=semantic_report)
        elif extra_computed_facts and extra_computed_facts.get("logic_gate_analysis"):
            lg = extra_computed_facts["logic_gate_analysis"]
            th_cur = format_slot_value(lg["theta"])
            b_z = format_slot_value(diff.derived_d.get("sample_b.z", 0.5))
            b_y = int(diff.derived_d.get("activate_b.y", 0))
            cmp_b = "达到" if b_y == 1 else "低于"
            and_lo, and_hi = format_slot_value(lg["and_theta_min_open"]), format_slot_value(lg["and_theta_max_closed"])
            or_hi = format_slot_value(lg["or_theta_max_closed"])
            q_clean = re.sub(r"\s+", " ", str(question or "")).strip()
            q_lead = f"针对“{q_clean[:24]}”：" if q_clean else ""
            if any(k in q_clean for k in ("范围", "区间", "阈值范围", "有效")):
                title = "M-P 逻辑门有效阈值范围"
                tmpl = (
                    f"@beat[id=b1, target=truth_table, intent=explain] {q_lead}权重 w1={format_slot_value(lg['w1'])}、w2={format_slot_value(lg['w2'])}，阈值 θ={th_cur} 时样本B加权和 {b_z} {cmp_b}阈值 {th_cur}，输出 {b_y}。"
                    f"@beat[id=b2, target=truth_table, intent=flip] 四种输入组合当前激活 {lg['activated_combos']}，严格 AND 门有效阈值范围为 {and_lo}<θ≤{and_hi}，OR 门为 0<θ≤{or_hi}。"
                )
            elif any(k in q_clean for k in ("四种", "组合", "全过程", "逐一", "示例")):
                title = "M-P 模型四组合逐项复算"
                tmpl = (
                    f"@beat[id=b1, target=truth_table, intent=explain] {q_lead}在 w1={format_slot_value(lg['w1'])}、w2={format_slot_value(lg['w2'])}、θ={th_cur} 下，逐一核对四组输入，样本B加权和 {b_z} {cmp_b}阈值 {th_cur}，输出 {b_y}。"
                    f"@beat[id=b2, target=truth_table, intent=flip] 四组输入中当前激活集合为 {lg['activated_combos']}，实现 AND 门需满足 {and_lo}<θ≤{and_hi}。"
                )
            else:
                title = "M-P 模型阈值与逻辑门判定"
                tmpl = (
                    f"@beat[id=b1, target=truth_table, intent=explain] {q_lead}当前权重 w1={format_slot_value(lg['w1'])}、w2={format_slot_value(lg['w2'])}，阈值 θ={th_cur} 时样本B加权和 {b_z} {cmp_b}阈值 {th_cur}，输出 {b_y}。"
                    f"@beat[id=b2, target=truth_table, intent=flip] 四种输入组合中当前激活 {lg['activated_combos']}，要实现严格 AND 门须满足 {and_lo}<θ≤{and_hi}。"
                )
            bullets = [f"当前 θ={th_cur}：B(z={b_z}→y={b_y})", f"AND 有效阈值范围：{and_lo} < θ ≤ {and_hi}", f"OR 有效阈值范围：0 < θ ≤ {or_hi}"]
        else:
            title, tmpl, bullets = _build_adaptive_template(
                teaching_action,
                module,
                diff,
                student_state,
                derived_before=derived_before,
                semantic_report=semantic_report,
            )
        prompt_t, comp_t, wall_s = 0, 0, 0.0
        fb = False

        if self.llm is not None and self.llm.enabled:
            from smartcourse.runtime.validation_pipeline import verify_quantitative_semantics

            allowed_keys = sorted(diff.derived_d.keys())
            if evaluated_scenarios and len(evaluated_scenarios) >= 2:
                sc0, sc_last = evaluated_scenarios[0], evaluated_scenarios[-1]
                delta_summary = _format_state_delta_summary(
                    sc0.get("theta_after") or {},
                    sc_last.get("theta_after") or {},
                    sc0.get("derived_d") or {},
                    sc_last.get("derived_d") or {},
                    sc0.get("regimes_r") or {},
                    sc_last.get("regimes_r") or {},
                )
            else:
                delta_summary = _format_state_delta_summary(
                    diff.theta_before,
                    diff.theta_after,
                    derived_before,
                    diff.derived_d,
                    regimes_before,
                    diff.regimes_r,
                )
            scenarios_block = ""
            if evaluated_scenarios and len(evaluated_scenarios) >= 2:
                sc_lines = []
                for si, sc in enumerate(evaluated_scenarios, start=1):
                    sc_lines.append(
                        f"情形{si}（明确对比对象{si}）：参数={json.dumps(sc.get('theta_after'), ensure_ascii=False)}，"
                        f"计算结果 D={json.dumps(sc.get('derived_d'), ensure_ascii=False)}，"
                        f"状态 R={json.dumps(sc.get('regimes_r'), ensure_ascii=False)}"
                    )
                scenarios_block = (
                    "\n本轮为多情形复合对比问题，请严格将每个样本在情形1与情形2下的精确计算值一一绑定并对比（严禁漏答任一情形，严禁把上一轮历史数值误安到情形1身上，若某样本在情形1与情形2下数值相同则必须说明保持不变）：\n"
                    + "\n".join(sc_lines)
                    + "\n"
                )
            if module.domain in ("neural_networks", "neural_networks_mp"):
                domain_rule = "仅叙述 delta_theta 中实际变化的参数（若只改了权重 w，严禁说阈值调到或降到）；严格遵守下方增减方向与大小比较结果，严禁把增大说成降至或把小于说成高于；"
                open_hint = (
                    "本次为开场片段（opening）：请严格只输出 2 个 @beat[id=b1/b2, target=..., intent=explain]，"
                    "第 1 拍先向同学们问好并引导观看左侧大屏开启的第四章 M-P 模型示例（提及阈值 {{D.activate_b.th}}），"
                    "第 2 拍简述当前 A、B 两组加权和与输出，每句不超过 26 字。\n"
                )
                sum_hint = (
                    "本次为结课总结（summary）：请严格只输出 2 个 @beat[id=b1/b2, target=..., intent=explain]，"
                    "第 1 拍先总结阈值控制分界线、权重改变加权和的规律，"
                    "第 2 拍给出最终 A、B 两组对照并自然收尾，每句不超过 26 字。\n"
                )
            elif module.domain == "neural_networks_optimization":
                domain_rule = (
                    "严格区分学习率 {{D.stability.lr}} 与收缩因子 {{D.stability.contraction}}（严禁把收缩因子数值说成学习率）；"
                    "严格遵守下方增减方向与大小比较结果；严禁提及神经元或阈值等无关学科术语；"
                )
                open_hint = (
                    "本次为开场片段（opening）：请严格只输出 2 个 @beat[id=b1/b2, target=..., intent=explain]，"
                    "第 1 拍先向同学们问好并引导观看左侧大屏开启的梯度下降与学习率示例（提及学习率 {{D.stability.lr}}），"
                    "第 2 拍简述当前收缩因子 {{D.stability.contraction}} 与终点损失 {{D.trajectory.final_loss}}，每句不超过 26 字。\n"
                )
                sum_hint = (
                    "本次为结课总结（summary）：请严格只输出 2 个 @beat[id=b1/b2, target=..., intent=explain]，"
                    "第 1 拍总结学习率与收缩因子 {{D.stability.contraction}} 对稳定下降或发散的决定作用，"
                    "第 2 拍结合最终参数 {{D.trajectory.final_w}} 与损失 {{D.trajectory.final_loss}} 自然收尾，每句不超过 26 字。\n"
                )
            elif module.domain == "probability_statistics":
                domain_rule = (
                    "严格区分后验概率 P(D|+)=TP/(TP+FP) 与灵敏度 P(+|D)=TP/(TP+FN)："
                    "若模型仅给出 TP 与 FP 而无 FN，严禁把后验概率称作灵敏度，也严禁凭 TP 与 FP 直接计算灵敏度；"
                    "凡使用“从 X 增大/减小/变为 Y”句式时，X 必须严格为变更前数值、Y 必须严格为变更后数值；"
                )
                open_hint = (
                    "本次为开场片段（opening）：请严格只输出 2 个 @beat[id=b1/b2, target=..., intent=explain]，"
                    "第 1 拍问好并引入左侧大屏的贝叶斯推断核心模型，第 2 拍结合 D 中关键槽位简述初始先验与后验概率，每句不超过 26 字。\n"
                )
                sum_hint = (
                    "本次为结课总结（summary）：请严格只输出 2 个 @beat[id=b1/b2, target=..., intent=explain]，"
                    "第 1 拍总结先验与假阳性对后验概率的影响规律，第 2 拍结合最终数值自然收尾，每句不超过 26 字。\n"
                )
            else:
                domain_rule = (
                    f"当前学科为 {module.domain}，严格仅叙述本学科及 delta_theta 中变化的参数，"
                    "严格遵守下方增减方向与起止数值（凡写“从 X 增大/减小/变为 Y”时，X 必须为变更前数值、Y 必须为变更后数值），禁止串入其他课程术语；"
                )
                open_hint = (
                    f"本次为开场片段（opening）：请严格只输出 2 个 @beat[id=b1/b2, target=..., intent=explain]，"
                    f"第 1 拍问好并引入左侧大屏的 {module.domain} 核心模型，第 2 拍结合 D 中关键槽位简述初始状态，每句不超过 26 字。\n"
                )
                sum_hint = (
                    f"本次为结课总结（summary）：请严格只输出 2 个 @beat[id=b1/b2, target=..., intent=explain]，"
                    "第 1 拍总结核心参数变化规律，第 2 拍结合最终数值结果自然收尾，每句不超过 26 字。\n"
                )
            extra_facts_block = ""
            if extra_computed_facts:
                extra_facts_block = f"\nPython 精确补充计算结果（若问题涉及逻辑门、全部输入组合或有效阈值区间，必须逐项正面回答）：\n{json.dumps(extra_computed_facts, ensure_ascii=False)}\n"
            sem_report_block = ""
            if semantic_report is not None:
                from smartcourse.contracts.math_semantics import format_semantic_report_for_prompt

                sem_txt = format_semantic_report_for_prompt(semantic_report)
                if sem_txt:
                    sem_report_block = f"\n结构化数学语义与推论约束（必须逐条严格遵守）：\n{sem_txt}\n"
            slide_eq_block = ""
            if slide_equations or slide_body_texts:
                eq_list_ctx = [str(e) for e in (slide_equations or [])[:12]]
                body_ctx = [str(b) for b in (slide_body_texts or [])[:6]]
                slide_eq_block = (
                    f"原课件当前页标题：{slide_title_orig or '(未命名)'}\n"
                    f"原课件本页真实公式（回答追问与推导时必须严格基于以下原页公式，严禁另行虚构无关函数）：{json.dumps(eq_list_ctx, ensure_ascii=False)}\n"
                    + (f"原课件本页正文要点：{json.dumps(body_ctx, ensure_ascii=False)}\n" if body_ctx else "")
                )
            is_multi_sc = bool(evaluated_scenarios and len(evaluated_scenarios) >= 2)
            base_usr = (
                f"当前学科：{module.domain}\n"
                f"{slide_eq_block}"
                f"本轮待回答问题（必须逐一回应问题中的全部子问，严禁答非所问或套用无关例子）：{question or '(按教学行为讲解)'}\n"
                f"教学行为：{teaching_action}\n"
                f"学生层级：{student_state.math_level}；掌握度：{json.dumps(student_state.mastery, ensure_ascii=False)}\n"
                + (
                    f"对比基准（情形1）参数：{json.dumps(evaluated_scenarios[0].get('theta_after'), ensure_ascii=False)}\n"
                    f"对比目标（情形{len(evaluated_scenarios)}）参数：{json.dumps(evaluated_scenarios[-1].get('theta_after'), ensure_ascii=False)}\n"
                    if is_multi_sc
                    else (
                        f"参数变更前 theta_before：{json.dumps(diff.theta_before, ensure_ascii=False)}\n"
                        f"参数变更后 theta_after：{json.dumps(diff.theta_after, ensure_ascii=False)}\n"
                        f"本轮实际改动参数 delta_theta：{json.dumps(diff.delta_theta, ensure_ascii=False)}"
                        + ("（本轮未修改任何数值参数，请直接针对问题本身做概念与原理解答，严禁虚构参数改动！）\n" if not diff.delta_theta else "\n")
                    )
                )
                + f"Python 核定的变化方向与大小比较关系（必须逐条严格遵守）：\n{delta_summary}\n"
                f"{scenarios_block}"
                f"{extra_facts_block}"
                f"{sem_report_block}"
                + (
                    "多情形书写规范：本轮包含多个情形，严禁在模板中使用 {{D.键名}} 或 {{R.键名}} 单一槽位（单一槽位只指向最后一个情形，会把情形1的数值误替换为情形2）；请严格照抄上方每个情形各自的精确阿拉伯数字。\n"
                    if is_multi_sc
                    else (
                        f"可用槽位键名（从下列键中选取 {{{{D.键名}}}}）：{json.dumps(allowed_keys, ensure_ascii=False)}\n"
                        f"当前计算结果 D：{json.dumps(diff.derived_d, ensure_ascii=False)}\n"
                        f"状态谓词 R：{json.dumps(diff.regimes_r, ensure_ascii=False)}\n"
                        f"本轮翻转谓词 delta_r_keys：{json.dumps(diff.delta_r_keys, ensure_ascii=False)}\n"
                    )
                )
                + f"要求：{domain_rule}"
                + (
                    open_hint
                    if teaching_action == "opening"
                    else (
                        sum_hint
                        if teaching_action == "summary"
                        else (
                            f"输出 2~3 个精炼 @beat[id=b1/b2/b3, target=..., intent=...] 节拍，发生翻转的节拍写 intent=flip，"
                            f"每拍不超过 34 字，全部台词总字数严格控制在 {max_spoken_chars} 字以内（保持清晰紧凑的课堂口播节奏，避免冗长重复）。\n"
                        )
                    )
                )
                + "严禁在正文台词、标题或要点中出现任何程序内部变量键名、eval./calc. 前缀、Markdown 星号(**)、英文布尔值、残余节拍标签或固定总结前缀（严禁出现 eval.、margin、same_decision、a_activated、b_activated、True、False、intent=、target=、**），请一律用自然中文数学表达；严禁脱离 Python 实算结果心算编造新数值；凡写“从 X 增大/减小/变为 Y”时，X 必须严格取变更前数值，严禁把变更后终值写在“从”字后面。\n"
                + (
                    f"数据来源标注：{module.bindings.get('data_origin_note', '')}（若引用示例坐标，须明确称之为“扩展示例参数”，不可混称为原课件给定数据）。\n"
                    if isinstance(module.bindings, dict) and module.bindings.get("data_origin") == "illustrative_example"
                    else ""
                )
                + "请输出严格 JSON：{slide_title, script_template, bullets}。"
            )
            llm_accepted = False
            last_err = ""
            usr = base_usr
            for attempt in range(4):
                try:
                    raw, u = self.llm.chat(self.system_prompt, usr, temperature=0.18, max_tokens=2200)
                    prompt_t += u.prompt_tokens
                    comp_t += u.completion_tokens
                    wall_s = round(wall_s + u.wall_time_s, 4)
                    js = extract_json_object(raw)
                    raw_tmpl_val = js.get("script_template", "")
                    if isinstance(raw_tmpl_val, list):
                        raw_tmpl_str = " ".join(str(x).strip() for x in raw_tmpl_val if str(x).strip())
                    else:
                        raw_tmpl_str = str(raw_tmpl_val)
                    cand_tmpl = clean_zh_text(raw_tmpl_str)
                    if is_multi_sc and ("{{D." in cand_tmpl or "{{R." in cand_tmpl):
                        last_err = "多情形对照严禁使用单一 {{D.}} 或 {{R.}} 槽位，请直接写出每个情形各自的精确数值"
                        usr = base_usr + f"\n上一次生成不合格（{last_err}），请修正后重新输出严格 JSON。"
                        continue
                    w_only = ("w" in diff.delta_theta) and ("theta" not in diff.delta_theta) and not is_multi_sc
                    wrong_th_claim = w_only and any(k in cand_tmpl for k in ("阈值调到", "阈值降到", "阈值改为", "阈值降为"))
                    need_slot = not (
                        is_multi_sc
                        or bool(extra_computed_facts and extra_computed_facts.get("logic_gate_analysis"))
                        or (not diff.delta_theta and bool(question))
                    )
                    if "@beat[" not in cand_tmpl or (need_slot and "{{D." not in cand_tmpl) or wrong_th_claim:
                        ex_slot = f"{{{{D.{allowed_keys[0]}}}}}" if allowed_keys else "{{D.key}}"
                        last_err = f"缺少 @beat 标记或槽位引用（请至少包含 {ex_slot}），或将权重变化误述为阈值变化"
                        usr = base_usr + f"\n上一次生成不合格（{last_err}），请修正后重新输出严格 JSON。"
                        continue
                    test_beats = bind_beat_timings(cand_tmpl, diff.derived_d, diff.regimes_r, diff.delta_r_keys)
                    if not test_beats:
                        last_err = "节拍解析为空"
                        usr = base_usr + f"\n上一次生成不合格（{last_err}），请修正后重新输出严格 JSON。"
                        continue
                    from smartcourse.runtime.validation_pipeline import (
                        _INTERNAL_LEAK_RE,
                        check_inline_radical_and_unexecuted_results,
                        strip_markdown_and_internal_tokens,
                    )

                    cand_sub = " ".join(b.subtitle_text for b in test_beats)
                    cand_spk = " ".join(b.tts_text for b in test_beats)
                    sub_compact_len = len(re.sub(r"\s+", "", cand_sub))
                    if max_spoken_chars > 0 and sub_compact_len > max_spoken_chars:
                        last_err = f"讲稿字数超限({sub_compact_len}>{max_spoken_chars})"
                        usr = (
                            base_usr
                            + f"\n上一次讲稿过长（共 {sub_compact_len} 字，超过上限 {max_spoken_chars} 字），导致单段口播节奏拖沓。\n"
                            + f"请保留全部关键公式、准确计算数值与正面回答，将全部节拍精简至 {max(60, max_spoken_chars - 18)} 字以内后重新输出严格 JSON。"
                        )
                        continue
                    leak_hits = sorted(set(_INTERNAL_LEAK_RE.findall(f"{cand_sub} {cand_spk}")))
                    if leak_hits:
                        last_err = f"讲稿混入内部变量、Markdown或禁用前缀：{leak_hits}"
                        usr = (
                            base_usr
                            + f"\n上一次讲稿混入了内部代码词、Markdown 符号、禁用前缀或未闭合标签：{leak_hits}\n"
                            + "请全部替换为自然中文数学表达（严禁出现 eval.、**、margin、same_decision、True、False、intent=），重新输出严格 JSON。"
                        )
                        continue
                    # Guard against degenerate "从 X 调至/改为/变为 X" (putting post-change slot in '从' position!)
                    if diff.delta_theta and not is_multi_sc:
                        same_trans = [
                            m.group(0)
                            for m in re.finditer(r"从\s*(-?\d+(?:\.\d+)?)\s*(?:调至|调到|改为|变为|升至|降至|增至|减至|调整到|调整为)\s*(-?\d+(?:\.\d+)?)", cand_sub)
                            if abs(float(m.group(1)) - float(m.group(2))) < 1e-9
                        ]
                        if same_trans:
                            last_err = f"起止数值写重（把变更后数值写进了“从”字后）：{same_trans}"
                            usr = (
                                base_usr
                                + f"\n上一次讲稿把变更后终值写进了“从”字后面：{same_trans}。\n"
                                + f"变更前参数 theta_before={json.dumps(diff.theta_before, ensure_ascii=False)}，变更后 theta_after={json.dumps(diff.theta_after, ensure_ascii=False)}。"
                                + "请严格将“从”字后写为变更前数值（或直接写“将参数设为...”），重新输出严格 JSON。"
                            )
                            continue
                    arith_v = check_inline_radical_and_unexecuted_results(
                        text=cand_sub,
                        field_name="subtitle_text",
                        question=question,
                        delta_theta=diff.delta_theta,
                        theta_before=diff.theta_before,
                        theta_after=diff.theta_after,
                        derived_before=derived_before,
                        derived_after=diff.derived_d,
                        evaluated_scenarios=evaluated_scenarios,
                    ) + check_inline_radical_and_unexecuted_results(
                        text=cand_spk,
                        field_name="spoken_text",
                        question=question,
                        delta_theta=diff.delta_theta,
                        theta_before=diff.theta_before,
                        theta_after=diff.theta_after,
                        derived_before=derived_before,
                        derived_after=diff.derived_d,
                        evaluated_scenarios=evaluated_scenarios,
                    )
                    if arith_v:
                        last_err = "; ".join(arith_v)
                        usr = (
                            base_usr
                            + f"\n上一次讲稿存在算术计算错误或未执行计算结果的编造：{last_err}\n"
                            + f"请严格使用 Python 计算得到的精确数值 D={json.dumps(diff.derived_d, ensure_ascii=False)} 重写严格 JSON。"
                        )
                        continue
                    sem_ok, _, sem_viols = verify_quantitative_semantics(
                        text=cand_sub,
                        field_name="subtitle_text",
                        question=question,
                        extra_computed_facts=extra_computed_facts,
                        theta_before=diff.theta_before,
                        theta_after=diff.theta_after,
                        derived_before=derived_before,
                        derived_after=diff.derived_d,
                        regimes_before=regimes_before,
                        regimes_after=diff.regimes_r,
                        requested_interventions=requested_interventions,
                        evaluated_scenarios=evaluated_scenarios,
                        params_schema=module.params_schema,
                    )
                    sem_spk_ok, _, sem_spk_viols = verify_quantitative_semantics(
                        text=cand_spk,
                        field_name="spoken_text",
                        question=question,
                        extra_computed_facts=extra_computed_facts,
                        theta_before=diff.theta_before,
                        theta_after=diff.theta_after,
                        derived_before=derived_before,
                        derived_after=diff.derived_d,
                        regimes_before=regimes_before,
                        regimes_after=diff.regimes_r,
                        requested_interventions=requested_interventions,
                        evaluated_scenarios=evaluated_scenarios,
                        params_schema=module.params_schema,
                    )
                    if not (sem_ok and sem_spk_ok):
                        last_err = "; ".join(sem_viols + sem_spk_viols)
                        usr = (
                            base_usr
                            + f"\n上一次讲稿未通过数值语义一致性检查：{last_err}\n"
                            + f"上一次错误文本：{cand_sub}\n"
                            + "请严格按照 Python 核定的大小比较关系、增减方向与全部情形结果重写严格 JSON。"
                        )
                        continue
                    from smartcourse.runtime.validation_pipeline import verify_semantic_inferences_and_targets

                    si_sub_ok, _, si_sub_v = verify_semantic_inferences_and_targets(
                        text=cand_sub,
                        field_name="subtitle_text",
                        semantic_report=semantic_report,
                        domain=module.domain,
                        is_asr=False,
                    )
                    si_spk_ok, _, si_spk_v = verify_semantic_inferences_and_targets(
                        text=cand_spk,
                        field_name="spoken_text",
                        semantic_report=semantic_report,
                        subtitle_text_for_tts=cand_sub,
                        domain=module.domain,
                        is_asr=False,
                    )
                    if not (si_sub_ok and si_spk_ok):
                        last_err = "; ".join((si_sub_v + si_spk_v)[:6])
                        usr = (
                            base_usr
                            + f"\n上一次讲稿未通过数学推论、精度或语音读法检查：{last_err}\n"
                            + f"上一次错误文本：{cand_sub}\n"
                            + "请严格遵守上方“结构化数学语义与推论约束”，修正无效推论、精度失真、缺漏实算目标、重复词或符号误读后重新输出严格 JSON。"
                        )
                        continue
                    if slide_equations or slide_body_texts:
                        from smartcourse.runtime.validation_pipeline import verify_slide_formula_fidelity

                        ok_ff_sub, _, v_ff_sub = verify_slide_formula_fidelity(
                            text=cand_sub, slide_equations=slide_equations, slide_body_texts=slide_body_texts, field_name="subtitle_text"
                        )
                        ok_ff_spk, _, v_ff_spk = verify_slide_formula_fidelity(
                            text=cand_spk, slide_equations=slide_equations, slide_body_texts=slide_body_texts, field_name="spoken_text"
                        )
                        if not (ok_ff_sub and ok_ff_spk):
                            last_err = "; ".join((v_ff_sub + v_ff_spk)[:4])
                            usr = (
                                base_usr
                                + f"\n上一次讲稿与原页公式存在冲突：{last_err}\n"
                                + "请严格对照原课件本页真实公式重新编写讲稿并输出严格 JSON。"
                            )
                            continue
                    tmpl = cand_tmpl
                    if js.get("slide_title"):
                        raw_ttl = strip_markdown_and_internal_tokens(clean_zh_text(str(js["slide_title"])))
                        title = raw_ttl if len(raw_ttl) <= 32 else raw_ttl[:32].rstrip("，：:、 ")
                    if isinstance(js.get("bullets"), list) and js["bullets"]:
                        from smartcourse.contracts.projector import resolve_template as _res_tmpl

                        # Resolve {{D.eval.xxx}} slots FIRST before stripping internal prefixes!
                        cand_bullets = [
                            strip_markdown_and_internal_tokens(_res_tmpl(clean_zh_text(str(b)), diff.derived_d, diff.regimes_r))
                            for b in js["bullets"][:4]
                        ]
                        b_leaks = sorted(set(_INTERNAL_LEAK_RE.findall(" ".join(cand_bullets))))
                        if b_leaks:
                            last_err = f"要点混入内部变量或Markdown：{b_leaks}"
                            usr = (
                                base_usr
                                + f"\n上一次 bullets 要点混入了内部字段或 Markdown：{b_leaks}，请用自然中文数学表达重写严格 JSON。"
                            )
                            continue
                        b_joined = "；".join(cand_bullets)
                        b_si_ok, _, b_si_v = verify_semantic_inferences_and_targets(
                            text=f"{cand_sub}；{b_joined}",
                            field_name="subtitle_text",
                            semantic_report=semantic_report,
                            domain=module.domain,
                            is_asr=False,
                        )
                        if not b_si_ok:
                            last_err = f"要点未通过数学推论或精度检查：{'; '.join(b_si_v[:4])}"
                            usr = (
                                base_usr
                                + f"\n上一次 bullets 要点未通过数学推论或精度检查：{'; '.join(b_si_v[:4])}\n"
                                + "请保证要点同样遵守精确数值与对比表述规范，重新输出严格 JSON。"
                            )
                            continue
                        bullets = cand_bullets
                    # Verify 4-way numeric projection consistency INSIDE retry loop so mismatches self-correct cleanly
                    test_raw_sub = " ".join(b.raw_template for b in test_beats)
                    test_vis_keys = [
                        k for k in diff.derived_d
                        if f"{{{{D.{k}}}}}" in test_raw_sub and isinstance(diff.derived_d[k], (int, float)) and not isinstance(diff.derived_d[k], bool)
                    ]
                    test_proj = project_four_ways(
                        module=module,
                        derived_d=diff.derived_d,
                        regimes_r=diff.regimes_r,
                        subtitle_template=test_raw_sub,
                        vis_slot_keys=test_vis_keys,
                        math_level=student_state.math_level,
                    )
                    if not test_proj.consistent:
                        last_err = f"跨模态数值投影不一致：{'; '.join(test_proj.mismatches[:4])}"
                        usr = (
                            base_usr
                            + f"\n上一次讲稿未通过跨模态数值投影一致性检查：{'; '.join(test_proj.mismatches[:4])}\n"
                            + "请确保所有引用的 {{D.键名}} 数值在字幕与口播中完整准确对应，重新输出严格 JSON。"
                        )
                        continue
                    llm_accepted = True
                    break
                except Exception as exc:
                    last_err = f"{type(exc).__name__}: {exc}"
            if not llm_accepted:
                fb = True
                if strict_live_llm:
                    raise RuntimeError(f"PedagogyLecturerAgent strict live LLM failed after 3 attempts: {last_err}")

        beats = bind_beat_timings(
            tmpl,
            diff.derived_d,
            diff.regimes_r,
            delta_r_keys=diff.delta_r_keys,
            measured_durations=measured_durations,
        )
        raw_sub_tmpl = " ".join(b.raw_template for b in beats)
        vis_keys = [
            k for k in diff.derived_d
            if f"{{{{D.{k}}}}}" in raw_sub_tmpl and isinstance(diff.derived_d[k], (int, float)) and not isinstance(diff.derived_d[k], bool)
        ]
        proj = project_four_ways(
            module=module,
            derived_d=diff.derived_d,
            regimes_r=diff.regimes_r,
            subtitle_template=raw_sub_tmpl,
            vis_slot_keys=vis_keys,
            math_level=student_state.math_level,
        )
        from smartcourse.contracts.projector import resolve_template
        from smartcourse.runtime.validation_pipeline import strip_markdown_and_internal_tokens

        bound_bullets = [
            strip_markdown_and_internal_tokens(resolve_template(str(b), diff.derived_d, diff.regimes_r))
            for b in bullets
        ]
        return LecturerOutput(
            slide_title=strip_markdown_and_internal_tokens(title),
            script_template=tmpl,
            bullets=bound_bullets,
            subtitle_text=proj.subtitle_text,
            spoken_text=proj.spoken_text,
            beats=beats,
            quiz_items=proj.quiz_items,
            consistent=proj.consistent,
            prompt_tokens=prompt_t,
            completion_tokens=comp_t,
            wall_time_s=wall_s,
            fallback_used=fb,
        )

    def draft_and_inspect_question_bridge(
        self,
        *,
        course_title: str,
        slide_title: str,
        question: str,
        teaching_action: str,
        bridge_style: str,
        target_dur_s: float,
        has_param_change: bool,
        delta_summary: str = "",
        answer_preview_text: str = "",
        lecturer_persona_zh: str = "温和、严谨、表达清楚的高校讲师",
        strict_live_llm: bool = False,
        measured_feedback: dict[str, Any] | None = None,
        domain: str = "",
    ) -> dict[str, Any]:
        """Draft a tailored spoken teacher bridge within measured 2-4s budget with strict anti-spoiler/filler checks."""
        from smartcourse.contracts.projector import audit_tts_pronunciation_risks, tts_normalize
        from smartcourse.runtime.validation_pipeline import (
            _find_duplicate_zh_phrases,
            strip_markdown_and_internal_tokens,
        )

        prompt_t, comp_t, wall_s, llm_calls = 0, 0, 0.0, 0
        inspection_log: list[dict[str, Any]] = []
        # Compute spoken-syllable cap dynamically from target_dur_s and any prior measured WAV feedback!
        # Real CosyVoice 3 / Chinese TTS speaks ~3.8-4.5 syllables/s + 0.35s trailing pause.
        eff_target_s = max(2.2, min(3.6, float(target_dur_s or 3.0)))
        speech_rate = 4.1
        if isinstance(measured_feedback, dict):
            prev_dur = float(measured_feedback.get("measured_dur_s", 0.0) or 0.0)
            prev_txt = str(measured_feedback.get("prev_text", "") or "")
            if prev_dur > 0.6 and prev_txt:
                prev_syl = len(re.findall(r"[\u4e00-\u9fff0-9A-Za-z]", tts_normalize(prev_txt)))
                if prev_syl >= 4:
                    speech_rate = max(2.4, min(6.0, prev_syl / max(0.5, prev_dur - 0.35)))
        min_syl = max(7, int(round(max(1.8, eff_target_s - 0.9) * speech_rate)))
        max_syl = max(min_syl + 5, min(17, int(round(max(2.4, eff_target_s + 0.45) * speech_rate))))
        if isinstance(measured_feedback, dict) and float(measured_feedback.get("measured_dur_s", 0.0) or 0.0) > 4.0:
            prev_syl = len(re.findall(r"[\u4e00-\u9fff0-9A-Za-z]", tts_normalize(str(measured_feedback.get("prev_text", "")))))
            if prev_syl > 8:
                max_syl = min(max_syl, max(8, int(prev_syl * (eff_target_s / float(measured_feedback["measured_dur_s"]))) - 1))
                min_syl = min(min_syl, max(7, max_syl - 4))
        elif isinstance(measured_feedback, dict) and 0.1 < float(measured_feedback.get("measured_dur_s", 0.0) or 0.0) < 2.0:
            prev_syl = len(re.findall(r"[\u4e00-\u9fff0-9A-Za-z]", tts_normalize(str(measured_feedback.get("prev_text", "")))))
            min_syl = max(min_syl, prev_syl + 3)
            max_syl = max(max_syl, min_syl + 4)

        _banned_bridge = (
            "切出", "切换", "\u4e0d\u662f", "\u800c\u975e", "\u7ed3\u8bba\uff1a", "\u6700\u7a33",
            "\u75db\u70b9", "\u6839\u56e0", "\u515c\u5e95", "\u843d\u76d8", "\u95ed\u73af",
            "\u53e3\u5f84", "\u8bc1\u636e", "\u8bda\u5b9e", "\u8fb9\u754c",
            "好问题", "这个问题很好", "问得很好", "问到了核心", "非常好的问题",
        )
        _spoiler_re = re.compile(
            r"(?:定向(?:已经|发生)?(?:了)?(?:反转|翻转)|保持定向|依然可逆|变为奇异|"
            r"面积(?:放大|缩小|增大|减小)(?:到|至|了)?\s*\d|"
            r"(?:最终|最后)?(?:会|将|已经|仍)(?:稳定|发散|归零|激活|不激活)|"
            r"(?:等于|结果为|变为|算得|算出)\s*-?\d+(?:\.\d+)?)"
        )
        q_nums = set(re.findall(r"-?\d+(?:\.\d+)?", str(question or "")))
        a_nums = set(re.findall(r"-?\d+(?:\.\d+)?", str(answer_preview_text or "")))

        def _hygiene_check(txt: str) -> list[str]:
            issues: list[str] = []
            c_txt = re.sub(r"\s+", "", txt)
            tts_txt = tts_normalize(txt)
            syl_len = len(re.findall(r"[\u4e00-\u9fff0-9A-Za-z]", tts_txt))
            if syl_len < min_syl:
                issues.append(f"too_short_syllables:{syl_len}<{min_syl}")
            if syl_len > max_syl:
                issues.append(f"too_long_syllables:{syl_len}>{max_syl}")
            for bw in _banned_bridge:
                if bw in c_txt:
                    issues.append(f"banned_phrase:{bw}")
            if re.match(r"^(?:好[，,。!！]|行[，,。!！]|嗯[，,。!！])", c_txt):
                issues.append("filler_opener")
            dups = _find_duplicate_zh_phrases(txt)
            if dups:
                issues.append(f"duplicate_phrase:{','.join(dups)}")
            if _spoiler_re.search(txt):
                issues.append("premature_answer_spoiler")
            leaked_n = [n for n in re.findall(r"-?\d+(?:\.\d+)?", txt) if (n in a_nums) and (n not in q_nums)]
            if leaked_n:
                issues.append(f"leaked_answer_numbers:{','.join(leaked_n)}")
            tts_ok, tts_errs = audit_tts_pronunciation_risks(tts_txt, subtitle_text=txt, domain=domain)
            if not tts_ok:
                issues.extend([f"tts_risk:{e}" for e in tts_errs])
            if re.search(r"\{\{|eval\.|sample_[ab]|theta_after|delta_theta|`|#", txt, flags=re.IGNORECASE):
                issues.append("internal_token_leak")
            return issues

        # Crisp deterministic fallback sized strictly to [min_syl, max_syl] (no filler, no spoilers!)
        if has_param_change:
            offline_cands = [
                "我们把新参数代入公式看看变化。",
                "接下来代入改动后的参数观察变化。",
                "我们代入这组参数看图像变化。",
                "现在把新参数代入公式演算。",
                "我们代入看看变化。",
            ]
        else:
            offline_cands = [
                "我们结合本页公式逐步拆解这个问题。",
                "下面结合原页公式看其中原因。",
                "我们从本页公式出发逐步分析。",
                "我们结合公式看看原因。",
            ]
        final_text = offline_cands[0]
        for oc in offline_cands:
            oc_clean = strip_markdown_and_internal_tokens(clean_zh_text(oc))
            if not _hygiene_check(oc_clean):
                final_text = oc_clean
                break
        else:
            # Pick candidate closest to target midpoint syllable count
            mid_syl = 0.5 * (min_syl + max_syl)
            final_text = min(
                (strip_markdown_and_internal_tokens(clean_zh_text(c)) for c in offline_cands),
                key=lambda s: abs(len(re.findall(r"[\u4e00-\u9fff0-9A-Za-z]", tts_normalize(s))) - mid_syl),
            )
        accepted = (len(_hygiene_check(final_text)) == 0)

        if self.llm is not None and self.llm.enabled:
            sys_draft = (
                f"你是 PedagogyLecturerAgent（高校主讲教师，风格：{lecturer_persona_zh}）。\n"
                f"现在学生刚提完问题，你需要说一句极简自然的课堂承接语（仅 1 句短句，转语音后严格控制在 {min_syl} 至 {max_syl} 个音节，实测约 {eff_target_s:.1f} 秒，必须落在 2.0 至 4.0 秒内），"
                "引出即将展示的新板书或动画演示。\n"
                "严格要求：\n"
                "1) 紧扣学生提问中的核心对象，不写“好问题/这个问题很好/好，”等空话，不重复字词；\n"
                "2) 严禁提前说出结论或最终计算数值（如定向反转、面积放大、稳定、发散、归零等均留在板书公布）；\n"
                "3) 避免长小数、英文下标或难读符号（注意 Δt 等符号转语音后会展开为“德尔塔t”占4个音节，易超音节上限），用简洁自然的中文；\n"
                '4) 严格只输出单个 JSON 对象：{"bridge_text": "一句自然中文短承接语", "focus_cue": "本句承接的关键词"}。'
            )
            sys_inspect = (
                "你是 PedagogyLecturerAgent 的自检审核环节，请严格检查拟播出的教师承接语是否合格：\n"
                "检查标准：\n"
                "1) addresses_question：紧扣学生提问且无“好问题”类套话或重复词；\n"
                f"2) duration_ok：语音音节数严格在 {min_syl} 至 {max_syl} 之间，实测时长约 2.0 至 4.0 秒；\n"
                "3) no_numeric_spoiler：未提前泄露最终计算答案、定性判断或新数字；\n"
                "4) tone_clean：语气专业自然、无禁用词、无代码变量名与感叹号。\n"
                '严格只输出单个 JSON 对象：{"passed": true|false, "issues": ["问题列表"], "suggestion": "修改建议"}。'
            )

            feedback_hint = ""
            if isinstance(measured_feedback, dict) and measured_feedback.get("measured_dur_s"):
                feedback_hint = (
                    f"上一版承接语“{measured_feedback.get('prev_text', '')}”实测音频时长为 {float(measured_feedback['measured_dur_s']):.2f} 秒，"
                    f"未落在 2.0–4.0 秒目标区间（目标约 {eff_target_s:.1f} 秒）；请严格控制为 {min_syl} 至 {max_syl} 个语音音节。"
                )
            accepted = False
            last_err = ""
            for att in range(5):
                try:
                    usr_draft = (
                        f"课程：{course_title}\n"
                        f"当前页：{slide_title}\n"
                        f"学生提问：{question}\n"
                        f"教学行为：{teaching_action}（承接类型：{bridge_style}，目标时长约 {eff_target_s:.1f} 秒，允许 2.0–4.0 秒）\n"
                        f"是否有参数变化：{has_param_change}（摘要：{delta_summary or '无'}）\n"
                        f"后续板书将讲解的主题参考：{answer_preview_text[:80]}\n"
                        + (f"修改要求：{feedback_hint}\n" if feedback_hint else "")
                        + "请输出严格 JSON。"
                    )
                    raw_d, u_d = self.llm.chat(sys_draft, usr_draft, temperature=0.2, max_tokens=260)
                    prompt_t += u_d.prompt_tokens
                    comp_t += u_d.completion_tokens
                    wall_s = round(wall_s + u_d.wall_time_s, 4)
                    llm_calls += 1
                    js_d = extract_json_object(raw_d)
                    cand = strip_markdown_and_internal_tokens(clean_zh_text(str(js_d.get("bridge_text") or "")))
                    cand = cand.replace("！", "。").replace("!", "。")
                    hyg = _hygiene_check(cand)

                    usr_ins = (
                        f"学生提问：{question}\n"
                        f"当前页：{slide_title}\n"
                        f"拟播出教师承接语：{cand}\n"
                        f"后续正式板书开头参考：{answer_preview_text[:90]}\n"
                        "请按 4 条标准逐项审查并输出严格 JSON。"
                    )
                    raw_i, u_i = self.llm.chat(sys_inspect, usr_ins, temperature=0.05, max_tokens=260)
                    prompt_t += u_i.prompt_tokens
                    comp_t += u_i.completion_tokens
                    wall_s = round(wall_s + u_i.wall_time_s, 4)
                    llm_calls += 1
                    js_i = extract_json_object(raw_i)
                    llm_pass = bool(js_i.get("passed", False))
                    llm_issues = [str(x) for x in (js_i.get("issues") or []) if str(x).strip()]
                    all_issues = hyg + llm_issues
                    ok_now = bool(cand) and (len(hyg) == 0) and llm_pass
                    inspection_log.append(
                        {
                            "attempt": att + 1,
                            "candidate_text": cand,
                            "tts_syllables": len(re.findall(r"[\u4e00-\u9fff0-9A-Za-z]", tts_normalize(cand))),
                            "hygiene_issues": hyg,
                            "agent_passed": llm_pass,
                            "agent_issues": llm_issues,
                            "suggestion": str(js_i.get("suggestion") or "")[:120],
                            "accepted": ok_now,
                        }
                    )
                    if ok_now:
                        final_text = cand
                        accepted = True
                        break
                    feedback_hint = "; ".join(all_issues[:4]) + (f"；建议：{js_i.get('suggestion', '')}" if js_i.get("suggestion") else "")
                    last_err = feedback_hint
                except Exception as exc:
                    last_err = f"{type(exc).__name__}: {exc}"
                    inspection_log.append({"attempt": att + 1, "error": last_err, "accepted": False})
            if not accepted:
                clean_cands = [x["candidate_text"] for x in inspection_log if x.get("candidate_text") and not x.get("hygiene_issues")]
                if clean_cands:
                    final_text = clean_cands[-1]
                    accepted = True
                elif strict_live_llm:
                    raise RuntimeError(f"PedagogyLecturerAgent question bridge inspection failed after 3 attempts: {last_err}")

        return {
            "bridge_text": final_text,
            "tts_text": tts_normalize(final_text),
            "tts_syllables": len(re.findall(r"[\u4e00-\u9fff0-9A-Za-z]", tts_normalize(final_text))),
            "allowed_syllable_range": [min_syl, max_syl],
            "passed": accepted,
            "hygiene_issues": _hygiene_check(final_text),
            "decision_source": "agent_llm_draft_and_inspect" if (self.llm is not None and self.llm.enabled) else "offline_fallback",
            "inspection_log": inspection_log,
            "prompt_tokens": prompt_t,
            "completion_tokens": comp_t,
            "llm_calls": llm_calls,
            "wall_time_s": wall_s,
        }
