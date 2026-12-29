"""Locate actual paragraphs, figures and tables without approving their meaning."""
from __future__ import annotations

import json
import re
import base64
import copy
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote_to_bytes


def material_version(path):
    stat = Path(path).stat()
    return {'bytes': stat.st_size, 'modifiedNs': stat.st_mtime_ns}


def _box(value):
    return [round(float(coordinate), 3) for coordinate in value]


class LocatedHTML(HTMLParser):
    def __init__(self):
        super().__init__()
        self.figures = []
        self.tables = []
        self.table_stack = []
        self.cell = None
        self.caption = None

    def handle_starttag(self, tag, attributes):
        attrs = dict(attributes)
        if tag == 'img' and attrs.get('src'):
            self.figures.append({'kind': 'html_image', 'elementId': attrs.get('id'),
                                 'url': attrs['src'], 'caption': attrs.get('alt', '')})
        if tag == 'table':
            table = {'kind': 'html_table', 'elementId': attrs.get('id'), 'rows': [], 'caption': ''}
            self.tables.append(table)
            self.table_stack.append(table)
        elif tag == 'tr' and self.table_stack:
            self.table_stack[-1]['rows'].append([])
        elif tag in {'td', 'th'} and self.table_stack:
            self.cell = []
        elif tag == 'caption' and self.table_stack:
            self.caption = []

    def handle_data(self, text):
        if self.cell is not None:
            self.cell.append(text)
        if self.caption is not None:
            self.caption.append(text)

    def handle_endtag(self, tag):
        if tag in {'td', 'th'} and self.cell is not None and self.table_stack:
            if not self.table_stack[-1]['rows']:
                self.table_stack[-1]['rows'].append([])
            self.table_stack[-1]['rows'][-1].append(' '.join(''.join(self.cell).split()))
            self.cell = None
        elif tag == 'caption' and self.caption is not None and self.table_stack:
            self.table_stack[-1]['caption'] = ' '.join(''.join(self.caption).split())
            self.caption = None
        elif tag == 'table' and self.table_stack:
            self.table_stack.pop()


def build_location_catalog(path, source_id):
    path = Path(path).resolve()
    suffix = path.suffix.lower()
    pages = []
    if suffix == '.pdf':
        import fitz
        with fitz.open(path) as document:
            for number, page in enumerate(document, 1):
                blocks = page.get_text('blocks', sort=True)
                paragraphs = [{'number': index, 'bbox': _box(block[:4]), 'text': block[4]}
                              for index, block in enumerate((b for b in blocks if b[6] == 0), 1)]
                figures = [{'kind': 'pdf_raster_image', 'bbox': _box(image['bbox']),
                            'width': image['width'], 'height': image['height']}
                           for image in page.get_image_info(hashes=False, xrefs=False)]
                # Vector regions remain candidates until the actual crop is read.
                if hasattr(page, 'cluster_drawings'):
                    for bounds in page.cluster_drawings():
                        if bounds.width >= 24 and bounds.height >= 24:
                            figures.append({'kind': 'pdf_vector_region_candidate', 'bbox': _box(bounds)})
                tables = []
                table_status = 'indexed_actual_detected_table_cells'
                try:
                    for table in page.find_tables().tables:
                        tables.append({'kind': 'pdf_detected_table', 'bbox': _box(table.bbox),
                                       'cells': [None if b is None else _box(b) for b in table.cells],
                                       'rows': table.extract()})
                except (AttributeError, ValueError, RuntimeError) as error:
                    table_status = 'pending_table_detection'
                    tables.append({'kind': 'unresolved_table_detection', 'message': str(error)})
                captions = [entry for entry in paragraphs if re.match(
                    r'^\s*(?:Fig(?:ure)?\.?\s*\d|Table\s*\d|[图表]\s*\d)', entry['text'], re.I)]
                pages.append({'page': number, 'size': [page.rect.width, page.rect.height],
                              'paragraphs': paragraphs, 'figures': figures, 'tables': tables,
                              'captions': captions, 'tableDetectionStatus': table_status,
                              'requiresVisualReading': len(page.get_text().strip()) < 40})
    elif suffix == '.pptx':
        from pptx import Presentation
        deck = Presentation(path)
        for number, slide in enumerate(deck.slides, 1):
            paragraphs, figures, tables = [], [], []
            for shape in slide.shapes:
                bounds = _box((shape.left, shape.top, shape.left + shape.width, shape.top + shape.height))
                common = {'shapeId': shape.shape_id, 'bbox': bounds, 'coordinateUnit': 'EMU'}
                if shape.has_text_frame:
                    for paragraph in shape.text_frame.paragraphs:
                        if paragraph.text.strip():
                            paragraphs.append({**common, 'number': len(paragraphs) + 1, 'text': paragraph.text})
                if shape.shape_type == 13:
                    figures.append({**common, 'kind': 'pptx_image', 'contentType': shape.image.content_type})
                if getattr(shape, 'has_chart', False):
                    chart = shape.chart
                    figures.append({**common, 'kind': 'pptx_chart', 'chartType': str(chart.chart_type),
                                    'title': chart.chart_title.text_frame.text if chart.has_title else ''})
                if getattr(shape, 'has_table', False):
                    tables.append({**common, 'kind': 'pptx_table',
                                   'rows': [[cell.text for cell in row.cells] for row in shape.table.rows]})
            pages.append({'page': number, 'size': [deck.slide_width, deck.slide_height],
                          'coordinateUnit': 'EMU', 'paragraphs': paragraphs, 'figures': figures, 'tables': tables})
    elif suffix in {'.html', '.htm'}:
        parser = LocatedHTML()
        parser.feed(path.read_text(errors='replace'))
        pages.append({'page': None, 'figures': parser.figures, 'tables': parser.tables,
                      'locationMethod': 'actual_document_element_order_and_id'})
    elif suffix == '.docx':
        from docx import Document
        document = Document(path)
        pages.append({'page': None, 'paginationStatus': 'unavailable_without_actual_document_render',
                      'paragraphs': [{'number': i, 'text': p.text} for i, p in enumerate(document.paragraphs, 1)],
                      'tables': [{'kind': 'docx_table', 'tableNumber': i,
                                  'rows': [[cell.text for cell in row.cells] for row in table.rows]}
                                 for i, table in enumerate(document.tables, 1)],
                      'figures': [{'kind': 'docx_inline_shape', 'shapeNumber': i,
                                   'width': shape.width, 'height': shape.height}
                                  for i, shape in enumerate(document.inline_shapes, 1)]})
    else:
        pages.append({'page': None, 'figures': [], 'tables': [], 'locationMethod': 'plain_source_text'})
    for page in pages:
        for kind in ('figures', 'tables'):
            for number, item in enumerate(page[kind], 1):
                item.update({'id': f'{source_id}:p{page["page"] or 0}:{kind[:-1]}{number}',
                             'readingStatus': 'pending_actual_visual_and_semantic_review'})
    return {'protocolVersion': 1, 'sourceId': source_id, 'path': str(path),
            'sourceVersion': material_version(path), 'pages': pages,
            'contentAcceptance': 'not_approved_by_location_indexing'}


def ensure_location_catalog(path, source_id):
    path = Path(path).resolve()
    destination = path.with_name(path.stem + '-locations.json')
    if destination.is_file():
        saved = json.loads(destination.read_text())
        if (saved.get('protocolVersion') == 1 and saved.get('sourceId') == source_id
                and saved.get('sourceVersion') == material_version(path)):
            return destination, saved
    catalog = build_location_catalog(path, source_id)
    destination.write_text(json.dumps(catalog, ensure_ascii=False, indent=2))
    return destination, catalog


def referenced_media_catalog(destination,catalog=None):
    """Keep every indexed location; store image bytes as files, outside prompts."""
    destination=Path(destination).resolve()
    catalog=json.loads(destination.read_text())if catalog is None else catalog
    if material_version(catalog['path'])!=catalog['sourceVersion']:
        raise ValueError('来源文件已改变，需更新定位索引后读取。')
    if catalog.get('protocolVersion')==2 and catalog.get('mediaDataStoredSeparately')is True:
        if (material_version(catalog['originalCatalog'])==catalog['originalCatalogVersion']
                and all(Path(name).is_file()and material_version(name)==version
                for name,version in catalog.get('inlineAssetVersions',{}).items())):return destination,catalog
        destination=Path(catalog['originalCatalog']);catalog=json.loads(destination.read_text())
    derived=destination.with_name(destination.stem+'-references.json')
    version=material_version(destination)
    if derived.is_file():
        saved=json.loads(derived.read_text())
        if (saved.get('protocolVersion')==2 and saved.get('originalCatalogVersion')==version
                and all(Path(name).is_file()and material_version(name)==stamp
                        for name,stamp in saved.get('inlineAssetVersions',{}).items())):return derived,saved
    result=copy.deepcopy(catalog);assets={}
    extensions={'image/png':'.png','image/jpeg':'.jpg','image/webp':'.webp','image/gif':'.gif',
        'image/svg+xml':'.svg','image/bmp':'.bmp','image/tiff':'.tiff'}
    for page_index,page in enumerate(result['pages'],1):
        for figure_index,figure in enumerate(page.get('figures',[]),1):
            url=figure.get('url','')
            if not isinstance(url,str)or not url.startswith('data:'):continue
            header,encoded=url[5:].split(',',1);media_type=header.split(';',1)[0].lower()
            if media_type not in extensions:raise ValueError('来源内嵌图片类型尚不支持：'+media_type)
            content=base64.b64decode(''.join(encoded.split()),validate=True)if header.endswith(';base64')else unquote_to_bytes(encoded)
            folder=destination.parent/(destination.stem+'-inline-assets')/str(catalog['sourceVersion']['modifiedNs'])
            folder.mkdir(parents=True,exist_ok=True)
            path=folder/f'image-{page_index:05d}-{figure_index:05d}{extensions[media_type]}'
            if path.is_file():
                if path.read_bytes()!=content:raise ValueError('已有来源图片与原索引中的实际图片内容不同。')
            else:
                pending=path.with_suffix(path.suffix+'.pending');pending.write_bytes(content);pending.replace(path)
            figure.update(url=str(path),mediaType=media_type,
                originalDataUrlCatalog=str(destination),originalFigureId=figure['id'])
            assets[str(path)]=material_version(path)
    result.update(protocolVersion=2,mediaDataStoredSeparately=True,originalCatalog=str(destination),
        originalCatalogVersion=version,inlineAssetVersions=assets)
    pending=derived.with_suffix('.pending');pending.write_text(json.dumps(result,ensure_ascii=False,indent=2));pending.replace(derived)
    return derived,result


def source_unit_reference(unit):
    """Preserve full source text and reference its complete shared media index."""
    destination=unit.get('locationCatalog')
    if not destination:return copy.deepcopy(unit)
    destination,catalog=referenced_media_catalog(destination)
    result={key:copy.deepcopy(value)for key,value in unit.items()if key not in {'figures','tables'}}
    page=next((page for page in catalog['pages']if page['page']==unit.get('page')),None)
    result.update(locationCatalog=str(destination),originalLocationCatalog=catalog['originalCatalog'],
        mediaLocationsEmbedded=False,
        mediaIndex={'path':str(destination),'page':unit.get('page'),'allLocationsRetained':True,
            'figures':len(page['figures'])if page else 0,'tables':len(page['tables'])if page else 0},
        figureCount=len(page['figures'])if page else 0,tableCount=len(page['tables'])if page else 0)
    return result


def attach_location_catalog(units, path, source_id):
    original, catalog = ensure_location_catalog(path, source_id)
    destination,catalog=referenced_media_catalog(original,catalog)
    pages = {page['page']: page for page in catalog['pages']}
    for unit in units:
        page = pages.get(unit.get('page'))
        unit['locationCatalog'] = str(destination)
        unit['originalLocationCatalog']=str(original)
        unit.pop('figures',None);unit.pop('tables',None)
        unit['mediaLocationsEmbedded']=False
        if page:
            unit['figureCount'] = len(page['figures'])
            unit['tableCount'] = len(page['tables'])
            unit['mediaIndex']={'path':str(destination),'page':unit.get('page'),'allLocationsRetained':True,
                'figures':len(page['figures']),'tables':len(page['tables'])}
            unit['visualReadingStatus'] = 'pending_actual_visual_and_semantic_review'
    return units


def render_pdf_location(catalog_path, location_id, output):
    """Read the actual source page/crop only when selected for teaching."""
    import fitz
    catalog = json.loads(Path(catalog_path).read_text())
    if material_version(catalog['path']) != catalog['sourceVersion']:
        raise ValueError('来源文件已改变，需更新图表定位索引后读取。')
    for page in catalog['pages']:
        for item in [*page['figures'], *page['tables']]:
            if item['id'] != location_id:
                continue
            if not item.get('bbox'):
                raise ValueError('该图表尚无实际画面位置，不能假定已读取。')
            output = Path(output)
            output.parent.mkdir(parents=True, exist_ok=True)
            with fitz.open(catalog['path']) as document:
                source = document[page['page'] - 1]
                source.get_pixmap(matrix=fitz.Matrix(2, 2), clip=fitz.Rect(item['bbox']), alpha=False).save(output)
            return {**item, 'image': str(output.resolve()), 'page': page['page'],
                    'sourceVersion': catalog['sourceVersion'], 'readingStatus': 'actual_crop_available_not_yet_reviewed'}
    raise ValueError('来源索引中不存在该图表编号。')
