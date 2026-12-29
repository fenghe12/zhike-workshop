"""Canonical spoken numbers without discarding signs, decimals or fractions."""
import re
import unicodedata
from decimal import Decimal

DIGITS={c:str(i) for i,c in enumerate('零一二三四五六七八九')};DIGITS.update({'〇':'0','两':'2'})
UNITS={'十':10,'百':100,'千':1000,'万':10000,'亿':100000000}
BODY=r'(?:\d{1,3}(?:,\d{3})+|[0-9零〇一二两三四五六七八九十百千万亿]+)(?:[点.][0-9零〇一二两三四五六七八九]+)?'
SIGNED=r'[+正负-]?'+BODY
NUMBER=re.compile(r'百分之'+SIGNED+'|'+SIGNED+r'分之'+SIGNED+'|'+SIGNED+r'\s*[/÷]\s*'+SIGNED+'|'+SIGNED+r'%?')
OPERATORS={'乘以':'×','除以':'÷','加上':'+','减去':'-','等于':'=','乘':'×','除':'÷','加':'+','减':'-'}
OPERATOR=re.compile('|'.join(map(re.escape,OPERATORS)))
MATH_NOTATION_POLICY='explicit_y_hat_name_v2'
MATH_NOTATION_NAME=re.compile(r'(?<!不)带帽号的\s*y(?![a-z0-9_])|(?<![a-z0-9_])y\s+hat(?![a-z0-9_])')


def integer_value(text):
    if all(c in DIGITS or c.isdigit() for c in text):return int(''.join(DIGITS.get(c,c) for c in text))
    total=section=number=0
    for part in re.findall(r'\d+|.',text):
        if part.isdigit() or part in DIGITS:number=int(DIGITS.get(part,part));continue
        unit=UNITS[part]
        if unit<10000:section+=(number or 1)*unit;number=0
        elif unit==10000:section=(section+number or 1)*unit;number=0
        else:total=(total+section+number or 1)*unit;section=number=0
    return total+section+number


def number_value(text):
    text=text.replace(',','')
    sign=''
    if text[0] in '+正负-':sign='-' if text[0] in '负-' else '';text=text[1:]
    parts=re.split(r'[点.]',text)
    value=sign+str(integer_value(parts[0]))
    if len(parts)>1:value+='.'+''.join(DIGITS.get(c,c) for c in parts[1])
    decimal=Decimal(value)
    return format(decimal.normalize(),'f')


def canonical_spoken(text, *, mathematical_notation_names=False):
    chars=[];origins=[]
    for index,char in enumerate(text):
        value=unicodedata.normalize('NFKC',char).casefold().replace('⁄','/')
        chars.extend(value);origins.extend([(index,index+1)]*len(value))
    raw=''.join(chars);notation_matches=[]
    # ASR may omit the pause in "面积110，三间房". Preserve source character offsets.
    boundaries=[m.start() for m in re.finditer(r'(?<=[0-9])(?=[一二两三四五六七八九](?:间房|间卧室|套房|名学生|位教师))',raw)]
    for i in reversed(boundaries):
        raw=raw[:i]+'，'+raw[i:]
        origins.insert(i,(origins[i][0],origins[i][0]))
    if mathematical_notation_names:
        parts=[];mapped=[];cursor=0
        for match in MATH_NOTATION_NAME.finditer(raw):
            a,b=match.span();parts.append(raw[cursor:a]);mapped.extend(origins[cursor:a])
            span=(origins[a][0],origins[b-1][1]);parts.append('ŷ');mapped.append(span)
            notation_matches.append({'original':text[span[0]:span[1]],'start':span[0],'end':span[1],'canonical':'ŷ'})
            cursor=b
        parts.append(raw[cursor:]);mapped.extend(origins[cursor:]);raw=''.join(parts);origins=mapped
    pieces=[];new_origins=[];cursor=0
    for operation in OPERATOR.finditer(raw):
        a,b=operation.span();pieces.append(raw[cursor:a]);new_origins.extend(origins[cursor:a])
        pieces.append(OPERATORS[operation.group()]);new_origins.append((origins[a][0],origins[b-1][1]));cursor=b
    pieces.append(raw[cursor:]);new_origins.extend(origins[cursor:]);raw=''.join(pieces);origins=new_origins
    output=[];mapping=[];numbers=[];position=0
    def append_plain(a,b):
        for index in range(a,b):
            if raw[index].isalnum() or raw[index] in '+-*/×÷=^':
                output.append({'*':'×'}.get(raw[index],raw[index]));mapping.append(origins[index])
    for match in NUMBER.finditer(raw):
        start,end=match.span();append_plain(position,start);token=match.group()
        # A hyphen in a model name is a separator rather than a negative value.
        numeric_start=start
        if token.startswith(('-','+')) and start:
            prefix=raw[:start].rstrip();previous=prefix[-1:] if prefix else ''
            name=re.search(r'[a-z]+$',prefix)
            if previous and (previous.isdigit() or previous in DIGITS or previous in UNITS or previous in ')]' or name):
                if not name or len(name.group())==1:
                    output.append(token[0]);mapping.append(origins[start])
                token=token[1:];numeric_start+=1
        if token.startswith('百分之'):value=number_value(token[3:])+'%'
        elif '分之' in token:
            denominator,numerator=token.split('分之');value=number_value(numerator)+'/'+number_value(denominator)
        elif '/' in token or '÷' in token:
            numerator,denominator=re.split(r'[/÷]',token);value=number_value(numerator.strip())+'/'+number_value(denominator.strip())
        elif token.endswith('%'):value=number_value(token[:-1])+'%'
        else:value=number_value(token)
        a,b=origins[numeric_start][0],origins[end-1][1];canonical='‹'+value+'›'
        output.extend(canonical);mapping.extend([(a,b)]*len(canonical))
        numbers.append({'value':value,'start':a,'end':b,'original':text[a:b]});position=end
    append_plain(position,len(raw))
    result={'text':''.join(output),'ranges':mapping,'numbers':numbers,
        'mathematicalNotationPolicyVersion':MATH_NOTATION_POLICY if mathematical_notation_names else None,
        'mathematicalNotationAliasMatches':notation_matches}
    result['literalCanonicalText']=(canonical_spoken(text,mathematical_notation_names=False)['text']
        if notation_matches else result['text'])
    return result


def verify_pronunciation_asr(recognized_text, spec):
    """Reject forbidden forms before any general fuzzy speech comparison."""
    def normalized(value, sensitive):
        value=unicodedata.normalize('NFKC',value)
        value=''.join(c for c in value if not c.isspace())
        return value if sensitive else value.casefold()
    rows=[];forbidden=[];missing=[]
    for term in (spec or {}).get('terms',[]):
        sensitive=term.get('caseSensitive',False);actual=normalized(recognized_text,sensitive)
        def forbidden_present(form):
            if re.fullmatch('[A-Za-z]+',form):
                expression=r'(?<![A-Za-z0-9])'+r'[\s.\-]*'.join(re.escape(c) for c in form)+r'(?![A-Za-z0-9])'
                return re.search(expression,recognized_text,0 if sensitive else re.IGNORECASE) is not None
            return normalized(form,sensitive) in actual
        bad=[form for form in term['forbiddenAsrForms'] if forbidden_present(form)]
        good=[form for form in term['asrExpectedForms'] if normalized(form,sensitive) in actual]
        forbidden.extend({'id':term['id'],'form':form} for form in bad)
        if not good:missing.append(term['id'])
        rows.append({'id':term['id'],'matchedExpectedForms':good,'forbiddenHits':bad})
    return {'passed':not forbidden and not missing,'recognizedText':recognized_text,'terms':rows,
            'forbiddenHits':forbidden,'forbiddenHitCount':len(forbidden),'missingExpectedTerms':missing}


def canonical_asr_projection(text,spec):
    """Map accepted ASR spellings to canonical text while retaining source character spans."""
    review=verify_pronunciation_asr(text,spec)
    if not review['passed']:raise ValueError('Pronunciation ASR validation failed: '+str(review))
    candidates=[]
    for term in (spec or {}).get('terms',[]):
        for form in term['asrExpectedForms']:
            for match in re.finditer(re.escape(form),text,0 if term.get('caseSensitive') else re.IGNORECASE):
                candidates.append((match.start(),match.end(),term['displayTerm']))
    selected=[]
    for a,b,value in sorted(candidates,key=lambda row:-(row[1]-row[0])):
        if not any(a<d and b>c for c,d,_ in selected):selected.append((a,b,value))
    result=[];ranges=[];cursor=0
    for a,b,value in sorted(selected):
        result.append(text[cursor:a]);ranges.extend((i,i+1) for i in range(cursor,a))
        result.append(value);ranges.extend([(a,b)]*len(value));cursor=b
    result.append(text[cursor:]);ranges.extend((i,i+1) for i in range(cursor,len(text)))
    return ''.join(result),ranges


