(() => {
  "use strict";

  const state = {
    token: null,
    user: null,
    courseId: "ai_ch04_mp_neuron",
    course: null,
    sandboxType: "mp_neuron",
    sessionId: "sess_" + Math.random().toString(36).slice(2, 10),
    currentSlide: 1,
    theta: { weights: [0.6, 0.5, 0.4], threshold: 1.0, input_a: [1, 1, 0], input_b: [0, 1, 0] },
    prevTheta: null,
    activeTurn: null,
    activeExamReviewId: "",
    pendingGateQuestion: null,
    pendingGatePauseS: 0,
    quizShownAt: 0,
    mediaRecorder: null,
    recordedChunks: [],
    danmakuTimer: null,
    fullAudioPoller: null,
    remedAudioPoller: null,
    lipsyncPoller: null,
  };

  const $ = (id) => document.getElementById(id);

  function fmtSec(s) {
    const v = Math.max(0, Number(s) || 0);
    const m = Math.floor(v / 60);
    const r = Math.floor(v % 60);
    return `${String(m).padStart(2, "0")}:${String(r).padStart(2, "0")}`;
  }

  function esc(str) {
    return String(str ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;");
  }

  async function api(url, opts = {}) {
    const headers = Object.assign({}, opts.headers || {});
    if (state.token && !headers.Authorization && !headers.authorization) {
      headers.Authorization = `Bearer ${state.token}`;
    }
    const res = await fetch(url, Object.assign({}, opts, { headers }));
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.detail || data.error || `HTTP ${res.status}`);
    return data;
  }

  function apiPost(url, body) {
    return api(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  }

  // -------------------- Auth --------------------
  async function doLogin(username, password) {
    const res = await apiPost("/api/auth/login", { username, password });
    state.token = res.token;
    state.user = res.user;
    $("loginModal").hidden = true;
    $("userPill").textContent = `${res.user.display_name} (${res.user.role === "teacher" ? "教师" : "学生"})`;
    if ($("navTeacherBench")) {
      $("navTeacherBench").hidden = res.user.role !== "teacher";
    }
    await loadCourses();
    await selectCourse(state.courseId);
    if (res.user.role === "teacher") {
      switchView("teacher-bench");
    } else {
      switchView("student-learn");
    }
  }

  function switchView(viewId) {
    if (viewId === "teacher-bench" && state.user?.role !== "teacher") {
      alert("仅教师账号可进入教师工作台，请点击右上角切换教师账号登录。");
      return;
    }
    document.querySelectorAll(".nav-btn").forEach((b) => b.classList.toggle("active", b.dataset.view === viewId));
    document.querySelectorAll(".view").forEach((v) => v.classList.toggle("active", v.id === `view-${viewId}`));
    if (viewId === "student-review") refreshForgettingView();
    if (viewId === "teacher-bench") {
      refreshHeatmap();
      refreshGpuStatus();
      refreshPronHistory();
    }
  }

  // -------------------- Course Loading --------------------
  async function loadCourses() {
    const data = await api("/api/courses");
    const sel = $("courseSelect");
    sel.innerHTML = (data.courses || [])
      .map((c) => `<option value="${esc(c.course_id)}">${esc(c.title)}</option>`)
      .join("");
    sel.value = state.courseId;
  }

  async function selectCourse(courseId) {
    state.courseId = courseId;
    const c = await api(`/api/courses/${courseId}`);
    state.course = c;
    state.sandboxType = c.sandbox_type || "mp_neuron";
    state.theta = JSON.parse(JSON.stringify(c.default_sandbox_params || { weights: [0.6, 0.5, 0.4], threshold: 1.0, input_a: [1, 1, 0], input_b: [0, 1, 0] }));
    configureSandboxMode(state.sandboxType);
    $("topCourseTitle").textContent = c.title;
    $("topCourseTitle").title = c.title;
    $("courseSelect").value = courseId;

    const vid = $("mainCourseVideo");
    if (c.slide_pngs?.["1"] || c.slide_pngs?.[1]) {
      vid.poster = c.slide_pngs["1"] || c.slide_pngs[1];
    }
    if (c.video_ready && c.video_url) {
      $("videoBuildingOverlay").hidden = true;
      if (vid.getAttribute("data-src") !== c.video_url) {
        vid.src = c.video_url;
        vid.setAttribute("data-src", c.video_url);
        vid.load();
      }
    } else {
      $("videoBuildingOverlay").hidden = false;
    }

    renderChapterStrip();
    updateSlideDisplay(1);
    await refreshStudentProfile();
  }

  function renderChapterStrip() {
    const slides = state.course?.timeline?.slides || state.course?.storyboard_slides || [];
    $("chapterStrip").innerHTML = slides
      .map((sl) => {
        const tStart = sl.global_start_s ?? sl.start_s ?? 0;
        return `<button type="button" class="chap-btn ${sl.page === state.currentSlide ? "active" : ""}" data-page="${sl.page}" data-time="${tStart}">P${sl.page} ${esc(sl.section || sl.headline || "")}</button>`;
      })
      .join("");
    $("chapterStrip").querySelectorAll(".chap-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const pg = Number(btn.dataset.page);
        const t = Number(btn.dataset.time) || 0;
        updateSlideDisplay(pg);
        const vid = $("mainCourseVideo");
        if (vid.readyState >= 1) {
          vid.currentTime = t + 0.05;
        }
      });
    });
  }

  function updateSlideDisplay(pageNum) {
    state.currentSlide = pageNum;
    const slides = state.course?.timeline?.slides || state.course?.storyboard_slides || [];
    const sl = slides.find((x) => Number(x.page) === Number(pageNum)) || slides[0];
    $("curSlideBadge").textContent = `第 ${pageNum} / ${slides.length || 9} 页`;
    $("refSlideNum").textContent = `第 ${pageNum} 页`;
    if (sl) {
      $("curSlideTitle").textContent = sl.headline || sl.section || "";
      $("curConceptBadge").textContent = `概念: ${sl.concept_id || "mp_concept"}`;
    }
    const pngUrl = state.course?.slide_pngs?.[String(pageNum)] || state.course?.slide_pngs?.[pageNum];
    const refImg = $("refSlideImg");
    let refNote = $("refSlideEmptyNote");
    if (pngUrl) {
      refImg.hidden = false;
      refImg.src = pngUrl;
      if (refNote) refNote.hidden = true;
    } else {
      refImg.hidden = true;
      refImg.removeAttribute("src");
      if (!refNote) {
        refNote = document.createElement("div");
        refNote.id = "refSlideEmptyNote";
        refNote.style.cssText = "padding:18px 12px;color:#94a3b8;font-size:12px;text-align:center;";
        refImg.parentElement.appendChild(refNote);
      }
      refNote.hidden = false;
      refNote.textContent = "本专题微课由分镜直接生成 1080p24 画面（无外部上传 PPTX 静图）";
    }
    $("chapterStrip").querySelectorAll(".chap-btn").forEach((b) => b.classList.toggle("active", Number(b.dataset.page) === Number(pageNum)));
  }

  // -------------------- Student Profile & Sidebar --------------------
  async function refreshStudentProfile() {
    const sid = state.user?.role === "student" ? state.user.user_id : "20240101";
    const prof = await api(`/api/student/${sid}/profile?course_id=${encodeURIComponent(state.courseId)}`);
    $("logCountTag").textContent = `${prof.interaction_log_count || 0} 条持久化日志`;

    const kgNodes = state.course?.knowledge_graph?.nodes || [];
    $("kgList").innerHTML = kgNodes
      .map((n) => {
        const st = prof.states?.[n.id] || { mastery: 0.48, retention_score: 0.48, misconceptions: [] };
        const pct = Math.round(st.retention_score * 100);
        const weakCls = st.retention_score < 0.62 ? "weak" : "";
        return `
          <div class="kg-item ${weakCls}">
            <div class="bar-top"><strong>${esc(n.name)}</strong><span class="mono">${pct}%</span></div>
            <div class="bar-track"><div class="bar-fill ${pct < 62 ? "warn" : ""}" style="width:${pct}%"></div></div>
            <div style="color:var(--muted);margin-top:3px;">${esc(n.summary)}</div>
          </div>
        `;
      })
      .join("");

    // Live 5D state bars for current concept
    const curConcept = (state.course?.storyboard_slides || []).find((s) => s.page === state.currentSlide)?.concept_id || "threshold_step";
    const st = prof.states?.[curConcept] || Object.values(prof.states || {})[0] || { mastery: 0.48, attention: 0.8, engagement: 0.72, cognitive_load: 0.42, retention_score: 0.48 };
    const dims = [
      ["概念掌握度 mastery", st.mastery, false],
      ["专注度 attention", st.attention, false],
      ["参与度 engagement", st.engagement, false],
      ["认知负荷 load", st.cognitive_load, st.cognitive_load >= 0.7],
      ["记忆保持度 retention", st.retention_score, st.retention_score < 0.62],
    ];
    $("liveStateBars").innerHTML = dims
      .map(([lbl, v, w]) => `
        <div class="bar-row">
          <div class="bar-top"><span>${lbl}</span><span class="mono">${Math.round(v * 100)}%</span></div>
          <div class="bar-track"><div class="bar-fill ${w ? "warn" : ""}" style="width:${Math.round(v * 100)}%"></div></div>
        </div>`)
      .join("");

    const turns = prof.recent_turns || [];
    $("recentActivity").innerHTML = turns.length
      ? turns.slice(0, 8).map((t) => `
          <div class="act-item">
            <div><strong>P${t.slide_page}</strong> [${esc(t.lang)}] ${esc(t.question_text.slice(0, 34))}</div>
            <div style="color:var(--muted);">档位:${esc(t.depth_tier)} · 延迟:${Math.round(t.fast_latency_ms)}ms · ${t.completed ? "已回主课" : "进行中"}</div>
          </div>`).join("")
      : `<div class="act-item" style="color:var(--muted);">暂无互动记录，请在左侧发起语音或文字提问。</div>`;
  }

  // -------------------- Interactive Multi-Course Sandbox SVG & Sliders --------------------
  function configureSandboxMode(sbType) {
    state.sandboxType = sbType || "mp_neuron";
    const isGeneric = state.sandboxType === "generic_concept";
    $("slidersMp").hidden = state.sandboxType !== "mp_neuron";
    $("slidersGd").hidden = state.sandboxType !== "gradient_descent";
    $("slidersAct").hidden = state.sandboxType !== "activation_fn";
    if ($("genericConceptBox")) $("genericConceptBox").hidden = !isGeneric;
    if ($("sandboxVizWrap")) $("sandboxVizWrap").hidden = isGeneric;
    const titles = {
      mp_neuron: "实时交互 M-P 神经元参数沙箱（5+1 视觉高亮联动）",
      gradient_descent: "实时交互梯度下降沙箱（L(w)=w² 学习率与收敛轨迹）",
      activation_fn: "实时交互激活函数对比沙箱（Sigmoid vs ReLU / LeakyReLU）",
      generic_concept: "当前学科概念推演与知识要点视图（通用课程自适应）",
    };
    $("sandboxTitle").textContent = titles[state.sandboxType] || titles.generic_concept;
  }

  function syncSlidersToTheta(th, sbType) {
    const mode = sbType || state.sandboxType || "mp_neuron";
    state.theta = JSON.parse(JSON.stringify(th || {}));
    if (mode === "generic_concept") {
      return;
    }
    if (mode === "gradient_descent") {
      $("slLr").value = th.learning_rate ?? 0.25; $("valLr").textContent = Number($("slLr").value).toFixed(2);
      $("slW0").value = th.w0 ?? 2.0; $("valW0").textContent = Number($("slW0").value).toFixed(1);
      $("slSteps").value = th.steps ?? 6; $("valSteps").textContent = String($("slSteps").value);
    } else if (mode === "activation_fn") {
      $("slZ").value = th.z ?? 1.2; $("valZ").textContent = Number($("slZ").value).toFixed(1);
      $("slAlpha").value = th.alpha ?? 0.1; $("valAlpha").textContent = Number($("slAlpha").value).toFixed(2);
    } else {
      $("slW1").value = th.weights[0]; $("valW1").textContent = th.weights[0].toFixed(1);
      $("slW2").value = th.weights[1]; $("valW2").textContent = th.weights[1].toFixed(1);
      $("slW3").value = th.weights[2]; $("valW3").textContent = th.weights[2].toFixed(1);
      $("slTh").value = th.threshold;  $("valTh").textContent = th.threshold.toFixed(1);
    }
  }

  function renderSandboxSnapshot(snap) {
    if (!snap) return;
    const sbType = snap.sandbox_type || state.sandboxType || "mp_neuron";
    configureSandboxMode(sbType);
    syncSlidersToTheta(snap.theta, sbType);
    const d = snap.d;

    if (sbType === "generic_concept") {
      $("gateKindBadge").textContent = "通用概念推演";
      const kgNodes = state.course?.knowledge_graph?.nodes || [];
      const curSl = (state.course?.storyboard_slides || []).find((s) => Number(s.page) === Number(state.currentSlide));
      const box = $("genericConceptBox");
      if (box) {
        box.hidden = false;
        box.innerHTML = `
          <div><strong>当前课件主题：</strong>${esc(state.course?.title || d.course_title || "")}（第 ${state.currentSlide} 页）</div>
          ${curSl ? `<div style="margin-top:6px;"><strong>本页要点：</strong>${esc(curSl.headline || "")} — ${esc(curSl.subhead || "")}</div>` : ""}
          <div style="margin-top:8px;"><strong>关联知识图谱节点：</strong></div>
          <ul style="margin:4px 0 0 18px;padding:0;line-height:1.6;">
            ${kgNodes.slice(0, 4).map((n) => `<li><strong>${esc(n.name)}</strong>：${esc(n.summary)}</li>`).join("") || "<li>结合上方 Qwen4 实时解答完成下方概念确认测验</li>"}
          </ul>
        `;
      }
      return;
    }

    if (sbType === "gradient_descent") {
      $("gateKindBadge").textContent = d.regime_zh || "梯度下降";
      $("sandboxMetrics").innerHTML = [
        ["学习率 η", d.learning_rate],
        ["收缩因子 |1-2η|", d.contraction_factor],
        ["初始 w₀", d.w0],
        ["终值 w_T", d.w_final],
        ["终损失 L(w_T)", d.loss_final],
        ["演化行为", d.regime_zh],
      ].map(([l, v]) => `<div class="metric-chip">${l}: <span class="mono">${esc(v)}</span></div>`).join("");

      const traj = snap.trajectory || [];
      const mapX = (w) => 210 + Math.max(-4.5, Math.min(4.5, w)) * 38;
      const mapY = (l) => 165 - Math.min(18, l) * 7.2;
      let curvePts = [];
      for (let w = -4.2; w <= 4.21; w += 0.25) curvePts.push(`${mapX(w).toFixed(1)},${mapY(w * w).toFixed(1)}`);
      const trajPts = traj.map((pt) => `${mapX(pt.w).toFixed(1)},${mapY(pt.loss).toFixed(1)}`).join(" ");
      $("neuronSvg").innerHTML = `
        <text x="14" y="20" fill="#7dd3fc" font-size="12" font-weight="700">二次损失曲线 L(w)=w² 与迭代轨迹</text>
        <line x1="30" y1="165" x2="395" y2="165" stroke="#475569" stroke-width="1.5"/>
        <line x1="210" y1="28" x2="210" y2="172" stroke="#475569" stroke-dasharray="3 3"/>
        <polyline points="${curvePts.join(" ")}" fill="none" stroke="#22d3ee" stroke-width="2.5"/>
        <polyline points="${trajPts}" fill="none" stroke="#f59e0b" stroke-width="2.2"/>
        ${traj.map((pt, idx) => `<circle cx="${mapX(pt.w)}" cy="${mapY(pt.loss)}" r="${idx === traj.length - 1 ? 6 : 4}" fill="${idx === traj.length - 1 ? "#4ade80" : "#fbbf24"}" stroke="#fff" stroke-width="1.2"/>`).join("")}
      `;
      const maxL = Math.max(1, ...traj.map((p) => p.loss));
      const lossPts = traj.map((pt, i) => `${(40 + (i / Math.max(1, traj.length - 1)) * 290).toFixed(1)},${(156 - Math.min(1, pt.loss / maxL) * 110).toFixed(1)}`).join(" ");
      $("stepSvg").innerHTML = `
        <text x="14" y="20" fill="#7dd3fc" font-size="12" font-weight="700">损失 L(w_t) 随步数 t 变化</text>
        <line x1="40" y1="156" x2="335" y2="156" stroke="#475569" stroke-width="1.5"/>
        <polyline points="${lossPts}" fill="none" stroke="${d.converges ? "#4ade80" : "#f87171"}" stroke-width="3"/>
        <text x="180" y="178" text-anchor="middle" fill="#fde047" font-size="11">|1-2η| = ${d.contraction_factor} (${d.converges ? "< 1 收敛" : ">= 1 发散/震荡"})</text>
      `;
      $("truthTable").innerHTML = `
        <thead><tr><th>步数 t</th><th>参数 w_t</th><th>梯度 g(w_t)=2w_t</th><th>损失 L(w_t)=w_t²</th></tr></thead>
        <tbody>${traj.slice(0, 7).map((r) => `<tr><td class="mono">${r.t}</td><td class="mono">${r.w}</td><td class="mono">${r.grad}</td><td class="mono">${r.loss}</td></tr>`).join("")}</tbody>
      `;
      return;
    }

    if (sbType === "activation_fn") {
      $("gateKindBadge").textContent = d.status_zh || "激活函数对比";
      $("sandboxMetrics").innerHTML = [
        ["输入 z", d.z],
        ["Sigmoid(z)", d.sigmoid],
        ["Sigmoid'(z)", d.sigmoid_grad],
        ["ReLU(z)", d.relu],
        ["ReLU'(z)", d.relu_grad],
        ["LeakyReLU(z)", d.leaky_relu],
      ].map(([l, v]) => `<div class="metric-chip">${l}: <span class="mono">${esc(v)}</span></div>`).join("");

      const mapX = (z) => 36 + ((z + 6) / 12) * 350;
      const mapY = (v) => 152 - Math.max(-1.2, Math.min(4.5, v)) * 26;
      let sigPts = [], reluPts = [], lrPts = [];
      for (let z = -6; z <= 6.01; z += 0.3) {
        const s = 1 / (1 + Math.exp(-z));
        sigPts.push(`${mapX(z).toFixed(1)},${mapY(s).toFixed(1)}`);
        reluPts.push(`${mapX(z).toFixed(1)},${mapY(Math.max(0, z)).toFixed(1)}`);
        lrPts.push(`${mapX(z).toFixed(1)},${mapY(z >= 0 ? z : d.alpha * z).toFixed(1)}`);
      }
      const zx = mapX(d.z);
      $("neuronSvg").innerHTML = `
        <text x="14" y="20" fill="#7dd3fc" font-size="12" font-weight="700">输出曲线：Sigmoid (青) vs ReLU (黄) vs LeakyReLU (绿)</text>
        <line x1="36" y1="152" x2="390" y2="152" stroke="#475569" stroke-width="1.4"/>
        <line x1="${mapX(0)}" y1="28" x2="${mapX(0)}" y2="174" stroke="#475569" stroke-dasharray="3 3"/>
        <polyline points="${sigPts.join(" ")}" fill="none" stroke="#22d3ee" stroke-width="2.5"/>
        <polyline points="${lrPts.join(" ")}" fill="none" stroke="#4ade80" stroke-width="2" stroke-dasharray="4 2"/>
        <polyline points="${reluPts.join(" ")}" fill="none" stroke="#fbbf24" stroke-width="2.8"/>
        <line x1="${zx}" y1="28" x2="${zx}" y2="174" stroke="#f87171" stroke-dasharray="3 2"/>
        <circle cx="${zx}" cy="${mapY(d.relu)}" r="6" fill="#fbbf24" stroke="#fff" stroke-width="1.5"/>
        <circle cx="${zx}" cy="${mapY(d.sigmoid)}" r="5" fill="#22d3ee" stroke="#fff" stroke-width="1.5"/>
      `;
      let sgPts = [];
      for (let z = -6; z <= 6.01; z += 0.3) {
        const s = 1 / (1 + Math.exp(-z));
        const g = s * (1 - s);
        sgPts.push(`${(36 + ((z + 6) / 12) * 296).toFixed(1)},${(156 - g * 105).toFixed(1)}`);
      }
      const gx = 36 + ((d.z + 6) / 12) * 296;
      $("stepSvg").innerHTML = `
        <text x="14" y="20" fill="#7dd3fc" font-size="12" font-weight="700">导数对比：Sigmoid'(最大0.25) vs ReLU'(0/1)</text>
        <line x1="36" y1="156" x2="335" y2="156" stroke="#475569" stroke-width="1.4"/>
        <polyline points="36,156 184,156 184,51 332,51" fill="none" stroke="#fbbf24" stroke-width="2.8"/>
        <polyline points="${sgPts.join(" ")}" fill="none" stroke="#22d3ee" stroke-width="2.5"/>
        <line x1="${gx}" y1="32" x2="${gx}" y2="164" stroke="#f87171" stroke-dasharray="3 2"/>
        <text x="180" y="178" text-anchor="middle" fill="#fde047" font-size="11">z=${d.z} → σ'=${d.sigmoid_grad} | ReLU'=${d.relu_grad}</text>
      `;
      $("truthTable").innerHTML = `
        <thead><tr><th>激活函数</th><th>当前输出 f(${d.z})</th><th>当前导数 f'(${d.z})</th><th>梯度特性</th></tr></thead>
        <tbody>
          <tr><td>Sigmoid</td><td class="mono">${d.sigmoid}</td><td class="mono">${d.sigmoid_grad}</td><td>最大导数 0.25，|z| 大时梯度消失</td></tr>
          <tr class="hl-row"><td>ReLU</td><td class="mono">${d.relu}</td><td class="mono">${d.relu_grad}</td><td>z&gt;0 导数恒为 1，z&lt;0 易失活</td></tr>
          <tr><td>LeakyReLU (α=${d.alpha})</td><td class="mono">${d.leaky_relu}</td><td class="mono">${d.leaky_relu_grad}</td><td>负半轴保留斜率 α 防止死区</td></tr>
        </tbody>
      `;
      return;
    }

    const dd = snap.delta_d || {};
    $("gateKindBadge").textContent = `两输入等效: ${snap.gate_2d.kind}`;

    // Metric chips with 5+1 warm highlight on changed fields
    const chips = [
      ["样本 A z_A", d.z_a, "z_a"],
      ["样本 A 输出 y_A", d.y_a, "y_a"],
      ["样本 B z_B", d.z_b, "z_b"],
      ["样本 B 输出 y_B", d.y_b, "y_b"],
      ["B 裕度 z_B - θ", d.margin_b, "margin_b"],
      ["迁移样本 C 输出 y_C", snap.transfer_c.y, ""],
    ];
    $("sandboxMetrics").innerHTML = chips
      .map(([lbl, val, key]) => {
        const ch = key && dd[key] ? "changed" : "";
        const oldStr = key && dd[key] ? ` (${dd[key].old}→${val})` : ` ${val}`;
        return `<div class="metric-chip ${ch}">${lbl}: <span class="mono">${oldStr}</span></div>`;
      })
      .join("");

    // SVG 1: Neuron Graph
    const w = snap.theta.weights;
    const bAct = d.y_b === 1;
    $("neuronSvg").innerHTML = `
      <text x="14" y="20" fill="#7dd3fc" font-size="12" font-weight="700">M-P 神经元实时信号图（样本 B=[0,1,0]）</text>
      ${[0, 1, 2].map((i) => {
        const y = 55 + i * 48;
        const active = snap.theta.input_b[i] === 1;
        const col = w[i] < 0 ? "#f87171" : (active ? "#fbbf24" : "#38bdf8");
        return `
          <line x1="65" y1="${y}" x2="188" y2="103" stroke="${col}" stroke-width="${active ? 3.5 : 1.8}" opacity="${active ? 0.95 : 0.45}"/>
          <circle cx="52" cy="${y}" r="16" fill="${active ? "#0e3a5c" : "#081c2e"}" stroke="${col}" stroke-width="2.2"/>
          <text x="52" y="${y + 4}" text-anchor="middle" fill="#fff" font-size="11" font-weight="700">x${i+1}=${snap.theta.input_b[i]}</text>
          <text x="118" y="${y - 6}" fill="${col}" font-size="11" font-weight="700">w${i+1}=${w[i]}</text>
        `;
      }).join("")}
      <circle cx="215" cy="103" r="30" fill="#0b2944" stroke="${bAct ? "#fbbf24" : "#38bdf8"}" stroke-width="3"/>
      <text x="215" y="99" text-anchor="middle" fill="#fff" font-size="12" font-weight="700">Σ z_B</text>
      <text x="215" y="116" text-anchor="middle" fill="#fde047" font-size="13" font-weight="800">${d.z_b}</text>
      <line x1="245" y1="103" x2="294" y2="103" stroke="#22d3ee" stroke-width="2.5"/>
      <rect x="294" y="79" width="52" height="48" rx="8" fill="#0d3150" stroke="#f59e0b" stroke-width="2"/>
      <text x="320" y="99" text-anchor="middle" fill="#fde68a" font-size="10">阶跃</text>
      <text x="320" y="115" text-anchor="middle" fill="#fff" font-size="11" font-weight="700">θ=${d.threshold}</text>
      <line x1="346" y1="103" x2="372" y2="103" stroke="${bAct ? "#4ade80" : "#94a3b8"}" stroke-width="3"/>
      <circle cx="390" cy="103" r="19" fill="${bAct ? "#16a34a" : "#334155"}" stroke="#fff" stroke-width="2"/>
      <text x="390" y="108" text-anchor="middle" fill="#fff" font-size="14" font-weight="800">${d.y_b}</text>
    `;

    // SVG 2: Step Function Curve
    const mapX = (z) => 38 + ((Math.max(-1.5, Math.min(2.5, z)) + 1.5) / 4.0) * 300;
    const thX = mapX(d.threshold);
    const zaX = mapX(d.z_a);
    const zbX = mapX(d.z_b);
    const yaY = d.y_a === 1 ? 48 : 148;
    const ybY = d.y_b === 1 ? 48 : 148;
    $("stepSvg").innerHTML = `
      <text x="14" y="20" fill="#7dd3fc" font-size="12" font-weight="700">阶跃激活曲线 y = Step(z - θ)</text>
      <line x1="38" y1="148" x2="338" y2="148" stroke="#475569" stroke-width="1.5"/>
      <line x1="38" y1="36" x2="38" y2="154" stroke="#475569" stroke-width="1.5"/>
      <text x="20" y="52" fill="#94a3b8" font-size="11">1</text>
      <text x="20" y="152" fill="#94a3b8" font-size="11">0</text>
      <polyline points="38,148 ${thX},148 ${thX},48 338,48" fill="none" stroke="#22d3ee" stroke-width="3"/>
      <line x1="${thX}" y1="36" x2="${thX}" y2="162" stroke="#f59e0b" stroke-width="2" stroke-dasharray="4 3"/>
      <text x="${Math.min(295, Math.max(45, thX))}" y="176" text-anchor="middle" fill="#fde047" font-size="11" font-weight="700">θ=${d.threshold}</text>
      <circle cx="${zaX}" cy="${yaY}" r="7" fill="#38bdf8" stroke="#fff" stroke-width="2"/>
      <text x="${zaX}" y="${yaY - 10}" text-anchor="middle" fill="#e0f2fe" font-size="11" font-weight="700">A(${d.z_a})</text>
      <circle cx="${zbX}" cy="${ybY}" r="8" fill="#f59e0b" stroke="#fff" stroke-width="2"/>
      <text x="${zbX}" y="${ybY + 20}" text-anchor="middle" fill="#fde047" font-size="11" font-weight="700">B(${d.z_b})→${d.y_b}</text>
    `;

    // Truth Table (compact 4 key rows: A, B, C + 2D gate)
    const rows = snap.truth_3d.filter((r) => r.tag || r.x.join(",") === "0,0,0" || r.x.join(",") === "1,1,1");
    $("truthTable").innerHTML = `
      <thead><tr><th>样本</th><th>输入 x</th><th>加权和 z</th><th>与 θ=${d.threshold} 裕度</th><th>输出 y</th></tr></thead>
      <tbody>${rows.map((r) => `
        <tr class="${r.tag === "样本 B" ? "hl-row" : ""}">
          <td>${esc(r.tag || "常规")}</td>
          <td class="mono">[${r.x.join(", ")}]</td>
          <td class="mono">${r.z}</td>
          <td class="mono">${r.margin >= 0 ? "+" : ""}${r.margin}</td>
          <td class="mono">${r.y} (${r.y === 1 ? "激活" : "静息"})</td>
        </tr>`).join("")}
      </tbody>
    `;
  }

  let sliderDebounce = null;
  function onSliderInput() {
    let newTh;
    if (state.sandboxType === "gradient_descent") {
      newTh = { learning_rate: Number($("slLr").value), w0: Number($("slW0").value), steps: Number($("slSteps").value) };
      $("valLr").textContent = newTh.learning_rate.toFixed(2);
      $("valW0").textContent = newTh.w0.toFixed(1);
      $("valSteps").textContent = String(newTh.steps);
    } else if (state.sandboxType === "activation_fn") {
      newTh = { z: Number($("slZ").value), alpha: Number($("slAlpha").value) };
      $("valZ").textContent = newTh.z.toFixed(1);
      $("valAlpha").textContent = newTh.alpha.toFixed(2);
    } else {
      newTh = {
        weights: [Number($("slW1").value), Number($("slW2").value), Number($("slW3").value)],
        threshold: Number($("slTh").value),
        input_a: state.theta.input_a || [1, 1, 0],
        input_b: state.theta.input_b || [0, 1, 0],
      };
      $("valW1").textContent = newTh.weights[0].toFixed(1);
      $("valW2").textContent = newTh.weights[1].toFixed(1);
      $("valW3").textContent = newTh.weights[2].toFixed(1);
      $("valTh").textContent = newTh.threshold.toFixed(1);
    }
    clearTimeout(sliderDebounce);
    sliderDebounce = setTimeout(async () => {
      const prev = state.theta;
      const res = await apiPost("/api/sandbox/compute", {
        student_id: state.user?.role === "student" ? state.user.user_id : "20240101",
        course_id: state.courseId,
        slide_page: state.currentSlide,
        theta: newTh,
        prev_theta: prev,
        log_event: true,
      });
      renderSandboxSnapshot(res.snapshot);
    }, 80);
  }

  // -------------------- Live Interrupt Q&A --------------------
  function setSandboxMasked(masked) {
    $("sandboxCard").classList.toggle("sandbox-masked", Boolean(masked));
    $("sandboxMaskOverlay").hidden = !masked;
    if (masked) {
      $("gateKindBadge").textContent = "待预测揭晓";
    }
  }

  function animateDanmaku(text, modeLabel) {
    $("danmakuMode").textContent = modeLabel;
    const wrap = $("danmakuText");
    const chars = Array.from(text);
    wrap.innerHTML = chars
      .map((c, i) => (c === " " ? `<span class="danmaku-space"> </span>` : `<span class="danmaku-char" data-i="${i}">${esc(c)}</span>`))
      .join("");
    clearInterval(state.danmakuTimer);
    let idx = 0;
    const litNodes = wrap.querySelectorAll(".danmaku-char");
    state.danmakuTimer = setInterval(() => {
      litNodes.forEach((sp, i) => sp.classList.toggle("lit", i === idx));
      idx++;
      if (idx >= litNodes.length) {
        clearInterval(state.danmakuTimer);
        litNodes.forEach((sp) => sp.classList.remove("lit"));
      }
    }, 85);
  }

  function setTeacherVideo(url, label, loop = true) {
    const tv = $("qaTeacherVideo");
    $("teacherLoopState").textContent = label;
    if (url && tv.getAttribute("data-src") !== url) {
      tv.src = url;
      tv.setAttribute("data-src", url);
      tv.loop = loop;
      tv.muted = true;
      tv.play().catch(() => {});
    }
  }

  async function submitInterrupt(questionText, opts = {}) {
    const q = (questionText || "").trim();
    if (!q) return;
    const vid = $("mainCourseVideo");
    const pauseS = opts.pauseTimeS ?? (vid.currentTime || 0);
    vid.pause();

    $("mainLecturePanel").hidden = true;
    $("qaStagePanel").hidden = false;
    $("qaPauseInfo").textContent = `主课已暂停于 ${fmtSec(pauseS)}`;
    $("antiCheatCard").hidden = true;
    $("prereqCard").hidden = true;
    $("quizCard").hidden = true;
    $("remediationBox").hidden = true;
    $("resumeBar").hidden = true;
    setSandboxMasked(false);
    $("qaReplyText").hidden = false;
    $("qaReplyText").textContent = "正在调用精确计算沙箱与 CosyVoice 3 快通道响应...";

    animateDanmaku(q, opts.inputMode === "voice" ? "语音识别打断" : "文字打断");
    const listenUrl = state.course?.qa_loops?.qa_listen_loop || "/media/courses/ai_ch04_mp_neuron/video/qa_loops/qa_listen_loop.mp4";
    setTeacherVideo(listenUrl, "数字人教师 · 静默倾听中 (Vidu S3)", true);

    const sid = state.user?.role === "student" ? state.user.user_id : "20240101";
    let lang = opts.lang || $("qaFollowupLang")?.value || $("qaLangSelect").value || "zh";
    if (!opts.lang && lang === "zh" && !/[\u4e00-\u9fff]/.test(q) && (q.match(/[A-Za-z]/g) || []).length >= 12) {
      lang = "en";
    }
    if ($("qaLangSelect")) $("qaLangSelect").value = lang;
    if ($("qaFollowupLang")) $("qaFollowupLang").value = lang;

    try {
      const res = await apiPost("/api/qa/interrupt", {
        student_id: sid,
        course_id: state.courseId,
        session_id: state.sessionId,
        slide_page: state.currentSlide,
        pause_time_s: pauseS,
        question_text: q,
        input_mode: opts.inputMode || "text",
        lang,
        current_theta: state.theta,
        student_prediction: opts.studentPrediction || null,
        prereq_answer: opts.prereqAnswer || null,
        prereq_concept_id: opts.prereqConceptId || null,
        prereq_expected: opts.prereqExpected || null,
        skip_gates: Boolean(opts.skipGates),
        quiz_category: opts.quizCategory || null,
      });
      await handleInterruptResponse(res, q, pauseS, lang);
    } catch (err) {
      $("qaReplyText").hidden = false;
      $("qaReplyText").textContent = "答疑请求提示：" + err.message;
    }
  }

  async function handleInterruptResponse(res, q, pauseS, lang) {

    if (res.cancelled) return;
    state.activeTurn = res;
    $("qaLatencyBadge").textContent = `快通道响应 ${Math.round(res.fast_latency_ms || 0)} ms`;
    $("qaDegradeBadge").hidden = !res.degraded_lightweight;
    $("qaPauseInfo").textContent = `主课暂停于 ${fmtSec(res.resume_time_s)}`;

    // Handle Anti-Cheat Socratic Gate
    if (res.gate_type === "anti_cheat_prediction") {
      state.pendingGateQuestion = q;
      state.pendingGatePauseS = pauseS;
      if (res.theta) syncSlidersToTheta(res.theta);
      setSandboxMasked(true);
      $("antiCheatCard").hidden = false;
      $("antiCheatMsg").textContent = res.message;
      $("qaReplyText").hidden = true;
      $("qaAudioStatus").textContent = "启发引导语音播报中";
      if (res.audio_url) playQaAudio(res.audio_url);
      $("antiCheatOpts").innerHTML = (res.prediction_options || [])
        .map((opt) => `<button type="button" class="opt-btn" data-pred="${esc(opt)}">${esc(opt)}</button>`)
        .join("");
      $("antiCheatOpts").querySelectorAll(".opt-btn").forEach((b) => {
        b.addEventListener("click", () => {
          submitInterrupt(state.pendingGateQuestion, {
            pauseTimeS: state.pendingGatePauseS,
            studentPrediction: b.dataset.pred,
            lang,
          });
        });
      });
      await refreshStudentProfile();
      return;
    }

    // Handle Prerequisite Graph Check
    if (res.gate_type === "prereq_check") {
      state.pendingGateQuestion = q;
      state.pendingGatePauseS = pauseS;
      $("prereqCard").hidden = false;
      $("prereqMsg").textContent = res.message;
      const wp = res.weakest_prerequisite || {};
      $("prereqQuestion").textContent = wp.quick_check?.question || "";
      $("qaReplyText").hidden = true;
      $("qaAudioStatus").textContent = "前置知识快测语音播报中";
      if (res.audio_url) playQaAudio(res.audio_url);
      $("prereqOpts").innerHTML = (wp.quick_check?.options || [])
        .map((opt) => `<button type="button" class="opt-btn" data-ans="${esc(opt)}">${esc(opt)}</button>`)
        .join("");
      $("prereqOpts").querySelectorAll(".opt-btn").forEach((b) => {
        b.addEventListener("click", () => {
          submitInterrupt("请结合当前参数，一步步带我看懂这一页的加权和与阶跃判定", {
            pauseTimeS: state.pendingGatePauseS,
            prereqAnswer: b.dataset.ans,
            prereqConceptId: wp.concept_id || null,
            prereqExpected: wp.quick_check?.correct || null,
            skipGates: true,
            lang,
          });
        });
      });
      await refreshStudentProfile();
      return;
    }

    // Normal Fast-Path Interactive Answer
    setSandboxMasked(false);
    clearInterval(state.lipsyncPoller);
    $("qaReplyText").hidden = false;
    $("qaDepthBadge").textContent = `教学档位: ${res.depth_tier}`;
    $("qaLlmBadge").hidden = !res.llm_used;
    $("teacherCacheTag").textContent = res.cache_hit ? `缓存命中: ${res.cache_hit}` : "实时远端 CosyVoice 3";
    $("qaReplyText").textContent = res.display_text;
    $("btnUpgradeLipsync").disabled = false;
    $("btnUpgradeLipsync").textContent = "生成本轮实时口型同步视频 (Vidu S3 慢通道)";
    const teacherLbl = res.lang === "en"
      ? "Digital Human Teacher · Live Explanation (Vidu S3)"
      : (res.lang === "ja" ? "デジタル講師・日本語解説中 (Vidu S3)" : "数字人教师 · 微笑回应与演算讲解 (Vidu S3)");
    setTeacherVideo(res.teacher_open_loop_url, teacherLbl, true);
    renderSandboxSnapshot(res.snapshot);

    if (res.audio_url) {
      $("qaAudioStatus").textContent = res.full_audio_status === "generating" ? "首句即时播报 · 完整语音后台续播" : "CosyVoice 3 完整语音就绪";
      playQaAudio(res.audio_url);
      if (res.full_audio_status === "generating" && res.turn_id) {
        pollFullTurnAudio(res.turn_id, res.audio_url);
      }
    }

    renderQuizCard(res.quiz);
    await refreshStudentProfile();
  }

  function playQaAudio(url) {
    const au = $("qaAudioPlayer");
    au.src = url;
    au.play().catch(() => {});
  }

  function pollFullTurnAudio(turnId, initialUrl) {
    clearInterval(state.fullAudioPoller);
    let tries = 0;
    state.fullAudioPoller = setInterval(async () => {
      tries++;
      if (tries > 20) { clearInterval(state.fullAudioPoller); return; }
      try {
        const st = await api(`/api/qa/turn/${turnId}/audio`);
        if (st.audio_url && st.audio_url !== initialUrl) {
          clearInterval(state.fullAudioPoller);
          $("qaAudioStatus").textContent = "CosyVoice 3 完整详解语音已无缝就绪";
          const au = $("qaAudioPlayer");
          if (au.paused || au.ended) {
            playQaAudio(st.audio_url);
          } else {
            au.addEventListener("ended", () => playQaAudio(st.audio_url), { once: true });
          }
        }
      } catch (_) {}
    }, 1500);
  }

  function pollRemediationAudio(quizId, initialUrl) {
    clearInterval(state.remedAudioPoller);
    let tries = 0;
    state.remedAudioPoller = setInterval(async () => {
      tries++;
      if (tries > 24) { clearInterval(state.remedAudioPoller); return; }
      try {
        const st = await api(`/api/qa/quiz/${quizId}/audio`);
        if (st.audio_url && st.audio_url !== initialUrl) {
          clearInterval(state.remedAudioPoller);
          $("qaAudioStatus").textContent = "CosyVoice 3 完整辅导语音已无缝续播";
          const au = $("qaAudioPlayer");
          if (au.paused || au.ended) {
            playQaAudio(st.audio_url);
          } else {
            au.addEventListener("ended", () => playQaAudio(st.audio_url), { once: true });
          }
        }
      } catch (_) {}
    }, 1500);
  }

  async function triggerLipsyncUpgrade() {
    const tid = state.activeTurn?.turn_id;
    if (!tid) return;
    const btn = $("btnUpgradeLipsync");
    btn.disabled = true;
    btn.textContent = "正在远端 H20 生成 Vidu S3 实时口型同步视频...";
    try {
      await apiPost(`/api/qa/turn/${tid}/lipsync`, {});
      clearInterval(state.lipsyncPoller);
      let tries = 0;
      state.lipsyncPoller = setInterval(async () => {
        tries++;
        if (tries > 45) {
          clearInterval(state.lipsyncPoller);
          btn.disabled = false;
          btn.textContent = "生成超时，点击重试 Vidu S3 口型同步";
          return;
        }
        const st = await api(`/api/qa/turn/${tid}/hd-video`);
        if (st.status === "ready" && st.hd_video_url) {
          clearInterval(state.lipsyncPoller);
          const tv = $("qaTeacherVideo");
          tv.src = st.hd_video_url;
          tv.setAttribute("data-src", st.hd_video_url);
          tv.loop = true;
          tv.muted = false;
          $("qaAudioPlayer").pause();
          tv.play().catch(() => { tv.muted = true; tv.play().catch(() => {}); });
          $("teacherLoopState").textContent = "Vidu S3 实时口型同步已就绪 (音画同步)";
          $("teacherCacheTag").textContent = "慢通道高清口型替换完成";
          btn.textContent = "✔ 本轮 Vidu S3 口型同步视频已切换";
        } else if (st.status === "failed") {
          clearInterval(state.lipsyncPoller);
          btn.disabled = false;
          btn.textContent = "远端 GPU 暂不可用，继续使用演播厅循环";
        }
      }, 2000);
    } catch (err) {
      btn.disabled = false;
      btn.textContent = "触发失败：" + err.message;
    }
  }

  function renderQuizCard(quiz) {
    if (!quiz) return;
    state.quizShownAt = Date.now();
    $("quizCard").hidden = false;
    $("quizCatBadge").textContent = quiz.category || "concept";
    $("quizQuestion").textContent = quiz.question;
    $("quizOpts").innerHTML = (quiz.options || [])
      .map((opt) => `<button type="button" class="opt-btn" data-opt="${esc(opt)}">${esc(opt)}</button>`)
      .join("");
    $("quizOpts").querySelectorAll(".opt-btn").forEach((b) => {
      b.addEventListener("click", () => submitQuizAnswer(quiz.quiz_id, b.dataset.opt));
    });
  }

  async function submitQuizAnswer(quizId, studentAnswer) {
    const elapsed = Math.max(500, Date.now() - state.quizShownAt);
    const sid = state.user?.role === "student" ? state.user.user_id : "20240101";
    const res = await apiPost("/api/qa/quiz/submit", {
      quiz_id: quizId,
      student_id: sid,
      student_answer: studentAnswer,
      elapsed_ms: elapsed,
      lang: state.activeTurn?.lang || "zh",
    });

    const box = $("remediationBox");
    box.hidden = false;
    if (res.is_correct) {
      box.innerHTML = `<h4>✔ ${esc(res.remediation.title)}</h4><p>${esc(res.remediation.summary)}</p>`;
      $("resumeBar").hidden = false;
      const isEn = state.activeTurn?.lang === "en";
      setTeacherVideo(
        res.teacher_close_loop_url,
        isEn ? "Digital Human Teacher · Wrapping Up & Ready to Resume (Vidu S3)" : "数字人教师 · 总结并准备回归主课 (Vidu S3)",
        isEn
      );
    } else {
      const rem = res.remediation;
      const cardsHtml = (rem.cards || []).map((c) => `<div><strong>[${esc(c.badge)}]</strong> ${esc(c.text)}</div>`).join("");
      const stepsHtml = (rem.steps || []).map((s) => `<div>• ${esc(s)}</div>`).join("");
      box.innerHTML = `
        <h4>错因诊断：${esc(res.error_name_zh)} → 触发【${esc(res.remediation_branch_zh)}】辅导分支</h4>
        <div><strong>${esc(rem.title)}</strong></div>
        ${cardsHtml}${stepsHtml}
        <p style="margin-top:6px;color:#fde68a;">请查看上方辅导解析，并完成下方同源复测题：</p>
      `;
      if (res.retest_quiz) {
        renderQuizCard(res.retest_quiz);
      }
    }
    if (res.audio_url) {
      $("qaAudioStatus").textContent = res.remediation_full_audio_status === "generating" ? "先导纠偏播报 · 完整辅导语音后台续播" : "CosyVoice 3 完整辅导语音就绪";
      playQaAudio(res.audio_url);
      if (res.remediation_full_audio_status === "generating" && res.quiz_id) {
        pollRemediationAudio(res.quiz_id, res.audio_url);
      }
    }
    await refreshStudentProfile();
  }

  async function resumeMainLecture() {
    const resumeS = state.activeTurn?.resume_time_s ?? 0;
    const sid = state.user?.role === "student" ? state.user.user_id : "20240101";
    if (state.activeTurn?.turn_id) {
      await apiPost("/api/qa/resume", {
        turn_id: state.activeTurn.turn_id,
        student_id: sid,
        course_id: state.courseId,
        resume_time_s: resumeS,
      });
    }
    clearInterval(state.fullAudioPoller);
    $("qaAudioPlayer").pause();
    $("qaStagePanel").hidden = true;
    $("mainLecturePanel").hidden = false;
    const vid = $("mainCourseVideo");
    if (vid.readyState >= 1) {
      vid.currentTime = resumeS;
      vid.play().catch(() => {});
    }
    await refreshStudentProfile();
  }

  // -------------------- Voice ASR Interruption --------------------
  async function sendAudioBlobToAsr(blob, filename) {
    const fd = new FormData();
    fd.append("file", blob, filename);
    fd.append("lang", $("qaLangSelect").value || "auto");
    fd.append("student_id", state.user?.role === "student" ? state.user.user_id : "20240101");
    fd.append("course_id", state.courseId);
    $("qaInput").value = "正在通过 SenseVoice 识别语音...";
    try {
      const res = await api("/api/asr/transcribe", { method: "POST", body: fd });
      const text = res.text || res.raw_text || "";
      $("qaInput").value = text;
      if (text) {
        await submitInterrupt(text, { inputMode: "voice" });
      }
    } catch (err) {
      $("qaInput").value = "";
      $("qaStagePanel").hidden = false;
      $("qaReplyText").hidden = false;
      $("qaReplyText").textContent = "语音识别提示：" + err.message;
    }
  }

  async function toggleMicRecording() {
    const btn = $("btnMicRecord");
    if (state.mediaRecorder && state.mediaRecorder.state === "recording") {
      state.mediaRecorder.stop();
      btn.classList.remove("recording");
      btn.textContent = "🎤 语音打断";
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      state.recordedChunks = [];
      const mr = new MediaRecorder(stream);
      state.mediaRecorder = mr;
      mr.ondataavailable = (e) => { if (e.data.size > 0) state.recordedChunks.push(e.data); };
      mr.onstop = async () => {
        stream.getTracks().forEach((t) => t.stop());
        const blob = new Blob(state.recordedChunks, { type: "audio/webm" });
        await sendAudioBlobToAsr(blob, "mic_interrupt.webm");
      };
      mr.start();
      btn.classList.add("recording");
      btn.textContent = "⏹ 停止并识别";
    } catch (err) {
      alert("无法打开麦克风（可使用旁边的“上传语音”上传 WAV 文件测试 SenseVoice 语音识别）：" + err.message);
    }
  }

  // -------------------- View 2: Forgetting Review & Exam Prep --------------------
  async function refreshForgettingView() {
    const sid = state.user?.role === "student" ? state.user.user_id : "20240101";
    const data = await api(`/api/review/forgetting/${sid}/${state.courseId}`);
    if ($("forgettingSchedulerNote") && data.scheduler) {
      const sc = data.scheduler;
      const lastTxt = sc.last_run_at ? String(sc.last_run_at).slice(0, 19).replace("T", " ") + " UTC" : "初始化中";
      $("forgettingSchedulerNote").textContent =
        `后台定时调度器${sc.running ? "运行中" : "已停止"}（每 ${sc.interval_s} 秒扫描真实流逝时间 · 已执行 ${sc.runs_count} 次 · 上次扫描 ${lastTxt} · 当前全库待复测 ${sc.due_total} 项）`;
    }
    $("forgettingConceptGrid").innerHTML = (data.all_concepts || [])
      .map((c) => {
        const pct = Math.round(c.retention_score * 100);
        return `
          <div class="kg-item ${c.due ? "weak" : ""}">
            <div class="bar-top"><strong>${esc(c.concept_name)}</strong><span class="mono">${pct}%</span></div>
            <div class="bar-track"><div class="bar-fill ${c.due ? "warn" : ""}" style="width:${pct}%"></div></div>
            <div style="color:var(--muted);margin-top:4px;">间隔 ${c.days_elapsed} 天 · ${c.due ? "待复测" : "稳固"}</div>
          </div>`;
      })
      .join("");

    const dues = data.due_items || [];
    $("forgettingDueList").innerHTML = dues.length
      ? dues.map((d) => `
          <div class="due-card">
            <div class="bar-top"><strong>[待延迟复测] ${esc(d.concept_name)}</strong><span class="pill-amber">保持度 ${Math.round(d.retention_score * 100)}%</span></div>
            <p>${esc(d.delayed_quiz.question)}</p>
            <div class="quiz-opts">
              ${d.delayed_quiz.options.map((opt) => `<button type="button" class="opt-btn js-fquiz" data-cid="${esc(d.concept_id)}" data-q="${esc(d.delayed_quiz.question)}" data-gt="${esc(d.delayed_quiz.ground_truth)}" data-opt="${esc(opt)}" data-th='${esc(JSON.stringify(d.delayed_quiz.theta))}'>${esc(opt)}</button>`).join("")}
            </div>
          </div>`).join("")
      : `<div class="result-box">当前所有知识点保持度均高于 62%，可点击“模拟推进 15 天”测试遗忘曲线自动复测推送。</div>`;

    $("forgettingDueList").querySelectorAll(".js-fquiz").forEach((b) => {
      b.addEventListener("click", async () => {
        const res = await apiPost("/api/review/forgetting/submit", {
          student_id: sid,
          course_id: state.courseId,
          concept_id: b.dataset.cid,
          question_text: b.dataset.q,
          ground_truth: b.dataset.gt,
          student_answer: b.dataset.opt,
          theta: JSON.parse(b.dataset.th || "{}"),
        });
        $("examReviewStatus").textContent = res.message;
        if (res.audio_url) {
          const au = $("forgettingAudio");
          au.hidden = false;
          au.src = res.audio_url;
          au.play().catch(() => {});
        }
        await refreshForgettingView();
      });
    });

    // Load previously generated exam reviews
    const ex = await api(`/api/review/exam/list/${sid}/${state.courseId}`);
    if (ex.reviews && ex.reviews.length) {
      showExamReview(ex.reviews[0]);
    }
  }

  function showExamReview(rev) {
    state.activeExamReviewId = rev.review_id || "";
    $("examReviewResult").hidden = false;
    $("examReviewVideo").src = rev.video_url;
    const concepts = rev.ordered_concepts || rev.weak_concepts || [];
    const tsLabel = rev.created_at ? `（生成快照 ${String(rev.created_at).slice(0, 16).replace("T", " ")} UTC）` : "";
    $("examReviewConcepts").innerHTML =
      concepts
        .map((c, i) => `<span class="pill-cyan">${i + 1}. ${esc(c.name)} (${Math.round((c.retention_score || 0.5) * 100)}%)</span>`)
        .join("") + (tsLabel ? `<span class="pill-muted">${esc(tsLabel)}</span>` : "");

    const quizzes = rev.consolidation_quiz || [];
    $("examConsolidationQuiz").innerHTML = quizzes
      .map((q, i) => `
        <div class="due-card" data-eq-idx="${i}">
          <div><strong>巩固重测题 ${i + 1}：</strong>${esc(q.question)}</div>
          <div class="quiz-opts" style="margin-top:8px;">
            ${(q.options || []).map((opt) => `<button type="button" class="opt-btn js-exam-opt" data-idx="${i}" data-cid="${esc(q.concept_id || "mp_concept")}" data-q="${esc(q.question)}" data-opt="${esc(opt)}" data-gt="${esc(q.ground_truth)}">${esc(opt)}</button>`).join("")}
          </div>
          <div class="exam-q-feedback" id="examQFeedback_${i}" style="margin-top:6px;font-size:12px;"></div>
        </div>`)
      .join("");

    $("examConsolidationQuiz").querySelectorAll(".js-exam-opt").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const idx = btn.dataset.idx;
        const sid = state.user?.role === "student" ? state.user.user_id : "20240101";
        const fb = $(`examQFeedback_${idx}`);
        try {
          const res = await apiPost("/api/review/exam/quiz/submit", {
            student_id: sid,
            course_id: state.courseId,
            review_id: state.activeExamReviewId,
            concept_id: btn.dataset.cid,
            question_text: btn.dataset.q,
            ground_truth: btn.dataset.gt,
            student_answer: btn.dataset.opt,
          });
          if (fb) {
            fb.style.color = res.is_correct ? "#86efac" : "#fca5a5";
            fb.textContent = (res.is_correct ? "✔ " : "✘ ") + res.message;
          }
          await refreshForgettingView();
        } catch (err) {
          if (fb) {
            fb.style.color = "#fca5a5";
            fb.textContent = "提交失败：" + err.message;
          }
        }
      });
    });
  }

  // -------------------- View 3: Teacher Workbench --------------------
  async function refreshHeatmap() {
    const hm = await api(`/api/teacher/heatmap/${state.courseId}`);
    const m = hm.summary_metrics;
    $("heatmapKpis").innerHTML = [
      ["选课活跃覆盖率", `${Math.round(m.student_coverage_rate * 100)}%`],
      ["累计实时追问轮次", m.total_qa_turns],
      ["参数滑块探究次数", m.total_slider_adjusts],
      ["单次即刻达标率", `${Math.round(m.first_try_pass_rate * 100)}%`],
      ["多轮累计解决率", `${Math.round(m.cumulative_resolution_rate * 100)}%`],
      ["快通道平均延迟", `${Math.round(m.avg_fast_latency_ms)} ms`],
    ].map(([l, v]) => `<div class="kpi-card"><div class="kpi-label">${l}</div><div class="kpi-val">${v}</div></div>`).join("");

    $("slideHeatmapBars").innerHTML = (hm.by_slide || [])
      .map((p) => {
        const pct = Math.round(p.heat_score * 100);
        return `
          <div class="bar-row">
            <div class="bar-top"><span>第 ${p.slide_page} 页</span><span class="mono">打断 ${p.interrupt_count} · 测验 ${p.quiz_correct}/${p.quiz_total}</span></div>
            <div class="bar-track"><div class="bar-fill ${pct >= 50 ? "warn" : ""}" style="width:${Math.max(4, pct)}%"></div></div>
          </div>`;
      })
      .join("");

    const maxErr = Math.max(1, ...(hm.error_distribution || []).map((e) => e.count));
    $("errorDistBars").innerHTML = (hm.error_distribution || [])
      .map((e) => `
        <div class="bar-row">
          <div class="bar-top"><span>${esc(e.name_zh)} (${e.error_type})</span><span class="mono">${e.count} 次</span></div>
          <div class="bar-track"><div class="bar-fill warn" style="width:${Math.round((e.count / maxErr) * 100)}%"></div></div>
        </div>`)
      .join("");

    if (hm.generated_microcourses && hm.generated_microcourses.length) {
      const mc = hm.generated_microcourses[0];
      $("heatmapMcResult").hidden = false;
      $("heatmapMcResult").innerHTML = `<strong>最新班级共性错题强化微课：</strong>${esc(mc.summary_text)} (${mc.duration_s}s)<video controls src="${esc(mc.video_url)}"></video>`;
    }
  }

  async function refreshPronHistory() {
    const data = await api(`/api/teacher/pronunciation/${state.courseId}`);
    $("pronHistory").innerHTML = (data.rules || [])
      .map((r) => `
        <div class="act-item">
          <div><strong>P${r.slide_page} B${r.beat_index}</strong>: 展示「${esc(r.display_word)}」 → 发音「${esc(r.spoken_override)}」 · ASR="${esc(r.asr_verified_text)}" (CER=${r.cer})</div>
          <audio controls src="${esc(r.audio_url)}" style="width:100%;height:30px;margin-top:4px;"></audio>
        </div>`)
      .join("");
  }

  async function refreshGpuStatus() {
    const data = await api("/api/gpu/status");
    const sc = data.scheduler;
    $("chkSimHighLoad").checked = Boolean(sc.force_high_load);
    $("gpuSummaryRow").innerHTML = [
      ["远端 GPU 引擎", data.remote?.reachable ? data.remote.gpu_name : "离线"],
      ["高优先级活跃/排队", `${sc.active_high} / ${sc.queued_high}`],
      ["低优先级活跃/排队", `${sc.active_low} / ${sc.queued_low}`],
      ["高优抢占次数", sc.total_preemptions],
      ["高负载轻量降级次数", sc.total_degradations],
      ["L4 音频缓存命中", sc.cache?.hits?.l4_audio || 0],
    ].map(([l, v]) => `<div class="kpi-card"><div class="kpi-label">${l}</div><div class="kpi-val" style="font-size:16px;">${esc(v)}</div></div>`).join("");

    $("gpuJobsTable").innerHTML = `
      <thead><tr><th>Job ID</th><th>优先级</th><th>类型</th><th>状态</th><th>排队(ms)</th><th>执行(ms)</th><th>轻量降级</th><th>缓存命中</th></tr></thead>
      <tbody>${(data.recent_jobs || []).map((j) => `
        <tr>
          <td class="mono">${esc(j.job_id)}</td>
          <td><span class="${j.priority === "high" ? "pill-amber" : "pill-cyan"}">${j.priority}</span></td>
          <td>${esc(j.job_type)}</td>
          <td>${esc(j.status)}</td>
          <td class="mono">${j.queue_wait_ms}</td>
          <td class="mono">${j.exec_ms}</td>
          <td>${j.degraded_lightweight ? "是" : "否"}</td>
          <td class="mono">${esc(j.cache_hit || "-")}</td>
        </tr>`).join("")}
      </tbody>
    `;
  }

  // -------------------- Event Bindings --------------------
  function bindEvents() {
    $("pickStudent").addEventListener("click", () => {
      $("pickStudent").classList.add("active"); $("pickTeacher").classList.remove("active");
      $("loginUser").value = "20240101"; $("loginPass").value = "hit2027";
    });
    $("pickTeacher").addEventListener("click", () => {
      $("pickTeacher").classList.add("active"); $("pickStudent").classList.remove("active");
      $("loginUser").value = "teacher_su"; $("loginPass").value = "hit2027";
    });
    $("loginForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      $("loginErr").hidden = true;
      try {
        await doLogin($("loginUser").value, $("loginPass").value);
      } catch (err) {
        $("loginErr").textContent = err.message;
        $("loginErr").hidden = false;
      }
    });
    $("btnSwitchUser").addEventListener("click", () => { $("loginModal").hidden = false; });

    $("mainNav").querySelectorAll(".nav-btn").forEach((b) => {
      b.addEventListener("click", () => switchView(b.dataset.view));
    });
    $("courseSelect").addEventListener("change", (e) => selectCourse(e.target.value));

    const vid = $("mainCourseVideo");
    vid.addEventListener("timeupdate", () => {
      const t = vid.currentTime || 0;
      $("lectureTimeTag").textContent = `${fmtSec(t)} / ${fmtSec(vid.duration || 0)}`;
      const slides = state.course?.timeline?.slides || [];
      const cur = slides.find((s) => t >= (s.global_start_s || 0) && t < (s.global_end_s || 99999));
      if (cur && cur.page !== state.currentSlide) updateSlideDisplay(cur.page);
    });

    $("btnQuickInterrupt").addEventListener("click", () => {
      $("mainCourseVideo").pause();
      $("qaInput").focus();
    });
    $("btnSendInterrupt").addEventListener("click", () => submitInterrupt($("qaInput").value));
    $("qaInput").addEventListener("keydown", (e) => { if (e.key === "Enter") submitInterrupt($("qaInput").value); });
    $("qaLangSelect").addEventListener("change", (e) => { $("qaFollowupLang").value = e.target.value; });
    $("qaFollowupLang").addEventListener("change", (e) => { $("qaLangSelect").value = e.target.value; });
    $("btnQaFollowupSend").addEventListener("click", () => {
      const val = $("qaFollowupInput").value.trim();
      if (val) {
        $("qaFollowupInput").value = "";
        submitInterrupt(val, {
          pauseTimeS: state.activeTurn?.resume_time_s ?? state.pendingGatePauseS,
          lang: $("qaFollowupLang").value,
        });
      }
    });
    $("qaFollowupInput").addEventListener("keydown", (e) => {
      if (e.key === "Enter") $("btnQaFollowupSend").click();
    });
    $("btnQaProceduralDrill").addEventListener("click", () => {
      submitInterrupt("请针对当前参数出一道分步加权和验算题", {
        pauseTimeS: state.activeTurn?.resume_time_s ?? state.pendingGatePauseS,
        skipGates: true,
        quizCategory: "procedural",
      });
    });
    document.querySelectorAll(".qp-btn").forEach((b) => {
      b.addEventListener("click", () => {
        if (b.dataset.lang) $("qaLangSelect").value = b.dataset.lang;
        $("qaInput").value = b.dataset.q;
        submitInterrupt(b.dataset.q, { lang: b.dataset.lang || $("qaLangSelect").value });
      });
    });

    $("btnMicRecord").addEventListener("click", toggleMicRecording);
    $("voiceFileUpload").addEventListener("change", async (e) => {
      const f = e.target.files?.[0];
      if (f) await sendAudioBlobToAsr(f, f.name);
      e.target.value = "";
    });

    ["slW1", "slW2", "slW3", "slTh", "slLr", "slW0", "slSteps", "slZ", "slAlpha"].forEach((id) => {
      if ($(id)) $(id).addEventListener("input", onSliderInput);
    });
    $("btnUpgradeLipsync").addEventListener("click", triggerLipsyncUpgrade);
    $("btnResumeMain").addEventListener("click", resumeMainLecture);
    $("btnCancelQa").addEventListener("click", () => {
      $("qaStagePanel").hidden = true;
      $("mainLecturePanel").hidden = false;
    });

    // Review View
    $("btnAdvance15d").addEventListener("click", async () => {
      const sid = state.user?.role === "student" ? state.user.user_id : "20240101";
      await apiPost("/api/review/forgetting/advance", { student_id: sid, course_id: state.courseId, delta_days: 15 });
      await refreshForgettingView();
    });
    $("btnRefreshReview").addEventListener("click", refreshForgettingView);
    $("btnGenExamReview").addEventListener("click", async () => {
      const sid = state.user?.role === "student" ? state.user.user_id : "20240101";
      $("btnGenExamReview").disabled = true;
      $("examReviewStatus").textContent = "正在按先修图谱排序薄弱点、合成 CosyVoice 3 串讲语音并渲染 1080p24 专属微课...";
      try {
        const rev = await apiPost("/api/review/exam/generate", { student_id: sid, course_id: state.courseId });
        $("examReviewStatus").textContent = `专属串讲微课已生成（时长 ${rev.duration_s}s，耗时 ${rev.elapsed_s}s）`;
        showExamReview(rev);
      } catch (err) {
        $("examReviewStatus").textContent = "生成失败：" + err.message;
      } finally {
        $("btnGenExamReview").disabled = false;
      }
    });

    // Teacher Workbench
    $("pptxUploadForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const f = $("pptxFileInput").files?.[0];
      if (!f) return;
      const fd = new FormData();
      fd.append("file", f);
      fd.append("title", $("pptxTitleInput").value);
      fd.append("max_slides", $("pptxMaxSlides").value);
      $("btnUploadPptx").disabled = true;
      $("pptxUploadResult").hidden = false;
      $("pptxUploadResult").textContent = "正在解析原版 PPTX、提取知识图谱、低优先级队列合成语音并渲染 1080p24 演播厅微课...";
      try {
        const res = await api("/api/teacher/pptx/upload", { method: "POST", body: fd });
        $("pptxUploadResult").innerHTML = `<strong>成课成功：</strong>${esc(res.title)}（${res.slides_count} 页，时长 ${res.duration_s}s，耗时 ${res.elapsed_s}s）<video controls src="${esc(res.video_url)}"></video>`;
        await loadCourses();
        await refreshGpuStatus();
      } catch (err) {
        $("pptxUploadResult").textContent = "成课失败：" + err.message;
      } finally {
        $("btnUploadPptx").disabled = false;
      }
    });

    $("topicForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      $("btnGenTopic").disabled = true;
      $("topicResult").hidden = false;
      $("topicResult").textContent = "正在按主题自动编排分镜并渲染 1080p24 专题微课...";
      try {
        const res = await apiPost("/api/teacher/topic/generate", { topic: $("topicInput").value });
        $("topicResult").innerHTML = `<strong>专题微课就绪：</strong>${esc(res.title)}（${res.duration_s}s）<video controls src="${esc(res.video_url)}"></video>`;
        await loadCourses();
        await refreshGpuStatus();
      } catch (err) {
        $("topicResult").textContent = "生成失败：" + err.message;
      } finally {
        $("btnGenTopic").disabled = false;
      }
    });

    $("pronForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      $("btnApplyPron").disabled = true;
      $("pronResult").hidden = false;
      $("pronResult").textContent = "正在单句重合成 CosyVoice 3 语音并经 SenseVoice ASR 检验读音...";
      try {
        const res = await apiPost("/api/teacher/pronunciation/override", {
          course_id: state.courseId,
          slide_page: Number($("pronSlide").value),
          beat_index: Number($("pronBeat").value),
          display_word: $("pronDisplay").value,
          spoken_override: $("pronSpoken").value,
        });
        const spliceMsg = res.master_video_spliced
          ? `主课视频音轨已无损回写替换（时间窗 ${res.splice_info?.splice_window_s?.join("–")} s）`
          : `未回写主课音轨（${res.splice_info?.reason || "无时间线"}）`;
        $("pronResult").innerHTML = `
          <div><strong>展示文本不变：</strong>${esc(res.display_text_unchanged)}</div>
          <div><strong>实际发音句：</strong>${esc(res.spoken_sentence)}</div>
          <div><strong>SenseVoice ASR 回听：</strong>${esc(res.asr_verified_text)} (CER=${res.cer})</div>
          <div style="color:${res.target_word_hit ? "#86efac" : "#fde68a"};"><strong>检验提示：</strong>${esc(res.asr_quality_note || "")}</div>
          <div style="color:#67e8f9;"><strong>主课成片同步：</strong>${esc(spliceMsg)}</div>
          <audio controls src="${esc(res.audio_url)}"></audio>
        `;
        if (res.master_video_spliced && state.course?.video_url) {
          const vid = $("mainCourseVideo");
          const busted = `${state.course.video_url}?v=${Date.now()}`;
          vid.src = busted;
          vid.setAttribute("data-src", busted);
          vid.load();
        }
        await refreshPronHistory();
        await refreshGpuStatus();
      } catch (err) {
        $("pronResult").textContent = "改音失败：" + err.message;
      } finally {
        $("btnApplyPron").disabled = false;
      }
    });

    $("btnRefreshHeatmap").addEventListener("click", refreshHeatmap);
    $("btnGenHeatmapMc").addEventListener("click", async () => {
      $("btnGenHeatmapMc").disabled = true;
      $("heatmapMcResult").hidden = false;
      $("heatmapMcResult").textContent = "正在合成全班共性错题与高频疑难 1080p24 强化微课...";
      try {
        const mc = await apiPost(`/api/teacher/heatmap/${state.courseId}/microcourse`, {});
        $("heatmapMcResult").innerHTML = `<strong>强化微课已合成：</strong>${esc(mc.summary_text)} (${mc.duration_s}s)<video controls src="${esc(mc.video_url)}"></video>`;
        await refreshGpuStatus();
      } catch (err) {
        $("heatmapMcResult").textContent = "合成失败：" + err.message;
      } finally {
        $("btnGenHeatmapMc").disabled = false;
      }
    });

    $("btnExportScorm").addEventListener("click", async () => {
      $("scormResult").hidden = false;
      $("scormResult").textContent = "正在打包 SCORM 1.2 标准课件包...";
      const res = await apiPost(`/api/teacher/scorm/${state.courseId}/export`, {});
      $("scormResult").innerHTML = `
        <strong>SCORM 1.2 标准包已导出：</strong>
        <a href="${esc(res.download_url)}" download="${esc(res.filename)}">${esc(res.filename)}</a>
        （${(res.size_bytes / 1048576).toFixed(2)} MB，内含：${esc(res.entries.join(", "))}）
      `;
    });

    $("chkSimHighLoad").addEventListener("change", async (e) => {
      await apiPost("/api/gpu/simulate-load", { force_high_load: e.target.checked });
      await refreshGpuStatus();
    });
    $("btnRefreshGpu").addEventListener("click", refreshGpuStatus);
  }

  bindEvents();
})();
