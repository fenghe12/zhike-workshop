"""Explicit visual tracks and per-slide Office animation detection."""
from __future__ import annotations

import os
import posixpath
import re
import zipfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal
from xml.etree import ElementTree as ET

TrackType = Literal['static_slide', 'manim_animation', 'dynamic_web_capture', 'native_office_animation']
TRACK_TYPES = {'static_slide', 'manim_animation', 'dynamic_web_capture', 'native_office_animation'}
NS = {'p': 'http://schemas.openxmlformats.org/presentationml/2006/main',
      'r': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'}
REL_NS = 'http://schemas.openxmlformats.org/package/2006/relationships'
DYNAMIC_SUFFIXES = {'.mp4', '.gif', '.m4v', '.mov', '.avi', '.wmv', '.webm', '.mpeg', '.mpg'}


class DynamicExportUnavailableError(RuntimeError):
    """A dynamic Office page cannot be represented by a static slide export."""


@dataclass
class SlideTrack:
    page_id: int
    track_type: TrackType
    image_path: str | None = None
    video_path: str | None = None
    url: str | None = None
    cues: list | None = None

    def to_dict(self):
        return asdict(self)


def detect_pptx_dynamic_elements(pptx_path):
    """Read slide XML and its own relationships, preserving presentation order.

    Unreferenced package media does not mark unrelated slides as animated.
    Timing nodes, including empty timing nodes, are always reported.
    """
    with zipfile.ZipFile(pptx_path) as package:
        names = set(package.namelist())
        slide_parts = sorted((n for n in names if re.fullmatch(r'ppt/slides/slide\d+\.xml', n)),
                             key=lambda n: int(re.search(r'slide(\d+)\.xml', n).group(1)))
        if 'ppt/presentation.xml' in names and 'ppt/_rels/presentation.xml.rels' in names:
            rels = ET.fromstring(package.read('ppt/_rels/presentation.xml.rels'))
            mapping = {r.attrib['Id']: posixpath.normpath(posixpath.join('ppt', r.attrib['Target'])).lstrip('/')
                       for r in rels if r.attrib.get('TargetMode') != 'External'}
            presentation = ET.fromstring(package.read('ppt/presentation.xml'))
            ordered = [mapping[n.attrib[f"{{{NS['r']}}}id"]]
                       for n in presentation.findall('p:sldIdLst/p:sldId', NS)]
            # Also inspect orphan slide parts, so malformed packages cannot conceal timing nodes.
            slide_parts = ordered + [n for n in slide_parts if n not in ordered]
        result = []
        for page_id, part in enumerate(slide_parts, 1):
            root = ET.fromstring(package.read(part))
            timing = root.find('.//p:timing', NS) is not None
            media = []
            rel_part = posixpath.join(posixpath.dirname(part), '_rels', posixpath.basename(part) + '.rels')
            referenced_ids = {value for node in root.iter() for key, value in node.attrib.items()
                              if key.startswith('{' + NS['r'] + '}')}
            if rel_part in names:
                for rel in ET.fromstring(package.read(rel_part)):
                    target = rel.attrib['Target']
                    external = rel.attrib.get('TargetMode') == 'External'
                    resolved = target if external else posixpath.normpath(posixpath.join(posixpath.dirname(part), target)).lstrip('/')
                    suffix = Path(target.split('?', 1)[0]).suffix.lower()
                    if rel.attrib['Id'] in referenced_ids and suffix in DYNAMIC_SUFFIXES:
                        media.append({'relationship_id': rel.attrib['Id'], 'target': resolved,
                                      'media_type': suffix[1:], 'external': external,
                                      'package_member_exists': resolved in names if not external else None})
            dynamic = timing or bool(media)
            result.append({'page_id': page_id, 'slide_part': part, 'has_timing': timing,
                           'has_dynamic_elements': dynamic, 'media_references': media,
                           'track_type': 'native_office_animation' if dynamic else 'static_slide'})
        return result


def office_exporter():
    """An exporter is an explicitly configured executable using the M3 CLI contract."""
    value = os.environ.get('SMARTCOURSE_OFFICE_ANIMATION_EXPORTER')
    if not value or not Path(value).is_file() or not os.access(value, os.X_OK):
        raise DynamicExportUnavailableError(
            'Native Office animation detected. Configure SMARTCOURSE_OFFICE_ANIMATION_EXPORTER '
            'as an executable dynamic exporter; static PNG export is blocked.')
    return str(Path(value).resolve())


def build_slide_track_manifest(pptx_path, pages):
    detections = detect_pptx_dynamic_elements(pptx_path) if Path(pptx_path).suffix.lower() == '.pptx' else []
    dynamic_pages = {item['page_id'] for item in detections if item['has_dynamic_elements']}
    result = []
    for page in pages:
        page_id = int(page['page_id'])
        explicit = page.get('visual_track', {})
        kind = explicit.get('track_type', 'static_slide')
        if page_id in dynamic_pages:
            if kind != 'native_office_animation' and explicit:
                raise DynamicExportUnavailableError(f'Page {page_id} has native Office dynamics; its declared track is {kind}.')
            kind = 'native_office_animation'
        if kind not in TRACK_TYPES:
            raise ValueError(f'Unknown page track type: {kind}')
        if kind == 'native_office_animation' and not page.get('nativeBindings') and not explicit.get('video_path'):
            office_exporter()
        result.append(SlideTrack(page_id, kind, explicit.get('image_path'), explicit.get('video_path'),
                                 explicit.get('url'), explicit.get('cues', [])))
    return result
