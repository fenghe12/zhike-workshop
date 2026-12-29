"""GestureEmbodimentAgent: fixed studio spatial mapping and anti-stiffness action grammar."""
from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field
from typing import Any

from smartcourse.agents.base import BaseAgent, LLMClient, extract_json_object
from smartcourse.agents.prompts import SYS_GESTURE_EMBODIMENT
from smartcourse.runtime.embodiment_guard import enforce_vidu_physical_constraints

MAX_SINGLE_POSE_S = 4.6

def _zone_descriptions_for(screen_side: str = "viewer_left", lecturer_gender: str = "female") -> dict[str, str]:
    poss = "his" if str(lecturer_gender).lower() == "male" else "her"
    if str(screen_side).lower() == "viewer_right":
        hand_dir = f"{poss} left open hand upward toward {poss} left (viewer's right)"
        palm_dir = f"{poss} left open palm at chest height toward {poss} left (viewer's right)"
        low_dir = f"{poss} left open palm smoothly toward {poss} left (viewer's right)"
    else:
        hand_dir = f"{poss} right open hand upward toward {poss} right (viewer's left)"
        palm_dir = f"{poss} right open palm at chest height toward {poss} right (viewer's left)"
        low_dir = f"{poss} right open palm smoothly toward {poss} right (viewer's left)"
    return {
        "upper_screen": f"maintains steady, warm eye contact directly with the camera while smoothly raising {hand_dir} to indicate the upper area of the screen near cell {{cell}}",
        "mid_screen": f"maintains steady, warm eye contact directly with the camera while smoothly extending {palm_dir} to present the screen content near cell {{cell}}",
        "lower_screen": f"maintains steady, warm eye contact directly with the camera while angling {low_dir} to highlight the lower screen area near cell {{cell}}",
        "camera": "stands warmly facing the camera directly with steady, focused eye contact, balanced posture, and relaxed shoulders",
    }


def map_focus_cell_to_zone(focus_cell: str, role: str = "turn_reply", screen_side: str = "viewer_left") -> str:
    cell = str(focus_cell or "C3").strip().upper()
    if role == "opening" and cell not in ("A1", "A2", "B1"):
        return "camera"
    if len(cell) >= 2 and cell[0] in "ABCDEF":
        row = cell[0]
        if row in ("A", "B"):
            return "upper_screen"
        if row in ("C", "D"):
            return "mid_screen"
        return "lower_screen"
    return "mid_screen"


@dataclass
class GestureClip:
    seg_id: str
    focus_cell: str
    gaze_target: str
    total_dur_s: float
    action_phrases: list[dict[str, Any]] = field(default_factory=list)
    prompt_tokens: int = 0
    completion_tokens: int = 0
    wall_time_s: float = 0.0
    fallback_used: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _enforce_grammar(
    phrases: list[dict[str, Any]],
    target_dur_s: float,
    zone_phrase: str,
    *,
    screen_side: str = "viewer_left",
    lecturer_gender: str = "female",
) -> list[dict[str, Any]]:
    """Delegate strictly to the deterministic Vidu physical control guard."""
    rep = enforce_vidu_physical_constraints(
        phrases,
        total_dur_s=target_dur_s,
        default_zone_phrase=zone_phrase,
        screen_side=screen_side,
        lecturer_gender=lecturer_gender,
    )
    return rep.sanitized_phrases


def _build_default_phrases(
    seg_id: str,
    role: str,
    focus_cell: str,
    zone: str,
    target_dur_s: float,
    *,
    screen_side: str = "viewer_left",
    lecturer_gender: str = "female",
) -> list[dict[str, Any]]:
    zmap = _zone_descriptions_for(screen_side=screen_side, lecturer_gender=lecturer_gender)
    zone_desc = zmap[zone].format(cell=focus_cell)
    is_male = str(lecturer_gender).lower() == "male"
    subj = "The male professor" if is_male else "The female lecturer"
    pron = "He" if is_male else "She"
    poss = "his" if is_male else "her"
    is_right_screen = str(screen_side).lower() == "viewer_right"
    lead_hand = f"{poss} left open hand" if is_right_screen else f"{poss} right open hand"
    screen_palm = f"{poss} left open palm outward toward {poss} left (viewer's right)" if is_right_screen else f"{poss} right open palm outward toward {poss} right (viewer's left)"

    n_slots = max(3 if role == "opening" else 2, min(4, int(math.ceil(target_dur_s / 3.8))))
    styles_cycle = [5, 3, 2, 0]
    phrases: list[dict[str, Any]] = []
    for i in range(n_slots):
        d = round(target_dur_s / float(n_slots), 2)
        if i == 0:
            if role == "opening":
                pr = f"{subj} stands warmly facing the camera with steady, focused eye contact, gives a gentle smile and lifts {lead_hand} lightly at chest height to welcome students to class while speaking clearly."
            else:
                pr = f"{subj} {zone_desc}, speaking calmly and clearly."
        elif i == 1 and role == "opening":
            pr = f"Maintaining steady, warm eye contact directly with the camera, {pron.lower()} smoothly extends {screen_palm} toward the large lecture screen as the presentation slides turn on and illuminate."
        elif i == n_slots - 1:
            pr = f"{pron} keeps calm, steady eye contact directly with the camera, nods gently to finish the sentence, and smoothly lowers both arms down to {poss} sides with a relaxed smile."
        else:
            pr = f"{pron} keeps steady, natural eye contact directly with the camera while making a calm, measured explanatory gesture with both open hands at waist-to-chest height."
        phrases.append({"dur_s": d, "style": styles_cycle[i % len(styles_cycle)], "prompt": pr})
    return _enforce_grammar(phrases, target_dur_s, zone_desc, screen_side=screen_side, lecturer_gender=lecturer_gender)


class GestureEmbodimentAgent(BaseAgent):
    name = "GestureEmbodimentAgent"
    system_prompt = SYS_GESTURE_EMBODIMENT

    def __init__(self, llm: LLMClient | None = None) -> None:
        super().__init__(llm=llm)

    def choreograph(
        self,
        seg_id: str,
        focus_cell: str,
        target_dur_s: float,
        role: str = "turn_reply",
        *,
        strict_live_llm: bool = False,
        lecturer_gender: str = "female",
        lecturer_side: str = "viewer_right",
        screen_side: str = "viewer_left",
    ) -> GestureClip:
        zone = map_focus_cell_to_zone(focus_cell, role=role, screen_side=screen_side)
        zmap = _zone_descriptions_for(screen_side=screen_side, lecturer_gender=lecturer_gender)
        zone_desc = zmap[zone].format(cell=focus_cell)
        phrases = _build_default_phrases(
            seg_id,
            role,
            focus_cell,
            zone,
            target_dur_s,
            screen_side=screen_side,
            lecturer_gender=lecturer_gender,
        )
        prompt_t, comp_t, wall_s = 0, 0, 0.0
        fb = False

        if self.llm is not None and self.llm.enabled:
            is_male = str(lecturer_gender).lower() == "male"
            is_right_screen = str(screen_side).lower() == "viewer_right"
            person_zh = "男教授（英文请用 The male professor / he / his）" if is_male else "女讲师（英文请用 The female lecturer / she / her）"
            layout_zh = (
                "演播厅空间方位：讲师站在画面左侧（viewer's left），教学大屏位于画面右侧（讲师左手边，viewer's right）。引导大屏请用左手展开掌心朝向自己左手边（viewer's right）。"
                if is_right_screen
                else "演播厅空间方位：讲师站在画面右侧（viewer's right），教学大屏位于画面左侧（讲师右手边，viewer's left）。引导大屏请用右手展开掌心朝向自己右手边（viewer's left）。"
            )
            hand_zh = "左手" if is_right_screen else "右手"
            dir_zh = "左手边（观众右侧）" if is_right_screen else "右手边（观众左侧）"
            opening_hint = (
                f"本次为开场片段（opening）：请仅输出 3 至 4 段舒缓动作短语。全程保持眼神平稳正视镜头，严禁左右转头或来回移眼。"
                f"第 1 段微笑问候并轻抬{hand_zh}；第 2 段保持正视镜头，{hand_zh}掌心平稳向{dir_zh}大屏展开，配合大屏开启课件；结尾平稳放下双臂。\n"
                if role == "opening"
                else f"请仅输出 3 至 4 段舒缓动作短语。全程保持眼神平稳正视镜头，严禁左右转头或视线反复来回移动，主要用{hand_zh}自然手势配合讲解，结尾平稳放下双臂。\n"
            )
            usr = (
                f"片段 ID：{seg_id}\n"
                f"人物身份：{person_zh}\n"
                f"{layout_zh}\n"
                f"角色：{role}\n"
                f"大屏关注网格 focus_cell：{focus_cell}（对应方位：{zone}）\n"
                f"实测语音目标时长 target_dur_s：{target_dur_s:.2f}\n"
                f"{opening_hint}"
                "请输出包含 clips 的严格 JSON，确保所有 action_phrases 的 dur_s 之和等于 target_dur_s 且相邻 style 不重复。"
            )
            last_exc: Exception | None = None
            accepted = False
            for _att in range(3):
                try:
                    raw, u = self.llm.chat(self.system_prompt, usr, temperature=0.2, max_tokens=1800)
                    prompt_t += u.prompt_tokens
                    comp_t += u.completion_tokens
                    wall_s = round(wall_s + u.wall_time_s, 4)
                    js = extract_json_object(raw)
                    clips = js.get("clips") or []
                    if clips and isinstance(clips[0], dict) and clips[0].get("action_phrases"):
                        phrases = _enforce_grammar(
                            clips[0]["action_phrases"],
                            target_dur_s,
                            zone_desc,
                            screen_side=screen_side,
                            lecturer_gender=lecturer_gender,
                        )
                        accepted = True
                        break
                    last_exc = RuntimeError(f"empty clips JSON on attempt {_att + 1}")
                except Exception as exc:
                    last_exc = exc
            if not accepted:
                fb = True
                if strict_live_llm:
                    raise RuntimeError(f"GestureEmbodimentAgent strict live LLM failed after 3 attempts: {last_exc}") from last_exc

        return GestureClip(
            seg_id=seg_id,
            focus_cell=focus_cell,
            gaze_target=zone,
            total_dur_s=round(float(target_dur_s), 2),
            action_phrases=phrases,
            prompt_tokens=prompt_t,
            completion_tokens=comp_t,
            wall_time_s=wall_s,
            fallback_used=fb,
        )
