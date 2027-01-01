"""Real OpenAI-compatible LLM Client for ZhiYan Platform (backed by Qwen4-35B-A3B-Ultra on remote H20 GPU 0).

Provides:
- Grounded open-ended teacher Q&A strictly anchored to immutable Python sandbox numbers (D_t) + slide content.
- Dynamic 3-slide topic micro-course storyboard + knowledge graph + quiz generation for ANY teacher topic.
- Dynamic course-specific diagnostic quiz generation for uploaded PPTX courses.
- Persistent L3 script caching under zhiyan_platform/data/cache/l3_script.
"""
from __future__ import annotations

import json
import os
import re
from typing import Any

import httpx

from backend.gpu_scheduler import CACHE, _cache_key

LLM_BASE_URL = os.environ.get("ZHIYAN_LLM_URL", "http://127.0.0.1:18102")
LLM_MODEL = os.environ.get("ZHIYAN_LLM_MODEL", "qwen4-35b-a3b-ultra")

_CLIENT = httpx.Client(
    timeout=httpx.Timeout(connect=3.0, read=45.0, write=10.0, pool=5.0),
    limits=httpx.Limits(max_keepalive_connections=0, max_connections=16),
)


def _strip_think(text: str) -> str:
    s = re.sub(r"<think>.*?</think>", "", str(text or ""), flags=re.S).strip()
    return s


def _extract_json_obj(text: str) -> dict[str, Any] | None:
    s = _strip_think(text)
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", s, flags=re.S)
    if m:
        s = m.group(1)
    else:
        i0 = s.find("{")
        i1 = s.rfind("}")
        if i0 != -1 and i1 > i0:
            s = s[i0 : i1 + 1]
    try:
        obj = json.loads(s)
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def llm_health() -> dict[str, Any]:
    try:
        r = _CLIENT.get(f"{LLM_BASE_URL}/v1/models", timeout=2.5)
        if r.status_code == 200:
            data = r.json()
            models = [m.get("id") for m in data.get("data", []) if isinstance(m, dict)]
            return {"reachable": True, "url": LLM_BASE_URL, "models": models, "model": models[0] if models else LLM_MODEL}
    except Exception as exc:
        return {"reachable": False, "url": LLM_BASE_URL, "error": str(exc)}
    return {"reachable": False, "url": LLM_BASE_URL}


def chat_completion(
    system_prompt: str,
    user_prompt: str,
    *,
    max_tokens: int = 512,
    temperature: float = 0.25,
    timeout_s: float = 18.0,
    cache_ns: str | None = None,
) -> str | None:
    """Call live Qwen4-35B-A3B-Ultra via /v1/chat/completions with optional L3 script cache."""
    ck = _cache_key("llm_v1", cache_ns or "nocache", system_prompt[:180], user_prompt) if cache_ns else None
    if ck:
        hit = CACHE.get_json("l3_script", ck)
        if hit and isinstance(hit.get("content"), str):
            return hit["content"]

    try:
        r = _CLIENT.post(
            f"{LLM_BASE_URL}/v1/chat/completions",
            json={
                "model": LLM_MODEL,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                "max_tokens": max_tokens,
                "temperature": temperature,
            },
            timeout=timeout_s,
        )
        if r.status_code != 200:
            return None
        body = r.json()
        content = body["choices"][0]["message"]["content"]
        clean = _strip_think(content)
        if ck and clean:
            CACHE.put_json("l3_script", ck, {"content": clean, "model": LLM_MODEL})
        return clean
    except Exception:
        return None


def generate_llm_teacher_reply(
    *,
    question: str,
    course_title: str,
    slide_page: int,
    slide_context: str,
    sandbox_type: str,
    snapshot: dict[str, Any],
    depth_tier: str,
    lang: str,
    student_prediction: str | None = None,
    prereq_feedback: str | None = None,
    timeout_s: float = 10.0,
) -> tuple[str, str, bool] | None:
    """Generate a real LLM-grounded teacher answer anchored strictly to immutable sandbox numbers D_t.

    Returns (display_text, spoken_text, llm_used=True) or None if LLM is unavailable/slow.
    """
    lang_map = {"zh": "简体中文", "en": "English", "ja": "日本語"}
    target_lang = lang_map.get(lang, "简体中文")
    tier_desc = {
        "foundation": "基础档位：用生活化类比、短句和清晰步骤解释，降低理解门槛",
        "standard": "标准档位：概念准确、结合具体数值与公式说明因果关系",
        "advanced": "进阶档位：深入本质、几何/数学机理与边界条件，引导延伸思考",
    }.get(depth_tier, "标准档位")

    # Compact immutable numeric truth from sandbox D_t so the LLM never fabricates values
    if sandbox_type == "mp_neuron":
        d = snapshot.get("d", {})
        truth_str = (
            f"当前 M-P 神经元沙箱精确数值：weights w={snapshot['theta']['weights']}, threshold θ={d.get('threshold')}, "
            f"Sample A=[1,1,0] -> z_A={d.get('z_a')}, y_A={d.get('y_a')} (margin {d.get('margin_a')}); "
            f"Sample B=[0,1,0] -> z_B={d.get('z_b')}, y_B={d.get('y_b')} (margin {d.get('margin_b')}); "
            f"2D等效门={snapshot.get('gate_2d', {}).get('kind')}; Sample C=[1,0,1] -> z_C={snapshot.get('transfer_c', {}).get('z')}, y_C={snapshot.get('transfer_c', {}).get('y')}."
        )
    elif sandbox_type == "gradient_descent":
        d = snapshot.get("d", {})
        truth_str = (
            f"当前梯度下降沙箱精确数值（目标函数 L(w)=w^2, g(w)=2w）：学习率 η={d.get('learning_rate')}, "
            f"初值 w0={d.get('w0')}, 步数={d.get('steps')}, 收缩因子 |1-2η|={d.get('contraction_factor')}, "
            f"终值 w_T={d.get('w_final')}, 终损失 L(w_T)={d.get('loss_final')}, 行为判定={d.get('regime_zh')}."
        )
    elif sandbox_type == "activation_fn":
        d = snapshot.get("d", {})
        truth_str = (
            f"当前激活函数沙箱精确数值：输入 z={d.get('z')}, LeakyReLU负斜率 α={d.get('alpha')}; "
            f"Sigmoid(z)={d.get('sigmoid')}, Sigmoid'(z)={d.get('sigmoid_grad')}; "
            f"ReLU(z)={d.get('relu')}, ReLU'(z)={d.get('relu_grad')}; "
            f"LeakyReLU(z)={d.get('leaky_relu')}, LeakyReLU'(z)={d.get('leaky_relu_grad')}."
        )
    else:  # generic_concept
        truth_str = (
            f"当前为通用学科概念课程《{course_title}》第 {slide_page} 页（非 M-P 滑块课程），"
            f"请严格结合本页课件内容与数学机理直接回答学生问题，不要引用其他无关课程的参数。"
        )

    sys_p = (
        f"你是哈尔滨工业大学《{course_title}》的主讲副教授，正在实时交互答疑舞台回答学生打断提问。\n"
        f"必须严格遵守以下规则：\n"
        f"1. 必须使用 {target_lang} 回答，直接针对学生的真实问题作答，不要答非所问，不要复读无关数值。\n"
        f"2. 如果涉及数值或公式结果，必须严格引用下方【程序沙箱精确值】，绝对不可编造或改写数字。\n"
        f"3. 遵循教学档位：{tier_desc}。\n"
        f"4. 严格按两行格式输出，不要使用 Markdown 代码块或 JSON：\n"
        f"DISPLAY: 屏幕展示解答（70-150字，条理清晰，公式准确）\n"
        f"SPOKEN: 语音朗读口语版（40-85字，自然流畅，适合直接朗读）\n"
    )
    extra = ""
    if student_prediction:
        extra += f"\n学生刚才提交的预测：{student_prediction}（请先简短核对预测对错，再解答）。"
    if prereq_feedback:
        extra += f"\n先修前置概念回溯情况：{prereq_feedback}。"

    user_p = (
        f"当前课程：{course_title}（第 {slide_page} 页）\n"
        f"当前页课件要点：{slide_context[:350]}\n"
        f"【程序沙箱精确值】：{truth_str}{extra}\n"
        f"学生提问：{question}\n"
        f"请严格按 DISPLAY: 与 SPOKEN: 两行输出："
    )

    raw = chat_completion(
        sys_p, user_p,
        max_tokens=560,
        temperature=0.2,
        timeout_s=timeout_s,
        cache_ns=f"qa_v2_{sandbox_type}_{lang}_{depth_tier}",
    )
    if not raw:
        return None
    m_disp = re.search(r"DISPLAY\s*[:：]\s*(.+?)(?=\n\s*SPOKEN\s*[:：]|\Z)", raw, flags=re.S | re.I)
    m_spok = re.search(r"SPOKEN\s*[:：]\s*(.+)", raw, flags=re.S | re.I)
    if m_disp:
        disp = re.sub(r"\s+", " ", m_disp.group(1)).strip()
        spok = re.sub(r"\s+", " ", m_spok.group(1)).strip() if m_spok else disp[:110]
        if len(disp) >= 12:
            return disp, spok, True
    obj = _extract_json_obj(raw)
    if obj and obj.get("display_text"):
        disp = str(obj["display_text"]).strip()
        spok = str(obj.get("spoken_text") or disp[:110]).strip()
        return disp, spok, True
    clean = re.sub(r"```[a-z]*|```", "", raw).strip()
    if len(clean) >= 20 and not clean.startswith("{"):
        return clean[:320], clean[:120], True
    return None


def generate_llm_topic_storyboard(topic: str, cid: str, instructor: str = "苏统华") -> dict[str, Any] | None:
    """Use live Qwen4-35B-A3B-Ultra to author a rich, domain-accurate 3-slide storyboard for ANY teacher topic."""
    sys_p = (
        "你是高校计算机与人工智能课程微课导演。请根据教师输入的专题名称，生成结构化的 3 页演播厅微课分镜 JSON。\n"
        "要求：\n"
        "1. 内容必须具备真实学科深度：包含该专题真正的数学定义、核心公式、具体对比指标或典型算例，严禁空洞套话。\n"
        "2. 严格返回单个 JSON 对象，格式如下：\n"
        "{\n"
        '  "headline": "不超过22字的专题主标题",\n'
        '  "subhead": "核心概念 · 数学公式 · 应用辨析",\n'
        '  "tagline": "一句28字以内的主旨导语",\n'
        '  "chips": [{"title":"6字内","desc":"18字内"}, {"title":"...","desc":"..."}, {"title":"...","desc":"..."}],\n'
        '  "intro_narration": "45-70字开场教师讲稿",\n'
        '  "intro_subtitle": "28字内字幕",\n'
        '  "s2_section": "6字内标签",\n'
        '  "s2_headline": "20字内对比/机理标题",\n'
        '  "s2_columns": [\n'
        '    {"badge":"6字内","title":"核心公式或对象1(24字内)","metric":"关键量化性质(18字内)","items":["要点1(26字内)","要点2(26字内)","要点3(26字内)"]},\n'
        '    {"badge":"6字内","title":"核心公式或对象2(24字内)","metric":"关键量化性质(18字内)","items":["要点1(26字内)","要点2(26字内)","要点3(26字内)"]}\n'
        '  ],\n'
        '  "s2_narration": "55-85字第二页教师讲稿",\n'
        '  "s2_subtitle": "32字内字幕",\n'
        '  "s3_section": "6字内标签",\n'
        '  "s3_headline": "20字内方法步骤标题",\n'
        '  "s3_steps": [\n'
        '    {"node":"5字内","sub":"English","caption":"22字内具体操作"},\n'
        '    {"node":"5字内","sub":"English","caption":"22字内具体操作"},\n'
        '    {"node":"5字内","sub":"English","caption":"22字内具体操作"}\n'
        '  ],\n'
        '  "s3_takeaway": "38字内核心总结口诀",\n'
        '  "s3_narration": "50-75字第三页教师讲稿",\n'
        '  "s3_subtitle": "32字内字幕",\n'
        '  "kg_nodes": [\n'
        '    {"id":"c1","name":"12字内前置概念","summary":"28字内摘要"},\n'
        '    {"id":"c2","name":"12字内核心机理","summary":"28字内摘要"},\n'
        '    {"id":"c3","name":"12字内实战应用","summary":"28字内摘要"}\n'
        '  ],\n'
        '  "quiz": {\n'
        '    "question": "一道贴合该专题的具体随堂选择题",\n'
        '    "options": ["正确答案", "概念混淆干扰项", "定义遗忘干扰项", "步骤误算干扰项"],\n'
        '    "ground_truth": "正确答案",\n'
        '    "explanation": "40字内解析"\n'
        '  }\n'
        "}\n"
    )
    raw = chat_completion(
        sys_p,
        f"教师输入的专题主题：{topic}\n请严格按上述 JSON 结构生成真实专业微课分镜（JSON 字符串内部请勿使用未转义的英文双引号，中文引号请用「」或“”）：",
        max_tokens=2200,
        temperature=0.25,
        timeout_s=45.0,
        cache_ns="topic_sb_v3",
    )
    if not raw:
        return None
    obj = _extract_json_obj(raw)
    if not obj or not obj.get("s2_columns") or not obj.get("s3_steps"):
        return None

    cols = obj.get("s2_columns", [])[:2]
    steps = obj.get("s3_steps", [])[:3]
    chips = obj.get("chips", [])[:3]
    if len(cols) < 2 or len(steps) < 3:
        return None

    kg_raw = obj.get("kg_nodes", [])[:3]
    kg_nodes = []
    kg_edges = []
    for i, n in enumerate(kg_raw or [{"name": f"{topic[:10]}基础", "summary": obj.get("tagline", "")}], 1):
        nid = f"{cid}_c{i}"
        kg_nodes.append({
            "id": nid,
            "name": str(n.get("name", f"概念{i}"))[:16],
            "slide_pages": [min(i, 3)],
            "summary": str(n.get("summary", ""))[:50],
        })
        if i > 1:
            kg_edges.append({"from": f"{cid}_c{i-1}", "to": nid})

    c1_id = kg_nodes[0]["id"]
    c2_id = kg_nodes[min(1, len(kg_nodes) - 1)]["id"]
    c3_id = kg_nodes[-1]["id"]

    slides = [
        {
            "page": 1,
            "concept_id": c1_id,
            "section": "专题导学",
            "template": "hero_cover",
            "teacher_host": True,
            "kicker": "HARBIN INSTITUTE OF TECHNOLOGY · Qwen4 智能编排专题微课",
            "headline": str(obj.get("headline", topic))[:28],
            "subhead": str(obj.get("subhead", "核心定义 · 数学推演 · 实战应用"))[:46],
            "tagline": str(obj.get("tagline", ""))[:46],
            "chips": [{"title": str(c.get("title", ""))[:12], "desc": str(c.get("desc", ""))[:26]} for c in chips],
            "beats": [
                {
                    "narration": str(obj.get("intro_narration", f"同学们好，本节专题微课聚焦{topic}。"))[:140],
                    "subtitle": str(obj.get("intro_subtitle", f"专题微课：{topic}"))[:40],
                }
            ],
        },
        {
            "page": 2,
            "concept_id": c2_id,
            "section": str(obj.get("s2_section", "核心对比"))[:8],
            "template": "comparison_matrix",
            "headline": str(obj.get("s2_headline", f"{topic}核心机理对比"))[:28],
            "subhead": "MATHEMATICAL DEFINITION · PROPERTIES · CONTRAST",
            "columns": [
                {
                    "badge": str(col.get("badge", "维度"))[:10],
                    "title": str(col.get("title", ""))[:44],
                    "metric": str(col.get("metric", ""))[:32],
                    "items": [str(it)[:36] for it in col.get("items", [])[:3]],
                }
                for col in cols
            ],
            "beats": [
                {
                    "narration": str(obj.get("s2_narration", ""))[:150],
                    "subtitle": str(obj.get("s2_subtitle", ""))[:42],
                }
            ],
        },
        {
            "page": 3,
            "concept_id": c3_id,
            "section": str(obj.get("s3_section", "应用步骤"))[:8],
            "template": "flow_pipeline",
            "headline": str(obj.get("s3_headline", f"{topic}三步实战流程"))[:28],
            "subhead": "THREE-STEP PRACTICAL WORKFLOW",
            "steps": [
                {
                    "node": str(st.get("node", ""))[:8],
                    "sub": str(st.get("sub", ""))[:16],
                    "caption": str(st.get("caption", ""))[:30],
                }
                for st in steps
            ],
            "takeaway": str(obj.get("s3_takeaway", ""))[:48],
            "beats": [
                {
                    "narration": str(obj.get("s3_narration", ""))[:150],
                    "subtitle": str(obj.get("s3_subtitle", ""))[:42],
                }
            ],
        },
    ]

    return {
        "course_slug": cid,
        "course_id": cid,
        "course_tag": "专题微课",
        "course_code": "HIT · TOPIC",
        "theme_id": "tech_cyan",
        "title": f"专题微课：{topic}",
        "instructor": instructor,
        "school": "哈尔滨工业大学 · 计算学部",
        "llm_generated": True,
        "llm_model": LLM_MODEL,
        "topic_quiz": obj.get("quiz"),
        "knowledge_graph": {"nodes": kg_nodes, "edges": kg_edges},
        "slides": slides,
    }


def generate_llm_course_quiz(
    *,
    course_title: str,
    slide_context: str,
    question_context: str,
    concept_id: str,
    lang: str = "zh",
) -> dict[str, Any] | None:
    """Generate a course-grounded 4-option diagnostic quiz for any non-MP course via Qwen4."""
    lang_str = {"zh": "简体中文", "en": "English", "ja": "日本語"}.get(lang, "简体中文")
    sys_p = (
        f"你是高校《{course_title}》课程助教，请用 {lang_str} 出一道紧扣当前页与学生提问的 4 选 1 随堂诊断题。\n"
        '仅输出 JSON：{"question":"题目","options":["正确项","概念混淆项","定义遗忘项","推导失误项"],"ground_truth":"正确项"}'
    )
    raw = chat_completion(
        sys_p,
        f"课件上下文：{slide_context[:300]}\n学生刚问的问题：{question_context[:180]}\n请输出 JSON：",
        max_tokens=320,
        temperature=0.2,
        timeout_s=12.0,
        cache_ns=f"quiz_{concept_id}_{lang}",
    )
    obj = _extract_json_obj(raw or "")
    if not obj or not obj.get("question") or not isinstance(obj.get("options"), list) or len(obj["options"]) < 4:
        return None
    opts = [str(o).strip() for o in obj["options"][:4]]
    gt = str(obj.get("ground_truth", opts[0])).strip()
    if gt not in opts:
        gt = opts[0]
    wrong_opts = [o for o in opts if o != gt]
    err_map = {}
    for w_opt, et in zip(wrong_opts, ("conceptual_gap", "recall_failure", "procedural_error")):
        err_map[w_opt] = et
    return {
        "category": "concept",
        "concept_id": concept_id,
        "question": str(obj["question"]).strip(),
        "options": opts,
        "ground_truth": gt,
        "option_error_map": err_map,
        "numeric_refs": [],
    }
