#!/usr/bin/env python3
"""Build crisp, accurate Chinese storyboards for 09_astro_bbn (3 slides) and 10_ai_nn (50 slides)."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

PROTO_ROOT = Path("/Users/Apple/Documents/New project/zhike-mooc-manim-20261125/smartcourse_film_proto")


def build_09_astro_bbn() -> Path:
    run_dir = PROTO_ROOT / "runs" / "09_astro_bbn"
    sb: dict[str, Any] = {
        "course_slug": "09_astro_bbn_cosmos",
        "course_tag": "原初核合成",
        "course_code": "ASTRO BBN",
        "theme_id": "cosmos_indigo",
        "slides": [
            {
                "page": 1,
                "section": "BBN 丰度演化",
                "template": "hero_cover",
                "teacher_host": True,
                "kicker": "BIG BANG NUCLEOSYNTHESIS  ·  PRIMORDIAL ABUNDANCES",
                "headline": "大爆炸原初核合成与重子密度测定",
                "subhead": "SBBN Freeze-Out Evolution & Schramm Plot vs CMB Band",
                "tagline": "宇宙诞生最初三分钟内的核反应锁定了氦-4、氘、氦-3与锂-7的原初丰度",
                "figure_asset": "img_2",
                "chips": [
                    {"title": "氘瓶颈效应", "desc": "温度降至约 70 keV 后核合成才大规模启动"},
                    {"title": "重子密度探针", "desc": "D/H 随重子光子比 η 急剧下降，灵敏度最高"},
                    {"title": "CMB 交叉验证", "desc": "原初氘丰度与微波背景测得的 Ω_B h^2 高度一致"},
                ],
                "beats": [
                    {
                        "narration": "欢迎进入大爆炸原初核合成专题。在宇宙诞生最初几分钟内，中子与质子退耦后，经过氘瓶颈阶段最终冻结出氦四、氘、氦三和锂七等轻元素。",
                        "subtitle": "大爆炸原初核合成（SBBN）：宇宙最初数分钟锁定轻元素原初丰度",
                    },
                    {
                        "narration": "右图展示了各轻元素丰度随重子光子比 η 的理论曲线，其中氘氢比 D/H 随重子密度单调陡降，与微波背景辐射测得的重子密度带完美交汇。",
                        "subtitle": "D/H 随重子光子比 η 急剧下降，与 CMB 重子密度测定带高度吻合",
                    },
                ],
            },
            {
                "page": 2,
                "section": "类星体氘吸收线",
                "template": "figure_focus",
                "headline": "高红移类星体吸收谱测量原初氘丰度（1994 vs 1996）",
                "subhead": "SONGAILA ET AL. (1994) VS TYTLER, FAN & BURLES (1996)",
                "figure_asset": "slide_png",
                "figure_bg": "#000044",
                "callouts": [
                    {
                        "badge": "早期争议（1994）",
                        "title": "Songaila 等人测得偏高 D/H",
                        "desc": "仅凭莱曼阿尔法单线拟合时，前景氢云速度污染容易把氘吸收线误判偏强。",
                        "zoom": 1.12,
                        "focus_xy": [0.26, 0.42],
                    },
                    {
                        "badge": "多线精测（1996）",
                        "title": "Tytler 等人联合高阶莱曼与金属线",
                        "desc": "同时比对 Ly-α 至 Ly-13 及硅、碳吸收线，锁定低氘丰度 D/H ≈ 2.5×10^-5。",
                        "zoom": 1.12,
                        "focus_xy": [0.74, 0.46],
                    },
                ],
                "beats": [
                    {
                        "narration": "观测原初氘需要借助遥远类星体光谱中蓝移八十二公里每秒的氘莱曼吸收线。一九九四年 Songaila 团队基于单条吸收线曾报告偏高的氘氢比。",
                        "subtitle": "1994 年早期单线测量易受前景氢云速度污染，给出偏高 D/H",
                    },
                    {
                        "narration": "一九九六年 Tytler、Fan 与 Burles 联合莱曼阿尔法到莱曼十三以及硅、碳金属线拆解出云团速度结构，将原初氘丰度精确收敛到约十万分之二点五。",
                        "subtitle": "1996 年多阶莱曼线与金属线联合定标，精确锁定 D/H ≈ 2.5×10^-5",
                    },
                ],
            },
            {
                "page": 3,
                "section": "HIRES 精密定标",
                "template": "figure_focus",
                "teacher_host": True,
                "headline": "Keck HIRES 高分辨光谱精密验证原初氘丰度",
                "subhead": "H I LYMAN SERIES (z_abs = 3.0498 & z_abs = 2.5256 · KIRKMAN ET AL. 2003)",
                "figure_asset": "slide_png",
                "figure_bg": "#000044",
                "callouts": [
                    {
                        "badge": "z = 3.05 吸收体",
                        "title": "14 条莱曼系谱线同步拟合",
                        "desc": "高阶饱和度低的莱曼线精确约束中性氢柱密度，彻底消除线宽简并。",
                        "zoom": 1.10,
                        "focus_xy": [0.26, 0.48],
                    },
                    {
                        "badge": "独立交叉检验",
                        "title": "新 HIRES 数据与 Kirkman (2003) 吻合",
                        "desc": "在 z = 2.5256 低金属度云团复现同一原初 D/H 值，确立宇宙普通物质仅占约 4.9%。",
                        "zoom": 1.10,
                        "focus_xy": [0.74, 0.50],
                    },
                ],
                "beats": [
                    {
                        "narration": "进入凯克望远镜 HIRES 高分辨率时代后，天文学家在红移三点零五与二点五三的低金属度原始气云中，同时拟合十余条莱曼系吸收线。",
                        "subtitle": "Keck HIRES 联合十余条莱曼系吸收线，高精度测定低金属度气云 D/H",
                    },
                    {
                        "narration": "不同视线方向独立测得的原初氘丰度高度一致，与宇宙微波背景共同确认重子普通物质仅占全宇宙能量密度的约百分之五。",
                        "subtitle": "BBN 与 CMB 独立互验：重子普通物质仅占宇宙总能量密度约 5%",
                    },
                ],
            },
        ],
    }
    out = run_dir / "storyboard.json"
    out.write_text(json.dumps(sb, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {out} (3 slides)")
    return out


# Concise curated Chinese title + narration table for all 50 slides of ch04_latest_script_aligned_v2.pptx
NN_SLIDE_GUIDE: dict[int, tuple[str, str, str]] = {
    1: ("第四章：神经网络基础", "神经网络基础导学", "欢迎进入第四章神经网络基础。本章从生物神经元与 M-P 数学模型出发，系统梳理感知机、激活函数、损失函数、反向传播与模型评估体系。"),
    2: ("本章内容目录", "章节知识全景", "全章共七个模块：神经元数学模型、感知机与多层感知机、激活函数、损失函数、参数优化与正则化、模型评估方法及拓展讨论。"),
    3: ("4.1 神经元的数学模型", "4.1 神经元模型", "首先进入第一节，了解人工神经网络如何从生物神经元的结构中抽象出可计算的数学模型。"),
    4: ("生物神经元的结构与工作原理", "生物神经元", "生物神经元由树突、细胞体和轴突三部分构成：树突接收多路电化学信号，细胞体汇总整合，超过阈值后经轴突向下游发射脉冲。"),
    5: ("M-P 神经元模型核心概念", "M-P 概念图示", "一九四三年提出的 M-P 模型用加权求和与阶跃阈值模拟神经元的激活过程，是最早的人工神经元数学抽象。"),
    6: ("M-P 模型的输入、权重与输出定义", "M-P 数学定义", "每个 M-P 神经元接收多路输入 x_i，乘以对应权重 w_i 并求和，减去阈值 θ 后再经过阶跃函数输出零或一。"),
    7: ("M-P 模型与生物神经元的映射关系", "生物与数学映射", "输入向量对应树突接收的外部信号，连接权重对应突触传递强度，加权求和与阈值判断分别对应细胞体整合与激发机制。"),
    8: ("M-P 模型实现逻辑门的工作流程", "M-P 逻辑门设计", "通过人为设定合适的权重和阈值，单个 M-P 神经元就能实现与门、或门、非门等基础布尔逻辑运算。"),
    9: ("M-P 模型工作流程数值演算示例", "M-P 逻辑门演算", "以两输入与门为例，分别代入零零、零一、一零和一一四组输入，只有全为一时加权和跨过阈值输出一。"),
    10: ("4.2 感知机与多层感知机", "4.2 感知机与MLP", "接下来进入第二节，看看神经元如何从手工设定权重进化为能够从数据中自动学习的感知机与多层网络。"),
    11: ("单层感知机：让权重从数据中自动学习", "单层感知机由来", "M-P 模型的权重和阈值必须手工写死；一九五七年罗森布拉特提出的感知机引入了基于误差的自动权重更新机制。"),
    12: ("单层感知机的结构与决策边界", "单层感知机结构", "单层感知机对输入特征做线性加权并加上偏置项，几何上相当于在特征空间中划出一条直线或超平面来区分两类样本。"),
    13: ("感知机与 M-P 模型的核心差异", "自动学习机制", "感知机最大的突破在于利用样本预测误差迭代调整权重和偏置，使分类超平面自动向正确边界移动。"),
    14: ("单层感知机的优势与局限（异或难题）", "单层感知机局限", "单层感知机结构简单、易于实现，但只能划分线性可分数据，面对经典的异或 XOR 问题无法用单条直线分开。"),
    15: ("多层感知机（MLP）结构突破", "多层感知机结构", "在输入层和输出层之间加入一层或多层隐藏层，就构成多层感知机 MLP，可以通过逐层特征变换轻松解决异或等非线性问题。"),
    16: ("从单层感知机迈向 MLP 的三大变化", "单层与MLP对比", "相比单层感知机，多层感知机增加了隐藏层深度、引入了平滑可微的非线性激活函数，并依托反向传播联合训练全部层参数。"),
    17: ("万能逼近定理（Universal Approximation）", "万能逼近定理", "万能逼近定理指出，只要包含至少一层足够宽的隐藏层和非线性激活函数，前馈神经网络就能以任意精度逼近闭区间上的任意连续函数。"),
    18: ("函数逼近示例：用 MLP 拟合 sin(x)", "sin(x) 拟合示例", "以连续周期函数 sin(x) 为例，隐藏层中的多个非线性单元像积木一样叠加组合，层宽越充足，拟合曲线就越贴近真实正弦波。"),
    19: ("4.3 激活函数（Activation Functions）", "4.3 激活函数", "现在进入第三节激活函数。没有非线性激活函数，再多层的神经网络叠加起来也依然等价于一层线性变换。"),
    20: ("激活函数的核心作用：引入非线性表达", "激活函数作用", "激活函数把每一层的线性加权结果映射到非线性空间，同时决定梯度能否顺畅回传，是深层网络具备强表达力的关键。"),
    21: ("Sigmoid 激活函数与梯度饱和特性", "Sigmoid 函数", "Sigmoid 函数把任意实数压缩到零和一之间，适合输出概率；但在绝对值较大区域斜率趋近于零，容易导致深层网络梯度消失。"),
    22: ("Tanh 双曲正切函数与零中心优势", "Tanh 函数", "Tanh 将输出映射到负一到正一区间，具备零中心对称性，收敛通常快于 Sigmoid，但两端依然存在饱和区梯度衰减问题。"),
    23: ("ReLU 激活函数与稀疏高效特性", "ReLU 函数", "ReLU 定义为 max(0, x)，正半轴梯度恒为一，极大缓解了梯度消失并大幅加速计算，但负半轴输出恒为零可能产生神经元死亡。"),
    24: ("Swish 平滑自门控激活函数", "Swish 函数", "Swish 定义为 x 乘以 Sigmoid(x)，在零点附近光滑连续且允许小幅负值回传梯度，在深层视觉与语言模型中表现优异。"),
    25: ("4.4 损失函数（Loss Functions）", "4.4 损失函数", "第四节介绍损失函数，它是衡量模型预测值与真实标签差距的标尺，也是驱动参数优化的方向盘。"),
    26: ("损失函数的作用：量化误差并指引优化", "损失函数作用", "训练过程中，模型通过计算每个样本的预测损失并求平均，把好坏的定性评价转化为可以求导最小化的连续目标值。"),
    27: ("0-1 损失函数及其不可微局限", "0-1 损失", "零一损失在预测正确时记零、错误时记一，最贴近分类准确率定义，但它是阶跃函数、处处导数为零，无法直接用于梯度下降。"),
    28: ("绝对值损失函数（MAE / L1 损失）", "MAE 绝对值损失", "平均绝对误差 MAE 对预测偏差取绝对值求均值，对异常离群点更加鲁棒，但在零误差点存在折角导数不连续。"),
    29: ("均方误差损失函数（MSE / L2 损失）", "MSE 均方误差", "均方误差 MSE 对误差取平方，处处光滑可微且会放大大误差的惩罚力度，是回归任务最经典的损失函数。"),
    30: ("交叉熵损失函数（Cross-Entropy Loss）", "交叉熵损失", "交叉熵衡量真实概率分布与模型预测分布的差异，当正确类别预测概率偏低时产生陡峭梯度，是多分类任务的首选损失。"),
    31: ("4.5 参数优化与正则化方法", "4.5 参数优化", "第五节聚焦参数优化与正则化，解决网络如何快速找到最优权重以及如何防止死记硬背训练集的问题。"),
    32: ("目标函数与迭代优化总览", "参数优化总览", "神经网络参数量庞大且损失曲面高度非凸，无法直接求解析解，必须依靠基于梯度的数值迭代方法逐步逼近低谷。"),
    33: ("梯度下降法（Gradient Descent）", "梯度下降法", "梯度下降沿着损失函数负梯度方向按学习率 η 迭代更新参数，学习率过小收敛慢，过大则容易跨过谷底引发振荡发散。"),
    34: ("动量法（Momentum）：借惯性冲出鞍点", "动量优化法", "动量法累加历史梯度的指数加权平均，像滚下山坡的小球一样在一致方向加速前进，同时抵消峡谷两侧的来回锯齿抖动。"),
    35: ("自适应学习率优化器（AdaGrad / RMSProp / Adam）", "自适应优化器", "自适应优化器为每个参数动态缩放步长，如 Adam 结合一阶动量与二阶梯度平方估计，在稀疏特征和深层网络上稳健高效。"),
    36: ("反向传播算法（Backpropagation）", "反向传播机理", "反向传播依托微积分链式法则，先正向计算每层输出与损失，再从输出层逐层反推每个权重的梯度，使深层网络训练成为可能。"),
    37: ("参数正则化：对抗过拟合的核心手段", "过拟合与正则化", "当模型容量过大或训练数据有限时，网络会在训练集上表现极好而在测试集上大幅滑坡，这就是过拟合，需要引入正则化约束。"),
    38: ("L2 正则化（权重衰减 / 岭回归）", "L2 正则化", "L2 正则化在损失中加入权重平方和惩罚项，鼓励所有权重保持较小且平滑的数值，有效降低模型对单个噪声特征的敏感度。"),
    39: ("L1 正则化与稀疏特征选择", "L1 正则化", "L1 正则化惩罚权重绝对值之和，倾向于把不重要特征的权重精确压缩为零，从而自动产生稀疏模型并实现特征筛选。"),
    40: ("Dropout 随机失活正则化", "Dropout 正则化", "Dropout 在训练每一步随机屏蔽一部分神经元，迫使网络不依赖单一路径、学出更冗余稳健的特征组合，推理时则恢复全部节点。"),
    41: ("4.6 模型评估方法与指标体系", "4.6 模型评估", "第六节学习模型评估，帮助我们用科学客观的指标衡量训练好的神经网络是否真正好用。"),
    42: ("准确率（Accuracy）的定义与类别不平衡陷阱", "准确率 Accuracy", "准确率统计预测正确的样本占总样本的比例，直观易懂；但在正负样本极度悬殊的场景下，单看准确率会产生严重误导。"),
    43: ("精确率（Precision）：预测为正中有多少真阳性", "精确率 Precision", "精确率衡量所有被模型判定为正类的样本里真正属于正类的比例，适合像垃圾邮件过滤这样严控误报的场景。"),
    44: ("召回率（Recall）：真实正样本找回了多少", "召回率 Recall", "召回率衡量所有真实正类样本中被模型成功检出的比例，适合疾病筛查和故障预警这类宁可多查也绝不能漏报的任务。"),
    45: ("F1 分数：精确率与召回率的调和平均", "F1 分数", "F1 分数是精确率与召回率的调和平均数，只有当两项指标同时较高时 F1 才会高，能有效避免偏科假象。"),
    46: ("基础划分法：训练集、验证集与测试集", "数据集三划分", "标准评估将原始数据分为训练集、验证集和测试集：训练集学参数，验证集调超参，测试集只用于最终无偏检验。"),
    47: ("K 折交叉验证（Cross-Validation）", "K 折交叉验证", "样本量有限时，K 折交叉验证轮流把每份数据当作验证集、取 K 次平均分，既充分利用数据又大幅降低单次划分的偶然波动。"),
    48: ("泛化能力评估与偏差-方差权衡", "泛化能力评估", "泛化能力衡量模型在从未见过的新数据上的表现，核心在于在欠拟合的高偏差与过拟合的高方差之间找到最佳平衡点。"),
    49: ("4.7 拓展讨论：深度学习的工程视野", "4.7 拓展讨论", "最后进入第七节拓展讨论，从单纯的算法原理跳出来，审视现实中大规模神经网络训练的工程挑战。"),
    50: ("训练效率、算力消耗与本章总结", "效率与全章总结", "深层神经网络的落地需要综合权衡算力、显存与能效。回顾本章，从单个神经元到反向传播与泛化评估，已构建起完整的深度学习基石。"),
}


def _first_sentence(s: str, max_len: int = 44) -> str:
    s = s.strip()
    parts = [p.strip() for p in re.split(r"[。；]", s) if p.strip()]
    if parts and len(parts[0]) <= max_len:
        return parts[0]
    if parts:
        sub = [p.strip() for p in parts[0].split("，") if p.strip()]
        out = ""
        for seg in sub:
            cand = f"{out}，{seg}" if out else seg
            if len(cand) <= max_len:
                out = cand
            else:
                break
        if out:
            return out
    return s[:max_len]


def _clean_slide_texts(raw_list: list[str]) -> list[str]:
    out = []
    for x in raw_list:
        s = re.sub(r"\s+", " ", x).strip()
        if not s or len(s) <= 3:
            continue
        if re.fullmatch(r"\d{1,3}", s):
            continue
        if "Tonghua Su" in s or "School of Software" in s:
            continue
        out.append(s)
    return out


def _trim_at_boundary(s: str, max_len: int) -> str:
    s = s.strip()
    if len(s) <= max_len:
        return s
    cut = s[:max_len]
    for sep in ("。", "；", "，", ". ", "; ", ", ", " "):
        idx = cut.rfind(sep)
        if idx >= int(max_len * 0.55):
            return cut[: idx + (1 if sep in ("。",) else 0)].strip()
    return cut.strip()


def build_10_ai_nn() -> Path:
    run_dir = PROTO_ROOT / "runs" / "10_ai_nn"
    deck = json.loads((run_dir / "extracted_deck.json").read_text(encoding="utf-8"))
    host_pages = {1, 19, 36, 50}

    slides_out: list[dict[str, Any]] = []
    for sl in deck["slides"]:
        pn = int(sl["visible_page"])
        zh_title, sec_lbl, narr = NN_SLIDE_GUIDE.get(pn, (sl.get("title") or f"第 {pn} 页", f"第 {pn} 页", f"本页讲解 {sl.get('title', '')}。"))
        raw_texts = _clean_slide_texts(sl.get("texts", []))
        imgs = sl.get("embedded_images", [])
        is_host = pn in host_pages
        clean_sub = _first_sentence(narr, 44)
        narr_parts = [p.strip() for p in re.split(r"[。；]", narr) if p.strip()]
        narr_p0 = narr_parts[0] if narr_parts else narr
        narr_p1 = narr_parts[1] if len(narr_parts) > 1 else narr_p0

        if pn == 1:
            spec: dict[str, Any] = {
                "page": pn,
                "section": sec_lbl,
                "template": "hero_cover",
                "teacher_host": True,
                "kicker": "AI GENERAL COURSE  ·  CHAPTER 4  ·  NEURAL NETWORKS BASICS",
                "headline": "Chapter 4 · 神经网络基础",
                "subhead": "神经元数学模型 · 多层感知机 · 激活与损失函数 · 反向传播与评估",
                "tagline": "从生物神经元抽象到现代深度学习训练全链路的核心数学基石",
                "chips": [
                    {"title": "模型结构演进", "desc": "M-P 神经元 → 单层感知机 → 多层感知机"},
                    {"title": "非线性与优化", "desc": "激活函数、损失函数与反向传播梯度更新"},
                    {"title": "正则化与评估", "desc": "L1/L2/Dropout 防过拟合与 F1 交叉验证"},
                ],
                "beats": [{"narration": narr, "subtitle": "第四章导学：从神经元模型到反向传播与泛化评估"}],
            }
        elif pn in (3, 10, 19, 25, 31, 41, 49):
            spec = {
                "page": pn,
                "section": sec_lbl,
                "template": "hero_cover",
                "teacher_host": is_host,
                "kicker": "CHAPTER 4  ·  SECTION ANCHOR",
                "headline": zh_title,
                "subhead": sl.get("title", ""),
                "tagline": clean_sub,
                "chips": [
                    {"title": "核心概念", "desc": "建立清晰的数学定义与直观物理图像"},
                    {"title": "关键机理", "desc": "掌握推导逻辑与典型应用场景"},
                    {"title": "避坑要点", "desc": "辨析常见误区与工程实践取舍"},
                ],
                "beats": [{"narration": narr, "subtitle": zh_title}],
            }
        elif imgs:
            c_desc0 = _trim_at_boundary(raw_texts[0], 92) if raw_texts else narr_p0
            c_desc1 = _trim_at_boundary(raw_texts[1], 92) if len(raw_texts) > 1 else narr_p1
            spec = {
                "page": pn,
                "section": sec_lbl,
                "template": "figure_focus",
                "teacher_host": is_host,
                "headline": zh_title,
                "subhead": (sl.get("title") or "DIAGRAM ANALYSIS").upper()[:64],
                "figure_asset": imgs[0]["asset_key"],
                "figure_bg": "#ffffff",
                "callouts": [
                    {"badge": "核心机制", "title": sec_lbl, "desc": c_desc0, "zoom": 1.0, "focus_xy": [0.5, 0.5]},
                    {"badge": "要点提炼", "title": "关键规律总结", "desc": c_desc1, "zoom": 1.0, "focus_xy": [0.5, 0.5]},
                ],
                "beats": [{"narration": narr, "subtitle": f"{sec_lbl}：{clean_sub}"}],
            }
        else:
            cards = []
            src_pts = raw_texts[:4] if raw_texts else [narr_p0]
            for ci, pt in enumerate(src_pts):
                cards.append({"tag": f"要点 0{ci+1}", "title": _trim_at_boundary(pt, 26), "desc": _trim_at_boundary(pt, 110)})
            spec = {
                "page": pn,
                "section": sec_lbl,
                "template": "concept_cards",
                "teacher_host": is_host,
                "headline": zh_title,
                "subhead": (sl.get("title") or "CONCEPT BREAKDOWN").upper()[:64],
                "anchor_badge": sec_lbl,
                "anchor_title": zh_title,
                "anchor_summary": clean_sub,
                "cards": cards,
                "beats": [{"narration": narr, "subtitle": f"{sec_lbl}：{clean_sub}"}],
            }
        slides_out.append(spec)

    sb = {
        "course_slug": "10_ai_nn_tech",
        "course_tag": "神经网络基础",
        "course_code": "AI CH04 / NN",
        "theme_id": "tech_cyan",
        "slides": slides_out,
    }
    out = run_dir / "storyboard.json"
    out.write_text(json.dumps(sb, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {out} ({len(slides_out)} slides, host={sorted(host_pages)})")
    return out


if __name__ == "__main__":
    build_09_astro_bbn()
    build_10_ai_nn()
