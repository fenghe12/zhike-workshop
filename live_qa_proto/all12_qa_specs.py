#!/usr/bin/env python3
"""12-Course (10 Uniform Cinematic Mid-Thigh + 2 Option-B Historical) Live-Danmaku Interactive Q&A Specs.

43 deeply course-grounded Q&A episodes total (3-4 per course), every single one rendered purely via
the universal 6-template `dynamic_ppt_engine.py` (zero per-question hardcoded rendering branches!).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path("/Users/Apple/Documents/New project/zhike-mooc-manim-20261125")
PROTO_RUNS = ROOT / "smartcourse_film_proto" / "runs"
VIDU_FINAL = ROOT / "smartcourse_film_proto" / "videos_vidu_final"

STUDENTS = {
    "siyu": {"name": "陈思语", "gender": "female", "voice_key": "student_female", "tag": "计算机系 · 在线提问", "accent": "#EC4899", "avatar_bg": "#1E1B4B", "shirt": "#3B82F6", "hair": "#1E293B", "glasses": False},
    "linchuan": {"name": "林川", "gender": "male", "voice_key": "student_male", "tag": "软件工程 · 在线提问", "accent": "#38BDF8", "avatar_bg": "#0F2942", "shirt": "#0EA5E9", "hair": "#0F172A", "glasses": True},
    "mingyuan": {"name": "周明远", "gender": "male", "voice_key": "student_male", "tag": "人工智能 · 在线提问", "accent": "#F59E0B", "avatar_bg": "#2B1E10", "shirt": "#D97706", "hair": "#1C1917", "glasses": False},
    "wanning": {"name": "苏婉宁", "gender": "female", "voice_key": "student_female", "tag": "数据科学 · 在线提问", "accent": "#A78BFA", "avatar_bg": "#23143F", "shirt": "#8B5CF6", "hair": "#271A38", "glasses": True},
    "haoran": {"name": "陆浩然", "gender": "male", "voice_key": "student_male", "tag": "物理天文 · 在线提问", "accent": "#34D399", "avatar_bg": "#0A2B26", "shirt": "#10B981", "hair": "#111827", "glasses": False},
    "zhiyan": {"name": "许知妍", "gender": "female", "voice_key": "student_female", "tag": "生命科学 · 在线提问", "accent": "#F472B6", "avatar_bg": "#2D1226", "shirt": "#EC4899", "hair": "#1F1624", "glasses": False},
}


def resolve_slide_cut_time(run_slug: str, page_num: int) -> float:
    """Resolve exact video timestamp (intro_dur_s + slide['end_s']) from out_vidu/render_timeline.json."""
    tl_p = PROTO_RUNS / run_slug / "out_vidu" / "render_timeline.json"
    tl = json.loads(tl_p.read_text(encoding="utf-8"))
    intro_s = float(tl.get("intro_dur_s", 3.2))
    for sl in tl.get("slides", []):
        if int(sl["page"]) == int(page_num):
            return round(intro_s + float(sl["end_s"]), 3)
    # Fallback to nearest page
    slides = tl.get("slides", [])
    best = min(slides, key=lambda s: abs(int(s["page"]) - int(page_num)))
    return round(intro_s + float(best["end_s"]), 3)


def _slide_png(run_slug: str, page: int) -> str:
    p = PROTO_RUNS / run_slug / "slide_pngs" / f"page-{page}.png"
    if p.is_file():
        return str(p)
    # Try zero-padded pdftoppm naming (page-01.png / page-001.png)
    for fmt in (f"page-{page:02d}.png", f"page-{page:03d}.png"):
        cand = PROTO_RUNS / run_slug / "slide_pngs" / fmt
        if cand.is_file():
            return str(cand)
    return ""


def _ep(
    qid: str,
    badge: str,
    student_key: str,
    insert_after_page: int,
    insert_time_s: float | None,
    question_text: str,
    opening_text: str,
    opening_gesture: str,
    closing_text: str,
    closing_gesture: str,
    topic_title: str,
    beat0: tuple[str, str, str],  # (narration, subtitle, highlight_text)
    beat1: tuple[str, str, str],
    takeaway_title: str,
    takeaway_bullets: list[str],
    board_spec: dict[str, Any],
) -> dict[str, Any]:
    return {
        "id": qid,
        "badge": badge,
        "student": STUDENTS[student_key],
        "insert_after_page": insert_after_page,
        "insert_time_s": insert_time_s,
        "question_text": question_text,
        "opening_text": opening_text,
        "opening_gesture": opening_gesture,
        "closing_text": closing_text,
        "closing_gesture": closing_gesture,
        "topic_title": topic_title,
        "answer_beats": [
            {"narration": beat0[0], "subtitle": beat0[1], "highlight_text": beat0[2]},
            {"narration": beat1[0], "subtitle": beat1[1], "highlight_text": beat1[2]},
        ],
        "takeaway_title": takeaway_title,
        "takeaway_bullets": takeaway_bullets,
        "board_spec": board_spec,
    }


COURSES: list[dict[str, Any]] = [
    # =========================================================================
    # 01_stanax: Stanford CS 106AX Interactive Graphics (4 Q&As)
    # =========================================================================
    {
        "slug": "01_stanax",
        "group": "uniform_10",
        "course_tag": "交互图形",
        "course_code": "CS 106AX",
        "theme_id": "tech_cyan",
        "total_slides": 13,
        "base_video": str(VIDU_FINAL / "01_stanax_tech_vidu_1080p24.mp4"),
        "run_slug": "01_stanax",
        "episodes": [
            _ep(
                "c01_q1", "P3+ · 实时答疑 #1", "siyu", 3, None,
                "老师，事件驱动和传统顺序执行到底差在哪？如果没人点鼠标，程序会卡死吗？",
                "思语这个问题问得特别好，正好戳中初学者最容易混淆的核心！我们马上把两种执行模型并排拆开来看。", "S5",
                "理解了事件休眠与回调唤醒，就不会再担心窗口卡死。我们回到刚才的课程，继续看一等函数特性。", "S10",
                "事件驱动 vs 顺序轮询：无点击时程序会卡死吗？",
                ("传统顺序程序如果不靠事件，就只能写死循环不断查询鼠标，既浪费全部处理器算力，又容易让界面彻底卡死。",
                 "传统轮询空转：CPU 持续占满 100%，界面响应极易卡顿假死",
                 "while (true) 轮询空转 · CPU 100%"),
                ("而事件驱动模型在没人点击时会交回控制权进入休眠，算力占用几乎为零；一旦鼠标点击，系统立刻打包事件并唤醒对应的回调函数。",
                 "事件驱动休眠：无操作时 CPU 仅 0.2%，点击即刻触发对应回调",
                 "空闲休眠 0.2% → 点击即刻唤醒回调"),
                "答疑小结 · 为什么事件驱动不会卡死",
                ["无交互时程序主动休眠交回处理器，避免死循环忙等", "用户动作到达瞬间由事件循环自动派发已注册回调函数"],
                {
                    "template": "compare_live_sim",
                    "left": {
                        "badge": "反例 · 传统顺序轮询", "tone": "danger",
                        "code_lines": ["while (true) {", "  if (mouseClicked()) handle();", "  // 永不休眠：每秒空转数千万次", "}"],
                        "meter": {"label": "CPU 处理器占用", "value_pct": 99.5, "status_text": "99.8% 满载卡顿", "caption": "界面消息队列阻塞，窗口失去响应", "dial_label": "死循环空转", "jitter": True},
                    },
                    "right": {
                        "badge": "正解 · 事件驱动循环", "tone": "ok",
                        "nodes": [{"title": "空闲休眠", "sub": "CPU 0.2%"}, {"title": "鼠标事件", "sub": "click(x, y)"}, {"title": "派发回调", "sub": "clickAction"}],
                        "meter": {"label": "CPU 处理器占用", "value_pct": 12.0, "status_text": "0.2% 节能休眠（毫秒级唤醒）", "caption": "执行完回调后立即自动回到休眠态，窗口始终流畅"},
                    },
                },
            ),
            _ep(
                "c01_q2", "P6+ · 实时答疑 #2", "linchuan", 6, None,
                "老师，外层函数都运行结束了，闭包为什么还能读到里面的窗口变量 gw？",
                "林川问到了 JavaScript 内存机制里最精彩的一点！外层函数虽然退出了，但变量其实被悄悄搬家了，我们来看内存对比图。", "S2",
                "搞清楚栈帧弹出和堆区闭包留存，以后看回调函数就不会发怵。我们回到刚才的课程，看看 DrawDots 的完整实现。", "S6",
                "外层函数结束后，闭包为何仍能访问 gw？",
                ("当 DrawDots 执行完毕返回时，它的调用栈帧确实立刻弹出释放，普通临时变量也会随之回收销毁。",
                 "外层函数返回瞬间，Call Stack 栈帧正常弹出，普通局部变量释放",
                 "Call Stack 栈帧弹出释放"),
                ("但引擎在编译时发现内部回调 clickAction 引用了外部变量 gw，因此提前把 gw 迁入堆区闭包环境，只要监听器还在，gw 就持续存活。",
                 "引擎将 gw 迁入堆区闭包环境，由 clickAction.[[Environment]] 持久引用",
                 "Heap 闭包环境持久保留 gw 引用"),
                "答疑小结 · 闭包为何能跨函数存活",
                ["普通局部变量随调用栈帧退出立即释放", "被内部回调捕获的变量迁入堆区闭包环境，随监听器持久存活"],
                {
                    "template": "memory_or_hierarchy_diagram",
                    "left": {"badge": "Call Stack · 调用栈帧弹出", "tone": "danger", "mode": "stack_pop", "base_frame": "Global Execution Context", "pop_title": "DrawDots() Stack Frame", "pop_lines": ["tempCount = 0  ->  [回收销毁]", "gw  -->  已迁入堆区闭包环境!"], "pop_tag": "↑ 函数返回：栈帧已弹出"},
                    "right": {"badge": "Heap · 闭包词法环境常驻", "tone": "ok", "mode": "heap_tether", "top_title": "Function: clickAction(e)", "top_sub": "[[Environment]] ==> Heap Closure #0x7A", "bot_title": "Closure Heap Frame #0x7A (Alive)", "bot_sub": "gw : GWindow(500 x 300)  [引用保护]", "bot_note": "只要鼠标监听器仍注册在窗口上，垃圾回收器就不会释放 gw"},
                },
            ),
            _ep(
                "c01_q3", "P7+ · 实时答疑 #3", "mingyuan", 7, None,
                "老师，如果漏写了 gw.add(dot)，或者连续点三次鼠标，画布上会分别发生什么？",
                "明远这两个假设问得非常扎实，都是写作业最常踩的坑！我们直接在画布里把两种情况实时演示出来。", "S5",
                "记住对象必须加入显示列表才会渲染，而且每次点击都会创建独立新圆点。我们回到刚才的课程，接着看事件监听器注册。", "S10",
                "漏写 gw.add(dot) 与每次点击新建对象有何区别？",
                ("如果只调用 GOval 构造圆点却漏写了 gw.add，这个圆点只作为孤立对象漂浮在内存堆里，没有挂入窗口显示列表，画布会始终一片空白。",
                 "漏写 gw.add(dot)：对象滞留孤立内存堆，GWindow 画布始终空白",
                 "缺少 gw.add(dot) → 画布无任何显示"),
                ("而写全 gw.add 后，每次点击都会运行一次回调、创建独立的新 GOval 实例并追加进显示列表，所以连续点击三次会在对应位置留存三颗圆点。",
                 "加上 gw.add(dot)：每次点击新建独立 GOval 实例，三次点击保留三颗圆点",
                 "每次回调新建实例 + gw.add(dot) 持久上屏"),
                "答疑小结 · 对象创建与显示列表挂载",
                ["构造图形对象只在内存中分配空间，必须调用 gw.add() 才能上屏", "每次点击回调独立实例化新对象，互不覆盖历史图形"],
                {
                    "template": "memory_or_hierarchy_diagram",
                    "left": {
                        "badge": "情况 A · 漏写 gw.add(dot)", "tone": "danger", "mode": "blocks",
                        "code_lines": ["let dot = GOval(x - r, y - r, 2*r, 2*r);", "// 漏写 gw.add(dot); <-- 未挂入显示列表"],
                        "blocks": [{"title": "GWindow 画布：始终空白", "sub": "显示列表长度 = 0，渲染器无任何绘制对象"}, {"title": "内存堆区：孤立 GOval 对象", "sub": "对象虽已创建但与窗口断连，用户完全看不见"}],
                    },
                    "right": {
                        "badge": "情况 B · 连续 3 次点击 + gw.add", "tone": "ok", "mode": "live_events",
                        "code_lines": ["let dot = GOval(x - r, y - r, 2*r, 2*r);", "dot.setFilled(true);  gw.add(dot);"],
                        "win_title": "GWindow (DrawDots Live)", "list_title": "显示列表 (Display List)",
                        "events": [{"xf": 0.24, "yf": 0.36, "label": "dot#1"}, {"xf": 0.54, "yf": 0.72, "label": "dot#2"}, {"xf": 0.80, "yf": 0.34, "label": "dot#3"}],
                    },
                },
            ),
            _ep(
                "c01_q4", "P12+ · 实时答疑 #4", "linchuan", 12, None,
                "老师，鼠标拖着画线的时候，为什么画布上没有留下一堆重影，只有一根线跟着拉长？",
                "林川观察得太仔细了！橡皮筋交互最精妙的地方就在于对象复用，我们来把错误重影和单线更新放在一起看。", "S5",
                "理解了单对象原地更新端点，这节课的交互编程精髓就彻底通透了。我们回到刚才的课程，一起做全课总结。", "S31",
                "鼠标拖拽画线为何没有满屏重影，只有一根橡皮筋？",
                ("如果在每次拖动回调里都新建并添加一根 GLine，鼠标每挪动几个像素就会多出一根线段，瞬间在画布上铺满凌乱的扇形重影。",
                 "反例：每次 drag 事件新建 GLine，瞬间堆积满屏扇形重影",
                 "每次 drag 新建对象 → 满屏重影"),
                ("DrawLines 只在鼠标按下时创建唯一一根线段并存入外部变量 line，后续拖动只反复调用 setEndPoint 原地改终点坐标，画布上自然只有一根丝滑拉伸的线。",
                 "正解：mousedown 建唯一 line，drag 仅调用 setEndPoint 原地更新终点",
                 "单对象复用 + setEndPoint(x, y) 实时拉伸"),
                "答疑小结 · 橡皮筋拖拽的对象复用策略",
                ["mousedown 回调只创建并添加 1 根 GLine 对象并保存在闭包变量中", "drag 回调持续调用 line.setEndPoint(e.getX(), e.getY()) 刷新终点，零重影"],
                {
                    "template": "memory_or_hierarchy_diagram",
                    "left": {"badge": "反例 · 每次 drag 新建 GLine", "tone": "danger", "mode": "live_ghost_drag", "win_title": "GWindow — Ghost Trail Fan (12 Objects)"},
                    "right": {"badge": "正解 · 单对象 + setEndPoint", "tone": "ok", "mode": "live_single_drag", "win_title": "GWindow — DrawLines.js (Only 1 GLine)"},
                },
            ),
        ],
    },

    # =========================================================================
    # 02_prob: UW CSE 312 Conditional Probability & Bayes (4 Q&As)
    # =========================================================================
    {
        "slug": "02_prob",
        "group": "uniform_10",
        "course_tag": "条件概率",
        "course_code": "CSE 312 / UW",
        "theme_id": "math_obsidian",
        "total_slides": 61,
        "base_video": str(VIDU_FINAL / "02_prob_obsidian_vidu_1080p24.mp4"),
        "run_slug": "02_prob",
        "episodes": [
            _ep(
                "c02_q1", "P8+ · 实时答疑 #1", "wanning", 8, None,
                "老师，条件概率公式里为什么分母一定要除以 P(B)，不能直接用交集概率 P(A∩B) 呢？",
                "婉宁这个问题问得直击核心！分母除以 P(B) 其实就是把世界缩小后重新把总概率拉回百分之百，我们来一步步推导。", "S5",
                "记住除以 P(B) 是在缩小后的新宇宙里做归一化，条件概率公式就再也不会背混。我们回到刚才的课程继续看双骰例题。", "S10",
                "条件概率为何必须除以 P(B)？新样本空间的归一化",
                ("一旦已知事件 B 发生，B 以外的所有结果全部淘汰，有效样本空间从全集 Ω 瞬间缩小为 B；若只看 P(A∩B)，全空间概率之和不再等于一。",
                 "已知 B 发生后样本空间缩小为 B，必须除以 P(B) 重新归一化为 1",
                 "新样本空间 Ω' = B → 总概率重归一为 1"),
                ("以掷单枚均匀骰子为例：已知掷出偶数 B={2,4,6}（概率 1/2），其中大于四的只有 6（交集概率 1/6），除以 1/2 才得到真实的 1/3。",
                 "双骰/单骰验证：P(6 ∩ 偶数) = 1/6，除以 P(偶数) = 1/2 得 P(6|偶数) = 1/3",
                 "P(A|B) = (1/6) / (1/2) = 1/3"),
                "答疑小结 · 分母 P(B) 的几何意义",
                ["已知条件 B 发生即把样本空间裁切为 B，剔除所有不可能分支", "除以 P(B) 将新世界总概率重新放缩回 1，保证概率公理成立"],
                {
                    "template": "formula_step_derivation",
                    "left_badge": "样本空间缩减推导", "right_badge": "均匀骰子数值演算",
                    "formula_steps": [
                        {"label": "原始全空间", "expr": "P(Ω) = 1,  P(A ∩ B) ≤ P(B)", "note": "未加条件前，整个样本空间概率总和为 1"},
                        {"label": "条件 B 生效", "expr": "Ω_new = B,  淘汰所有 B^c 结果", "note": "B 以外事件概率清零，剩余概率质量仅剩 P(B)"},
                        {"label": "比例重新归一化", "expr": "P(A | B) = P(A ∩ B) / P(B)", "note": "确保 P(B | B) = P(B)/P(B) = 1 满足概率公理"},
                    ],
                    "worked_title": "示例：掷 6 面均匀骰子，已知点为偶数 B={2,4,6}，求点为 6 的概率",
                    "example_rows": [
                        {"lhs": "交集 P(A ∩ B)", "arrow_txt": "仅点数 6", "rhs": "1 / 6 ≈ 16.7%", "color": "#FBBF24"},
                        {"lhs": "条件 P(B)", "arrow_txt": "{2, 4, 6}", "rhs": "3 / 6 = 50.0%", "color": "#38BDF8"},
                        {"lhs": "归一化相除", "arrow_txt": "(1/6) ÷ (1/2)", "rhs": "P(A | B) = 1 / 3", "color": "#34D399"},
                    ],
                    "result_badge": "核心直觉：P(A | B) = A∩B 在新宇宙 B 中所占的真实面积比",
                },
            ),
            _ep(
                "c02_q2", "P20+ · 实时答疑 #2", "mingyuan", 20, None,
                "老师，P(A|B) 和 P(B|A) 看着就换了下顺序，实际场景里差别真有那么大吗？",
                "明远问到了概率论里最容易掉坑的“检察官谬误”！调换条件方向，结果往往差出几十倍，我们来看具体对照。", "S2",
                "以后看到条件概率一定先盯紧竖线右边是谁，绝不把方向写反。我们回到刚才的课程，继续学习用符号锁定待求概率。", "S6",
                "条件方向反转：P(A | B) 与 P(B | A) 为何天差地别？",
                ("两者分子完全相同，都是联合概率 P(A∩B)，但分母决定基准群体：一个以 B 为分母，另一个以 A 为分母，两个群体体量悬殊时结果天差地别。",
                 "分子同为 P(A∩B)，分母基准群体体量不同导致数值可相差数十倍",
                 "基准分母不同：P(B) vs P(A)"),
                ("比如“是天鹅则有翅膀”概率接近百分之百，但“有翅膀则是天鹅”在所有鸟类和昆虫里概率极低，调换方向就会闹出离谱结论。",
                 "直觉反例：P(有翅膀 | 天鹅) ≈ 100%，但 P(天鹅 | 有翅膀) < 0.1%",
                 "方向不可互换：100% vs < 0.1%"),
                "答疑小结 · 警惕条件方向混淆",
                ["P(A|B) 与 P(B|A) 共享分子 P(A∩B)，但分母基准完全不同", "当 P(A) 与 P(B) 相差悬殊时，反转条件会导致严重误判"],
                {
                    "template": "compare_live_sim",
                    "left": {
                        "badge": "正向条件 · P(有翅膀 | 天鹅)", "tone": "ok",
                        "code_lines": ["P(翅膀 | 天鹅) = P(翅膀 ∩ 天鹅) / P(天鹅)", "// 分母限定在所有天鹅集合内"],
                        "meter": {"label": "条件成立概率", "value_pct": 99.5, "status_text": "≈ 99.9%（几乎必然）", "caption": "基准群体小而纯粹：只要是天鹅，几乎都有翅膀"},
                    },
                    "right": {
                        "badge": "反向条件 · P(天鹅 | 有翅膀)", "tone": "danger",
                        "code_lines": ["P(天鹅 | 翅膀) = P(翅膀 ∩ 天鹅) / P(翅膀)", "// 分母瞬间扩大到全部鸟类与昆虫"],
                        "meter": {"label": "条件成立概率", "value_pct": 4.0, "status_text": "< 0.1%（极其罕见）", "caption": "基准群体骤然膨胀百万倍，绝不能与正向概率画等号", "jitter": True},
                    },
                },
            ),
            _ep(
                "c02_q3", "P30+ · 实时答疑 #3", "siyu", 30, None,
                "老师，贝叶斯定理这一长串公式，怎么才能靠直觉记住，不用每次死背？",
                "思语这个方法意识非常棒！把贝叶斯想象成“沿着概率树先正向走、再按观测结果反推占比”，一遍就能彻底记住。", "S5",
                "掌握了这个三步信号流，再复杂的贝叶斯题都能顺畅拆解。我们回到刚才的课程，继续看乘法规则变形。", "S10",
                "贝叶斯定理直觉：如何沿概率树实现因果反转？",
                ("正向建树时，我们先知道各原因的先验比例 P(H)，再乘上每个原因引发观测现象的似然度 P(E|H)，得到每条路径的联合概率。",
                 "正向路径权重 = 先验概率 P(H) × 观测似然度 P(E|H)",
                 "先验 P(H) × 似然 P(E|H) = 联合路径"),
                ("一旦真正观测到现象 E，就把所有能通向 E 的路径权重相加作为新分母 P(E)，目标路径占这个总和的比例就是反转后的后验概率 P(H|E)。",
                 "后验概率 = 目标路径权重 ÷ 所有通向观测 E 的路径总权重",
                 "P(H|E) = 目标支路 / 全概率分母 P(E)"),
                "答疑小结 · 贝叶斯定理的三步直觉",
                ["先验 × 似然 = 每条因果分支的联合概率权重", "观测发生后，目标分支占全部触发观测分支之和的比重即后验概率"],
                {
                    "template": "mechanism_flow_pipeline",
                    "stages": [
                        {"title": "先验概率", "sub": "P(H) 初始占比", "tone": "accent"},
                        {"title": "观测似然", "sub": "P(E | H) 触发率", "tone": "violet"},
                        {"title": "全概率汇流", "sub": "P(E) = Σ 路径", "tone": "warn"},
                        {"title": "后验更新", "sub": "P(H | E) 占比", "tone": "ok"},
                    ],
                    "left": {
                        "badge": "第一步 · 正向乘出每条路径", "tone": "accent",
                        "formula": "Path_i = P(H_i) · P(E | H_i)",
                        "bullets": ["原因发生概率 × 产生当前观测信号的概率", "每条分支权重代表“原因与结果同时出现”的真实比例"],
                    },
                    "right": {
                        "badge": "第二步 · 锁定观测 E 反求占比", "tone": "ok",
                        "formula": "P(H_1 | E) = Path_1 / (Path_1 + Path_2)",
                        "bullets": ["剔除未产生观测 E 的无关分支", "目标分支除以剩余有效总和，自动完成方向反转"],
                    },
                },
            ),
            _ep(
                "c02_q4", "P50+ · 实时答疑 #4", "linchuan", 50, None,
                "老师，仪器准确率都有 90% 了，测出来阳性为什么真正中奖的还只有大约 10%？",
                "林川问到了现实生活和医学筛查里最震撼的基准率效应！我们用一千块巧克力把账算清楚，一眼就会恍然大悟。", "S2",
                "遇到罕见事件检测时，一定要把基准率和假阳性人数算出来。我们回到刚才的课程，看看记号避坑指南。", "S31",
                "90% 准确率下为何真阳性仅约 10%？基准率效应拆解",
                ("假设一千块巧克力里只有十块真有金券、九百九十块没有。90% 准确率会在十块真货里精准抓出九块真阳性。",
                 "1000 块样本中真金券仅 10 块，90% 检出率产生 9 块真阳性",
                 "真金券基数极小 → 真阳性仅 9 块"),
                ("但剩下的九百九十块普通巧克力即使只有 10% 误报率，也会冒出九十九块假阳性！九块真货淹没在一百零八块阳性里，占比自然只有约 8.3% 到 10%。",
                 "990 块普通样本 × 10% 误报 = 99 块假阳性，9 ÷ 108 ≈ 8.3%",
                 "假阳性 99 块淹没真阳性 9 块 → 后验 < 10%"),
                "答疑小结 · 罕见事件的基准率陷阱",
                ["当真实发生率极低（如 1%）时，庞大的阴性基数会放大微小误报率", "一次阳性结果后须做二次复检，把先验提升后再得出最终判断"],
                {
                    "template": "formula_step_derivation",
                    "left_badge": "1000 块巧克力拆账", "right_badge": "真阳性 vs 假阳性占比",
                    "left_tone": "warn", "right_tone": "ok",
                    "formula_steps": [
                        {"label": "总样本划分", "expr": "1000 块 = 10 块真金券 + 990 块普通", "note": "先验中奖率仅 1%（罕见事件）"},
                        {"label": "真阳性检出", "expr": "10 × 90% = 9 块真阳性", "note": "仪器在真品上表现极佳"},
                        {"label": "假阳性洪水", "expr": "990 × 10% = 99 块假阳性", "note": "庞大阴性基数把 10% 误报放大了 99 倍"},
                    ],
                    "worked_title": "所有被仪器亮绿灯（阳性）的 108 块巧克力构成",
                    "example_rows": [
                        {"lhs": "真阳性 TP", "arrow_txt": "真金券", "rhs": "9 块 (8.3%)", "color": "#34D399"},
                        {"lhs": "假阳性 FP", "arrow_txt": "普通误报", "rhs": "99 块 (91.7%)", "color": "#F87171"},
                        {"lhs": "后验真概率", "arrow_txt": "9 / (9+99)", "rhs": "P(真 | 阳) ≈ 8.3%", "color": "#FBBF24"},
                    ],
                    "result_badge": "核心教训：罕见事件先验极低，微小假阳率也会压倒真阳性",
                },
            ),
        ],
    },

    # =========================================================================
    # 03_wpi: WPI IMGD 2905 Presenting Data (4 Q&As)
    # =========================================================================
    {
        "slug": "03_wpi",
        "group": "uniform_10",
        "course_tag": "数据呈现",
        "course_code": "IMGD 2905 / WPI",
        "theme_id": "editorial_coral",
        "total_slides": 51,
        "base_video": str(VIDU_FINAL / "03_wpi_editorial_vidu_1080p24.mp4"),
        "run_slug": "03_wpi",
        "episodes": [
            _ep(
                "c03_q1", "P5+ · 实时答疑 #1", "siyu", 5, None,
                "老师，帕累托图为什么既要把柱子从高到低排，又要硬加一条向上的累计百分比折线？",
                "思语抓住了帕累托图最核心的设计巧思！排降序和加累计线合在一起，是为了帮决策者一秒锁住那 20% 的关键少数。", "S5",
                "记住柱子看单因排序、折线看累计贡献，做业务分析图就非常专业。我们回到刚才的课程，继续看数值频数分布。", "S10",
                "帕累托图双轴设计：降序柱状与累计折线如何配合？",
                ("把原因按频次从高到低排列，目光从左往右扫过去就能立刻锁定排在最前面的头号元凶，避免在杂乱无序的柱子里来回比大小。",
                 "左轴降序柱状：从左到右直观看清最主要的少数诱因",
                 "降序柱状 → 瞬间锁定头号诱因"),
                ("叠加向上的累计百分比曲线后，只要沿纵轴 80% 水平线往右找交点，就能瞬间看出前两三项问题已经贡献了八成故障，优先修复性价比最高。",
                 "右轴累计曲线：80% 参考线交点即“关键少数”优先治理边界",
                 "累计折线交 80% → 确定优先整改范围"),
                "答疑小结 · 帕累托图与二八法则可视化",
                ["柱子严格降序排列，减少读者横向比较高度的认知负担", "累计折线标定 80% 拐点，直接指引有限资源优先投入方向"],
                {
                    "template": "plot_and_curve_live",
                    "plot_badge": "帕累托双轨曲线（单因下降 + 累计上升）", "right_badge": "决策价值拆解",
                    "left_tone": "warn", "right_tone": "ok",
                    "x_label": "故障原因（按频次从高到低排序）", "y_label": "占比 %",
                    "ref_line_y": 0.80, "ref_line_label": "80% 关键少数阈值线",
                    "curves": [
                        {"name": "累计占比折线", "color": "#34D399", "fn": "pareto_cum"},
                        {"name": "单项频次递减", "color": "#F87171", "fn": "pareto_bars"},
                    ],
                    "annotations": [{"u": 0.34, "v": 0.80, "label": "前 25% 原因贡献 80% 问题"}],
                    "insights": [
                        {"tone": "danger", "title": "左端高柱：头号瓶颈", "desc": "降序排布确保最重要的少数因素第一时间映入眼帘。"},
                        {"tone": "ok", "title": "80% 交点：资源切分线", "desc": "交点左侧集中投入研发精力，右侧长尾暂缓处理。"},
                        {"tone": "accent", "title": "适用前提：分类计数", "desc": "仅用于可独立累计的离散类别频次，不用于连续时间序列。"},
                    ],
                },
            ),
            _ep(
                "c03_q2", "P10+ · 实时答疑 #2", "mingyuan", 10, None,
                "老师，直方图和柱状图看着都是竖着的条，它们到底有什么本质区别，不能混着用吗？",
                "明远这个问题在数据分析评审里出现频率超高！别看它们都画柱子，横轴一个是连续数轴、一个是离散标签，绝对不能混画。", "S2",
                "以后画图先问横轴是连续区间还是离散分类，柱缝留不留空一眼就能定下来。我们回到刚才的课程继续看时间序列图。", "S6",
                "直方图 vs 柱状图：柱子紧贴与留缝背后的统计逻辑",
                ("柱状图用于离散分类对比，横轴顺序可以按大小任意调换，柱子之间必须留出明显空隙，强调彼此是互相独立的类别。",
                 "柱状图：离散分类对比，柱间留缝，横轴可按数值重排",
                 "柱状图：离散类别 · 柱间留缝可重排"),
                ("直方图用于展示连续数值的分布密度，横轴是严格递增的连续区间分箱，相邻柱子紧密相连不留缝隙，而且面积直接代表落在该区间的样本占比。",
                 "直方图：连续数值分箱，柱子紧贴不可打乱，展现整体分布形态",
                 "直方图：连续分箱 · 紧贴无隙显分布"),
                "答疑小结 · 一秒区分柱状图与直方图",
                ["分类对比用柱状图：类别独立、柱间留空、支持排序", "连续分布用直方图：区间相连、紧贴无隙、禁止打乱横轴顺序"],
                {
                    "template": "compare_live_sim",
                    "left": {
                        "badge": "柱状图 (Bar Chart) · 离散分类", "tone": "accent",
                        "code_lines": ["横轴类型：游戏职业 / 国家 / 型号（无连续数值）", "柱间关系：必须留空隙，可按高度降序重排"],
                        "meter": {"label": "类别独立性", "value_pct": 100.0, "status_text": "独立离散项对比（高度 = 数量）", "caption": "调换“法师”与“战士”的位置完全不影响数据含义"},
                    },
                    "right": {
                        "badge": "直方图 (Histogram) · 连续分布", "tone": "ok",
                        "code_lines": ["横轴类型：帧率 / 得分 / 耗时 [0,10), [10,20)...", "柱间关系：紧密贴合无空隙，严禁打乱区间顺序"],
                        "meter": {"label": "数轴连续性", "value_pct": 100.0, "status_text": "连续密度分布（观察偏态与峰值）", "caption": "直观揭示数据集中在哪个区间、是否左右偏态或双峰"},
                    },
                },
            ),
            _ep(
                "c03_q3", "P20+ · 实时答疑 #3", "wanning", 20, None,
                "老师，像游戏地图热力图这种全是颜色的图，设计师实际怎么靠它定位关卡问题？",
                "婉宁问到了游戏数据分析最实用的技能！我们直接拉出课件里的玩家位置地图热力图，分两个区域拆解怎么读图。", "S5",
                "把玩家轨迹压成空间热力密度，关卡里的卡点和闲置区立刻一目了然。我们回到刚才的课程，继续看优秀图表五大准则。", "S10",
                "实战读图：如何用游戏地图热力图诊断关卡设计？",
                ("观察高亮暖色热点区域，如果玩家死亡或停留密度在某个狭窄拐角异常爆表，通常意味着这里掩体失衡、视野盲区过大或路径出现严重卡点。",
                 "高亮暖色区：暴露交火瓶颈、地形卡点或高死亡集中区",
                 "暖色超高密度区 → 排查拥堵与平衡性"),
                ("再看大面积冷色或无颜色覆盖区域，说明玩家几乎不愿绕行这些通道，策划可以据此增设补给点、缩短动线或移除冗余死角，盘活整张地图。",
                 "冷色空白区：识别无人问津的冗余路径，优化动线与资源投放",
                 "冷色闲置区域 → 调整动线与资源点"),
                "答疑小结 · 地图热力图的双向诊断法",
                ["盯暖色极值区：定位地图拥堵瓶颈、刷怪过密或单边优势点", "盯冷色空白区：发现利用率低下的通道并重新平衡资源分布"],
                {
                    "template": "figure_zoom_callout",
                    "image_path": _slide_png("03_wpi", 18),
                    "figure_caption": "原课件 IMGD 2905 第 18 页：玩家位置地图热力图",
                    "focus_rects": [[0.10, 0.18, 0.44, 0.68], [0.54, 0.18, 0.38, 0.68]],
                    "card0": {"badge": "诊断 1 · 暖色密集热点", "tone": "danger", "title": "定位高密度交火与卡点", "desc": "红黄高亮处标明玩家高频滞留或阵亡区域，优先检查掩体、视野与通道宽度。"},
                    "card1": {"badge": "诊断 2 · 冷色低频盲区", "tone": "ok", "title": "识别闲置路径与动线失衡", "desc": "长期无玩家涉足的边缘区块可通过放置任务目标或捷径引导分流。"},
                },
            ),
            _ep(
                "c03_q4", "P40+ · 实时答疑 #4", "linchuan", 40, None,
                "老师，给几个毫无先后关系的分类数据连上折线，为什么算严重的数据可视化错误？",
                "林川问到了图表评审里最容易扣分的一条红线！折线的每一段斜率都在向大脑暗示“连续演变和中间值”，我们对照看就明白了。", "S2",
                "选图时千万记住：折线留给时间或连续自变量，无序类别老老实实用柱状图。我们回到刚才的课程继续拆解误导手法。", "S31",
                "可视化红线：为何严禁对无序分类数据画折线图？",
                ("当横轴是“苹果、香蕉、橙子”这类无序类别时，强行用折线相连会让读者下意识把斜坡读成“上升或下降趋势”，还制造出根本不存在的中间插值点。",
                 "误用折线：人为制造虚假的“升降趋势”和不存在的中间值",
                 "折线暗示连续趋势 → 误导读者判断"),
                ("把同一组数据改回独立柱状图并按数值降序排列后，读者只能看到客观的高低对比，既零歧义又能在半秒内准确读出冠亚军。",
                 "改用柱状图：准确传达离散项数值大小，彻底消除虚假趋势暗示",
                 "无序分类用柱状图 → 清晰客观零歧义"),
                "答疑小结 · 折线图与柱状图的边界",
                ["折线斜率自带“先后推移与趋势变化”心理暗示，仅限有序连续轴", "无序离散类别一律用柱状图或点图表达，杜绝伪造趋势线"],
                {
                    "template": "compare_live_sim",
                    "left": {
                        "badge": "误区 · 无序类别硬连折线", "tone": "danger",
                        "code_lines": ["横轴：射击类 → 益智类 → 竞速类（顺序任意）", "问题：两类连线中点毫无物理意义，调顺序曲线剧变"],
                        "meter": {"label": "视觉误导风险", "value_pct": 94.0, "status_text": "极高：伪造“下滑/攀升”假趋势", "caption": "仅交换横轴两个品类位置，折线就会从“大涨”变“暴跌”", "dial_label": "伪造趋势", "jitter": True},
                    },
                    "right": {
                        "badge": "正解 · 离散分类使用柱状图", "tone": "ok",
                        "code_lines": ["横轴：按销量/时长降序排列独立柱子", "优势：每根柱子独立表达数值，无任何虚构中间点"],
                        "meter": {"label": "阅读准确度", "value_pct": 98.0, "status_text": "零歧义：一眼看清真实排名差距", "caption": "严格匹配变量类型，是高质量数据呈现的第一铁律"},
                    },
                },
            ),
        ],
    },

    # =========================================================================
    # 04_ill: UIUC CS 421 Type Systems & Recursive Types (4 Q&As)
    # =========================================================================
    {
        "slug": "04_ill",
        "group": "uniform_10",
        "course_tag": "类型系统",
        "course_code": "CS 421 / UIUC",
        "theme_id": "violet_logic",
        "total_slides": 88,
        "base_video": str(VIDU_FINAL / "04_ill_violet_vidu_1080p24.mp4"),
        "run_slug": "04_ill",
        "episodes": [
            _ep(
                "c04_q1", "P5+ · 实时答疑 #1", "linchuan", 5, None,
                "老师，二叉树类型定义里自己引用了自己，创建数据的时候不会无限套娃把内存撑爆吗？",
                "林川这个顾虑特别自然！递归类型之所以不会无限套娃，全靠那条不引用自己的叶子分支帮它踩住刹车，我们拆开看。", "S5",
                "只要记住任何合法递归类型都必须包含非递归的终止构造子，就再也不会怕套娃了。我们回到刚才的课程继续看 AST 构造。", "S10",
                "递归类型自引用为何不会无限套娃？基准分支终止机制",
                ("如果一个类型定义只有内部节点 Node(left, right) 而没有终止分支，那么任何有限步都造不出第一个合法值，类型就变成空的无底洞。",
                 "缺少非递归基例分支 → 无法构造有限深度的合法值",
                 "无基准构造子 → 无法在有限步终止"),
                ("OCaml 的 int_Bin_Tree 明确提供了不带子树的 IntLeaf 基准构造子，每次构造从有限个 IntLeaf 出发逐层向上组装 Node，深度始终有限、内存绝对可控。",
                 "IntLeaf 作为递归底座终止展开，任何具体树实例深度严格有限",
                 "IntLeaf 基例封底 → 严格有限结构"),
                "答疑小结 · 递归类型的停机底座",
                ["递归分支（Node）负责向上扩展层级，基例分支（IntLeaf）负责封底停机", "合法代数数据类型必须至少存在一条不依赖自身的基础构造路径"],
                {
                    "template": "memory_or_hierarchy_diagram",
                    "left": {
                        "badge": "无基例 · 无限展开死胡同", "tone": "danger", "mode": "blocks",
                        "code_lines": ["type bad = Node of bad * bad", "// 没有任何不含 bad 的底座构造子！"],
                        "blocks": [{"title": "Node( ?, ? )", "sub": "需要两个 bad 子树 -> 永远停不下来"}, {"title": "无法实例化任何有限值", "sub": "既构不成树叶，也无法在有限内存中结束"}],
                    },
                    "right": {
                        "badge": "合法递归 · IntLeaf 底座封顶", "tone": "ok", "mode": "blocks",
                        "blocks": [
                            {"title": "Root: Node( L, R )", "sub": "顶层分支指向有限左右子树"},
                            {"title": "Subtree: Node( IntLeaf 3, IntLeaf 5 )", "sub": "逐层收敛，规模严格递减"},
                            {"title": "Base Case: IntLeaf n", "sub": "不含自身递归引用 → 构造圆满终止！"},
                        ],
                    },
                },
            ),
            _ep(
                "c04_q2", "P35+ · 实时答疑 #2", "siyu", 35, None,
                "老师，统计多叉树叶子数量时，为什么非要拆成 tree_size 和 treeList_size 两个函数互相调用？",
                "思语问到了函数式编程里最优雅的“结构同构”思想！函数怎么拆，完全跟着数据类型的定义形状走，我们用流程图一眼看穿。", "S2",
                "记住“数据长什么样、递归函数就长什么样”，互递归代码写起来反而特别顺手。我们回到刚才的课程看内部链表结构。", "S6",
                "互递归拆解：为何 tree_size 与 treeList_size 成对出现？",
                ("多叉树节点里存的不是固定两棵子树，而是一整条长度不定的子树列表 tree list；数据类型本身由 tree 和 tree list 相互嵌套而成。",
                 "数据结构呈互嵌套：单棵树内含子树列表，列表元素又是单棵树",
                 "数据类型互嵌套：tree ↔ tree list"),
                ("因此用 and 定义一对互递归函数：tree_size 专职拆开单棵树并把孩子列表交给 treeList_size，后者再逐个元素调回 tree_size 累加，职责清晰绝不混乱。",
                 "结构递归镜像：tree_size 处理节点，treeList_size 遍历列表并回呼",
                 "tree_size ↔ treeList_size 精准对应"),
                "答疑小结 · 结构递归的黄金法则",
                ["有几种互相嵌套的数据类型，就自然对应几个互相调用的结构递归函数", "每个函数只匹配自己对应类型的构造子，边界清晰、极易验证正确性"],
                {
                    "template": "mechanism_flow_pipeline",
                    "stages": [
                        {"title": "输入 tree", "sub": "Leaf 或 Branch", "tone": "accent"},
                        {"title": "tree_size", "sub": "拆节点交列表", "tone": "violet"},
                        {"title": "treeList_size", "sub": "遍历 t :: ts", "tone": "warn"},
                        {"title": "递归汇总", "sub": "求和返回 int", "tone": "ok"},
                    ],
                    "left": {
                        "badge": "tree_size：专攻单棵树", "tone": "violet",
                        "formula": "TreeLeaf _ -> 1  |  TreeNode ts -> treeList_size ts",
                        "bullets": ["遇到叶子直接返回 1", "遇到分支不手工写循环，直接转交列表函数处理"],
                    },
                    "right": {
                        "badge": "treeList_size：专攻子树列表", "tone": "ok",
                        "formula": "[] -> 0  |  t :: ts -> tree_size t + treeList_size ts",
                        "bullets": ["空列表返回 0 终止遍历", "表头交回 tree_size 计算，表尾继续递归累加"],
                    },
                },
            ),
            _ep(
                "c04_q3", "P50+ · 实时答疑 #3", "mingyuan", 50, None,
                "老师，C++ 和 OCaml 都是静态类型语言，为什么说 OCaml 的强类型安全性比 C++ 更严格？",
                "明远这个问题切中了编程语言设计的核心差异！关键就在“允不允许绕过类型系统强行操作裸内存”，我们来并排对照。", "S5",
                "明白了强弱类型边界，就能理解为什么现代语言越来越强调编译期安全。我们回到刚才的课程进入类型推导专题。", "S10",
                "静态类型对比：C++ 强类型实践 vs OCaml 严格类型安全",
                ("C++ 为了追求底层硬件控制，允许使用强制类型转换和裸指针算术，编译期虽有检查，但仍可通过强制转换把一块内存按错误类型解释，埋下越界崩溃隐患。",
                 "C++：允许裸指针偏移与强制转型，存在绕过静态类型检查的逃逸口",
                 "C++：支持裸指针与强制类型转换"),
                ("OCaml 和 SML 则彻底关闭了非法类型转换通道，再结合 Hindley-Milner 全自动类型推导，不写满屏类型标注也能在编译期杜绝绝大多数内存类型错误。",
                 "OCaml：严禁非法类型强转 + 全自动推导，编译通过即保障类型安全",
                 "OCaml：零非法强转 + 编译期自动推导"),
                "答疑小结 · 静态检查与严格类型安全",
                ["C++ 偏向零开销底层控制，保留指针运算与强制类型转换出口", "OCaml 偏向形式化类型安全，以严格代数类型与自动推导杜绝越界错读"],
                {
                    "template": "compare_live_sim",
                    "left": {
                        "badge": "C++ · 静态但保留底层逃逸口", "tone": "warn",
                        "code_lines": ["int x = 42;", "float* p = reinterpret_cast<float*>(&x);", "// 编译通过，但按错误类型误读内存位！"],
                        "meter": {"label": "类型逃逸风险", "value_pct": 78.0, "status_text": "允许强转与裸指针越界读写", "caption": "极致底层掌控力，但需程序员自行守住内存安全边界", "jitter": True},
                    },
                    "right": {
                        "badge": "OCaml / SML · 严格强类型 + 推导", "tone": "ok",
                        "code_lines": ["let f x = x + 1  (* 自动推导 int -> int *)", "(* 严禁把 int 强行视作 float 或指针 *)"],
                        "meter": {"label": "编译期类型保障", "value_pct": 99.0, "status_text": "良类型程序绝不会发生类型崩溃", "caption": "无需繁琐手工声明，由类型推导系统统一把关"},
                    },
                },
            ),
            _ep(
                "c04_q4", "P70+ · 实时答疑 #4", "wanning", 70, None,
                "老师，if-then-else 的类型推导规则里，为什么硬性规定 then 和 else 两个分支必须返回同一个类型 τ？",
                "婉宁问到了静态类型检查最根本的原则！编译期并不知道运行时会走哪条路，必须提前给外层调用者一个确定承诺，来看推导规则。", "S2",
                "记住静态类型必须覆盖所有可能的执行分支，以后读任何形式化推导规则都会倍感清晰。我们回到刚才的课程继续看多态讨论。", "S31",
                "形式化类型规则：if-then-else 两分支为何必须同为 τ？",
                ("观察条件分支的推导横线：前提要求条件 e1 必须为 bool，且在同样环境 Γ 下，分支 e2 和 e3 必须推导出完全一致的类型 τ，整个表达式才能确定为 τ。",
                 "推导规则要求 Γ ⊢ e1:bool 且 e2、e3 同为 τ，方能推出整体类型 τ",
                 "Γ ⊢ e2 : τ 且 Γ ⊢ e3 : τ ⇒ 整体 : τ"),
                ("假如允许 then 返回整数 1、else 返回字符串 hello，外层再对结果加 10 时，编译期无法预测条件真假，运行到字符串分支就会立刻崩溃，所以必须提前拒绝。",
                 "若两分支分属 int 与 string，外层运算 + 10 无法在编译期保证安全",
                 "分支类型冲突 → 编译期即刻拦截报错"),
                "答疑小结 · 静态类型对分支一致性的约束",
                ["编译期不执行代码、未知条件真假，必须给整个 if 表达式赋予唯一静态类型", "若确需返回不同类型，须用代数和类型（Variant）显式包装后由模式匹配安全拆包"],
                {
                    "template": "formula_step_derivation",
                    "left_badge": "if-then-else 形式推导规则", "right_badge": "合法 vs 冲突代码校验",
                    "left_tone": "violet", "right_tone": "ok",
                    "formula_steps": [
                        {"label": "条件前提", "expr": "Γ ⊢ e_1 : bool", "note": "判断条件必须严格为布尔类型"},
                        {"label": "双分支对齐", "expr": "Γ ⊢ e_2 : τ   且   Γ ⊢ e_3 : τ", "note": "两条支路必须汇入同一目标类型 τ"},
                        {"label": "推出整体结论", "expr": "Γ ⊢ (if e_1 then e_2 else e_3) : τ", "note": "外层表达式可安全按 τ 继续参与运算"},
                    ],
                    "worked_title": "外层表达式 (if cond then e_2 else e_3) + 10 静态检查",
                    "example_rows": [
                        {"lhs": "then 1 else 2", "arrow_txt": "τ = int", "rhs": "✓ 安全通过，整体为 int", "color": "#34D399"},
                        {"lhs": "then 1 else \"hi\"", "arrow_txt": "int ≠ string", "rhs": "✕ Type Error 编译拦截", "color": "#F87171"},
                        {"lhs": "合法跨类型方案", "arrow_txt": "Variant 包装", "rhs": "IntVal 1 | StrVal \"hi\"", "color": "#A78BFA"},
                    ],
                    "result_badge": "核心准则：编译期必须为所有可能路径提供唯一安全类型承诺",
                },
            ),
        ],
    },

    # =========================================================================
    # 05_oregon: UOregon CIS 441 3D Cameras & Matrices (4 Q&As)
    # =========================================================================
    {
        "slug": "05_oregon",
        "group": "uniform_10",
        "course_tag": "计算机图形学",
        "course_code": "CIS 441 / UOREGON",
        "theme_id": "tech_cyan",
        "total_slides": 141,
        "base_video": str(VIDU_FINAL / "05_oregon_tech_vidu_1080p24.mp4"),
        "run_slug": "05_oregon",
        "episodes": [
            _ep(
                "c05_q1", "P30+ · 实时答疑 #1", "haoran", 30, None,
                "老师，在三维空间里随便挑三个非零向量，为什么只要它们共面就不能作为一组基？",
                "浩然这个问题问得太精准了！基的使命是用唯一坐标覆盖整个三维空间，一旦共面，整个高度维度就塌掉了，我们并排看。", "S5",
                "记住三维基必须满足线性无关、互不共面，后面构建相机标架就能信手拈来。我们回到刚才的课程继续看标架转换。", "S10",
                "三维空间的基（Basis）：为何共面三向量必然失效？",
                ("三个共面向量存在线性相关关系：第三个向量总能由前两个拼出来。无论怎么线性组合，所有结果都被死死困在二维平面里，永远够不到平面外的三维点。",
                 "共面向量线性相关：张成空间塌缩为二维平面，且坐标表示不唯一",
                 "线性相关共面 → 空间塌缩至 2D 平面"),
                ("只有当三个向量两两不共线、整体不共面（线性无关）时，它们才能撑起完整三维空间，并且空间中每一个点都有唯一一组坐标系数。",
                 "线性无关三向量撑起完整 3D 空间，每个点拥有唯一线性组合坐标",
                 "线性无关 → 覆盖全 3D + 坐标唯一"),
                "答疑小结 · 合法基向量的两条铁律",
                ["线性无关：没有任何一个基向量可以由其余基向量拼出", "完备张成：能够以唯一坐标组合覆盖目标空间的每一个点"],
                {
                    "template": "compare_live_sim",
                    "left": {
                        "badge": "反例 · 三个共面向量（线性相关）", "tone": "danger",
                        "code_lines": ["v_3 = 2·v_1 + v_2   (位于同一平面内)", "rank([v_1, v_2, v_3]) = 2 < 3  →  det = 0"],
                        "meter": {"label": "覆盖三维空间能力", "value_pct": 33.0, "status_text": "空间降维塌缩：缺失第三维高度", "caption": "无法表达平面外任何点，且平面内坐标有无穷多组解", "dial_label": "维度塌缩", "jitter": True},
                    },
                    "right": {
                        "badge": "正解 · 三维正交/独立基（线性无关）", "tone": "ok",
                        "code_lines": ["u, v, w 互不共面（如相机标架右、上、前轴）", "rank([u, v, w]) = 3  →  det ≠ 0 矩阵可逆"],
                        "meter": {"label": "覆盖三维空间能力", "value_pct": 100.0, "status_text": "100% 撑起完整 3D 空间（坐标唯一）", "caption": "确保世界坐标与相机坐标之间可以精确互转"},
                    },
                },
            ),
            _ep(
                "c05_q2", "P60+ · 实时答疑 #2", "linchuan", 60, None,
                "老师，咱们画的是三维图形，为什么非要多加一维用 4×4 齐次坐标矩阵来算平移呢？",
                "林川问到了计算机图形学里最经典的数学魔法！三维乘法天生搬不动原点，多添一个 w 等于一就能把平移、旋转、缩放全部拧成一次矩阵乘法。", "S2",
                "明白齐次坐标把平移纳入线性矩阵乘法，整个图形管线的矩阵连乘就彻底通顺了。我们回到刚才的课程继续看视锥体。", "S6",
                "三维图形学为何升维至 4×4 齐次坐标矩阵？",
                ("在纯 3×3 矩阵乘法里，原点 (0,0,0) 乘以任何矩阵结果永远是零向量，这意味着纯线性变换只能旋转和缩放，绝无法实现整体平移。",
                 "3×3 矩阵乘法固定锁定原点 (0,0,0)，无法直接表达平移 +t",
                 "3×3 矩阵固定原点 → 无法表达平移"),
                ("给三维点补上第四维 w=1 变为 (x,y,z,1) 后，把平移量 (dx,dy,dz) 放进 4×4 矩阵最后一列，相乘瞬间自动加上偏移量，旋转、缩放和平移从此统一连乘！",
                 "4×4 齐次坐标 (x,y,z,1) 让平移变为矩阵乘法，全部变换统一连乘",
                 "4×4 齐次坐标 → 旋转缩放平移一键连乘"),
                "答疑小结 · 齐次坐标统一三维变换",
                ["三维点记作 (x, y, z, 1) 响应平移，方向向量记作 (x, y, z, 0) 免疫平移", "所有刚体与投影变换统一为 4×4 矩阵连乘，完美契合 GPU 硬件并行"],
                {
                    "template": "formula_step_derivation",
                    "left_badge": "为何 3×3 无法平移 → 4×4 破局", "right_badge": "点与向量的第四维奥秘",
                    "left_tone": "accent", "right_tone": "ok",
                    "formula_steps": [
                        {"label": "3×3 线性局限", "expr": "M_{3×3} · [0, 0, 0]^T = [0, 0, 0]^T", "note": "原点永远不动，平移只能写成额外加法 + t"},
                        {"label": "引入齐次坐标", "expr": "P = [x, y, z, 1]^T", "note": "升维到四维，把仿射平移转化为高维错切"},
                        {"label": "4×4 统一相乘", "expr": "T · P = [x + dx, y + dy, z + dz, 1]^T", "note": "一次矩阵乘法同时完成旋转、缩放与平移"},
                    ],
                    "worked_title": "第四维 w 的绝妙区分：位置点 (w=1) vs 方向向量 (w=0)",
                    "example_rows": [
                        {"lhs": "空间点 (x,y,z,1)", "arrow_txt": "乘平移矩阵 T", "rhs": "(x+dx, y+dy, z+dz, 1)", "color": "#34D399"},
                        {"lhs": "方向向量 (x,y,z,0)", "arrow_txt": "乘平移矩阵 T", "rhs": "(x, y, z, 0) 保持不变!", "color": "#38BDF8"},
                        {"lhs": "GPU 管线收益", "arrow_txt": "M = P·V·M_obj", "rhs": "百万顶点单次矩阵乘完", "color": "#FACC15"},
                    ],
                    "result_badge": "升维 1 格，换来旋转、缩放、平移、透视投影全链路大统一",
                },
            ),
            _ep(
                "c05_q3", "P75+ · 实时答疑 #3", "siyu", 75, None,
                "老师，相机视锥体里既有向上向量 Up，又有近裁剪面和远裁剪面，它们各自管什么用？",
                "思语观察得很细致！我们把课件第 75 页的相机视锥体原图调出来，一边看向上向量定姿态、一边看近远裁剪面框定可见深度。", "S5",
                "记住 Up 防止画面歪斜、近远裁剪面框定可见盒子并保护深度精度，相机参数就全懂了。我们回到刚才的课程继续进阶数学准备。", "S10",
                "相机视锥体拆解：Up 向量与近/远裁剪面的分工",
                ("光知道相机位置和注视方向，镜头依然可以像扭方向盘一样绕视线旋转；引入向上向量 Up 并做叉乘，就能唯一锁定相机“头朝哪边”，画面绝不歪斜。",
                 "Up 向量通过叉乘唯一确定相机横滚姿态，防止画面左右歪斜",
                 "Up 向量 → 唯一锁定镜头水平与正立"),
                ("近裁剪面 Near 与远裁剪面 Far 在前后把无限视锥截成有限平截头体，既剔除镜头背后和极远物体省算力，也决定深度缓冲 Z-Buffer 的精度分布。",
                 "Near/Far 裁剪面框定可见视锥，剔除不可见物体并保护深度精度",
                 "Near / Far → 裁剪省算力 + 保障深度精度"),
                "答疑小结 · 视锥体核心几何参数",
                ["位置 + 朝向 + Up 向量共同构成唯一正交相机标架 (u, v, w)", "Near 不能设为 0 且不宜过小，否则会严重压缩远景深度缓冲精度"],
                {
                    "template": "figure_zoom_callout",
                    "image_path": _slide_png("05_oregon", 75),
                    "figure_caption": "原课件 CIS 441 第 75 页：视锥体与向上向量（Up）几何配合",
                    "focus_rects": [[0.06, 0.14, 0.44, 0.72], [0.50, 0.14, 0.44, 0.72]],
                    "card0": {"badge": "姿态控制 · Up 向上向量", "tone": "accent", "title": "消除相机绕视线的自由旋转", "desc": "用视线向量与 Up 向量叉乘求出水平右轴，确保地平线保持水平正立。"},
                    "card1": {"badge": "深度范围 · Near & Far 裁剪面", "tone": "ok", "title": "截断视锥并保护 Z-Buffer 精度", "desc": "只渲染近远裁剪面之间的几何体；Near 过小会导致远景深度抖动闪烁。"},
                },
            ),
            _ep(
                "c05_q4", "P130+ · 实时答疑 #4", "mingyuan", 130, None,
                "老师，把相机变换、投影变换和视口变换三大矩阵乘在一起时，如果顺序写反了会出什么事？",
                "明远问到了图形学调试里最高发的黑屏元凶！矩阵乘法坚决不满足交换律，顺序错一步整个三维世界就会飞出屏幕，来看管线对比。", "S2",
                "写着色器时牢记从右往左依次经过相机、投影和视口，画面就能稳稳落在屏幕正中。我们回到刚才的课程做最后融会贯通。", "S31",
                "三大变换矩阵连乘：为什么顺序绝不能颠倒？",
                ("顶点列向量从右往左依次进入三大变换：先由相机变换把世界坐标搬到镜头前，再经透视投影压进标准立方体，最后由视口变换映射到像素屏幕。",
                 "标准顺序：屏幕坐标 = Viewport · Projection · Camera · P_world",
                 "严格顺序：Camera → Projection → Viewport"),
                ("一旦把顺序写反，比如先乘投影再乘相机平移，透视除法会彻底扭曲原本的刚体平移和旋转，物体瞬间变形飞出视锥，屏幕直接黑屏什么都看不见。",
                 "顺序颠倒（矩阵不可交换）：透视与刚体变换错乱，画面严重畸变或黑屏",
                 "M_1·M_2 ≠ M_2·M_1 → 写反即畸变黑屏"),
                "答疑小结 · 图形管线的严格变换序",
                ["列向量约定下，最先执行的变换写在最右侧（靠近顶点 P）", "标准链路固定为：模型/世界 → 相机标架 → 投影立方体 → 屏幕视口"],
                {
                    "template": "mechanism_flow_pipeline",
                    "stages": [
                        {"title": "世界坐标", "sub": "P_world (x,y,z,1)", "tone": "accent"},
                        {"title": "相机变换 V", "sub": "对齐镜头标架", "tone": "violet"},
                        {"title": "透视投影 P", "sub": "近大远小压入NDC", "tone": "warn"},
                        {"title": "视口映射 S", "sub": "输出 1920×1080", "tone": "ok"},
                    ],
                    "left": {
                        "badge": "正确连乘（从右向左生效）", "tone": "ok",
                        "formula": "P_screen = M_viewport · M_proj · M_camera · P_world",
                        "bullets": ["先完成刚体坐标系对齐，再做透视变形与裁剪", "每一步的几何前提严格衔接，物体准确成像"],
                    },
                    "right": {
                        "badge": "顺序写反的灾难后果", "tone": "danger",
                        "formula": "M_camera · M_proj ≠ M_proj · M_camera",
                        "bullets": ["透视后物体已呈非线性扭曲，再做平移旋转会撕裂模型", "极易将顶点推到裁剪盒子之外导致全屏黑屏"],
                    },
                },
            ),
        ],
    },

    # =========================================================================
    # 06_astro: Berkeley ASTRO 8873 CMB Anisotropy (3 Q&As)
    # =========================================================================
    {
        "slug": "06_astro",
        "group": "uniform_10",
        "course_tag": "宇宙微波背景",
        "course_code": "ASTRO 8873",
        "theme_id": "cosmos_indigo",
        "total_slides": 9,
        "base_video": str(VIDU_FINAL / "06_astro_cosmos_vidu_1080p24.mp4"),
        "run_slug": "06_astro",
        "episodes": [
            _ep(
                "c06_q1", "P3+ · 实时答疑 #1", "haoran", 3, None,
                "老师，宇宙微波背景声学功率谱的第一主峰，为什么偏偏长在多极矩 ℓ ≈ 200、也就是大约 1 度的位置？",
                "浩然这个问题直指精确宇宙学最震撼的发现！那大约一度的角尺度，其实就是宇宙大尺度的“几何量角器”，我们画曲线来看。", "S5",
                "记住第一主峰位置就是用声视界标准尺量宇宙曲率，后面看宇宙学参数移动峰位就一目了然。我们回到刚才的课程继续看气球实验。", "S10",
                "CMB 第一声学主峰为何锁定在 ℓ ≈ 200（θ ≈ 1°）？",
                ("宇宙诞生后三十八万年复合瞬间，声波在光子重子流体里传播的最远距离称为“声视界”，这是物理尺寸完全已知的一把宇宙标准尺。",
                 "复合时刻声波最大传播距离构成已知物理长度的“声视界标准尺”",
                 "声视界标准尺 → 已知物理尺寸"),
                ("把这把标准尺放在距今一百三十八亿光年外的最后散射面上，如果宇宙空间平坦，它张开的视角恰好就是约一度（ℓ ≈ 200）；若空间弯曲，主峰就会明显左移或右移。",
                 "平坦空间下该标准尺张角恰为 ~1°（ℓ ≈ 200），直接实证宇宙平坦",
                 "ℓ ≈ 200 (1°) → 直接锁定平坦宇宙几何"),
                "答疑小结 · 用声学主峰丈量宇宙几何",
                ["第一主峰对应复合前刚好完成第一次最大压缩的声波尺度", "正曲率使光线会聚峰位左移（ℓ<200），平坦宇宙精准命中 ℓ ≈ 200"],
                {
                    "template": "plot_and_curve_live",
                    "plot_badge": "CMB 声学功率谱 D_ℓ 动态曲线", "right_badge": "空间几何量角器",
                    "left_tone": "gold", "right_tone": "ok",
                    "x_label": "多极矩 ℓ（越向右角尺度越精细）", "y_label": "涨落 D_ℓ",
                    "curves": [{"name": "CMB 声学功率谱", "color": "#FACC15", "fn": "cmb_spectrum"}],
                    "annotations": [{"u": 0.34, "v": 0.80, "label": "第一主峰 ℓ ≈ 200 (θ ≈ 1°)"}],
                    "insights": [
                        {"tone": "gold", "title": "第一主峰 (ℓ ≈ 200)：宇宙平坦度", "desc": "对应最大声波压缩尺度，张角恰好 1° 证明大尺度空间曲率接近零。"},
                        {"tone": "accent", "title": "第二/三峰：重子与暗物质秤", "desc": "次级谐波峰高比值精确称出普通物质（~5%）与暗物质（~27%）比例。"},
                        {"tone": "violet", "title": "高 ℓ 阻尼尾：光子扩散抹平", "desc": "极小尺度涨落在复合瞬间被光子随机漫步扩散平滑衰减。"},
                    ],
                },
            ),
            _ep(
                "c06_q2", "P6+ · 实时答疑 #2", "siyu", 6, None,
                "老师，从 COBE、WMAP 到 Planck 卫星，天图拍得越来越清楚，除了更好看之外到底多测出了什么？",
                "思语问到了观测仪器升级的核心科学回报！我们直接调用课件里的 Planck 高分辨天图，看看高分辨率带来的本质跨越。", "S2",
                "分辨率每提升一个量级，就多解锁数个声学谐波峰与偏振信号。我们回到刚才的课程继续看球谐展开数学表达。", "S6",
                "三代 CMB 卫星跃迁：超高角分辨率解锁了哪些新物理？",
                ("1992 年 COBE 角分辨率仅 7 度，只能看见超大尺度起伏、根本分辨不出 1 度主峰；WMAP 推进到 0.2 度，清晰锁定前三个声学峰。",
                 "COBE（7°）仅见大尺度平台 → WMAP（0.2°）精准锁定前 3 个主峰",
                 "7° → 0.2°：解锁前三个声学峰"),
                ("Planck 卫星把分辨率拉升至 5 角分、将功率谱测到 ℓ > 2000 的阻尼尾，不仅将宇宙年龄误差压到百分之一以内，还测出原初引力透镜与轻中微子代数约束。",
                 "Planck（5 角分）测穿 ℓ > 2000 阻尼尾，确立全宇宙组分百分比精度",
                 "Planck 5' 分辨率 → 测至 ℓ > 2000 阻尼尾"),
                "答疑小结 · 角分辨率与精确宇宙学",
                ["更小的角分辨对应更高的多极矩 ℓ 上限，解锁高频声学谐波与扩散阻尼尾", "Planck 全天多频段剥离银河系前景，把宇宙学参数推入百分比精密时代"],
                {
                    "template": "figure_zoom_callout",
                    "image_path": _slide_png("06_astro", 6),
                    "figure_caption": "原课件 ASTRO 8873 第 6 页：Planck 卫星超高分辨率全天 CMB 天图",
                    "focus_rects": [[0.14, 0.20, 0.36, 0.62], [0.50, 0.20, 0.36, 0.62]],
                    "card0": {"badge": "精度飞跃 · 5 角分细纹", "tone": "gold", "title": "看清七个声学峰与阻尼尾", "desc": "相比 COBE 7° 粗斑块，Planck 将像素锐度提升近百倍，直达 ℓ > 2000 极细尺度。"},
                    "card1": {"badge": "科学突破 · 组分精测", "tone": "ok", "title": "锁定暗能量、暗物质与重子比", "desc": "多频段精密去除银河尘埃前景，测得宇宙年龄 138 亿年与重子占比约 4.9%。"},
                },
            ),
            _ep(
                "c06_q3", "P8+ · 实时答疑 #3", "haoran", 8, None,
                "老师，增加宇宙里的普通重子物质时，为什么功率谱里的奇数峰变高、偶数峰反而相对变矮？",
                "浩然这个问题直达声学振荡的弹簧物理本质！把光子当弹簧、重子当挂在弹簧上的铅块，奇偶峰一升一降瞬间就懂了。", "S5",
                "掌握了这个弹簧加重块模型，宇宙学参数如何挪动整条 CMB 曲线就再也不用死记硬背。我们回到刚才的课程做全讲总结。", "S31",
                "光子-重子弹簧模型：为何加码重子会拉大奇偶峰高差？",
                ("早期光子重子流体在暗物质引力势阱里做受迫简谐振动：奇数峰（第 1、3 峰）代表向势阱中心极度压缩的波峰，偶数峰（第 2 峰）代表被光子辐射压弹回极度稀疏的波谷。",
                 "奇数峰 = 引力最大压缩态；偶数峰 = 辐射压最大反弹稀疏态",
                 "奇数峰（压缩） vs 偶数峰（反弹）"),
                ("重子只增加引力惯性、不提供辐射压强，就像给竖直弹簧挂上更重的铁块：向下压缩冲得更深（奇数峰暴涨），向上反弹却被重力拽住飞不高（偶数峰受压变矮）！",
                 "重子加重“弹簧惯性”：压缩更深（奇数峰↑），反弹受阻（偶数峰↓）",
                 "重子增多 → 奇数峰↑ / 偶数峰↓"),
                "答疑小结 · 用奇偶峰比值称量普通物质",
                ["重子增大流体惯性质量，强化引力压缩（抬高奇数峰）、抑制膨胀反弹（压低偶数峰）", "观测到的第一与第二峰高比值，直接称出宇宙重子密度 Ω_B h² ≈ 0.022"],
                {
                    "template": "mechanism_flow_pipeline",
                    "stages": [
                        {"title": "暗物质势阱", "sub": "提供引力洼地", "tone": "violet"},
                        {"title": "重子加惯性", "sub": "强化向下压缩", "tone": "gold"},
                        {"title": "光子辐射压", "sub": "产生向外弹力", "tone": "accent"},
                        {"title": "峰高不对称", "sub": "奇峰↑ 偶峰↓", "tone": "ok"},
                    ],
                    "left": {
                        "badge": "奇数峰（第 1、3 峰）· 引力压缩", "tone": "gold",
                        "formula": "压缩振幅 ∝ 引力拉扯(重子 + 暗物质)",
                        "bullets": ["重子像挂在弹簧上的重锤，把流体拉进势阱更深处", "温度密度极度飙升 → 奇数峰显著抬高"],
                    },
                    "right": {
                        "badge": "偶数峰（第 2 峰）· 辐射压反弹", "tone": "accent",
                        "formula": "反弹振幅 ∝ 光子压强 − 重子拖曳",
                        "bullets": ["重子不贡献光子压却拖累回弹加速度", "压缩后弹不回原来高度 → 偶数峰相对压低"],
                    },
                },
            ),
        ],
    },

    # =========================================================================
    # 07_texas: UT Austin AST 309 Supermassive Black Holes (4 Q&As)
    # =========================================================================
    {
        "slug": "07_texas",
        "group": "uniform_10",
        "course_tag": "超大质量黑洞",
        "course_code": "AST 309 / UT AUSTIN",
        "theme_id": "cosmos_indigo",
        "total_slides": 29,
        "base_video": str(VIDU_FINAL / "07_texas_cosmos_vidu_1080p24.mp4"),
        "run_slug": "07_texas",
        "episodes": [
            _ep(
                "c07_q1", "P3+ · 实时答疑 #1", "haoran", 3, None,
                "老师，类星体 3C 273 远在二十多亿光年外，天文学家怎么只靠亮度闪烁周期就断定它体积很小？",
                "浩然问到了天体物理里最优雅的“光速因果律标尺”！不用望远镜直接看清轮廓，靠光变时间就能把尺度上限框死，来看推导。", "S5",
                "记住 R ≤ c·Δt 这把光速尺子，就能瞬间理解为什么百倍星系亮度竟挤在太阳系大小里。我们回到刚才的课程看天鹅座 A 喷流。", "S10",
                "光速因果标尺：为何几天光变就能锁死类星体体积上限？",
                ("任何物理信号传播速度都不能超过光速 c。如果一个发光区要整体同步变亮或变暗，信号至少要在光变周期 Δt 内横穿整个发光区，因此尺寸必然满足 R ≤ c·Δt。",
                 "信号同步通信受限于光速 c，发光区尺度严格满足因果上限 R ≤ c·Δt",
                 "光速因果上限：R ≤ c · Δt"),
                ("3C 273 在几天到数周内就出现显著亮度起伏，代入光速算出核心尺度还不到几光天——差不多只有太阳系大小，却发出超过百个银河系的总光度！",
                 "Δt ≈ 数天 → 半径仅太阳系量级，却释放百倍星系光度，唯超大黑洞可解",
                 "太阳系尺度 + 百倍星系光度 → 超大质量黑洞"),
                "答疑小结 · 光变周期与致密天体判定",
                ["相干亮度变化周期 Δt 直接限定发光区域直径上限 c·Δt", "极小体积内释放极端光度，直接排除了普通恒星团假说，锁定超大质量黑洞"],
                {
                    "template": "formula_step_derivation",
                    "left_badge": "光速因果约束推导", "right_badge": "3C 273 数量级震撼对比",
                    "left_tone": "gold", "right_tone": "ok",
                    "formula_steps": [
                        {"label": "同步变亮前提", "expr": "t_cross = R / c ≤ Δt_var", "note": "一端信号必须赶在光变周期内传到另一端"},
                        {"label": "得出尺度上限", "expr": "R_max ≤ c · Δt_var", "note": "光变越快，发光引擎核心就必然越致密"},
                        {"label": "推算能量密度", "expr": "L ≈ 10^12 L_☉ 挤入太阳系尺度", "note": "常规恒星核聚变完全无法在如此狭小空间供能"},
                    ],
                    "worked_title": "典型光变周期对应的最大发光区尺度",
                    "example_rows": [
                        {"lhs": "Δt = 1 天", "arrow_txt": "× 光速 c", "rhs": "R ≤ 1 光天 ≈ 173 AU", "color": "#FACC15"},
                        {"lhs": "整个银河系直径", "arrow_txt": "尺度对比", "rhs": "100,000 光年（大千万倍）", "color": "#38BDF8"},
                        {"lhs": "唯一物理引擎", "arrow_txt": "能量密度", "rhs": "10^8–10^9 M_☉ 黑洞吸积", "color": "#34D399"},
                    ],
                    "result_badge": "太阳系大小空间发出百个星系光芒 → 锁定黑洞吸积引擎",
                },
            ),
            _ep(
                "c07_q2", "P10+ · 实时答疑 #2", "siyu", 10, None,
                "老师，黑洞连光都逃不出去，为什么说类星体的超级亮光反而是黑洞制造出来的？",
                "思语这个反差问得特别精彩！发光的并不是黑洞事件视界里面，而是物质掉进去之前在视界外围高速摩擦烧得通红的吸积盘。", "S2",
                "分清“视界内漆黑、视界外吸积盘炽热”以及极高的质能转化率，类星体引擎就完全立住了。我们回到刚才的课程看休眠黑洞。", "S6",
                "漆黑黑洞如何点亮宇宙？吸积盘引力势能转化机理",
                ("气体受黑洞超强引力拉扯不会笔直掉入，而是带着角动量在事件视界外旋成高速吸积盘，层间剧烈黏滞摩擦把气体加热到数百万度，释放耀眼紫外与 X 射线。",
                 "事件视界外吸积盘剧烈摩擦生热，把引力势能转为极致电磁辐射",
                 "视界外吸积盘摩擦 → 万度至百万度炽热发光"),
                ("相比恒星氢核聚变仅有 0.7% 的质能转化效率，物质坠入旋转黑洞吸积盘可把高达 10% 到 42% 的静止质量直接变成辐射能，堪称宇宙最高效发电站。",
                 "质能转化率对比：黑洞吸积 10%–42% 远超恒星核聚变 0.7%",
                 "吸积效率 10%–42% >> 核聚变 0.7%"),
                "答疑小结 · 宇宙最高效的能量引擎",
                ["辐射全部来自事件视界之外的高速炽热吸积盘与磁场准直喷流", "引力势能转化率比恒星核聚变高出十余倍到数十倍"],
                {
                    "template": "mechanism_flow_pipeline",
                    "stages": [
                        {"title": "气体落入", "sub": "携带角动量", "tone": "accent"},
                        {"title": "吸积盘摩擦", "sub": "加热至百万度", "tone": "gold"},
                        {"title": "极效放能", "sub": "η = 10%–42% mc²", "tone": "ok"},
                        {"title": "磁场喷流", "sub": "近光速双极射出", "tone": "violet"},
                    ],
                    "left": {
                        "badge": "能量来源：视界外引力势能", "tone": "gold",
                        "formula": "L = η · (dM / dt) · c²,   η ≈ 0.10 – 0.42",
                        "bullets": ["光从事件视界外逃逸，完全不违背黑洞逃逸速度定律", "每年仅吞噬数个太阳质量气体，即可照亮整座星系"],
                    },
                    "right": {
                        "badge": "为什么比核聚变强几十倍", "tone": "ok",
                        "formula": "η_吸积 (10%–42%)  >>  η_氢核聚变 (0.7%)",
                        "bullets": ["核聚变仅把极小部分质量亏损化为光热", "黑洞超深引力势阱榨干高达四成静止质能"],
                    },
                },
            ),
            _ep(
                "c07_q3", "P15+ · 实时答疑 #3", "mingyuan", 15, None,
                "老师，课件里拍了好多 CFHT 天文台圆顶和控制室的照片，为什么测星系中心黑洞一定要抢这种夜测条件？",
                "明远关注到了实测天文学最硬核的一面！黑洞引力影响半径在天球上小得像针尖，大气抖动稍微大一点信号就会糊掉，我们看原图拆解。", "S5",
                "明白大气视宁度和长曝光光谱为何如此挑剔，就能体会每一条黑洞质量实测曲线背后有多不容易。我们回到刚才的课程看 M 32 动力学建模。", "S10",
                "CFHT 实测揭秘：为何核区黑洞光谱观测极度挑剔？",
                ("星系中心黑洞的引力主控区（影响球半径）在地面看只有不到一角秒宽。夏威夷莫纳克亚山顶 CFHT 圆顶选址在逆温层之上，就是为了抓住亚角秒级的极稳大气视宁度。",
                 "黑洞影响球张角仅亚角秒级，须借高山极佳视宁度防止星像抖糊",
                 "亚角秒视宁度 → 锁定针尖大小星系核区"),
                ("在控制室里，天文学家要整夜紧盯狭缝精准压在星系核中央，连续数小时累积微弱星光、测量多普勒谱线展宽，才能把黑洞拖拽恒星飙升的旋转速度分离出来。",
                 "狭缝微米级精准对核 + 长曝光光谱，分离核区陡增的恒星速度弥散",
                 "精准狭缝长曝光 → 捕捉核区高速恒星谱线"),
                "答疑小结 · 高山望远镜与黑洞实测门槛",
                ["黑洞引力影响半径在天球上极窄，微弱大气湍流就会抹平核区速度尖峰", "必须结合高山绝佳视宁度与高精度长缝光谱才能称出黑洞真实质量"],
                {
                    "template": "figure_zoom_callout",
                    "image_path": _slide_png("07_texas", 15),
                    "figure_caption": "原课件 AST 309 第 15 页：夏威夷 CFHT 天文台控制室精密夜测实景",
                    "focus_rects": [[0.06, 0.14, 0.45, 0.72], [0.51, 0.14, 0.44, 0.72]],
                    "card0": {"badge": "观测窗口 · 莫纳克亚视宁度", "tone": "gold", "title": "抢抓亚角秒级稳定大气", "desc": "只有大气扰动低于 1 角秒，望远镜才不会把星系核区高速恒星信号糊成一团。"},
                    "card1": {"badge": "控制室精测 · 多普勒谱线", "tone": "ok", "title": "狭缝精准压核长曝光", "desc": "通宵监控导星与光谱信噪比，从微弱星光中量出中心陡升的恒星速度弥散 σ。"},
                },
            ),
            _ep(
                "c07_q4", "P25+ · 实时答疑 #4", "wanning", 25, None,
                "老师，既然说大星系中心普遍藏着超大质量黑洞，为什么近邻的三角座星系 M 33 却几乎测不出黑洞？",
                "婉宁把前面 M 32 和 M 33 的对比连起来了，问得非常有科研洞察力！秘密就在“星系有没有中心核球”，我们直接并排对照。", "S2",
                "记住黑洞质量紧跟的是经典核球而不是星系盘，M 32 与 M 33 的巨大反差就彻底讲通了。我们回到刚才的课程完成收尾总结。", "S31",
                "M 32 vs M 33：为什么并不是所有星系都有超大质量黑洞？",
                ("M 32 虽然个头不大，但整体是一个致密的经典椭圆/核球结构，恒星速度弥散高，核心实测藏着约两百五十万倍太阳质量的超大质量黑洞。",
                 "M 32（致密核球）：核区速度弥散陡升，实证存在约 2.5×10⁶ M_☉ 黑洞",
                 "M 32 致密核球 → 实测 2.5×10⁶ M_☉ 黑洞"),
                ("而 M 33 几乎是一个纯圆盘星系、缺少经典中心核球，核区速度弥散仅每秒二十公里，给出黑洞质量上限极低（不足一千五百倍太阳质量），证明黑洞是与星系核球协同演化的。",
                 "M 33（纯盘无核球）：速度弥散仅 20 km/s，黑洞上限 < 1500 M_☉",
                 "M 33 纯盘无核球 → 黑洞上限极低"),
                "答疑小结 · 黑洞与星系核球协同演化",
                ["黑洞质量严格关联星系经典核球质量与速度弥散 σ（M–σ 关系）", "纯盘无核球星系（如 M 33）未经历剧烈并合建核球，因此缺乏超大黑洞"],
                {
                    "template": "compare_live_sim",
                    "left": {
                        "badge": "M 32 · 致密核球星系", "tone": "gold",
                        "code_lines": ["结构形态：致密椭圆星系（纯经典核球）", "实测黑洞质量：M_BH ≈ 2.5 × 10⁶ M_☉"],
                        "meter": {"label": "核区引力势与黑洞置信度", "value_pct": 94.0, "status_text": "明确探测到百万太阳质量黑洞", "caption": "多代动力学建模一致证实中心存在致密暗天体"},
                    },
                    "right": {
                        "badge": "M 33 · 纯盘无核球星系", "tone": "accent",
                        "code_lines": ["结构形态：纯旋涡盘，几乎无经典中心核球", "核区速度弥散：σ ≈ 20 km/s（极低）"],
                        "meter": {"label": "中心超大黑洞质量上限", "value_pct": 6.0, "status_text": "M_BH < 1500 M_☉（几乎无黑洞）", "caption": "有力证明超大黑洞伴随星系核球而非星系盘共同成长"},
                    },
                },
            ),
        ],
    },

    # =========================================================================
    # 08_bio: BIO 4 Environmental Grain & r/K Selection (3 Q&As)
    # =========================================================================
    {
        "slug": "08_bio",
        "group": "uniform_10",
        "course_tag": "景观生态",
        "course_code": "BIO 4 / 4H",
        "theme_id": "botanical_emerald",
        "total_slides": 3,
        "base_video": str(VIDU_FINAL / "08_bio_emerald_vidu_1080p24.mp4"),
        "run_slug": "08_bio",
        "episodes": [
            _ep(
                "c08_q1", "P1+ · 实时答疑 #1", "zhiyan", 1, None,
                "老师，环境粒度听起来像是地形本身的属性，为什么同一片森林对老鹰是细粒、对小鸟却是粗粒？",
                "知妍一眼就点破了景观生态学最容易误解的概念！环境粒度其实是一个相对比例，要看生物活动半径和斑块尺寸谁大谁小。", "S5",
                "记住粒度是“斑块尺寸除以生物活动尺度”，以后判断任何物种的生境感知都不会出错。我们回到刚才的课程看具体鸟类案例。", "S10",
                "环境粒度为何因物种而异？活动尺度与斑块尺寸之比",
                ("当生物的活动范围远小于单个生境斑块时，它一辈子可能只待在一两块林地里，斑块边界显得巨大无比，对它而言环境就是“粗粒”的。",
                 "活动范围 << 斑块尺寸 → 终身居于少数斑块内（粗粒感知）",
                 "小活动半径 / 大斑块 = 粗粒环境"),
                ("当大型猛禽一天就能飞越几十块农田、林地和草甸时，各种生境高频交替掠过，对它而言整片大地被揉成了均匀拼接的“细粒”环境。",
                 "活动范围 >> 斑块尺寸 → 高频跨越多种斑块（细粒感知）",
                 "大活动半径 / 小斑块 = 细粒环境"),
                "答疑小结 · 生态粒度的尺度相对性",
                ["环境粒度不是地形固定标签，而是生物移动尺度与斑块尺度的比值", "同一景观下，体型小、活动窄者感知为粗粒；活动广者感知为细粒"],
                {
                    "template": "compare_live_sim",
                    "left": {
                        "badge": "粗粒感知 · 小尺度活动物种", "tone": "warn",
                        "code_lines": ["代表物种：卡罗来纳鹪鹩（领地仅数公顷）", "尺度比：活动半径 << 景观斑块尺寸"],
                        "meter": {"label": "单生境停留占比", "value_pct": 92.0, "status_text": "长期固守单一斑块，对局部剧变极敏感", "caption": "更倾向演化出专化适应策略，依赖特定微生境质量"},
                    },
                    "right": {
                        "badge": "细粒感知 · 广域巡航物种", "tone": "ok",
                        "code_lines": ["代表物种：红尾鹰（高空巡猎跨越数平方公里）", "尺度比：活动半径 >> 景观斑块尺寸"],
                        "meter": {"label": "跨斑块综合利用度", "value_pct": 95.0, "status_text": "高频穿梭多类斑块，按景观平均质量取食", "caption": "更倾向广谱通才策略，抗单块局部扰动能力更强"},
                    },
                },
            ),
            _ep(
                "c08_q2", "P2+ · 实时答疑 #2", "mingyuan", 2, None,
                "老师，红尾鹰和卡罗来纳鹪鹩生活在同一个破碎化的栖息地里，哪一种更容易受到森林砍伐冲击？",
                "明远把生态原理直接连到了保护生物学实战！我们拉出课件第 2 页的原图对照，看看生境破碎化如何给两种鸟带来完全不同的考验。", "S2",
                "做自然保护区规划时，既要留够大片连通核心林保护专化小鸟，也要维护廊道服务广域猛禽。我们回到刚才的课程看 r 与 K 生活史策略。", "S6",
                "生境破碎化冲击：广域通才（红尾鹰）vs 局域专才（鹪鹩）",
                ("对活动范围极小的卡罗来纳鹪鹩，一旦所居林块被公路或砍伐切碎，个体很难跨过开阔危险区迁移到远处新林地，局部灭绝风险会骤然上升。",
                 "卡罗来纳鹪鹩（粗粒专才）：迁移受阻，单块森林破碎即可致命",
                 "粗粒小鸟 → 对单块森林完整度高度敏感"),
                ("而红尾鹰凭宽广飞行能力把林地边缘与开阔草地当作互补猎场，反而能整合多种破碎斑块资源，但仍需足够大的总有效面积维持顶级捕食者能量需求。",
                 "红尾鹰（细粒广域）：可利用农林交错带，但依赖宏观总面积",
                 "细粒猛禽 → 依赖大尺度景观总面积与连通性"),
                "答疑小结 · 保护生物学中的多尺度规划",
                ["粗粒专才物种急需连续大块核心生境，减少边缘效应与阻隔", "细粒广域物种需要宏观生态廊道与充足总面积以保障食物网能量"],
                {
                    "template": "figure_zoom_callout",
                    "image_path": _slide_png("08_bio", 2),
                    "figure_caption": "原课件 BIO 4 第 2 页：红尾鹰与卡罗来纳鹪鹩的尺度依赖感知",
                    "focus_rects": [[0.06, 0.16, 0.44, 0.68], [0.50, 0.16, 0.44, 0.68]],
                    "card0": {"badge": "局域专才 · 卡罗来纳鹪鹩", "tone": "danger", "title": "林块破碎即失去全部家园", "desc": "跨斑块扩散能力弱，森林内部被割裂后会迅速引发局域种群孤立衰退。"},
                    "card1": {"badge": "广域巡航 · 红尾鹰", "tone": "ok", "title": "跨斑块整合但受总承载力约束", "desc": "能同时利用林缘筑巢与草地捕猎，但在宏观尺度仍受总猎物密度限制。"},
                },
            ),
            _ep(
                "c08_q3", "P3+ · 实时答疑 #3", "zhiyan", 3, None,
                "老师，r-策略和 K-策略除了记“生得多还是养得精”，在种群增长曲线上怎么一眼看出来？",
                "知妍问到了生态学模型里最经典的曲线对照！我们直接在坐标系里把两条动态增长曲线画出来，两条截然不同的命运轨迹一秒就分清。", "S5",
                "记住 r 代表拼命冲增速、K 代表稳守环境天花板，整个生活史权衡就彻底装进脑子里了。我们回到刚才的课程完成全讲总结。", "S31",
                "r-策略 vs K-策略：动态种群增长曲线直观对照",
                ("r-策略物种瞄准高内禀增长率 r，遇到灾后空地等不稳定环境时呈陡峭指数级暴涨，短时间抢占资源；一旦环境恶化便急剧崩盘，呈现大起大落的“脉冲曲线”。",
                 "r-策略（脉冲暴涨暴跌）：不稳环境中高速增殖抢占先机，抗波动弱",
                 "r-策略：高速指数冲刺 + 大起大落"),
                ("K-策略物种面对稳定但拥挤的环境，沿逻辑斯蒂 S 型曲线平稳爬升，最终贴近环境容纳量 K 维持长期动态平衡，把能量重点投入后代存活率与种内竞争力。",
                 "K-策略（S 型稳态贴近 K）：少生精育，长期稳定于环境容纳量附近",
                 "K-策略：S 型逻辑斯蒂增长 → 稳守容纳量 K"),
                "答疑小结 · 增长速率 r 与容纳量 K 的演化权衡",
                ["r-策略适应不可预测的扰动环境：早熟、多产、低抚育、种群剧烈波动", "K-策略适应稳定饱和环境：晚熟、少产、高抚育、紧贴环境容纳量 K 竞争"],
                {
                    "template": "plot_and_curve_live",
                    "plot_badge": "种群规模 N(t) 动态增长曲线对比", "right_badge": "生活史策略核心权衡",
                    "left_tone": "warn", "right_tone": "ok",
                    "x_label": "时间 t", "y_label": "种群数量 N",
                    "ref_line_y": 0.78, "ref_line_label": "环境容纳量 K（Carrying Capacity）",
                    "curves": [
                        {"name": "K-策略 (逻辑斯蒂 S 曲线)", "color": "#34D399", "fn": "k_selected_logistic"},
                        {"name": "r-策略 (暴涨暴跌脉冲)", "color": "#F59E0B", "fn": "r_selected_exp"},
                    ],
                    "annotations": [{"u": 0.52, "v": 0.90, "label": "r-策略冲高回落"}, {"u": 0.80, "v": 0.78, "label": "K-策略稳态贴近 K"}],
                    "insights": [
                        {"tone": "warn", "title": "r-策略：数量取胜（如杂草、昆虫）", "desc": "把能量押注在爆发繁殖速率 r，抢在环境剧变前扩散后代。"},
                        {"tone": "ok", "title": "K-策略：质量取胜（如大象、猛禽）", "desc": "长期在饱和线 K 附近激烈竞争，高亲代抚育换取高存活率。"},
                        {"tone": "accent", "title": "连续谱：无绝对二分", "desc": "自然界多数生物位于 r 与 K 连续谱的中间平衡位置。"},
                    ],
                },
            ),
        ],
    },

    # =========================================================================
    # 09_astro_bbn: Big Bang Nucleosynthesis (Option A Uniform New Base, 3 Q&As)
    # =========================================================================
    {
        "slug": "09_astro_bbn",
        "group": "uniform_10",
        "course_tag": "原初核合成",
        "course_code": "ASTRO BBN",
        "theme_id": "cosmos_indigo",
        "total_slides": 3,
        "base_video": str(VIDU_FINAL / "09_astro_bbn_cosmos_vidu_1080p24.mp4"),
        "run_slug": "09_astro_bbn",
        "episodes": [
            _ep(
                "c09_q1", "P1+ · 实时答疑 #1", "haoran", 1, None,
                "老师，大爆炸原初核合成产出了好几种轻元素，为什么天文学家偏偏把氘氢比 D/H 当成最灵敏的宇宙重子秤？",
                "浩然这个问题抓住了 BBN 理论曲线的灵魂！只要对比氦四和氘随重子密度的斜率，一眼就能明白为什么氘最灵敏。", "S5",
                "记住氘越怕重子撞击就烧得越干净、曲线最陡，以后看施拉姆丰度图一眼就能抓到核心。我们回到刚才的课程看类星体光谱实测。", "S10",
                "宇宙重子秤：为何氘氢比 D/H 对重子密度 η 最灵敏？",
                ("氦四的丰度曲线非常平缓，重子密度变化一倍，氦四占比只挪动不到百分之一；而氘核结合能极脆弱，重子越稠密，核碰撞越频繁，氘就会迅速聚变成氦四而被烧掉。",
                 "重子越密碰撞越猛，脆弱的氘核被大量烧成氦-4，D/H 曲线陡峭单调下滑",
                 "D/H 随 η 急剧陡降 → 极高测量灵敏度"),
                ("更重要的是，恒星内部只会消耗氘、几乎无法净产出氘，所以遥远低金属度气云里测到的氘直接保留了宇宙最初三分钟的原始印记，斜率最陡、反推 η 误差最小。",
                 "恒星只耗不产氘 + 理论斜率极陡 → 测准 D/H 即可高精度锁定 Ω_B h²",
                 "无恒星污染 + 陡峭斜率 → 精准称出重子密度"),
                "答疑小结 · 为什么选 D/H 做重子密度计",
                ["D/H 随重子光子比 η 近似满足幂律陡降（∝ η^-1.6），读数分辨力远胜 ⁴He", "宇宙演化中恒星只破坏氘而不制造氘，原始低金属度云团忠实保留原初值"],
                {
                    "template": "plot_and_curve_live",
                    "plot_badge": "轻元素丰度随重子光子比 η 变化曲线", "right_badge": "灵敏度对比拆解",
                    "left_tone": "accent", "right_tone": "ok",
                    "x_label": "重子光子比 η = n_b / n_γ（向右重子更稠密）", "y_label": "丰度",
                    "curves": [
                        {"name": "D/H（陡峭单调下降）", "color": "#38BDF8", "fn": "bbn_deuterium"},
                        {"name": "⁴He 质量比 Y_p（平缓）", "color": "#A78BFA", "fn": "bbn_helium"},
                    ],
                    "annotations": [{"u": 0.62, "v": 0.22, "label": "CMB 交汇处 D/H ≈ 2.5×10^-5"}],
                    "insights": [
                        {"tone": "accent", "title": "斜率决定标尺精度", "desc": "D/H 曲线极陡，微小观测误差仅对应极窄的重子密度区间。"},
                        {"tone": "violet", "title": "⁴He 曲线平缓难做秤", "desc": "氦-4 主要受中子质子比冻结时刻控制，对重子密度变化不敏感。"},
                        {"tone": "ok", "title": "纯原始化石同位素", "desc": "氘结合能仅 2.2 MeV，在恒星中只被燃烧消耗，无二次增丰污染。"},
                    ],
                },
            ),
            _ep(
                "c09_q2", "P2+ · 实时答疑 #2", "siyu", 2, None,
                "老师，1994 年 Songaila 团队和 1996 年 Tytler 团队同样看类星体吸收谱，为什么测出的氘丰度差出将近十倍？",
                "思语观察得特别犀利！那场 1990 年代的“高氘低氘大论战”是观测天文学的经典一课，我们直接把课件第 2 页原图放大对照。", "S2",
                "多条莱曼系谱线加金属线协同定标，就是排除前景假信号的铁律。我们回到刚才的课程看凯克望远镜 HIRES 最终一锤定音。", "S6",
                "1994 vs 1996 大论战：单线误判与多线定标之别",
                ("氘比氢重一倍，莱曼阿尔法吸收线只向蓝端偏了短短 82 公里每秒。1994 年只看单条饱和的 Ly-α 线时，视线中一团偶然同速的前景氢云正好叠在蓝移 82 公里处，被误当成超强氘信号。",
                 "1994 年单线拟合易被蓝移 −82 km/s 处的前景氢云假信号污染",
                 "单线拟合 → 前景氢云冒充强氘吸收"),
                ("1996 年 Tytler、Fan 与 Burles 同时拉通 Ly-α 到 Ly-13 共十余条高阶不饱和谱线，再拿硅、碳金属线锚定云团精确速度结构，彻底剔除假信号，锁定低氘真值。",
                 "1996 年多阶莱曼系 + Si/C 金属线定速，精准剔除污染锁定 D/H ≈ 2.5×10^-5",
                 "多阶莱曼 + 金属线 → 锁定真实低氘丰度"),
                "答疑小结 · 破解高红移氘丰度争议",
                ["氘吸收线仅蓝移 82 km/s，单条饱和 Ly-α 极易混入前景氢云假象", "高阶不饱和莱曼系结合窄金属线速度锚定，成为现代精密测氘标准"],
                {
                    "template": "figure_zoom_callout",
                    "image_path": _slide_png("09_astro_bbn", 2),
                    "figure_caption": "原课件 ASTRO BBN 第 2 页：Songaila (1994) vs Tytler, Fan & Burles (1996)",
                    "focus_rects": [[0.04, 0.08, 0.42, 0.50], [0.50, 0.06, 0.48, 0.78]],
                    "card0": {"badge": "1994 · 单线易混叠", "tone": "danger", "title": "−82 km/s 前景氢云伪装", "desc": "单条 Ly-α 深度饱和，视线中偶然蓝移的弱氢云被误判为高达 2×10^-4 的氘信号。"},
                    "card1": {"badge": "1996 · 多线精密拆解", "tone": "ok", "title": "Ly-α~Ly-13 + Si/C 联合锁定", "desc": "借助高阶非饱和莱曼线和窄金属吸收线分离速度组分，确立低氘真值。"},
                },
            ),
            _ep(
                "c09_q3", "P3+ · 实时答疑 #3", "haoran", 3, None,
                "老师，大爆炸核合成发生在宇宙三分钟，微波背景在三十八万年，两者测出的重子密度竟然能完全重合，这说明什么？",
                "浩然问到了现代大爆炸宇宙学最硬核的交叉互验！两套物理原理完全独立、相隔三十八万年却指向同一个数字，我们来看对照。", "S5",
                "两大独立宇宙探针精准汇合，是大爆炸理论最坚实的支柱之一。我们回到刚才的课程完成收尾总结。", "S31",
                "相隔 38 万年的双探针交汇：BBN 与 CMB 为何高度一致？",
                ("BBN 测量的是宇宙诞生最初三分钟内的强弱核相互作用与核反应截面，靠类星体遥远原始气云里的氘吸收线反推重子密度，完全不依赖声波振荡理论。",
                 "探针一（t ≈ 3 min）：核物理反应截面 + 类星体氘吸收谱 → Ω_B h² ≈ 0.022",
                 "BBN（3 分钟核物理）→ Ω_B h² ≈ 0.022"),
                ("CMB 测量的是三十八万年后电磁力主导的声学振荡奇偶峰高比。两套截然不同的物理学跨越五个数量级时间，却测出完全重合的重子占比约 4.9%，强力证实大爆炸热史模型自洽无误。",
                 "探针二（t ≈ 38 万年）：电磁声学功率谱 → Ω_B h² ≈ 0.0224，双探针精准重合",
                 "CMB（38 万年声学）→ 高度吻合 4.9%"),
                "答疑小结 · 宇宙学最经典的独立交叉验证",
                ["BBN（核物理，3 分钟）与 CMB（声学电磁物理，38 万年）机制完全独立", "两者测得的普通重子物质占比精确吻合在 ~5%，同时反向确证暗物质非重子本质"],
                {
                    "template": "compare_live_sim",
                    "left": {
                        "badge": "探针 A · BBN 原初核合成 (t ≈ 3 min)", "tone": "accent",
                        "code_lines": ["主导物理：核反应截面 + 弱相互作用冻结", "观测手段：Keck HIRES 类星体 D/H 吸收谱"],
                        "meter": {"label": "测得重子密度参数 Ω_B h²", "value_pct": 88.0, "status_text": "Ω_B h² = 0.022 ± 0.001（占比 ~4.9%）", "caption": "直接称出宇宙诞生最初几分钟锁定的全部重子总数"},
                    },
                    "right": {
                        "badge": "探针 B · CMB 微波背景 (t ≈ 38 万年)", "tone": "ok",
                        "code_lines": ["主导物理：引力势阱 + 光子重子声学振荡", "观测手段：WMAP / Planck 奇偶声学峰高比"],
                        "meter": {"label": "测得重子密度参数 Ω_B h²", "value_pct": 89.0, "status_text": "Ω_B h² = 0.0224 ± 0.0002（精准重合！）", "caption": "跨越 38 万年两套独立物理学完美对账，确证大爆炸标准模型"},
                    },
                },
            ),
        ],
    },

    # =========================================================================
    # 10_ai_nn: Chapter 4 Neural Networks Basics (Option A Uniform New Base, 4 Q&As)
    # =========================================================================
    {
        "slug": "10_ai_nn",
        "group": "uniform_10",
        "course_tag": "神经网络基础",
        "course_code": "AI CH04 / NN",
        "theme_id": "tech_cyan",
        "total_slides": 50,
        "base_video": str(VIDU_FINAL / "10_ai_nn_tech_vidu_1080p24.mp4"),
        "run_slug": "10_ai_nn",
        "episodes": [
            _ep(
                "c10_q1", "P14+ · 实时答疑 #1", "siyu", 14, None,
                "老师，单层感知机都能轻松学会与门和或门了，为什么偏偏死活解决不了异或 XOR 问题？",
                "思语问到了引发第一次人工智能寒冬的著名难题！我们直接从几何上画直线来看，为什么一条线怎么摆都切不开异或四个点。", "S5",
                "记住单层只画一条直线、多层通过隐藏层把空间折弯就能一刀切开，MLP 的意义就全通透了。我们回到刚才的课程进入多层感知机。", "S10",
                "异或 XOR 难题：单层感知机几何死结与 MLP 破局",
                ("把异或四个输入点画在二维平面上：(0,0) 和 (1,1) 输出零，(0,1) 和 (1,0) 输出一，同色点正好卡在正方形对角线上，你无论怎么旋转挪动单条直线都不可能把它们干净切开。",
                 "单层感知机仅有一条线性边界，无法切开对角分布的 XOR 四个点",
                 "单条直线无法切开对角分布样本"),
                ("多层感知机加入一层隐藏神经元，相当于先用两条直线（与非门和或门）把二维输入映射到新的隐藏特征空间，原本对角纠缠的点瞬间排成线性可分，输出层一刀就能完美切开！",
                 "MLP 隐藏层执行非线性空间重排，将纠缠样本映射为线性可分",
                 "隐藏层特征映射 → 空间折弯一刀切开"),
                "答疑小结 · 为什么深度学习必须有多层隐藏层",
                ["单层线性分类器本质只是单个超平面，面对非线性可分数据（如 XOR）无解", "多层感知机用隐藏层组合多条边界实现空间变换，突破线性表达天花板"],
                {
                    "template": "compare_live_sim",
                    "left": {
                        "badge": "单层感知机 · 单条直线几何死结", "tone": "danger",
                        "code_lines": ["(0,0)->0, (1,1)->0   [主对角线]", "(0,1)->1, (1,0)->1   [副对角线]"],
                        "meter": {"label": "XOR 最高分类准确率", "value_pct": 75.0, "status_text": "封顶 75%（必错 1 个角点，永不收敛）", "caption": "无论怎么调权重 w_1, w_2, b，单条直线至多切对 3 个点", "dial_label": "线性不可分", "jitter": True},
                    },
                    "right": {
                        "badge": "多层感知机 MLP · 隐藏层升维破局", "tone": "ok",
                        "nodes": [{"title": "输入 (x1,x2)", "sub": "原始对角纠缠"}, {"title": "隐藏层 h1,h2", "sub": "OR 与 NAND 变换"}, {"title": "输出层 AND", "sub": "100% 线性切开"}],
                        "meter": {"label": "XOR 分类准确率", "value_pct": 100.0, "status_text": "100% 完美切分（非线性空间折叠）", "caption": "隐藏层负责“扭转坐标系”，输出层负责“线性切分”"},
                    },
                },
            ),
            _ep(
                "c10_q2", "P23+ · 实时答疑 #2", "linchuan", 23, None,
                "老师，早期的 Sigmoid 函数光滑又好求导，为什么现在的深层神经网络反而普遍改用带折角的 ReLU？",
                "林川问到了深度学习从浅层迈向百层大模型的关键转折点！我们把两条函数曲线摆在同一个坐标系里，一眼就能看出梯度死在哪里。", "S2",
                "记住 ReLU 在正半轴让梯度一路畅通无阻且计算极快，激活函数选型就彻底清楚了。我们回到刚才的课程继续看 Swish 函数。", "S6",
                "Sigmoid vs ReLU：深层网络为何改用 ReLU 破除梯度消失？",
                ("Sigmoid 曲线在绝对值大于四以后几乎拉成水平直线，导数最大值也只有 0.25；深层网络反向传播连续乘上十几层小于 0.25 的数，梯度传到底层早已衰减成零、权重完全学不动。",
                 "Sigmoid 导数上限仅 0.25 且两端饱和，多层连乘迅速触发梯度消失",
                 "Sigmoid 导数 ≤ 0.25 → 多层连乘梯度消失"),
                ("ReLU 在正半轴是一条斜率恒等于 1 的笔直斜线，无论叠多少层梯度相乘都不会缩水；而且只需一次取最大值比较、不需算指数，计算速度成倍提升并自带稀疏激活优势。",
                 "ReLU 正半轴导数恒为 1，极大缓解梯度消失且计算无指数开销",
                 "ReLU 正区导数 = 1 → 深层梯度畅通高速"),
                "答疑小结 · 激活函数演进的底层动力",
                ["Sigmoid 饱和区斜率趋零，是早期深层网络难以训练的核心元凶", "ReLU 以恒定单位斜率与极低算力开销打开了深度网络训练大门"],
                {
                    "template": "plot_and_curve_live",
                    "plot_badge": "激活函数形态对比：Sigmoid vs ReLU", "right_badge": "深层梯度回传拆解",
                    "left_tone": "accent", "right_tone": "ok",
                    "x_label": "净输入 z = w·x + b", "y_label": "激活输出",
                    "curves": [
                        {"name": "ReLU: max(0, z)", "color": "#34D399", "fn": "relu"},
                        {"name": "Sigmoid: 1/(1+e^-z)", "color": "#F87171", "fn": "sigmoid"},
                    ],
                    "annotations": [{"u": 0.78, "v": 0.65, "label": "ReLU 斜率恒 = 1（不衰减）"}, {"u": 0.85, "v": 0.88, "label": "Sigmoid 饱和斜率 ≈ 0"}],
                    "insights": [
                        {"tone": "danger", "title": "Sigmoid 梯度连乘衰减", "desc": "每经过一层梯度至少缩小 4 倍，10 层连乘衰减至百万分之一。"},
                        {"tone": "ok", "title": "ReLU 正区梯度无损直通", "desc": "正半轴导数恒定为 1，同时把负激活置零带来高效稀疏表示。"},
                        {"tone": "accent", "title": "工程小贴士：避开死神经元", "desc": "学习率过大易让 ReLU 落入永久负区，可用 LeakyReLU 或 Swish 缓解。"},
                    ],
                },
            ),
            _ep(
                "c10_q3", "P36+ · 实时答疑 #3", "mingyuan", 36, None,
                "老师，神经网络动辄几百万个权重，反向传播到底是怎么精准算出每一个权重该调大还是调小的？",
                "明远问到了深度学习最核心的引擎！反向传播本质上就是把输出层的总误差，借微积分链式法则像接力棒一样一层层分摊回每个权重。", "S5",
                "记住正向算预测存缓存、反向乘局部导数传误差，反向传播算法就再也不是黑盒。我们回到刚才的课程继续看正则化防过拟合。", "S10",
                "反向传播（Backprop）：百万权重的梯度是如何精准分摊的？",
                ("第一步前向传播把输入层层送达输出，算出预测与真实标签的总损失，并顺手缓存每一层的中间激活值，为反推导数留好原材料。",
                 "前向传播：逐层计算预测与损失 L，并缓存每层激活值供反推使用",
                 "前向计算损失 L + 缓存中间激活"),
                ("第二步从输出损失出发，利用链式法则将上游传来的误差梯度乘上本层局部导数，就能算出每个权重对总误差的责任大小，再沿负梯度方向各调各的权重。",
                 "反向传播：上游梯度 × 局部导数 = 各权重梯度，实现全网精准归责更新",
                 "链式法则逐层回传 → 精准归责更新权重"),
                "答疑小结 · 反向传播两阶段协同",
                ["前向算损失、存中间量；反向从终点往回套链式法则避免重复求导", "复杂度与前向传播同量级，使百万乃至百亿参数联合训练成为现实"],
                {
                    "template": "mechanism_flow_pipeline",
                    "stages": [
                        {"title": "前向计算", "sub": "输入 → 隐藏 → 预测", "tone": "accent"},
                        {"title": "损失评估", "sub": "L = Loss(ŷ, y)", "tone": "warn"},
                        {"title": "链式反传", "sub": "∂L/∂w = 上游 × 局部", "tone": "violet"},
                        {"title": "梯度更新", "sub": "w ← w − η·∂L/∂w", "tone": "ok"},
                    ],
                    "left": {
                        "badge": "前向传播 · 算误差并存中间态", "tone": "accent",
                        "formula": "z^(l) = W^(l)a^(l-1) + b^(l),   a^(l) = σ(z^(l))",
                        "bullets": ["从左向右逐层推进，评估当前权重预测有多偏", "缓存每层 z 与 a，供反向求导直接复用"],
                    },
                    "right": {
                        "badge": "反向传播 · 链式法则逐层分责", "tone": "ok",
                        "formula": "∂L / ∂W^(l) = (∂L / ∂z^(l)) · (a^(l-1))^T",
                        "bullets": ["每层只需把上游误差乘上本层导数再传给前一层", "一次反向扫描同步拿到全网所有权重的精确更新方向"],
                    },
                },
            ),
            _ep(
                "c10_q4", "P45+ · 实时答疑 #4", "wanning", 45, None,
                "老师，有些模型准确率高达 99% 听起来已经逆天了，为什么老师还强调一定要看召回率和 F1 分数？",
                "婉宁问到了实战落地最容易翻车的评估陷阱！遇到极度不平衡的数据，一个什么都不干的“偷懒模型”也能拿 99% 准确率，我们算笔账。", "S2",
                "记住类别不平衡时绝不单看准确率，把精确率、召回率和 F1 一起拉出来看，模型好坏瞬间现原形。我们回到刚才的课程继续看数据集划分。", "S31",
                "99% 准确率的陷阱：类别不平衡下为何必须看 Recall 与 F1？",
                ("假设一千名体检者里只有十名真正患病、九百九十名健康。一个把所有人一律判健康的“瞎猜模型”，准确率高达惊人的 99%，但十名病人全被漏掉，召回率直接为零！",
                 "1000 人仅 10 阳性时，全判阴性准确率达 99%，但病人漏报 100%（Recall=0）",
                 "准确率 99% 假象 → Recall = 0% 全漏报"),
                ("引入 F1 分数作为精确率与召回率的调和平均后，只要任意一项拉垮，F1 就会立刻暴跌趋近于零，一眼识破偏科偷懒模型，逼着网络真正学出识别少数类的本领。",
                 "调和平均 F1 对短板极敏感：Recall=0 则 F1=0，立刻戳穿偷懒模型",
                 "F1 = 2PR/(P+R) → 短板暴露无遗"),
                "答疑小结 · 类别不平衡场景的指标选型",
                ["正负样本悬殊时，高准确率极易掩盖对少数关键类别的完全失效", "漏报代价高盯 Recall，误报代价高盯 Precision，综合平衡必看 F1"],
                {
                    "template": "formula_step_derivation",
                    "left_badge": "精确率、召回率与 F1 公式", "right_badge": "1000 例疾病筛查实战拆账",
                    "left_tone": "accent", "right_tone": "ok",
                    "formula_steps": [
                        {"label": "准确率 Accuracy", "expr": "Acc = (TP + TN) / Total", "note": "易被海量阴性 TN 撑高，掩盖漏报"},
                        {"label": "召回率 Recall", "expr": "R = TP / (TP + FN)", "note": "真实病人里到底成功找出了几成"},
                        {"label": "调和平均 F1", "expr": "F1 = 2 · P · R / (P + R)", "note": "P 与 R 必须双高，任一偏低都会拽垮 F1"},
                    ],
                    "worked_title": "样本分布：10 名真实患者 + 990 名健康人",
                    "example_rows": [
                        {"lhs": "偷懒全判健康", "arrow_txt": "TP=0, FN=10", "rhs": "Acc=99% 但 R=0, F1=0!", "color": "#F87171"},
                        {"lhs": "合格筛查模型", "arrow_txt": "TP=9, FP=3", "rhs": "P=75%, R=90%, F1=81.8%", "color": "#34D399"},
                        {"lhs": "评估铁律", "arrow_txt": "短板敏感", "rhs": "不平衡任务首选 PR 与 F1", "color": "#FACC15"},
                    ],
                    "result_badge": "核心警示：99% 准确率可能是 0 分废模型，必须联合检验 F1",
                },
            ),
        ],
    },

    # =========================================================================
    # 11_nankai_physics: Nankai University Physics Vector Kinematics (Option B, 3 Q&As)
    # =========================================================================
    {
        "slug": "11_nankai_physics",
        "group": "option_b_reuse",
        "course_tag": "大学物理",
        "course_code": "NANKAI PHYS",
        "theme_id": "math_obsidian",
        "total_slides": 24,
        "base_video": str(ROOT / "fh/smartcourse/deliverables/unified_v2_production/nankai_physics_24slides_repair_v26/final_lecture.mp4"),
        "run_slug": None,
        "episodes": [
            _ep(
                "c11_q1", "P5+ · 实时答疑 #1", "haoran", 5, 91.5,
                "老师，位移的大小 |Δr| 和质点走过的路程 Δs，什么时候相等、什么时候一定不相等？",
                "浩然问到了运动学开篇最容易混的一对概念！位移只看起点到终点的有向直线，路程则要一米一米累加真实走过的弯路，我们来对照看。", "S5",
                "分清矢量直线位移和标量真实轨迹长度，后面算平均速度和平均速率就绝不会混。我们回到刚才的课程继续学习矢量导数。", "S10",
                "位移大小 |Δr| vs 路程 Δs：何时相等，何时严格不等？",
                ("只有在质点沿单方向做直线运动、绝不拐弯也绝不折返时，起点到终点的直线距离才恰好等于轨迹总长度，即 |Δr| = Δs。",
                 "仅单向直线运动无折返时，位移大小才严格等于路程 |Δr| = Δs",
                 "单向直线无折返 → |Δr| = Δs"),
                ("只要运动轨迹出现弯曲，或者在直线上掉头折返，两点间线段总短于曲线和折线，必然严格满足 |Δr| < Δs；绕操场跑完一圈回到原点时，路程四百米而位移为零！",
                 "曲线运动或直线折返必有 |Δr| < Δs；回到起点时位移为零但路程非零",
                 "弯曲或折返 → |Δr| < Δs（绕圈位移 = 0）"),
                "答疑小结 · 位移与路程的核心边界",
                ["位移 Δr = r₂ − r₁ 是只管首尾的矢量，路程 Δs 是累加真实轨迹的标量", "普遍不等式 |Δr| ≤ Δs 恒成立，等号仅在单向直线运动中取到"],
                {
                    "template": "compare_live_sim",
                    "left": {
                        "badge": "特例 · 单向直线运动", "tone": "ok",
                        "code_lines": ["x(0) = 0m  →  单向直行  →  x(t) = 100m", "|Δr| = 100m,   Δs = 100m   (严格相等)"],
                        "meter": {"label": "|Δr| / Δs 比值", "value_pct": 100.0, "status_text": "比值 = 1.0（位移大小等于路程）", "caption": "要求既不转弯也不回头，瞬时微元 dr 方向始终一致"},
                    },
                    "right": {
                        "badge": "常态 · 曲线或往返折返", "tone": "warn",
                        "code_lines": ["操场跑 1 圈回起点：Δs = 400m，但 Δr = 0!", "普遍规律：|Δr| < Δs（微元极限 |dr| = ds）"],
                        "meter": {"label": "|Δr| / Δs 典型比值", "value_pct": 38.0, "status_text": "严格小于 1（闭环路径跌至 0）", "caption": "切记：平均速度大小 ≠ 平均速率，只有瞬时速率等于瞬时速度大小", "jitter": True},
                    },
                },
            ),
            _ep(
                "c11_q2", "P11+ · 实时答疑 #2", "linchuan", 11, 203.0,
                "老师，课件里把加速度 dv/dt 用链式法则改写成 v·dv/dx，做物理题时什么情况下非用这个技巧不可？",
                "林川抓住了大学物理最实用的微积分绝招！当题目只给加速度随位置变化的关系 a(x)、根本没提时间 t 时，这招一秒就能把时间消掉，来看推导。", "S2",
                "记住“已知 a(x) 求 v(x) 就请出 v·dv/dx”，运动学积分题立刻化繁为简。我们回到刚才的课程继续看速度方程算例。", "S6",
                "微积分消时神技：何时用 a = v · (dv / dx)？",
                ("正常情况下若已知加速度随时间变化 a(t)，直接对时间积分就能得出速度 v(t)；但如果遇到弹簧弹力、万有引力这类只与空间位置 x 有关的力，a 是 x 的函数、无法直接对 t 积分。",
                 "已知 a(x) 不含时间 t 时，常规 ∫a(t)dt 无法直接下笔积分",
                 "已知 a(x) 缺时间 t → 直接积分受阻"),
                ("套用链式法则把 dv/dt 写成 (dv/dx)·(dx/dt) = v·dv/dx 后，分离变量得到 v·dv = a(x)·dx，两边一积分直接得出速度与位置的解析关系，完美绕开时间 t！",
                 "分离变量得 v·dv = a(x)·dx，直接积出 ½(v² − v₀²) = ∫a(x)dx",
                 "v·dv = a(x)·dx → 消去 t 一步积出 v(x)"),
                "答疑小结 · 运动学链式消时技巧",
                ["看到 a(x) 求 v(x)（不含时间 t），立即启用 a = v · dv/dx 分离变量", "两边积分后左侧自然冒出 ½v²，这正是后面动能定理的数学雏形"],
                {
                    "template": "formula_step_derivation",
                    "left_badge": "链式法则消去时间 t 推导", "right_badge": "典型物理场景对照",
                    "left_tone": "accent", "right_tone": "ok",
                    "formula_steps": [
                        {"label": "加速度定义", "expr": "a = dv / dt", "note": "当题干只给 a(x) 时无法直接对 t 积分"},
                        {"label": "插入位置微元 dx", "expr": "a = (dv / dx) · (dx / dt) = v · (dv / dx)", "note": "利用 v = dx/dt 巧妙消去时间微分 dt"},
                        {"label": "分离变量积分", "expr": "∫ v dv = ∫ a(x) dx  ⇒  ½(v² − v₀²) = ∫ a(x) dx", "note": "一步打通速度与位置，无缝衔接动能定理"},
                    ],
                    "worked_title": "常见物理问题选法速查",
                    "example_rows": [
                        {"lhs": "已知 a(t)", "arrow_txt": "直接对 t 积", "rhs": "v(t) = v₀ + ∫ a(t)dt", "color": "#38BDF8"},
                        {"lhs": "已知 a(x)", "arrow_txt": "v·dv = a(x)dx", "rhs": "直接解出 v(x) 关系", "color": "#34D399"},
                        {"lhs": "已知 a(v)", "arrow_txt": "dv/a(v) = dt", "rhs": "空气阻力求终端速度", "color": "#FACC15"},
                    ],
                    "result_badge": "口诀：见 a(x) 消时间，v·dv/dx 一步通向动能形式",
                },
            ),
            _ep(
                "c11_q3", "P15+ · 实时答疑 #3", "siyu", 15, 348.0,
                "老师，算出来 t=2 秒时速度是 −8 m/s，这个负号是说物体速度比零还慢吗？",
                "思语这个问题帮全班避了一个超级高频的物理坑！矢量里的负号根本不代表数值小，而是清清楚楚告诉你它掉头往反方向冲了，我们对比看。", "S5",
                "以后答物理大题算出负的速度或加速度，一定顺手补写一句“方向沿坐标轴负向”，卷面规范一分不丢。我们回到刚才的课程继续看复合求导。", "S31",
                "矢量符号辨析：v = −8 m/s 的负号究竟代表什么？",
                ("在纯标量（如温度 −8℃）里负号代表比零低；但在一维运动矢量表达式中，正负号纯粹是方向标签：正号表示沿 x 轴正方向运动，负号表示沿 x 轴负方向反向飞驰。",
                 "矢量正负号仅标示方向：−8 m/s 表示沿 x 轴负向运动，绝非比零小",
                 "负号 = 沿 x 轴负方向运动"),
                ("比较快慢要看速度的绝对值也就是速率：t=1 秒时 v₁ = 0 物体正好刹停在折返点，而 t=2 秒时 v₂ = −8 m/s 速率已飙升到每秒八米，比零快得多！",
                 "快慢看绝对值速率：|−8 m/s| = 8 m/s > 0 m/s（已掉头加速反向运动）",
                 "速率 |v₂| = 8 m/s >> |v₁| = 0 m/s"),
                "答疑小结 · 物理矢量结果的规范表达",
                ["矢量表达式中的正负号只表示相对所选坐标轴的指向，不代表快慢大小", "求矢量物理量时，大小（绝对值）与方向必须同时交代清楚"],
                {
                    "template": "compare_live_sim",
                    "left": {
                        "badge": "误解 · 当成标量比大小", "tone": "danger",
                        "code_lines": ["错误直觉：−8 < 0  ⇒  以为比静止还慢", "后果：漏写方向、错判加速还是减速"],
                        "meter": {"label": "概念偏差风险", "value_pct": 88.0, "status_text": "混淆矢量方向与数值大小", "caption": "当速度与加速度同为负号时，物体其实在反向越跑越快！", "dial_label": "标矢混淆", "jitter": True},
                    },
                    "right": {
                        "badge": "正解 · 大小与方向分离解读", "tone": "ok",
                        "code_lines": ["v(t) = 8 − 8t ：t=1s 刹停折返，t=2s 时 v = −8 m/s", "规范答法：速率 8 m/s，方向沿 x 轴负向"],
                        "meter": {"label": "t=2s 真实瞬时速率", "value_pct": 100.0, "status_text": "|v| = 8 m/s（与初速同快，方向相反）", "caption": "物理结论牢记：同号加速、异号减速，矢量必标方向"},
                    },
                },
            ),
        ],
    },

    # =========================================================================
    # 12_grad_descent: Optimization Gradient Descent (Option B, 3 Q&As)
    # =========================================================================
    {
        "slug": "12_grad_descent",
        "group": "option_b_reuse",
        "course_tag": "梯度下降法",
        "course_code": "OPT / GD",
        "theme_id": "botanical_emerald",
        "total_slides": 4,
        "base_video": str(ROOT / "fh/smartcourse/deliverables/videos/02_optimization_grad_descent_1080p.mp4"),
        "run_slug": None,
        "episodes": [
            _ep(
                "c12_q1", "P2+ · 实时答疑 #1", "linchuan", 2, 56.8,
                "老师，二次函数迭代里的收缩因子 |1 − 2η| < 1 是怎么推出来的，为什么一超过 1 就会炸掉？",
                "林川问到了梯度下降稳定性理论的根基！只要把二次函数梯度代进更新公式做一步化简，等比数列的公比瞬间就浮出水面了。", "S5",
                "记住公比绝对值小于一才能越缩越小，学习率上限的来历就彻底明白了。我们回到刚才的课程继续观察学习率增大引发的振荡。", "S10",
                "收缩因子 |1 − 2η| < 1：梯度下降收敛与发散的分水岭",
                ("对二次损失 L(w) = w²，梯度 g(w) = 2w。代入一步更新公式 w_{t+1} = w_t − η·2w_t，提取公因式立刻化简为 w_{t+1} = (1 − 2η)·w_t，这就是一个公比为 (1−2η) 的等比数列。",
                 "迭代化简为等比数列 w_t = (1 − 2η)^t · w_0，公比决定生死",
                 "w_t = (1 − 2η)^t · w_0"),
                ("只有当公比绝对值 |1 − 2η| < 1（即 0 < η < 1）时，t 次方才会稳步衰减至零点极小值；一旦 η > 1，公比绝对值大于一，每步误差按指数级越跳越远直接发散爆炸！",
                 "0 < η < 1 误差衰减收敛；η = 0.5 一步归零；η > 1 指数发散爆炸",
                 "|1 − 2η| < 1 收敛 · |1 − 2η| > 1 发散"),
                "答疑小结 · 等比公比与学习率安全区间",
                ["二次目标下每步误差按公比 (1 − 2η) 缩放，收敛充要条件为 0 < η < 1", "η = 0.5 时公比恰为零实现一步归零，超过上界 1 则触发指数发散"],
                {
                    "template": "formula_step_derivation",
                    "left_badge": "等比收缩因子推导", "right_badge": "不同学习率 η 命运对照",
                    "left_tone": "accent", "right_tone": "ok",
                    "formula_steps": [
                        {"label": "目标与梯度", "expr": "L(w) = w²,   g(w) = dL/dw = 2w", "note": "极小值点位于 w* = 0"},
                        {"label": "提取公因式", "expr": "w_{t+1} = w_t − η(2w_t) = (1 − 2η) w_t", "note": "每一步参数距谷底的距离乘以 (1 − 2η)"},
                        {"label": "t 步通项公式", "expr": "w_t = (1 − 2η)^t · w_0", "note": "收敛充要条件：|1 − 2η| < 1 ⇔ 0 < η < 1"},
                    ],
                    "worked_title": "四种典型学习率 η 的迭代行为",
                    "example_rows": [
                        {"lhs": "η = 0.15", "arrow_txt": "公比 +0.7", "rhs": "单调平稳滑向谷底", "color": "#34D399"},
                        {"lhs": "η = 0.50", "arrow_txt": "公比 0.0", "rhs": "一步精准直达 w*=0", "color": "#38BDF8"},
                        {"lhs": "η = 0.90", "arrow_txt": "公比 −0.8", "rhs": "左右跨谷振荡慢收敛", "color": "#FBBF24"},
                        {"lhs": "η = 1.10", "arrow_txt": "公比 −1.2", "rhs": "越跳越高发散爆炸!", "color": "#F87171"},
                    ],
                    "result_badge": "安全红线：0 < η < 2/L（本例曲率 L=2，上限 η < 1）",
                },
            ),
            _ep(
                "c12_q2", "P3+ · 实时答疑 #2", "siyu", 3, 90.0,
                "老师，当学习率调到 0.9 时明明还在收敛区间里，为什么参数轨迹会在抛物线两侧左右来回反弹振荡？",
                "思语观察得特别细！公比虽然绝对值小于一，但一旦跨过 0.5 变成负数，每迈一步就会直接冲过谷底跳到对面坡上，我们看曲线动态演示。", "S2",
                "看到训练损失曲线像锯齿一样上下剧烈震荡，第一反应就该把学习率往下调。我们回到刚才的课程看完最终误差对比。", "S6",
                "跨谷振荡机理：为什么 η = 0.9 会引发左右锯齿反弹？",
                ("当学习率在 0.5 到 1.0 之间时，收缩因子 1 − 2η 落入 (−1, 0) 负区间。比如 η = 0.9 时公比等于 −0.8，每迭代一次参数 w 都会强行变号、跨过极小值零点冲上对面山坡。",
                 "0.5 < η < 1 时公比 1 − 2η < 0，每步变号跨过谷底左右反复横跳",
                 "公比 = −0.8 < 0 → 跨过谷底左右变号"),
                ("尽管每次跳跃幅度都在缩小至原来的 0.8 倍、最终仍能勉强落回谷底，但大量步数白白浪费在来回折返上，收敛速度比温和步长慢得多。",
                 "振荡虽最终趋稳，但六步后损失仍远高于平稳下降，效率大打折扣",
                 "锯齿振荡白耗步数 → 应适当调小学习率"),
                "答疑小结 · 负公比导致的跨谷振荡",
                ["η ∈ (0, 0.5) 公比为正，沿单侧山坡平稳滑降无振荡", "η ∈ (0.5, 1.0) 公比为负，步子迈太大冲过谷底引发低效锯齿振荡"],
                {
                    "template": "plot_and_curve_live",
                    "plot_badge": "抛物线损失曲面 L(w) = w² 与振荡轨迹", "right_badge": "步长区间诊断",
                    "left_tone": "warn", "right_tone": "ok",
                    "x_label": "参数 w（中心 w* = 0 为谷底极小值）", "y_label": "损失 L(w)",
                    "curves": [{"name": "二次损失曲线 L(w) = w²", "color": "#38BDF8", "fn": "parabola_loss"}],
                    "annotations": [{"u": 0.50, "v": 0.14, "label": "谷底 w* = 0（η>0.5 必跨过此点）"}],
                    "insights": [
                        {"tone": "ok", "title": "温和区 0 < η ≤ 0.5：单侧滑降", "desc": "公比 1−2η ≥ 0，参数始终停在同侧平稳逼近零点。"},
                        {"tone": "warn", "title": "振荡区 0.5 < η < 1：跨谷锯齿", "desc": "步长过大冲过头，在左右两壁之间来回反弹浪费迭代。"},
                        {"tone": "danger", "title": "失控区 η ≥ 1：梯度爆炸", "desc": "每跳一次离谷底更远，损失函数迅速飙升溢出。"},
                    ],
                },
            ),
            _ep(
                "c12_q3", "P4+ · 实时答疑 #3", "mingyuan", 4, 122.8,
                "老师，既然二次函数里取 η = 1/L 就能一步直达谷底，真实训练神经网络为什么不能直接套这个最优步长？",
                "明远这个问题问出了从理想数学题到真实深度学习工程的鸿沟！真实损失曲面是上亿维的崇山峻岭，处处曲率天差地别，我们来并排对比。", "S5",
                "理解了曲率多变与自适应步长的必要性，梯度下降这一整章就融会贯通了。我们回到刚才的课程完成全节收尾。", "S31",
                "理想二次碗 vs 真实深度网络：为何无法一步算出最优步长？",
                ("理想一维抛物线处处曲率恒定且已知为 L=2，所以能精确算出 η = 1/L = 0.5 一步到位；但真实深度神经网络有亿级参数，损失地形既非凸又在各个方向陡缓悬殊。",
                 "真实网络非凸高维，不同方向曲率相差百万倍，不存在统一的一步最优 η",
                 "亿维非凸地形 + 曲率剧变 → 无固定一步最优"),
                ("因此工程实践中结合学习率余弦衰减、动量加速以及 Adam 自适应优化器，为每个参数按历史梯度动态估算局部曲率并独立缩放步长，既防振荡又提速度。",
                 "工程破局：动量抑制峡谷振荡 + Adam 按参数自适应缩放局部步长",
                 "动量 + Adam 自适应步长 → 稳健高效收敛"),
                "答疑小结 · 从理论一步收敛到工程优化器",
                ["计算真实高维网络精确二阶曲率（Hessian 逆）算力开销不可承受", "现代深度学习采用学习率调度 + Momentum / Adam 近似自适应曲率"],
                {
                    "template": "compare_live_sim",
                    "left": {
                        "badge": "理想一维二次碗 · 恒定曲率 L", "tone": "accent",
                        "code_lines": ["曲率 L = L''(w) = 2（全局常数且已知）", "直接令 η = 1/L = 0.5 → 一步直达极小值"],
                        "meter": {"label": "理论解析步长可行性", "value_pct": 100.0, "status_text": "仅限极简凸二次函数有效", "caption": "一旦维度升至百万且曲面扭曲，全局固定最优步长即刻失效"},
                    },
                    "right": {
                        "badge": "真实深度网络 · 亿维非凸峡谷", "tone": "ok",
                        "nodes": [{"title": "陡峭维度", "sub": "缩小步长防振荡"}, {"title": "平缓维度", "sub": "放大步长提速"}, {"title": "Adam + 调度", "sub": "稳健穿越鞍点"}],
                        "meter": {"label": "自适应优化器稳健度", "value_pct": 94.0, "status_text": "按参数实时估计局部曲率动态调步长", "caption": "结合 Warmup 与余弦退火，成为大模型训练通用标准"},
                    },
                },
            ),
        ],
    },
]


# Tier-2 Bespoke Scientific, Physics, Geometry, Astro, AI & CS Mechanism Animations (19 episodes across all 12 courses)
EPISODE_MECHANISM_MAP: dict[str, str] = {
    "c01_q1": "stanax_event_loop_sim",
    "c01_q4": "stanax_rubberband_canvas",
    "c02_q1": "prob_sample_space_crop",
    "c03_q2": "wpi_bar_vs_hist_morph",
    "c04_q1": "ill_recursive_tree_growth",
    "c05_q1": "oregon_3d_basis_span",
    "c05_q2": "oregon_4x4_homogeneous_shear",
    "c05_q4": "oregon_matrix_order_3d",
    "c06_q1": "astro_cmb_standard_ruler",
    "c06_q3": "astro_baryon_spring_osc",
    "c07_q1": "texas_quasar_light_cone",
    "c07_q2": "texas_accretion_disk_sim",
    "c08_q1": "bio_habitat_grain_sim",
    "c09_q1": "bbn_deuterium_reaction_sim",
    "c10_q1": "ai_xor_space_warp_sim",
    "c10_q3": "ai_backprop_network_sim",
    "c11_q1": "physics_displacement_vs_path",
    "c12_q1": "gd_parabola_regimes_sim",
    "c12_q2": "gd_zigzag_osc_sim",
}
for _c in COURSES:
    for _ep in _c["episodes"]:
        if _ep["id"] in EPISODE_MECHANISM_MAP:
            _ep["mechanism_id"] = EPISODE_MECHANISM_MAP[_ep["id"]]


def get_resolved_courses(selected_slugs: set[str] | None = None) -> list[dict[str, Any]]:
    """Return courses with exact slide-boundary `insert_time_s` resolved from each course's render_timeline.json."""
    out: list[dict[str, Any]] = []
    for c in COURSES:
        if selected_slugs and c["slug"] not in selected_slugs:
            continue
        c_copy = {**c, "episodes": []}
        for ep in c["episodes"]:
            ep_copy = dict(ep)
            if ep_copy["insert_time_s"] is None and c["run_slug"]:
                ep_copy["insert_time_s"] = resolve_slide_cut_time(c["run_slug"], ep_copy["insert_after_page"])
            c_copy["episodes"].append(ep_copy)
        out.append(c_copy)
    return out


if __name__ == "__main__":
    tot_eps = sum(len(c["episodes"]) for c in COURSES)
    tot_mech = sum(1 for c in COURSES for e in c["episodes"] if e.get("mechanism_id"))
    print(f"Configured {len(COURSES)} courses, {tot_eps} total live-danmaku Q&A episodes ({tot_mech} Tier-2 custom mechanisms)!")
    for c in COURSES:
        tpls = [e.get("mechanism_id") or e["board_spec"]["template"] for e in c["episodes"]]
        print(f"  {c['slug']:18s} ({c['group']:14s}) theme={c['theme_id']:17s} eps={len(c['episodes'])} tpls={tpls}")
