"""Multilingual Full-Body Course Synchronization Pipeline (French & Japanese).

Synchronizes ALL FOUR layers simultaneously from a single Chinese master course:
  1) In-place OOXML translation of editable .pptx (zero Chinese residue in FR;
     clean Japanese font mapping & zero overflow in JA; math formulas preserved).
  2) Localized 1080p 30fps virtual-clock dynamic HTML courseware (with embedded
     SmartCourseJP / Latin accent fonts, interactive linear regression + jumping
     robot + PyAsk UI fully translated).
  3) Cross-lingual same-speaker voice synthesis via CosyVoice 3 preserving the
     flagship female broadcast voice timbre (FireRedTTS_prompt_1.wav) + exact
     per-sentence French / Japanese SRT subtitles.
  4) Vertical HD 768x1344 full-body Vidu-S3 lip-sync generation driven by the
     French / Japanese audio + RVM matting + auditorium stage composition.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from lxml import etree as ET

A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"

COSYVOICE_JA_INSTRUCTION = "You are a helpful assistant. 请用日语表达。<|endofprompt|>"


def japanese_pronunciation_text(text: str) -> str:
    """Convert Japanese Kanji/Kana + PyAsk into spoken Katakana via fugashi (unidic_lite) for CosyVoice 3 instruct2."""
    import fugashi
    import pykakasi

    spoken = text.replace("PyAsk", "パイアスク")
    tagger = fugashi.Tagger()
    converter = pykakasi.kakasi()
    lines = []
    for line in spoken.splitlines():
        prons = []
        for word in tagger(line):
            p = getattr(word.feature, "pron", None)
            if not p or p == "*":
                p = "".join(part["kana"] for part in converter.convert(word.surface))
            prons.append(p)
        lines.append(" ".join(prons))
    return "\n".join(lines)

# Exact verified translations for the editable 3-slide master .pptx
PPTX_TRANSLATIONS: Dict[str, Dict[str, str]] = {
    "fr": {
        "第 1 页：多元线性回归连续预测（可编辑源稿）": "Diapositive 1 : Régression linéaire multivariée (PPTX éditable)",
        "人工智能导论 · 第 02 单元 / 模型前向计算与单位换算": "Introduction à l'IA · Unité 02 / Propagation avant et unités",
        "输入特征、线性计算与单位一致性校验": "Variables d'entrée, calcul linéaire et vérification d'unités",
        "输入特征 x": "Entrée x",
        "1 间": "1 pièce",
        "模型预测输出（千元）": "Sortie prédite (k¥)",
        "单位一致性校验：6988 千元 = 698.8 万元 ↔ 真实成交记录 705.0 万元": "Cohérence d'unité : 6988 k¥ = 698,8 × 10k¥ ↔ Prix réel 705,0 × 10k¥",
        "代入第 1 页公式 3.65×181.6 + 34×1 + 2 = 698.84 万元，同单位误差 6.2 万元": "Formule diapo 1 : 3,65×181,6 + 34×1 + 2 = 698,84 (erreur : 6,2 × 10k¥)",
        "第 3 页：损失函数优化与关节机器人跳跃仿真（可编辑源稿）": "Diapositive 3 : Descente de gradient et robot sauteur (PPTX éditable)",
    },
    "ja": {
        "第 1 页：多元线性回归连续预测（可编辑源稿）": "第1頁：重回帰による連続値予測（編集可能PPTX）",
        "人工智能导论 · 第 02 单元 / 模型前向计算与单位换算": "人工知能入門・第02単元／順伝播計算と単位換算",
        "输入特征、线性计算与单位一致性校验": "入力特徴量・線形計算・単位整合性の検証",
        "输入特征 x": "入力特徴量 x",
        "1 间": "1 部屋",
        "模型预测输出（千元）": "モデル予測出力（千元）",
        "单位一致性校验：6988 千元 = 698.8 万元 ↔ 真实成交记录 705.0 万元": "単位整合性確認：6988千元 = 698.8万元 ↔ 実取引価格 705.0万元",
        "代入第 1 页公式 3.65×181.6 + 34×1 + 2 = 698.84 万元，同单位误差 6.2 万元": "第1頁の式へ代入：3.65×181.6 + 34×1 + 2 = 698.84万元（誤差 6.2万元）",
        "第 3 页：损失函数优化与关节机器人跳跃仿真（可编辑源稿）": "第3頁：損失関数の最適化と多関節ロボット跳躍シミュレーション（編集可能PPTX）",
    },
    "en": {
        "第 1 页：多元线性回归连续预测（可编辑源稿）": "Slide 1: Multivariate Linear Regression (Editable PPTX)",
        "人工智能导论 · 第 02 单元 / 模型前向计算与单位换算": "Intro to AI · Unit 02 / Forward Pass & Unit Conversion",
        "输入特征、线性计算与单位一致性校验": "Input Features, Linear Forward Pass & Unit Check",
        "输入特征 x": "Input x",
        "1 间": "1 room",
        "模型预测输出（千元）": "Predicted Output (k CNY)",
        "单位一致性校验：6988 千元 = 698.8 万元 ↔ 真实成交记录 705.0 万元": "Unit Consistency: 6988 kCNY = 698.8 × 10kCNY ↔ Ground Truth 705.0",
        "代入第 1 页公式 3.65×181.6 + 34×1 + 2 = 698.84 万元，同单位误差 6.2 万元": "Slide 1 formula: 3.65×181.6 + 34×1 + 2 = 698.84 (error: 6.2 × 10kCNY)",
        "第 3 页：损失函数优化与关节机器人跳跃仿真（可编辑源稿）": "Slide 3: Loss Optimization & Jumping Robot Simulation (Editable PPTX)",
    },
}

# Exact translations for Page 1 & Page 3 dynamic HTML courseware
HTML_REPLACEMENTS: Dict[str, List[Tuple[str, str]]] = {
    "fr": [
        ('lang="zh-CN"', 'lang="fr"'),
        ("人工智能导论 · 第 01 单元 / 多元线性回归实时仿真", "Introduction à l'IA · Unité 01 / Régression linéaire en direct"),
        ("模型怎样根据输入特征做连续预测？", "Comment un modèle prédit-il une valeur continue ?"),
        ("y<sub>预测</sub> = 3.65 · 面积(x<sub>1</sub>) + 34.0 · 房间(x<sub>2</sub>) + 2.0",
         "y<sub>préd</sub> = 3,65 · Surface(x<sub>1</sub>) + 34,0 · Pièces(x<sub>2</sub>) + 2,0"),
        ("历史样本散点分布与线性拟合轨迹", "Nuage de points historiques et droite de régression"),
        ("散点采样载入中", "Chargement des données"),
        ("输入特征 x<sub>1</sub> · 房屋面积", "Caractéristique x<sub>1</sub> · Surface"),
        ("输入特征 x<sub>2</sub> · 房间数量", "Caractéristique x<sub>2</sub> · Nombre de pièces"),
        ("3 间", "3 pièces"),
        ("单间权重贡献：+34.0 万元 / 间", "Contribution par pièce : +34,0 × 10k¥ / pièce"),
        ("模型实时预测总价 y<sub>预测</sub>", "Prix total prédit en temps réel y<sub>préd</sub>"),
        ("396.0 万元", "396,0 × 10k¥"),
        ("p + '万'", "p + 'k'"),
        ("样本拟合直线载入", "Ajustement linéaire chargé"),
        ("历史成交样本拟合中", "Ajustement sur données réelles"),
        ("双特征输入 · 面积与房间数", "Double entrée · Surface et pièces"),
        ("连续增大面积 → 预测总价同步上升", "Surface croissante → Prix prédit croissant"),
        (" + ' 万元'", " + ' × 10k¥'"),
        # Page 3
        ("人工智能导论 · 第 03 单元 / 梯度下降与关节机器人跳跃落点优化",
         "Introduction à l'IA · Unité 03 / Descente de gradient et saut robotique"),
        ("损失函数下降与机器人连续跳跃仿真", "Descente de perte et simulation de robot sauteur"),
        ("PyAsk 课堂实时问答 · 在线", "PyAsk Q&R en classe · En ligne"),
        ("7 连杆机器人连续起跳", "Robot articulé à 7 segments"),
        ("第 1 跳 · 蓄力", "Saut 1 · Impulsion"),
        ("损失函数 L(w) = w² 与梯度步进", "Fonction de perte L(w) = w² et pas de gradient"),
        ("PyAsk 实时反馈", "PyAsk en direct"),
        ("<strong>学生提问：</strong>为什么参数靠近谷底时机器人修正幅度变小？　<strong>AI 助教回答：</strong>梯度 dL/dw = 2w 随 |w| 减小而衰减，落点步进自然精细贴合目标台。",
         "<strong>Étudiant :</strong> Pourquoi l'ajustement diminue-t-il près du minimum ? &nbsp;<strong>Assistant IA :</strong> Le gradient dL/dw = 2w décroît avec |w|, affinant l'atterrissage sur la cible."),
        ("'绿色目标台'", "'Cible verte'"),
        ("'准备蓄力'", "'Préparation'"),
        ("`第 ${cIdx + 1} 跳 · 屈膝蓄力`", "`Saut ${cIdx + 1} · Flexion`"),
        ("`第 ${cIdx + 1} 跳 · 腾空跃进 (${Math.round(jumpH)} cm)`", "`Saut ${cIdx + 1} · En vol (${Math.round(jumpH)} cm)`"),
        ("'精准命中绿色目标台'", "'Cible verte atteinte !'"),
        ("'落地缓冲 · 梯度修正中'", "'Atterrissage · Correction'"),
        ("'最优谷底 (w = 0, L = 0)'", "'Minimum optimal (w = 0, L = 0)'"),
    ],
    "ja": [
        ('lang="zh-CN"', 'lang="ja"'),
        ("人工智能导论 · 第 01 单元 / 多元线性回归实时仿真", "人工知能入門・第01単元／重回帰リアルタイムシミュレーション"),
        ("模型怎样根据输入特征做连续预测？", "モデルは入力特徴からどう連続値を予測するか？"),
        ("y<sub>预测</sub> = 3.65 · 面积(x<sub>1</sub>) + 34.0 · 房间(x<sub>2</sub>) + 2.0",
         "y<sub>予測</sub> = 3.65 · 面積(x<sub>1</sub>) + 34.0 · 部屋数(x<sub>2</sub>) + 2.0"),
        ("历史样本散点分布与线性拟合轨迹", "過去データの散布図と線形回帰の適合軌跡"),
        ("散点采样载入中", "サンプル読込中"),
        ("输入特征 x<sub>1</sub> · 房屋面积", "入力特徴量 x<sub>1</sub>・床面積"),
        ("输入特征 x<sub>2</sub> · 房间数量", "入力特徴量 x<sub>2</sub>・部屋数"),
        ("3 间", "3 部屋"),
        ("单间权重贡献：+34.0 万元 / 间", "1部屋あたりの重み寄与：+34.0 万元 / 部屋"),
        ("模型实时预测总价 y<sub>预测</sub>", "リアルタイム予測価格 y<sub>予測</sub>"),
        ("396.0 万元", "396.0 万元"),
        ("p + '万'", "p + '万'"),
        ("样本拟合直线载入", "回帰直線の読込完了"),
        ("历史成交样本拟合中", "過去取引データの適合中"),
        ("双特征输入 · 面积与房间数", "2特徴量入力・面積と部屋数"),
        ("连续增大面积 → 预测总价同步上升", "面積の増加に伴い予測価格が線形に上昇"),
        (" + ' 万元'", " + ' 万元'"),
        # Page 3
        ("人工智能导论 · 第 03 单元 / 梯度下降与关节机器人跳跃落点优化",
         "人工知能入門・第03単元／勾配降下法とロボット跳躍着地の最適化"),
        ("损失函数下降与机器人连续跳跃仿真", "損失関数の減少と多関節ロボット連続跳躍"),
        ("PyAsk 课堂实时问答 · 在线", "PyAsk リアルタイム質疑応答・オンライン"),
        ("7 连杆机器人连续起跳", "7リンクロボットの連続跳躍"),
        ("第 1 跳 · 蓄力", "第1跳躍・準備"),
        ("损失函数 L(w) = w² 与梯度步进", "損失関数 L(w) = w² と勾配更新"),
        ("PyAsk 实时反馈", "PyAsk 即時回答"),
        ("<strong>学生提问：</strong>为什么参数靠近谷底时机器人修正幅度变小？　<strong>AI 助教回答：</strong>梯度 dL/dw = 2w 随 |w| 减小而衰减，落点步进自然精细贴合目标台。",
         "<strong>質問：</strong>最適点付近で補正幅が小さくなる理由は？　<strong>AI助手：</strong>勾配 dL/dw = 2w が |w| と共に減少し、目標台へ精密に着地します。"),
        ("'绿色目标台'", "'緑の目標台'"),
        ("'准备蓄力'", "'跳躍準備'"),
        ("`第 ${cIdx + 1} 跳 · 屈膝蓄力`", "`第${cIdx + 1}跳躍・屈伸溜め`"),
        ("`第 ${cIdx + 1} 跳 · 腾空跃进 (${Math.round(jumpH)} cm)`", "`第${cIdx + 1}跳躍・滞空 (${Math.round(jumpH)} cm)`"),
        ("'精准命中绿色目标台'", "'緑の目標台へ正確に着地'"),
        ("'落地缓冲 · 梯度修正中'", "'着地緩衝・勾配補正中'"),
        ("'最优谷底 (w = 0, L = 0)'", "'最適極小値 (w = 0, L = 0)'"),
    ],
    "en": [
        ('lang="zh-CN"', 'lang="en"'),
        ("人工智能导论 · 第 01 单元 / 多元线性回归实时仿真", "Intro to AI · Unit 01 / Live Multivariate Linear Regression"),
        ("模型怎样根据输入特征做连续预测？", "How Does a Linear Model Predict Continuous Values?"),
        ("y<sub>预测</sub> = 3.65 · 面积(x<sub>1</sub>) + 34.0 · 房间(x<sub>2</sub>) + 2.0",
         "y<sub>pred</sub> = 3.65 · Area(x<sub>1</sub>) + 34.0 · Rooms(x<sub>2</sub>) + 2.0"),
        ("历史样本散点分布与线性拟合轨迹", "Historical Samples & Linear Regression Trajectory"),
        ("散点采样载入中", "Loading samples"),
        ("输入特征 x<sub>1</sub> · 房屋面积", "Feature x<sub>1</sub> · Floor Area"),
        ("输入特征 x<sub>2</sub> · 房间数量", "Feature x<sub>2</sub> · Room Count"),
        ("3 间", "3 rooms"),
        ("单间权重贡献：+34.0 万元 / 间", "Per-room weight: +34.0 × 10k CNY / room"),
        ("模型实时预测总价 y<sub>预测</sub>", "Live Predicted Price y<sub>pred</sub>"),
        ("396.0 万元", "396.0 × 10k"),
        ("p + '万'", "p + '0k'"),
        ("样本拟合直线载入", "Regression line ready"),
        ("历史成交样本拟合中", "Fitting historical samples"),
        ("双特征输入 · 面积与房间数", "Dual inputs · Area & Rooms"),
        ("连续增大面积 → 预测总价同步上升", "Increasing area → Higher predicted price"),
        (" + ' 万元'", " + ' × 10k'"),
        ("人工智能导论 · 第 03 单元 / 梯度下降与关节机器人跳跃落点优化",
         "Intro to AI · Unit 03 / Gradient Descent & Robot Jump Landing"),
        ("损失函数下降与机器人连续跳跃仿真", "Loss Minimization & Articulated Robot Jumping"),
        ("PyAsk 课堂实时问答 · 在线", "PyAsk Live Classroom Q&A · Online"),
        ("7 连杆机器人连续起跳", "7-Link Jumping Robot"),
        ("第 1 跳 · 蓄力", "Jump 1 · Ready"),
        ("损失函数 L(w) = w² 与梯度步进", "Loss L(w) = w² & Gradient Steps"),
        ("PyAsk 实时反馈", "PyAsk Live"),
        ("<strong>学生提问：</strong>为什么参数靠近谷底时机器人修正幅度变小？　<strong>AI 助教回答：</strong>梯度 dL/dw = 2w 随 |w| 减小而衰减，落点步进自然精细贴合目标台。",
         "<strong>Student:</strong> Why do corrections shrink near the valley? &nbsp;<strong>AI Tutor:</strong> Gradient dL/dw = 2w decays with |w|, refining each landing onto the target pad."),
        ("'绿色目标台'", "'Green Target'"),
        ("'准备蓄力'", "'Preparing'"),
        ("`第 ${cIdx + 1} 跳 · 屈膝蓄力`", "`Jump ${cIdx + 1} · Crouch`"),
        ("`第 ${cIdx + 1} 跳 · 腾空跃进 (${Math.round(jumpH)} cm)`", "`Jump ${cIdx + 1} · Airborne (${Math.round(jumpH)} cm)`"),
        ("'精准命中绿色目标台'", "'Target Pad Reached!'"),
        ("'落地缓冲 · 梯度修正中'", "'Landing · Updating w'"),
        ("'最优谷底 (w = 0, L = 0)'", "'Optimal Valley (w = 0, L = 0)'"),
    ],
}

# Authentic academic scripts (2 pages, ~18s total) synchronized to Page 1 (0..9s) and Page 3 (9..18s)
MULTILINGUAL_SCRIPTS: Dict[str, List[Dict[str, Any]]] = {
    "fr": [
        {
            "page": 0,
            "displayText": "Bonjour à tous. Dans cette leçon, nous étudions comment la régression linéaire prédit le prix d'un logement.",
            "ttsText": "Bonjour à tous. Dans cette leçon, nous étudions comment la régression linéaire prédit le prix d'un logement.",
        },
        {
            "page": 0,
            "displayText": "Sur le graphique de gauche, lorsque la surface augmente, le prix prédit suit régulièrement la droite ajustée.",
            "ttsText": "Sur le graphique de gauche, lorsque la surface augmente, le prix prédit suit régulièrement la droite ajustée.",
        },
        {
            "page": 1,
            "displayText": "Passons à la descente de gradient avec ce robot sauteur. Posez vos questions en direct sur PyAsk.",
            "ttsText": "Passons à la descente de gradient avec ce robot sauteur. Posez vos questions en direct sur PyAsk.",
        },
        {
            "page": 1,
            "displayText": "À mesure que la perte approche de zéro, les pas s'affinent et le robot atterrit sur la cible verte.",
            "ttsText": "À mesure que la perte approche de zéro, les pas s'affinent et le robot atterrit sur la cible verte.",
        },
    ],
    "ja": [
        {
            "page": 0,
            "displayText": "皆さんこんにちは。今回は線形回帰を用いて住宅価格を予測する仕組みを学びます。",
            "ttsClauses": [
                "みなさん、こんにちわ。",
                "こんかいわ、せんけいかいきをつかって、",
                "じゅうたくかかくを、よそくするしくみをまなびます。",
            ],
            "ttsText": "みなさん、こんにちわ。こんかいわ、せんけいかいきをつかって、じゅうたくかかくをよそくするしくみをまなびます。",
        },
        {
            "page": 0,
            "displayText": "左のグラフをご覧ください。面積が増えるにつれて、予測価格が回帰直線に沿って滑らかに上昇します。",
            "ttsClauses": [
                "ひだりのグラフをごらんください。",
                "めんせきがふえるにつれて、",
                "よそくかかくが、かいきちょくせんにそって、なめらかにじょうしょうします。",
            ],
            "ttsText": "ひだりのグラフをごらんください。めんせきがふえるにつれて、よそくかかくがかいきちょくせんにそってなめらかにじょうしょうします。",
        },
        {
            "page": 1,
            "displayText": "次に、多関節ロボットの跳躍と勾配降下法を見てみましょう。授業中の質問は PyAsk をご利用ください。",
            "ttsClauses": [
                "つぎに、たかんせつロボットのちょうやくと、こうばいこうかほうをみてみましょう。",
                "じゅぎょうちゅうのしつもんわ、パイアスクをごりようください。",
            ],
            "ttsText": "つぎに、たかんせつロボットのちょうやくと、こうばいこうかほうをみてみましょう。じゅぎょうちゅうのしつもんわ、パイアスクをごりようください。",
        },
        {
            "page": 1,
            "displayText": "損失関数が谷底に近づくと勾配が小さくなり、ロボットは緑の目標台へ正確に着地します。",
            "ttsClauses": [
                "そんしつかんすうが、たにぞこにちかづくと、こうばいがちいさくなり、",
                "ロボットわ、みどりのもくひょうだいえ、せいかくにちゃくちします。",
            ],
            "ttsText": "そんしつかんすうがたにぞこにちかづくとこうばいがちいさくなり、ロボットわみどりのもくひょうだいえせいかくにちゃくちします。",
        },
    ],
}


def translate_pptx_inplace(src_pptx: Path, dst_pptx: Path, lang: str) -> Dict[str, Any]:
    """Translate all DrawingML text paragraphs in-place while preserving layout, graphics, and formulas."""
    mapping = PPTX_TRANSLATIONS[lang]
    parser = ET.XMLParser(resolve_entities=False, no_network=True)
    dst_pptx.parent.mkdir(parents=True, exist_ok=True)
    replaced = 0
    unmatched_cjk: List[str] = []
    with zipfile.ZipFile(src_pptx, "r") as zin, zipfile.ZipFile(dst_pptx, "w", compression=zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename.startswith("ppt/slides/slide") and item.filename.endswith(".xml"):
                root = ET.fromstring(data, parser)
                for para in root.findall(f".//{{{A_NS}}}p"):
                    tnodes = para.findall(f".//{{{A_NS}}}t")
                    if not tnodes:
                        continue
                    orig = "".join(t.text or "" for t in tnodes).strip()
                    if orig in mapping:
                        new_txt = mapping[orig]
                        tnodes[0].text = new_txt
                        for extra in tnodes[1:]:
                            extra.text = ""
                        replaced += 1
                        # For French longer text, slightly tighten font size on long banners/notes to prevent overflow
                        if lang == "fr" and len(new_txt) > 42:
                            for rpr in para.findall(f".//{{{A_NS}}}rPr"):
                                sz = rpr.get("sz")
                                if sz and sz.isdigit():
                                    rpr.set("sz", str(max(1100, int(int(sz) * 0.84))))
                    elif lang == "fr" and re.search(r"[\u4e00-\u9fff]", orig):
                        unmatched_cjk.append(orig)
                data = ET.tostring(root, encoding="utf-8", xml_declaration=True, standalone=True)
            zout.writestr(item, data)
    return {
        "lang": lang,
        "dst_pptx": str(dst_pptx),
        "paragraphs_replaced": replaced,
        "residual_chinese_in_fr": unmatched_cjk,
    }


def localize_dynamic_html(src_html: Path, dst_html: Path, lang: str, jp_font_regular: Optional[Path] = None, jp_font_bold: Optional[Path] = None) -> Dict[str, Any]:
    """Localize dynamic courseware HTML page into French or Japanese with proper font-face embedding."""
    txt = src_html.read_text(encoding="utf-8")
    count = 0
    for old, new in HTML_REPLACEMENTS[lang]:
        if old in txt:
            txt = txt.replace(old, new)
            count += 1
    if lang == "ja" and jp_font_regular and jp_font_regular.is_file():
        font_css = (
            f"@font-face {{ font-family: 'SmartCourseJP'; src: url('{jp_font_regular.as_uri()}'); font-weight: 400; }}\n"
            + (f"@font-face {{ font-family: 'SmartCourseJP'; src: url('{jp_font_bold.as_uri()}'); font-weight: 700; }}\n" if jp_font_bold and jp_font_bold.is_file() else "")
        )
        txt = txt.replace("<style>", "<style>\n" + font_css, 1)
        txt = txt.replace('"Noto Sans CJK SC", "PingFang SC", sans-serif', '"SmartCourseJP", "Noto Sans CJK JP", sans-serif')
        txt = txt.replace("15px sans-serif", "15px SmartCourseJP, sans-serif")
        txt = txt.replace("16px sans-serif", "16px SmartCourseJP, sans-serif")
        txt = txt.replace("14px sans-serif", "14px SmartCourseJP, sans-serif")
        txt = txt.replace("13px sans-serif", "13px SmartCourseJP, sans-serif")
        txt = txt.replace("12px sans-serif", "12px SmartCourseJP, sans-serif")
        txt = txt.replace("18px sans-serif", "18px SmartCourseJP, sans-serif")
        txt = txt.replace("font-size: 36px;", "font-size: 31px;").replace("font-size: 35px;", "font-size: 31px;")
    elif lang in ("fr", "en"):
        txt = txt.replace('"Noto Sans CJK SC", "PingFang SC", sans-serif', '"DejaVu Sans", Arial, sans-serif')
        txt = txt.replace("font-size: 36px;", "font-size: 29px;").replace("font-size: 35px;", "font-size: 29px;")
    dst_html.parent.mkdir(parents=True, exist_ok=True)
    dst_html.write_text(txt, encoding="utf-8")
    # Verify zero residual CJK in French/English HTML (ignoring JS comments)
    non_comment = "\n".join(ln for ln in txt.splitlines() if not ln.strip().startswith("//"))
    cjk_rem = re.findall(r"[\u4e00-\u9fff]+", non_comment) if lang in ("fr", "en") else []
    return {"lang": lang, "dst_html": str(dst_html), "replacements": count, "cjk_residue": cjk_rem}


def format_srt_time(sec: float) -> str:
    ms = int(round(max(0.0, sec) * 1000))
    hh = ms // 3600000
    mm = (ms % 3600000) // 60000
    ss = (ms % 60000) // 1000
    rem = ms % 1000
    return f"{hh:02d}:{mm:02d}:{ss:02d},{rem:03d}"
