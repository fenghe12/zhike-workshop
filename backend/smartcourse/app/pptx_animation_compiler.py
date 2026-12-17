"""Compile native PresentationML timing and LibreOffice-rendered layers to a frame clock.
Upgraded for broad real-world external .pptx compatibility:
  - Arbitrary aspect ratios (4:3, 16:10, A4, custom) cleanly letterboxed/pillarboxed onto 1920x1080
  - WordArt 3D / scene3d / sp3d graceful rasterization with non-fatal warnings
  - Relative & extended SVG motion paths (m/l/c/h/v/q/Q/H/V -> absolute M/L/C/Z)
  - Embedded video/media support across .mp4/.gif/.avi/.mov/.wmv/.mkv/.webm + <p:cmd> play triggers
  - Interactive click/trigger resilience (indefinite delays/durations, extra clicks auto-paced)
  - SmartArt / bldDgm / animClr / unknown PowerPoint filter graceful fallback with explicit warnings
"""
import copy, json, math, os, re, subprocess, zipfile, uuid, shutil, io
from pathlib import Path
from lxml import etree as ET
from PIL import Image, ImageSequence
import numpy as np
from concurrent.futures import ThreadPoolExecutor
from .dynamic_slide_capture import capture_dynamic_slide

P = '{http://schemas.openxmlformats.org/presentationml/2006/main}'
A = '{http://schemas.openxmlformats.org/drawingml/2006/main}'
R = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'
VIDEO_EXTS = ('.gif', '.mp4', '.avi', '.mov', '.wmv', '.mkv', '.webm', '.m4v')


def tag(e):
    return ET.QName(e).localname if isinstance(getattr(e, 'tag', None), str) else ''


def xml(blob):
    return ET.fromstring(blob, parser=ET.XMLParser(resolve_entities=False, no_network=True))


def page_parts(z):
    doc = xml(z.read('ppt/presentation.xml'))
    rels = xml(z.read('ppt/_rels/presentation.xml.rels'))
    targets = {r.get('Id'): r.get('Target') for r in rels}
    return [(t.lstrip('/') if t.startswith('/') else 'ppt/' + t) for t in (targets[x.get(R + 'id')] for x in doc.find(P + 'sldIdLst'))]


def inspect_deck(deck):
    with zipfile.ZipFile(deck) as z:
        issues = []
        for i, part in enumerate(page_parts(z), 1):
            for e in xml(z.read(part)).iter():
                if tag(e) in ('morph', 'scene3d', 'sp3d'):
                    issues.append(dict(page=i, effect=tag(e)))
        return issues


def _compute_viewport(cx: int, cy: int):
    """Map any slide aspect ratio cleanly onto 1920x1080 preserving exact aspect ratio."""
    ar = float(cx) / max(1.0, float(cy))
    if abs(ar - 16.0 / 9.0) <= 0.015:
        return 0, 0, 1920, 1080
    if ar < 16.0 / 9.0:
        rh = 1080
        rw = max(2, int(round(1080.0 * ar)))
        rw = min(1920, rw - (rw % 2))
        ox = (1920 - rw) // 2
        oy = 0
    else:
        rw = 1920
        rh = max(2, int(round(1920.0 / ar)))
        rh = min(1080, rh - (rh % 2))
        ox = 0
        oy = (1080 - rh) // 2
    return ox, oy, rw, rh


def path_segments(value, scale_w: float = 1920.0, scale_h: float = 1080.0):
    """Parse OOXML <p:animMotion path='...'> supporting both absolute (M/L/C/Q/H/V/Z)
    and lowercase relative (m/l/c/q/h/v/z) commands into absolute M/L/C/Z segments."""
    if not value:
        return [['M', 0.0, 0.0], ['L', 0.0, 0.0]]
    tokens = re.findall(r'[a-zA-Z]|[-+]?(?:\d*\.\d+|\d+\.?\d*)(?:[eE][-+]?\d+)?', value)
    out = []
    i = 0
    cx, cy = 0.0, 0.0
    ox, oy = 0.0, 0.0
    while i < len(tokens):
        raw_op = tokens[i]
        i += 1
        if not raw_op.isalpha():
            continue
        op = raw_op.upper()
        rel = raw_op.islower()
        if op == 'E':
            break
        if op == 'Z':
            out.append(['Z'])
            cx, cy = ox, oy
            continue
        if op == 'M' and i + 1 < len(tokens):
            x = float(tokens[i]) * scale_w + (cx if rel else 0.0)
            y = float(tokens[i + 1]) * scale_h + (cy if rel else 0.0)
            i += 2
            cx, cy = x, y
            if not out:
                ox, oy = x, y
            out.append(['M', x, y])
        elif op == 'L' and i + 1 < len(tokens):
            x = float(tokens[i]) * scale_w + (cx if rel else 0.0)
            y = float(tokens[i + 1]) * scale_h + (cy if rel else 0.0)
            i += 2
            cx, cy = x, y
            out.append(['L', x, y])
        elif op == 'H' and i < len(tokens):
            x = float(tokens[i]) * scale_w + (cx if rel else 0.0)
            i += 1
            cx = x
            out.append(['L', cx, cy])
        elif op == 'V' and i < len(tokens):
            y = float(tokens[i]) * scale_h + (cy if rel else 0.0)
            i += 1
            cy = y
            out.append(['L', cx, cy])
        elif op == 'C' and i + 5 < len(tokens):
            pts = [float(tokens[i + j]) * (scale_w if j % 2 == 0 else scale_h) for j in range(6)]
            i += 6
            if rel:
                pts = [pts[j] + (cx if j % 2 == 0 else cy) for j in range(6)]
            cx, cy = pts[4], pts[5]
            out.append(['C', *pts])
        elif op == 'Q' and i + 3 < len(tokens):
            qx = float(tokens[i]) * scale_w + (cx if rel else 0.0)
            qy = float(tokens[i + 1]) * scale_h + (cy if rel else 0.0)
            x2 = float(tokens[i + 2]) * scale_w + (cx if rel else 0.0)
            y2 = float(tokens[i + 3]) * scale_h + (cy if rel else 0.0)
            i += 4
            # Exact degree elevation from quadratic to cubic Bezier
            c1x, c1y = cx + 2.0 / 3.0 * (qx - cx), cy + 2.0 / 3.0 * (qy - cy)
            c2x, c2y = x2 + 2.0 / 3.0 * (qx - x2), y2 + 2.0 / 3.0 * (qy - y2)
            cx, cy = x2, y2
            out.append(['C', c1x, c1y, c2x, c2y, x2, y2])
        else:
            # Skip unsupported arc/unknown numeric args gracefully without crashing
            while i < len(tokens) and not tokens[i].isalpha():
                i += 1
    if not out or out[0][0] != 'M':
        out.insert(0, ['M', 0.0, 0.0])
    return out


def _safe_delay_sec(cond) -> float:
    if cond is None:
        return 0.0
    raw = cond.get('delay')
    if raw is None or str(raw).lower() == 'indefinite':
        return 0.0
    try:
        return max(0.0, float(raw) / 1000.0)
    except Exception:
        return 0.0


def _map_filter(raw_filter: str, warnings: list) -> tuple[str, str]:
    raw = (raw_filter or '').strip()
    match = re.fullmatch(
        r'(fade|fly|wipe|split|wheel|blinds|flip3d|float|pulse_glow|shimmer|circle|diamond|plus|barn)(?:\(([^)]+)\))?',
        raw,
        re.I,
    )
    if match:
        return match[1].lower(), (match[2] or '')
    low = raw.lower()
    if any(k in low for k in ('checker', 'strips', 'randombar', 'venetian')):
        warnings.append(f'Mapped PowerPoint filter "{raw}" -> blinds(horizontal)')
        return 'blinds', 'horizontal'
    if any(k in low for k in ('wedge', 'clock')):
        warnings.append(f'Mapped PowerPoint filter "{raw}" -> wheel(1)')
        return 'wheel', '1'
    if any(k in low for k in ('box', 'zoom', 'stretch')):
        warnings.append(f'Mapped PowerPoint filter "{raw}" -> split(out)')
        return 'split', 'out'
    if any(k in low for k in ('peek', 'crawl', 'slide')):
        warnings.append(f'Mapped PowerPoint filter "{raw}" -> wipe(right)')
        return 'wipe', 'right'
    if raw:
        warnings.append(f'Mapped PowerPoint filter "{raw}" -> fade')
    return 'fade', ''


def compile_tree(slide, bindings, page, *, duration: float = 8.0, scale_w: float = 1920.0, scale_h: float = 1080.0, warnings: list | None = None):
    if warnings is None:
        warnings = []
    timing = slide.find(P + 'timing')
    effects = []
    click = 0
    total_clicks = sum(1 for n in (timing.iter() if timing is not None else []) if tag(n) == 'cTn' and n.get('nodeType') == 'clickEffect')

    def visit(node, base, prior, group, opts):
        nonlocal click
        kind = tag(node)
        attrs = dict(opts)
        if kind == 'cTn':
            mode = node.get('nodeType')
            if mode == 'clickEffect':
                if click < len(bindings):
                    link = bindings[click]
                    base = float(link['timeSec'])
                else:
                    # Auto-pace extra clicks cleanly across remaining slide duration instead of crashing
                    auto_t = round(max(0.25, min(duration - 0.6, duration * (click + 1) / float(max(total_clicks, click + 1) + 1.2))), 3)
                    link = {'timeSec': auto_t, 'autoPaced': True}
                    base = auto_t
                    warnings.append(f'Page {page}: auto-paced extra click #{click + 1} at {auto_t}s')
                click += 1
                attrs['binding'] = link
                attrs['trigger'] = mode
            elif mode == 'withEffect':
                base = group
                attrs['trigger'] = mode
            elif mode == 'afterEffect':
                base = prior
                attrs['trigger'] = mode
            st_conds = node.findall(P + 'stCondLst/' + P + 'cond')
            if any(c.get('evt') == 'onClick' for c in st_conds) and mode != 'clickEffect':
                # Linearize interactive click-trigger sequence deterministically after main clicks
                trig_t = round(max(0.45, min(duration - 0.8, duration * (click + 1) / float(max(total_clicks, click + 1) + 1.15))), 3)
                base = trig_t
                click += 1
                attrs['trigger'] = 'interactiveOnClick'
                warnings.append(f'Page {page}: linearized interactive onClick trigger at {trig_t}s')
            delay = st_conds[0] if st_conds else None
            base += _safe_delay_sec(delay)
            for field in ['dur', 'accel', 'decel', 'repeatCount', 'autoRev']:
                if node.get(field) is not None:
                    attrs[field] = node.get(field)

        if kind in ['animEffect', 'animMotion', 'animScale', 'animRot', 'anim', 'animClr']:
            target = node.find('.//' + P + 'spTgt')
            ct = node.find(P + 'cBhvr/' + P + 'cTn')
            if target is None or ct is None:
                warnings.append(f'Page {page}: skipped non-shape {kind} animation target')
                return None, base
            attrs.update(ct.attrib)
            cond = ct.find(P + 'stCondLst/' + P + 'cond')
            base += _safe_delay_sec(cond)
            raw_dur = attrs.get('dur')
            if raw_dur is None or str(raw_dur).lower() == 'indefinite':
                dur = 0.6
                warnings.append(f'Page {page}: defaulted indefinite/missing dur on {kind} to 0.6s')
            else:
                try:
                    dur = max(0.05, float(raw_dur) / 1000.0)
                except Exception:
                    dur = 0.6
            raw_rep = attrs.get('repeatCount', 1000)
            try:
                repeat = 100.0 if str(raw_rep).lower() == 'indefinite' else max(0.1, float(raw_rep) / 1000.0)
            except Exception:
                repeat = 1.0
            rev = attrs.get('autoRev') in ('1', 'true')
            end = base + dur * repeat * (2 if rev else 1)
            para = target.find('.//' + P + 'pRg')
            e = dict(
                spid=target.get('spid'),
                start=base,
                frame=round(base * 30),
                duration=dur,
                end=end,
                repeat=repeat,
                reverse=rev,
                accel=float(attrs.get('accel', 0)) / 100000,
                decel=float(attrs.get('decel', 0)) / 100000,
                trigger=attrs.get('trigger'),
                binding=attrs.get('binding'),
                paragraph=[int(para.get('st')), int(para.get('end'))] if (para is not None and para.get('st') is not None and para.get('end') is not None) else None,
                exit=node.get('transition') == 'out',
            )
            if kind == 'animEffect':
                ftype, fdir = _map_filter(node.get('filter', ''), warnings)
                e.update(type=ftype, direction=fdir)
            elif kind == 'animMotion':
                e.update(type='motion', path=path_segments(node.get('path'), scale_w, scale_h))
            elif kind == 'animRot':
                e.update(type='rotate', degrees=float(node.get('by', node.get('to', '0'))) / 60000)
            elif kind == 'animScale':
                def xy(name, default):
                    obj = node.find(P + name)
                    return [float(obj.get(k)) / 100000 for k in ['x', 'y']] if obj is not None else default
                e.update(type='scale', initial=xy('from', [1, 1]), final=xy('to', xy('by', [1, 1])), bounce=True)
            elif kind == 'animClr':
                e.update(type='pulse_glow', direction='')
                warnings.append(f'Page {page}: mapped animClr on spid={e["spid"]} to pulse_glow')
            else:
                key = (node.findtext('.//' + P + 'attrName') or '').strip()
                values = [o.get('val') for o in node.iter() if tag(o) in ('strVal', 'fltVal') and o.get('val') is not None]
                if key in ('ppt_x', 'ppt_y') and values:
                    value = values[-1] if e['exit'] else values[0]
                    e.update(type='fly', direction=('left' if '-' in value else 'right') if key == 'ppt_x' else ('up' if '-' in value else 'down'))
                elif key in ('ppt_w', 'ppt_h'):
                    e.update(type='scale', initial=[0.2, 0.2], final=[1.0, 1.0], bounce=False)
                    warnings.append(f'Page {page}: mapped generic anim {key} to scale')
                elif 'opacity' in key.lower() or 'visibility' in key.lower():
                    e.update(type='fade', direction='')
                else:
                    e.update(type='fade', direction='')
                    warnings.append(f'Page {page}: mapped generic anim "{key}" to fade')
            effects.append(e)
            return base, end

        if kind in ['cmd', 'animSkew']:
            warnings.append(f'Page {page}: handled {kind} behavior gracefully (media/skew trigger)')
            return base, base

        last = prior
        group_start = group
        first = None
        finish = base
        for child in node:
            if tag(child) in ('stCondLst', 'endCondLst', 'prevCondLst', 'nextCondLst', 'iterate', 'endSync', 'tgtEl', 'extLst'):
                continue
            child_start, child_end = visit(child, last if kind == 'seq' else base, last, group_start, attrs)
            if child_start is not None:
                if first is None:
                    first = child_start
                group_start = child_start
                last = child_end
                finish = max(finish, child_end)
        return first, finish

    if timing is not None:
        visit(timing, 0, 0, 0, {})
    return effects


def _protect_cjk_text_overflow(slide_root):
    """Prevent CJK single-line text boxes with wrap=none from overflowing off-slide under fallback fonts."""
    import copy as _cp
    s_copy = _cp.deepcopy(slide_root)
    for sp in s_copy.iter(P + 'sp'):
        tx = sp.find(P + 'txBody')
        if tx is None:
            continue
        txt = ''.join(t.text or '' for t in tx.iter(A + 't'))
        if not any('\u4e00' <= ch <= '\u9fff' for ch in txt):
            continue
        bpr = tx.find(A + 'bodyPr')
        if bpr is None:
            continue
        if bpr.get('wrap') == 'none' and len(txt.strip()) >= 8:
            bpr.set('wrap', 'square')
            if bpr.find(A + 'normAutofit') is None and bpr.find(A + 'noAutofit') is None:
                af = ET.SubElement(bpr, A + 'normAutofit')
                af.set('fontScale', '92000')
    return s_copy


def _detect_smartart_items(z: zipfile.ZipFile, targets: dict, slide_root):
    """Inspect linked ppt/diagrams/drawing*.xml to detect SmartArt visual item count and axis."""
    drawing_targets = [v for v in targets.values() if 'diagrams/drawing' in v.lower() and v.lower().endswith('.xml')]
    if not drawing_targets:
        return None
    for rel_t in drawing_targets:
        zpath = 'ppt/diagrams/' + Path(rel_t).name
        if zpath not in z.namelist():
            continue
        droot = xml(z.read(zpath))
        centers = []
        for sp in droot.iter():
            if tag(sp) != 'sp':
                continue
            txt = ''.join(t.text or '' for t in sp.iter(A + 't')).strip()
            if not txt:
                continue
            off = sp.find('.//' + A + 'off')
            ext = sp.find('.//' + A + 'ext')
            if off is not None and ext is not None:
                cx = int(off.get('x', '0')) + int(ext.get('cx', '0')) / 2.0
                cy = int(off.get('y', '0')) + int(ext.get('cy', '0')) / 2.0
                centers.append((cx, cy))
            else:
                centers.append((float(len(centers)), 0.0))
        if len(centers) >= 2:
            xs = [c[0] for c in centers]
            ys = [c[1] for c in centers]
            axis = 'x' if (max(xs) - min(xs)) >= (max(ys) - min(ys)) else 'y'
            return {'steps': min(8, len(centers)), 'axis': axis}
    return None


def _one_deck(src, part, slide, path, page):
    safe_slide = _protect_cjk_text_overflow(slide)
    with zipfile.ZipFile(src) as z, zipfile.ZipFile(path, 'w', compression=zipfile.ZIP_DEFLATED) as w:
        pres = xml(z.read('ppt/presentation.xml'))
        ids = pres.find(P + 'sldIdLst')
        for i, e in enumerate(list(ids), 1):
            if i != page:
                ids.remove(e)
        for n in z.namelist():
            value = ET.tostring(safe_slide) if n == part else ET.tostring(pres) if n == 'ppt/presentation.xml' else z.read(n)
            w.writestr(n, value)


def _raster(path, viewport=(0, 0, 1920, 1080), pad_rgb=(20, 25, 35)):
    parent = path.parent
    profile = parent / ('profile-' + path.stem)
    soffice = os.environ.get('SMARTCOURSE_SOFFICE') or shutil.which('soffice')
    pdftoppm = os.environ.get('SMARTCOURSE_PDFTOPPM') or shutil.which('pdftoppm')
    if not soffice or not pdftoppm:
        raise RuntimeError('LibreOffice (soffice) and pdftoppm are required for native PPTX rasterization')
    subprocess.run(
        [soffice, '-env:UserInstallation=' + profile.as_uri(), '--headless', '--convert-to', 'pdf', '--outdir', str(parent), str(path)],
        stdin=subprocess.DEVNULL, check=True, capture_output=True,
    )
    ox, oy, rw, rh = viewport
    subprocess.run(
        [pdftoppm, '-singlefile', '-scale-to-x', str(rw), '-scale-to-y', str(rh), '-png', str(path.with_suffix('.pdf')), str(path.with_suffix(''))],
        check=True,
    )
    im = Image.open(path.with_suffix('.png')).convert('RGB')
    if (ox, oy, rw, rh) == (0, 0, 1920, 1080) and im.size == (1920, 1080):
        return np.array(im)
    if im.size != (rw, rh):
        im = im.resize((rw, rh), Image.LANCZOS)
    canvas = Image.new('RGB', (1920, 1080), pad_rgb)
    canvas.paste(im, (ox, oy))
    canvas.save(path.with_suffix('.png'))
    return np.array(canvas)


def _layer(job):
    deck, part, page, shape_id, prg, targets, folder, stem, viewport = job
    with zipfile.ZipFile(deck) as z:
        s = xml(z.read(part))
    for t in list(s):
        if tag(t) in ('timing', 'transition'):
            s.remove(t)
    cs = s.find(P + 'cSld')
    tree = cs.find(P + 'spTree')

    def _prune(container):
        for sh in list(container):
            local = tag(sh)
            if local == 'grpSp':
                grp_id = sh.find(P + 'nvGrpSpPr/' + P + 'cNvPr')
                gid = grp_id.get('id') if grp_id is not None else None
                if shape_id is None and gid in targets:
                    container.remove(sh)
                    continue
                if shape_id is not None and gid == shape_id:
                    continue
                _prune(sh)
                if not any(tag(c) in ('sp', 'pic', 'cxnSp', 'graphicFrame', 'grpSp') for c in sh):
                    container.remove(sh)
                continue
            ident = sh.find('.//' + P + 'cNvPr')
            if ident is None:
                continue
            sid = ident.get('id')
            if (shape_id is None and sid in targets) or (shape_id is not None and sid != shape_id):
                container.remove(sh)
                continue
            if prg is not None:
                for j, para in enumerate(sh.iter(A + 'p')):
                    if not prg[0] <= j <= prg[1]:
                        for run in para.iter(A + 'r'):
                            props = run.find(A + 'rPr')
                            if props is None:
                                props = ET.Element(A + 'rPr')
                                run.insert(0, props)
                            for x in list(props):
                                if tag(x).endswith('Fill'):
                                    props.remove(x)
                            ET.SubElement(props, A + 'noFill')

    _prune(tree)
    path = folder / (stem + '.pptx')
    if shape_id is None:
        _one_deck(deck, part, s, path, page)
        _raster(path, viewport=viewport, pad_rgb=(20, 25, 35))
        return dict(file=stem + '.png', spid=None, box=[0, 0, 1920, 1080])

    s.set('showMasterSp', '0')

    def background(color):
        old = cs.find(P + 'bg')
        if old is not None:
            cs.remove(old)
        bg = ET.Element(P + 'bg')
        props = ET.SubElement(bg, P + 'bgPr')
        fill = ET.SubElement(props, A + 'solidFill')
        ET.SubElement(fill, A + 'srgbClr', val=color)
        cs.insert(0, bg)

    layers = []
    for color, pad in [('000000', (0, 0, 0)), ('FFFFFF', (255, 255, 255))]:
        background(color)
        tmp = folder / (stem + '-' + color + '.pptx')
        _one_deck(deck, part, s, tmp, page)
        layers.append(_raster(tmp, viewport=viewport, pad_rgb=pad).astype(np.float32))
    black, white = layers
    alpha = np.clip(255 - np.median(white - black, axis=2), 0, 255)
    rgb = np.clip(black * 255 / np.maximum(alpha[:, :, None], 1), 0, 255)
    result = Image.fromarray(np.rint(np.dstack([rgb, alpha])).astype('uint8'))
    bounds = result.getbbox()
    if not bounds:
        return None
    if bounds == (0, 0, 1920, 1080):
        # Allow full-frame SmartArt/background shapes gently cropped to viewport
        ox, oy, rw, rh = viewport
        bounds = (ox, oy, ox + rw, oy + rh)
    result.save(folder / (stem + '.png'))
    bg = cs.find(P + 'bg')
    props = bg.find(P + 'bgPr')
    props.clear()
    ET.SubElement(props, A + 'noFill')
    _one_deck(deck, part, s, path, page)
    return dict(file=stem + '.png', spid=shape_id, box=list(bounds), paragraph=prg)


def compile_page(deck, page, folder, bindings, duration):
    folder = Path(folder).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    warnings = []
    unsupported = [r for r in inspect_deck(deck) if r['page'] == page]
    if unsupported:
        warnings.append(f'Rasterizing 3D/morph elements via LibreOffice: {unsupported}')

    with zipfile.ZipFile(deck) as z:
        part = page_parts(z)[page - 1]
        s = xml(z.read(part))
        pres = xml(z.read('ppt/presentation.xml')).find(P + 'sldSz')
        cx, cy = int(pres.get('cx')), int(pres.get('cy'))
        viewport = _compute_viewport(cx, cy)
        ox, oy, rw, rh = viewport
        if viewport != (0, 0, 1920, 1080):
            warnings.append(f'Non-16:9 deck ({cx}x{cy}) letterboxed cleanly into {rw}x{rh} at ({ox},{oy})')

        fx = compile_tree(s, bindings, page, duration=duration, scale_w=float(rw), scale_h=float(rh), warnings=warnings)
        rels_path = 'ppt/slides/_rels/' + Path(part).name + '.rels'
        targets = {}
        if rels_path in z.namelist():
            rels = xml(z.read(rels_path))
            targets = {rel.get('Id'): rel.get('Target') for rel in rels if rel.get('TargetMode') != 'External'}

        media = []
        order = []
        graphic_frames = []

        def _collect_shapes(container):
            for sh in container:
                if tag(sh) == 'grpSp':
                    grp_id = sh.find(P + 'nvGrpSpPr/' + P + 'cNvPr')
                    if grp_id is not None and grp_id.get('id'):
                        order.append(grp_id.get('id'))
                    _collect_shapes(sh)
                    continue
                ident = sh.find('.//' + P + 'cNvPr')
                if ident is None:
                    continue
                sid = ident.get('id')
                order.append(sid)
                if tag(sh) == 'graphicFrame':
                    graphic_frames.append(sid)
                refs = [targets[v] for n in sh.iter() for k, v in n.attrib.items() if k.startswith(R) and v in targets and targets[v].lower().endswith(VIDEO_EXTS)]
                if not refs:
                    continue
                ref = next((x for x in refs if not x.lower().endswith('.gif')), refs[0])
                media_zip_path = 'ppt/media/' + Path(ref).name
                if media_zip_path not in z.namelist():
                    warnings.append(f'Missing embedded media file {media_zip_path}')
                    continue
                blob = z.read(media_zip_path)
                xf = sh.find('.//' + A + 'xfrm')
                off = xf.find(A + 'off') if xf is not None else None
                ext = xf.find(A + 'ext') if xf is not None else None
                if off is not None and ext is not None:
                    bx = ox + round(int(off.get('x')) * rw / float(cx))
                    by = oy + round(int(off.get('y')) * rh / float(cy))
                    bw = max(16, round(int(ext.get('cx')) * rw / float(cx)))
                    bh = max(16, round(int(ext.get('cy')) * rh / float(cy)))
                    box = [bx, by, bw, bh]
                else:
                    box = [ox, oy, rw, rh]
                prefix = 'media-' + sid
                src = folder / (prefix + Path(ref).suffix)
                src.write_bytes(blob)
                ff = os.environ.get('FF') or os.environ.get('SMARTCOURSE_FFMPEG') or shutil.which('ffmpeg')
                r_ff = subprocess.run(
                    [ff, '-nostdin', '-y', '-v', 'error', '-i', str(src), '-vf', f'fps=30,scale={box[2]}:{box[3]}', '-threads', '2', str(folder / (prefix + '-%05d.png'))],
                    capture_output=True,
                )
                frames = sorted(x.name for x in folder.glob(prefix + '-*.png'))
                if r_ff.returncode != 0 or not frames:
                    warnings.append(f'Could not decode embedded media {src.name}; kept poster frame')
                    continue
                media.append(dict(spid=sid, rect=box, frames=frames, loop=ref.lower().endswith('.gif')))

        _collect_shapes(s.find(P + 'cSld/' + P + 'spTree'))
        sa_info = _detect_smartart_items(z, targets, s)
        if sa_info and graphic_frames:
            sa_spid = graphic_frames[0]
            has_fx = any(e.get('spid') == sa_spid for e in fx)
            if not has_fx:
                t_start = round(max(0.35, min(1.0, duration * 0.12)), 3)
                t_dur = round(max(1.2, min(duration * 0.65, 0.75 * sa_info['steps'])), 3)
                fx.append({
                    'spid': sa_spid, 'type': 'smartart_step', 'direction': sa_info['axis'],
                    'steps': sa_info['steps'], 'start': t_start, 'duration': t_dur,
                    'end': round(t_start + t_dur, 4), 'repeat': 1.0, 'reverse': False, 'accel': 0.0, 'decel': 0.0,
                    'frame': round(t_start * 30), 'exit': False, 'paragraph': None,
                })
                warnings.append(f'Page {page}: synthesized SmartArt {sa_info["steps"]}-item progressive reveal ({sa_info["axis"]}-axis) for spid={sa_spid}')
            else:
                for e in fx:
                    if e.get('spid') == sa_spid and not e.get('exit') and e.get('type') in ('fade', 'wipe'):
                        e['type'] = 'smartart_step'
                        e['direction'] = sa_info['axis']
                        e['steps'] = sa_info['steps']
                        e['duration'] = max(float(e.get('duration', 1.0)), 0.55 * sa_info['steps'])
                        warnings.append(f'Page {page}: upgraded SmartArt entrance to {sa_info["steps"]}-item progressive reveal for spid={sa_spid}')

        # Remap or drop SmartArt sub-node targets that do not exist in top-level spTree order
        order_set = set(order)
        filtered_fx = []
        for e in fx:
            if e['spid'] in order_set:
                filtered_fx.append(e)
            elif graphic_frames:
                warnings.append(f'Remapped SmartArt/sub-node animation target spid={e["spid"]} -> graphicFrame {graphic_frames[0]}')
                e_copy = dict(e, spid=graphic_frames[0], paragraph=None)
                filtered_fx.append(e_copy)
            else:
                warnings.append(f'Skipped animation targeting missing spid={e["spid"]}')
        fx = filtered_fx

        by_id = {}
        for e in fx:
            by_id.setdefault(e['spid'], []).append(e)

        ids = set(by_id) | {x['spid'] for x in media}
        jobs = [(deck, part, page, None, None, ids, folder, 'background', viewport)]
        for sid in order:
            if sid not in by_id or any(m['spid'] == sid for m in media):
                continue
            for prg in dict.fromkeys(tuple(e['paragraph']) if e['paragraph'] else None for e in by_id[sid]):
                jobs.append((deck, part, page, sid, prg, ids, folder, 'layer-' + str(len(jobs)), viewport))

    with ThreadPoolExecutor(4) as pool:
        raw_layers = list(pool.map(_layer, jobs))

    layers = []
    dropped_spids = set()
    for job_info, lay in zip(jobs, raw_layers):
        if lay is None:
            dropped_spids.add(job_info[3])
            warnings.append(f'Layer for spid={job_info[3]} rendered empty in LibreOffice; kept static')
        else:
            layers.append(lay)
    if dropped_spids:
        fx = [e for e in fx if e['spid'] not in dropped_spids]
        # Re-render background keeping dropped shapes visible
        keep_ids = (ids - dropped_spids)
        layers[0] = _layer((deck, part, page, None, None, keep_ids, folder, 'background', viewport))

    if len(layers) > 1:
        _one_deck(deck, part, s, folder / 'reference.pptx', page)
        reference = _raster(folder / 'reference.pptx', viewport=viewport, pad_rgb=(20, 25, 35)).astype(np.int32)
        backdrop = np.array(Image.open(folder / 'background.png').convert('RGB'), dtype=np.int32)
        for layer in layers[1:]:
            image = Image.open(folder / layer['file']).convert('RGBA')
            l, t, r, b = layer['box']
            rgba = np.array(image.crop((l, t, r, b)), dtype=np.int32)
            bg = backdrop[t:b, l:r]
            target = reference[t:b, l:r]
            alpha = rgba[:, :, 3:4]
            color = rgba[:, :, :3]
            composed = (color * alpha + bg * (255 - alpha) + 127) // 255
            eligible = (alpha[:, :, 0] > 0) & (abs(composed - target).max(2) <= 3)
            for inc in (0, 1, 2, 3):
                a0 = np.minimum(alpha + inc, 255)
                best = np.clip(np.rint((255 * target - (255 - a0) * bg) / np.maximum(1, a0)), 0, 255).astype(np.int32)
                exact = eligible & np.all((best * a0 + bg * (255 - a0) + 127) // 255 == target, axis=2)
                color[exact] = best[exact]
                alpha[exact] = a0[exact]
                eligible[exact] = False
            image.paste(Image.fromarray(rgba.astype(np.uint8)), (l, t))
            image.save(folder / layer['file'])

    ir = dict(page=page, duration=duration, fps=30, layers=layers, effects=fx, media=media, zOrder=order, bindings=bindings, warnings=warnings, viewport=list(viewport))
    (folder / 'animation-ir.json').write_text(json.dumps(ir, ensure_ascii=False, indent=2))
    return ir


def record(ir, folder, output, *, start=0, end=None):
    folder = Path(folder).resolve()
    out = Path(output).resolve()
    start_frame = round(start * 30)
    end_frame = round((end if end is not None else ir['duration']) * 30)
    if start_frame < 0 or not start_frame < end_frame <= round(ir['duration'] * 30):
        raise ValueError('Invalid recording range')
    dur_sec = (end_frame - start_frame) / 30.0
    # Static slides (or slides whose unsupported animations gracefully degraded to static) encode directly at 30fps without failing motion telemetry
    if not ir.get('effects') and not ir.get('media'):
        bg_png = folder / 'background.png'
        ff = os.environ.get('FF') or os.environ.get('SMARTCOURSE_FFMPEG') or shutil.which('ffmpeg')
        subprocess.run(
            [
                ff, '-nostdin', '-y', '-v', 'error',
                '-loop', '1', '-framerate', '30', '-i', str(bg_png),
                '-t', f'{dur_sec:.4f}', '-c:v', 'libx264', '-crf', '18', '-pix_fmt', 'yuv420p',
                '-r', '30', '-movflags', '+faststart', str(out),
            ],
            check=True,
        )
        return {'mode': 'static_fallback_30fps', 'output': str(out), 'durationSec': dur_sec}
    data = {**ir, 'frameOffset': start_frame}
    page = folder / 'player.html'
    page.write_text(Path(__file__).with_name('pptx_player.html').read_text().replace('__IR__', json.dumps(data).replace('<', '\\u003c')))
    cues = [dict(cueId=f"step-{i}", timeSec=c['timeSec'] - start, payload=c) for i, c in enumerate(ir['bindings']) if start <= c['timeSec'] < end_frame / 30]
    return capture_dynamic_slide(page.as_uri(), dur_sec, cues, out, out.with_suffix('.telemetry.json'))
