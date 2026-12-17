"""Complete local material indexing and source-backed course retrieval."""
from __future__ import annotations

from .authoring_gateway import authoring_gateway

import collections
import copy
import ipaddress
import json
import math
import re
import socket
import urllib.error
import urllib.parse
import urllib.request
import uuid
from html.parser import HTMLParser
from pathlib import Path

from .agent_request import checked_json
from .mooc_manim import write_json


class MaterialHTML(HTMLParser):
    def __init__(self):
        super().__init__();self.parts=[];self.images=[];self.links=[];self.ignored=0;self.anchor=None;self.ignore_stack=[]

    def handle_starttag(self, tag, attributes):
        attrs=dict(attributes)
        if tag in {'script','style','noscript'}:
            ignore=not (tag=='script' and attrs.get('type','').startswith(('math/tex','math/latex')))
            self.ignore_stack.append(ignore)
            if ignore:self.ignored+=1
        if tag in {'p','div','h1','h2','h3','h4','li','tr','section','article','br'}:self.parts.append('\n')
        if tag=='img' and attrs.get('src'):
            self.images.append({'url':attrs['src'],'caption':attrs.get('alt','')})
            if attrs.get('alt'):self.parts.append(' '+attrs['alt']+' ')
        if tag=='a' and attrs.get('href'):
            self.anchor={'url':attrs['href'],'title':''};self.links.append(self.anchor)
        if tag=='meta' and attrs.get('name')=='citation_pdf_url' and attrs.get('content'):
            self.links.append({'url':attrs['content'],'title':'Full original paper PDF'})

    def handle_endtag(self, tag):
        if tag in {'script','style','noscript'}:
            if self.ignore_stack and self.ignore_stack.pop():self.ignored=max(0,self.ignored-1)
        if tag=='a':self.anchor=None
        if tag in {'p','div','h1','h2','h3','h4','li','tr','section','article'}:self.parts.append('\n')

    def handle_data(self, text):
        if not self.ignored:self.parts.append(text)
        if self.anchor is not None:self.anchor['title']+=text

    def text(self):
        return '\n'.join(line for raw in ''.join(self.parts).splitlines()
                         if (line:=re.sub(r'\s+',' ',raw).strip()))


def public_url(url):
    parsed=urllib.parse.urlparse(url)
    if parsed.scheme not in {'https','http'} or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError('来源必须使用没有凭据的公开 HTTP 地址。')
    for address in socket.getaddrinfo(parsed.hostname,parsed.port or (443 if parsed.scheme=='https' else 80),type=socket.SOCK_STREAM):
        if not ipaddress.ip_address(address[4][0]).is_global:
            raise ValueError('公开材料检索不能访问内网、环回或本机服务。')
    return url


class PublicRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        public_url(newurl)
        return super().redirect_request(req,fp,code,msg,headers,newurl)


def paragraphs(text, maximum=1800):
    """Index all text; long paragraphs are split without omitting content."""
    result=[];buffer=''
    for line in text.splitlines():
        line=line.strip()
        if not line:continue
        if buffer and len(buffer)+len(line)+1>maximum:
            result.append(buffer);buffer=''
        while len(line)>maximum:
            if buffer:result.append(buffer);buffer=''
            result.append(line[:maximum]);line=line[maximum:]
        buffer+=(('\n' if buffer else '')+line)
    if buffer:result.append(buffer)
    return result


def locate_source_quote(text, quote):
    """Locate exact words while allowing PDF line wrapping, never paraphrases."""
    if not isinstance(quote,str) or not quote.strip():return None
    direct=text.find(quote)
    if direct>=0:return {'quote':text[direct:direct+len(quote)],'startOffset':direct,'endOffset':direct+len(quote),
                         'matchMethod':'exact_source_text'}
    normalized=[];positions=[];space=False
    for index,char in enumerate(text):
        if char.isspace():
            if not space:normalized.append(' ');positions.append(index)
            space=True
        else:normalized.append(char);positions.append(index);space=False
    expected=re.sub(r'\s+',' ',quote).strip();actual=''.join(normalized)
    offset=actual.find(expected)
    if offset<0:return None
    start,end=positions[offset],positions[offset+len(expected)-1]+1
    return {'quote':text[start:end],'startOffset':start,'endOffset':end,
            'matchMethod':'exact_words_with_pdf_whitespace_mapping'}


def index_file(path, source_id, *, title=None, url=None):
    path=Path(path).resolve();suffix=path.suffix.lower();pages=[]
    if suffix=='.pdf':
        import fitz
        with fitz.open(path) as book:
            for number,page in enumerate(book,1):
                text=page.get_text(sort=True)
                pages.append({'page':number,'text':text,'figureCount':len(page.get_images()),
                              'needsVisualReading':len(text.strip())<40})
    elif suffix=='.pptx':
        from pptx import Presentation
        for number,slide in enumerate(Presentation(path).slides,1):
            text='\n'.join(shape.text for shape in slide.shapes if shape.has_text_frame)
            try:notes=slide.notes_slide.notes_text_frame.text
            except AttributeError:notes=''
            pages.append({'page':number,'text':text+'\n'+notes,
                          'figureCount':sum(shape.shape_type==13 for shape in slide.shapes)})
    elif suffix=='.docx':
        import zipfile
        from xml.etree import ElementTree
        with zipfile.ZipFile(path) as archive:
            document=ElementTree.fromstring(archive.read('word/document.xml'))
        paragraphs_xml=document.findall('.//{http://schemas.openxmlformats.org/wordprocessingml/2006/main}p')
        text='\n'.join(''.join(p.itertext()) for p in paragraphs_xml)
        pages=[{'page':None,'text':text,'figureCount':0}]
    elif suffix in {'.html','.htm'}:
        parser=MaterialHTML();parser.feed(path.read_text(errors='replace'))
        pages=[{'page':None,'text':parser.text(),'figureCount':len(parser.images),'figures':parser.images}]
    elif suffix in {'.md','.txt','.json'}:
        pages=[{'page':None,'text':path.read_text(encoding='utf-8'),'figureCount':0}]
    else:
        raise ValueError('材料格式尚不能完整读取：'+path.name)
    units=[]
    for page in pages:
        if page.get('needsVisualReading'):
            units.append({'id':f'{source_id}:p{page["page"]}:visual','sourceId':source_id,'title':title or path.stem,
                'page':page['page'],'paragraph':None,'text':'','path':str(path),'url':url,
                'status':'requires_actual_page_visual_reading','figureCount':page['figureCount']})
        for number,text in enumerate(paragraphs(page['text']),1):
            figures=[f for f in page.get('figures',[]) if f.get('caption') and f['caption'] in text]
            units.append({'id':f'{source_id}:p{page["page"] or 0}:s{number}','sourceId':source_id,
                'title':title or path.stem,'page':page['page'],'paragraph':number,'text':text,
                'path':str(path),'url':url,'status':'indexed_source_text',
                'figureCount':page['figureCount'],'figures':figures})
    if not units:raise ValueError('材料没有可定位内容：'+path.name)
    from .mooc_material_locations import attach_location_catalog
    return attach_location_catalog(units,path,source_id)


def fetch_material(url, destination):
    url=public_url(url)
    import ssl
    try:
        import certifi
        context=ssl.create_default_context(cafile=certifi.where())
    except ImportError:context=ssl.create_default_context()
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),PublicRedirect(),urllib.request.HTTPSHandler(context=context))
    request=urllib.request.Request(url,headers={'User-Agent':'SmartCourse educational source retrieval/1.0'})
    with opener.open(request,timeout=60) as response:
        public_url(response.geturl())
        kind=response.headers.get_content_type()
        suffix=('.pdf' if kind=='application/pdf' or urllib.parse.urlparse(response.geturl()).path.endswith('.pdf')
                else '.txt' if kind=='text/plain' else '.json' if kind=='application/json' else '.html')
        path=Path(destination).with_suffix(suffix);path.parent.mkdir(parents=True,exist_ok=True)
        with path.open('wb') as output:
            while block:=response.read(1024*1024):output.write(block)
        metadata={'requestedUrl':url,'resolvedUrl':response.geturl(),'mediaType':kind,
                  'path':str(path),'bytes':path.stat().st_size,
                  'lastModified':response.headers.get('Last-Modified')}
    if not path.stat().st_size:raise ValueError('来源没有返回实际内容。')
    return path,metadata


def teaching_links(path, url):
    parser=MaterialHTML();parser.feed(Path(path).read_text(errors='replace'))
    links=[]
    for row in parser.links:
        resolved=urllib.parse.urljoin(url,row['url']);parsed=urllib.parse.urlparse(resolved)
        title=row['title'].strip();name=parsed.path.lower()
        if parsed.scheme not in {'http','https'} or any(x in name for x in ['/assignments/','/homework/','/exams/','/login','/signin']):continue
        document=name.endswith('.pdf') or name.startswith('/pdf/') or '/contents/' in name and name.endswith('.html')
        note=any(word in title.lower() for word in ['lecture notes','course notes','slides','full paper','pdf','chapter'])
        if document or note:
            resolved=urllib.parse.urlunparse(parsed._replace(fragment=''))
            if resolved!=url:links.append({'url':resolved,'title':title or Path(parsed.path).name})
    return list({r['url']:r for r in links}.values())


def tokens(text):
    text=text.casefold()
    latin=re.findall(r'[a-z][a-z0-9_-]{1,}',text)
    chinese=re.findall(r'[\u3400-\u9fff]+',text)
    return latin+[word[i:i+2] for word in chinese for i in range(max(1,len(word)-1))]


def retrieve_units(units, query, count=12):
    query=set(tokens(query));available=[u for u in units if u.get('text')]
    counts=[collections.Counter(tokens(u['text']+' '+u.get('title',''))) for u in available]
    frequencies=collections.Counter(term for row in counts for term in row)
    scored=[]
    for unit,row in zip(available,counts):
        score=sum((1+math.log(row[t]))*math.log(1+len(available)/(1+frequencies[t])) for t in query if row[t])
        scored.append((score,unit))
    from .mooc_material_locations import source_unit_reference
    return [source_unit_reference(unit) for score,unit in sorted(scored,key=lambda x:x[0],reverse=True)[:count] if score>0]


def discover_course_materials(plan, supplied, gateway, directory):
    """Retrieve real materials before source-backed course planning can pass."""
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
    index_path=directory/'source-index.json'
    saved=json.loads(index_path.read_text()) if index_path.is_file() else {}
    if saved:
        if saved.get('indexVersion') in {2,3} and saved.get('courseTitle')==plan['title'] and saved.get('planLessons')==plan['lessons']:
            from .mooc_material_locations import attach_location_catalog,material_version
            for document in saved['documents']:
                selected=[unit for unit in saved['units'] if unit.get('sourceId')==document['id']]
                actual_version=material_version(document['path'])
                if document.get('indexedContentVersion')!=actual_version:
                    selected=index_file(document['path'],document['id'],title=document['title'],url=document['resolvedUrl'])
                    for unit in selected:unit['candidateLessons']=document.get('lessons',[])
                    saved['units']=[unit for unit in saved['units'] if unit.get('sourceId')!=document['id']]+selected
                    document['indexedContentVersion']=actual_version
                else:attach_location_catalog(selected,document['path'],document['id'])
                if selected:document['locationCatalog']=selected[0]['locationCatalog']
            saved['indexVersion']=3;write_json(index_path,saved)
            return saved['units']
    units=[];documents=[];failures=[]
    for source in supplied:
        text='\n'.join([source.get('title',''),*map(str,source.get('keyPoints',[])),source.get('text','')])
        units.append({**source,'text':text,'status':'indexed_owned_course_content'})
    lesson_topics=[{'id':l['id'],'title':l['title'],'objective':l['objective'],'concepts':l['introduces']}
                   for l in plan['lessons']]
    def validate(value):
        rows=value.get('sources') if isinstance(value,dict) else None
        if not isinstance(rows,list) or not rows:raise ValueError('必须提出可实际读取的可靠教学来源。')
        for row in rows:
            if not isinstance(row,dict) or not isinstance(row.get('url'),str) or not row.get('title'):
                raise ValueError('材料候选必须有名称和公开地址。')
        return rows
    cache=directory/'source-candidates.json'
    candidates=json.loads(cache.read_text()) if cache.is_file() else None
    if candidates is None:
        from .gateway import extract_json
        for path in sorted((directory/'discovery-requests').glob('attempt-*/*.json'),reverse=True):
            try:
                candidates=validate(extract_json(json.loads(path.read_text())['rawText']));break
            except (ValueError,KeyError,TypeError):continue
    if candidates is None:candidates=checked_json(authoring_gateway(gateway),
        'Identify primary, publicly accessible teaching sources for the specified course and each lesson. '
        'Prefer author-hosted open textbooks, official university course notes, original papers and official technical documentation. '
        'Return JSON {"sources":[{"title":"actual source title","url":"public original URL",'
        '"lessons":["L01"],"reason":"specific scope supported"}]}. '
        'These are candidates only: the program will fetch and index their actual content. Do not claim that a URL was read. '
        'Cover all lesson topics with sources that contain full explanations and examples. Do not return a search engine results page. '
        'Do not include private file names, personal data or private source excerpts in external queries or URLs.\n'
        +json.dumps({'course':plan['title'],'lessons':lesson_topics},ensure_ascii=False),validate,
        directory/'discovery-requests',max_output_tokens=5000)
    write_json(cache,candidates)
    queue=[{**candidate,'depth':0} for candidate in candidates];visited=set()
    existing={d['requestedUrl']:d for d in saved.get('documents',[])}
    number=0
    while queue:
        candidate=queue.pop(0)
        if candidate['url'] in visited:continue
        visited.add(candidate['url']);number+=1
        source_id='source_'+uuid.uuid4().hex[:12]
        try:
            previous=existing.get(candidate['url'])
            if previous and Path(previous['path']).is_file():
                metadata={k:previous.get(k) for k in ['requestedUrl','resolvedUrl','mediaType','path','bytes','lastModified']}
                path=Path(previous['path']);source_id=previous['id']
            else:path,metadata=fetch_material(candidate['url'],directory/'documents'/source_id)
            if path.suffix=='.html' and candidate['depth']<2:
                for child in teaching_links(path,metadata['resolvedUrl']):
                    parent_host=urllib.parse.urlparse(metadata['resolvedUrl']).hostname or ''
                    child_host=urllib.parse.urlparse(child['url']).hostname or ''
                    if candidate['depth']>0 and parent_host.removeprefix('www.')!=child_host.removeprefix('www.'):
                        continue
                    if child['url'] not in visited:
                        queue.append({**candidate,'url':child['url'],'title':candidate['title']+' / '+child['title'],
                                      'depth':candidate['depth']+1})
            extracted=index_file(path,source_id,title=candidate['title'],url=metadata['resolvedUrl'])
            from .mooc_material_locations import material_version
            metadata['indexedContentVersion']=material_version(path)
            if path.suffix=='.html':
                html=MaterialHTML();html.feed(path.read_text(errors='replace'))
                catalog=directory/'documents'/(source_id+'-figures.json')
                write_json(catalog,[{'id':f'{source_id}:figure:{i}',
                    'url':urllib.parse.urljoin(metadata['resolvedUrl'],figure['url']),
                    'caption':figure['caption'],'readingStatus':'not_yet_visually_reviewed'}
                    for i,figure in enumerate(html.images,1)])
                metadata['figureCatalog']=str(catalog)
            for unit in extracted:unit['candidateLessons']=candidate.get('lessons',[])
            units.extend(extracted);documents.append({**candidate,**metadata,'id':source_id,'locationCatalog':extracted[0]['locationCatalog'],
                'unitCount':len(extracted),'sourceReview':'pending_lecture_claim_review'})
        except (OSError,ValueError,urllib.error.URLError) as error:
            failures.append({'url':candidate['url'],'message':str(error)})
        write_json(directory/'retrieval-progress.json',{'processed':number,'total':len(candidates),
            'queuedDocuments':len(queue),'documents':documents,'failures':failures})
    if not any(u.get('text') for u in units):
        raise ValueError('未取得可读取的实际课程材料，不能把候选链接当作来源审查通过。')
    write_json(index_path,{'indexVersion':3,'courseTitle':plan['title'],'planLessons':plan['lessons'],
        'documents':documents,'units':units,'retrievalFailures':failures,
        'sourceReview':'pending_independent_content_review'})
    return units


def discover_and_refine_sources(plan, supplied, gateway, directory):
    units=discover_course_materials(plan,supplied,gateway,directory)
    from .mooc_source_coverage import refine_sources_with_spans
    return refine_sources_with_spans(plan,units,gateway,directory)


