"""Route every requested course deck through official DeepPresenter generation."""
from __future__ import annotations

import os
from pathlib import Path


def generate_course(topic: str, destination: Path, *, pages: int, audience: str,
                    minutes: int, language: str, requirements: str = "", source_material=None, gateway=None,
                    generator=None, teaching_plan=None) -> dict:
    if not topic.strip() or not 1 <= pages <= 30:
        raise ValueError("课程主题不能为空，生成页数须为 1 至 30")
    engine = generator or os.environ.get('SMARTCOURSE_PPT_GENERATOR', 'deeppresenter-native')
    if engine not in {'deeppresenter-native', 'deeppresenter'}:
        raise ValueError('课件生成只使用DeepPresenter，不能调用直接模型加固定版式的替代路径。')
    from .deeppresenter_native import generate_native
    return generate_native(topic,destination,pages=pages,audience=audience,minutes=minutes,
                           language=language,requirements=requirements,source_material=source_material,
                           teaching_plan=teaching_plan)
