"""Canonical display text, controlled TTS text, and independent ASR expectations."""
from __future__ import annotations
import copy
import json
import re
import unicodedata
from pathlib import Path


class PronunciationValidationError(ValueError):
    status = 422


VOWELS = set('AA AE AH AO AW AY EH ER EY IH IY OW OY UH UW'.split())
CONSONANTS = set('B CH D DH F G HH JH K L M N NG P R S SH T TH V W Y Z ZH'.split())
ARPABET39 = VOWELS | CONSONANTS
PRIORITY = {'global':0,'course':1,'lesson':2,'sentence':3}
MODES = {'alias_text','pinyin_inpaint','cmu_phoneme','ipa_phoneme','homophone_word'}
INITIALS = set('b p m f d t n l g k h j q x zh ch sh r z c s y w'.split())
FINALS = set('a o e ai ei ao ou an en ang eng ong i ia ie iao iu ian in iang ing iong u ua uo uai ui uan un uang ueng ü üe üan ün v ve van vn er'.split())
SYLLABLES=set(('a ai an ang ao ba bai ban bang bao bei ben beng bi bian biao bie bin bing bo bu '
    'ca cai can cang cao ce cen ceng cha chai chan chang chao che chen cheng chi chong chou chu chua chuai chuan chuang chui chun chuo ci cong cou cu cuan cui cun cuo '
    'da dai dan dang dao de dei den deng di dia dian diao die ding diu dong dou du duan dui dun duo e ei en eng er '
    'fa fan fang fei fen feng fo fou fu ga gai gan gang gao ge gei gen geng gong gou gu gua guai guan guang gui gun guo '
    'ha hai han hang hao he hei hen heng hong hou hu hua huai huan huang hui hun huo ji jia jian jiang jiao jie jin jing jiong jiu ju juan jue jun '
    'ka kai kan kang kao ke ken keng kong kou ku kua kuai kuan kuang kui kun kuo '
    'la lai lan lang lao le lei leng li lia lian liang liao lie lin ling liu lo long lou lu luan lun luo lv lve '
    'ma mai man mang mao me mei men meng mi mian miao mie min ming miu mo mou mu '
    'na nai nan nang nao ne nei nen neng ni nian niang niao nie nin ning niu nong nou nu nuan nuo nv nve o ou '
    'pa pai pan pang pao pei pen peng pi pian piao pie pin ping po pou pu qi qia qian qiang qiao qie qin qing qiong qiu qu quan que qun '
    'ran rang rao re ren reng ri rong rou ru ruan rui run ruo '
    'sa sai san sang sao se sen seng sha shai shan shang shao she shei shen sheng shi shou shu shua shuai shuan shuang shui shun shuo si song sou su suan sui sun suo '
    'ta tai tan tang tao te teng ti tian tiao tie ting tong tou tu tuan tui tun tuo '
    'wa wai wan wang wei wen weng wo wu xi xia xian xiang xiao xie xin xing xiong xiu xu xuan xue xun '
    'ya yan yang yao ye yi yin ying yo yong you yu yuan yue yun '
    'za zai zan zang zao ze zei zen zeng zha zhai zhan zhang zhao zhe zhei zhen zheng zhi zhong zhou zhu zhua zhuai zhuan zhuang zhui zhun zhuo zi zong zou zu zuan zui zun zuo').split())
IPA = {'tʃ':'CH','dʒ':'JH','eɪ':'EY','aɪ':'AY','ɔɪ':'OY','aʊ':'AW','oʊ':'OW','əʊ':'OW',
       'iː':'IY','uː':'UW','ɜː':'ER','ɑː':'AA','ɔː':'AO','ɪ':'IH','i':'IY','ɛ':'EH','e':'EH',
       'æ':'AE','ə':'AH','ʌ':'AH','ɒ':'AA','ɑ':'AA','ɔ':'AO','ʊ':'UH','u':'UW','ɜ':'ER','ɚ':'ER','ɝ':'ER',
       'p':'P','b':'B','t':'T','d':'D','k':'K','ɡ':'G','g':'G','f':'F','v':'V','θ':'TH','ð':'DH',
       's':'S','z':'Z','ʃ':'SH','ʒ':'ZH','h':'HH','m':'M','n':'N','ŋ':'NG','l':'L','ɹ':'R','r':'R','w':'W','j':'Y'}

POLYPHONE_EXEMPLARS = {
    ('行走', '行'): '[x][íng]',
    ('行动', '行'): '[x][íng]',
    ('可行', '行'): '[x][íng]',
    ('银行', '行'): '[h][áng]',
    ('行业', '行'): '[h][áng]',
    ('行列', '行'): '[h][áng]',
    ('重复', '重'): '[ch][óng]',
    ('重新', '重'): '[ch][óng]',
    ('重量', '重'): '[zh][òng]',
    ('重要', '重'): '[zh][òng]',
    ('处理', '处'): '[ch][ǔ]',
    ('相处', '处'): '[ch][ǔ]',
    ('到处', '处'): '[ch][ù]',
    ('长大', '长'): '[zh][ǎng]',
    ('生长', '长'): '[zh][ǎng]',
    ('长度', '长'): '[ch][áng]',
    ('音乐', '乐'): '[y][uè]',
    ('快乐', '乐'): '[l][è]',
    ('数量', '数'): '[sh][ù]',
    ('数落', '数'): '[sh][ǔ]',
    ('效率', '率'): '[l][ǜ]',
    ('率领', '率'): '[sh][uài]',
}


def cmu_tokens(spec):
    if not isinstance(spec,str):raise PronunciationValidationError('CMU 音素必须为文本')
    if '[' in spec or ']' in spec:
        tokens=re.findall(r'\[([A-Z]+[012]?)\]',spec)
        if re.sub(r'\[[A-Z]+[012]?\]|\s+','',spec):raise PronunciationValidationError('CMU 方括号格式无效')
    else:tokens=spec.split()
    if not tokens:raise PronunciationValidationError('CMU 音素为空')
    for token in tokens:
        match=re.fullmatch(r'([A-Z]+)([012]?)',token)
        if not match or match[1] not in ARPABET39 or (match[1] in CONSONANTS and match[2]):
            raise PronunciationValidationError('非法 CMU 音素：'+token)
    return tokens


def ipa_to_cmu(spec):
    if not isinstance(spec,str):raise PronunciationValidationError('IPA 音标必须为文本')
    value=unicodedata.normalize('NFC',spec.strip())
    if value.startswith('/') and value.endswith('/'):value=value[1:-1]
    if value.startswith('[') and value.endswith(']'):value=value[1:-1]
    has_explicit_stress = any(c in 'ˈˌ' for c in value)
    tokens=[];position=0;stress=None;word_had_vowel=False
    keys=sorted(IPA,key=len,reverse=True)
    while position<len(value):
        char=value[position]
        if char in 'ˈˌ':stress=1 if char=='ˈ' else 2;position+=1;continue
        if char in ' .':
            if char == ' ':
                word_had_vowel = False
            position+=1;continue
        key=next((key for key in keys if value.startswith(key,position)),None)
        if key is None:raise PronunciationValidationError('不支持的 IPA 符号：'+char)
        phone=IPA[key]
        if phone in VOWELS:
            if stress is not None:
                phone += str(stress)
                stress = None
            elif not has_explicit_stress and not word_had_vowel:
                phone += '1'
            else:
                phone += '0'
            word_had_vowel = True
        tokens.append(phone);position+=len(key)
    if stress is not None:raise PronunciationValidationError('IPA 重音后缺少元音')
    return cmu_tokens(' '.join(tokens))


def _split_tone_syllable_to_brackets(tone_syl: str) -> str:
    """Convert tone-marked pinyin syllable (e.g. 'xíng', 'háng', 'yuè') into '[x][íng]'."""
    s = unicodedata.normalize('NFC', tone_syl.strip().lower())
    for ini in sorted(INITIALS, key=len, reverse=True):
        if s.startswith(ini) and len(s) > len(ini):
            fin = s[len(ini):]
            cand = f'[{ini}][{fin}]'
            validate_pinyin(cand)
            return cand
    raise PronunciationValidationError('无法拆解同音词拼音声母韵母：' + tone_syl)


def compile_homophone_word(display_term: str, spec: str) -> str:
    """Compile teacher natural word-exemplar pronunciation instructions while keeping display_term unchanged.
    Examples:
      - display_term='李行', spec='按行走的行读' / '行走的行' / '行(行走)' -> '李[x][íng]'
      - display_term='银行', spec='按行业的行读' -> '银[h][áng]'
      - display_term='PyAsk', spec='按 pie ask 读' / 'pie ask' -> 'pie ask'
    """
    if not isinstance(spec, str) or not spec.strip():
        raise PronunciationValidationError('同音词或示范词读法为空')
    raw = unicodedata.normalize('NFC', spec.strip())
    # Strip conversational Chinese wrappers: "按……读/发音/念"
    m_wrap = re.fullmatch(r'(?:按照?|像|参考)\s*(?:单词|词组|词语)?\s*[“"「]?(.+?)[”"」]?\s*(?:那样)?(?:来)?(?:读|发音|念)', raw)
    core = m_wrap.group(1).strip() if m_wrap else raw

    # Pattern 1: "<示范词>的<目标字>" or "<目标字>(<示范词>)"
    word_char = re.fullmatch(r'([\u4e00-\u9fff]{2,6})的([\u4e00-\u9fff])', core)
    char_word = re.fullmatch(r'([\u4e00-\u9fff])[（(]([\u4e00-\u9fff]{2,6})[)）]', core)
    if word_char or char_word:
        exemplar_word = word_char.group(1) if word_char else char_word.group(2)
        target_char = word_char.group(2) if word_char else char_word.group(1)
        if target_char not in exemplar_word:
            raise PronunciationValidationError(f'示范词“{exemplar_word}”中不包含目标字“{target_char}”')
        if target_char not in display_term:
            raise PronunciationValidationError(f'原词“{display_term}”中不包含目标字“{target_char}”')
        bracket = POLYPHONE_EXEMPLARS.get((exemplar_word, target_char))
        if bracket is None:
            try:
                from pypinyin import Style, pinyin
                idx = exemplar_word.index(target_char)
                syls = pinyin(exemplar_word, style=Style.TONE, heteronym=False)
                bracket = _split_tone_syllable_to_brackets(syls[idx][0])
            except Exception as exc:
                raise PronunciationValidationError(f'无法从示范词“{exemplar_word}”解析“{target_char}”读音') from exc
        validate_pinyin(bracket)
        return display_term.replace(target_char, bracket)

    # Pattern 2: Direct English / Chinese homophone word alias (e.g. "pie ask", "李刑")
    cleaned = core.strip('“”"\'「」 ')
    if not cleaned or any(c in cleaned for c in '[]/'):
        raise PronunciationValidationError('同音词读法格式无效：' + spec)
    return cleaned


def validate_pinyin(spec):
    if not isinstance(spec,str) or not spec:raise PronunciationValidationError('声调拼音为空')
    spec=unicodedata.normalize('NFC',spec)
    pattern=r'\[([a-z]+)\]\[([^\[\]]+)\]'
    found=list(re.finditer(pattern,spec))
    if not found:raise PronunciationValidationError('使用原生格式，例如 李[x][íng]')
    residual=re.sub(pattern,'',spec)
    if any(char in residual for char in '[]') or re.search(r'[A-Za-z]',residual):
        raise PronunciationValidationError('拼音须使用完整的声母与带声调韵母方括号')
    for match in found:
        initial,final=match.groups()
        marks=[char for char in unicodedata.normalize('NFD',final) if char in '\u0304\u0301\u030c\u0300']
        plain=''.join(char for char in unicodedata.normalize('NFD',final) if char not in '\u0304\u0301\u030c\u0300')
        plain=unicodedata.normalize('NFC',plain)
        if (initial and initial not in INITIALS) or len(marks)!=1 or plain not in FINALS:
            raise PronunciationValidationError('拼音声母、韵母或声调无效：'+match.group())
        syllable=initial+plain.replace('ü','v')
        if initial in {'j','q','x','y'}:syllable=syllable.replace('v','u')
        if syllable not in SYLLABLES:raise PronunciationValidationError('拼音声母与韵母的组合无效：'+match.group())
        accented=[i for i,c in enumerate(final) if any(mark in unicodedata.normalize('NFD',c) for mark in '\u0304\u0301\u030c\u0300')]
        expected=plain.index('a') if 'a' in plain else plain.index('e') if 'e' in plain else plain.index('o') if 'ou' in plain else max(i for i,c in enumerate(plain) if c in 'aoeiuvü')
        if accented!=[expected]:raise PronunciationValidationError('拼音声调位置无效：'+match.group())
    return spec


def validate_lexicon(value):
    entries=value.get('entries') if isinstance(value,dict) else value
    if not isinstance(entries,list):raise PronunciationValidationError('词典必须包含 entries 列表')
    ids=set();result=[]
    fields={'id','displayTerm','language','mode','spokenSpec','asrExpectedForms','forbiddenAsrForms','scope','caseSensitive','enabled'}
    for entry in entries:
        if not isinstance(entry,dict) or fields-set(entry):raise PronunciationValidationError('词条缺少必要字段')
        if any(not isinstance(entry[k],str) or not entry[k].strip() for k in ['id','displayTerm','language','mode','spokenSpec','scope']):
            raise PronunciationValidationError('词条文本字段不得为空')
        if entry['id'] in ids:raise PronunciationValidationError('词条 id 重复')
        ids.add(entry['id'])
        if entry['mode'] not in MODES or entry['scope'] not in PRIORITY:raise PronunciationValidationError('词条模式或作用范围无效')
        if any(not isinstance(entry[k],bool) for k in ['enabled','caseSensitive']):raise PronunciationValidationError('enabled 与 caseSensitive 须为布尔值')
        for key in ['asrExpectedForms','forbiddenAsrForms']:
            if not isinstance(entry[key],list) or any(not isinstance(x,str) or not x.strip() for x in entry[key]):
                raise PronunciationValidationError(key+' 须为文本列表')
        if not entry['asrExpectedForms']:raise PronunciationValidationError('必须给出允许的 ASR 识别形式')
        if 'wordBreakAfter' in entry:
            if entry['mode'] not in ('cmu_phoneme','ipa_phoneme'):
                raise PronunciationValidationError('音素分词只能用于 CMU 或 IPA')
            tokens=(ipa_to_cmu if entry['mode']=='ipa_phoneme' else cmu_tokens)(entry['spokenSpec'])
            if type(entry['wordBreakAfter']) is not int or not 0<entry['wordBreakAfter']<len(tokens):
                raise PronunciationValidationError('英文分词位置不在音素之间')
        if 'boundaryPause' in entry:
            if entry['mode'] not in ('cmu_phoneme','ipa_phoneme') or entry['boundaryPause'] not in ('short','comma'):
                raise PronunciationValidationError('英文音标停顿应为 short 或 comma')
        if entry['mode']=='pinyin_inpaint':validate_pinyin(entry['spokenSpec'])
        if entry['mode']=='cmu_phoneme':cmu_tokens(entry['spokenSpec'])
        if entry['mode']=='ipa_phoneme':ipa_to_cmu(entry['spokenSpec'])
        if entry['mode']=='homophone_word':compile_homophone_word(entry['displayTerm'], entry['spokenSpec'])
        result.append(copy.deepcopy(entry))
    return {'schemaVersion':1,'entries':result}


def default_global_entries(language):
    lang=language.split('-')[0]
    if lang not in {'zh','en'}:return []
    common=dict(language=lang,scope='global',caseSensitive=False,enabled=True)
    return [dict(common,id='math-y-hat',displayTerm='ŷ',mode='alias_text',
                 spokenSpec='y 估计值' if lang=='zh' else 'y hat',
                 asrExpectedForms=['y估计值','y估計值','y hat'],forbiddenAsrForms=['带帽号','戴帽号']),
            dict(common,id='pyask',displayTerm='PyAsk',mode='cmu_phoneme',spokenSpec='P AY1 AE1 S K',
                 asrExpectedForms=['PyAsk','pie ask','pieask','py ask'],forbiddenAsrForms=['APS','拍阿斯克','帕阿斯克'])]


def compile_utterance_tracks(canonical_text, language, lexicon=None, context=None):
    if not isinstance(canonical_text,str):raise PronunciationValidationError('规范讲稿必须为文本')
    context=context or {};entries=validate_lexicon(lexicon or {'entries':[]})['entries']
    ids={entry['id'] for entry in entries}
    user_keys={(entry['displayTerm'].lower(),entry['language'].split('-')[0]) for entry in entries}
    entries += [entry for entry in default_global_entries(language)
                if entry['id'] not in ids and (entry['displayTerm'].lower(),entry['language'].split('-')[0]) not in user_keys]
    candidates=[]
    for entry in entries:
        if not entry['enabled'] or entry['language'].split('-')[0] not in {language.split('-')[0],'*'}:continue
        scope=entry['scope'];key={'course':'courseId','lesson':'lessonId','sentence':'sentenceId'}.get(scope)
        if key and entry.get(key) is not None and entry[key]!=context.get(key):continue
        if scope in {'lesson','sentence'} and not context.get(key):continue
        for match in re.finditer(re.escape(entry['displayTerm']),canonical_text,0 if entry['caseSensitive'] else re.IGNORECASE):
            candidates.append((entry,match.start(),match.end()))
    selected=[]
    for entry,start,end in sorted(candidates,key=lambda row:(-PRIORITY[row[0]['scope']],-len(row[0]['displayTerm']),row[1],row[0]['id'])):
        if any(start<b and end>a for _,a,b in selected):continue
        selected.append((entry,start,end))
    output=[];cursor=0;terms=[]
    for entry,start,end in sorted(selected,key=lambda row:row[1]):
        output.append(canonical_text[cursor:start]);spoken=entry['spokenSpec']
        if entry['mode']=='cmu_phoneme':spoken=''.join('['+p+']' for p in cmu_tokens(spoken))
        elif entry['mode']=='ipa_phoneme':spoken=''.join('['+p+']' for p in ipa_to_cmu(spoken))
        elif entry['mode']=='pinyin_inpaint':spoken=validate_pinyin(spoken)
        elif entry['mode']=='homophone_word':spoken=compile_homophone_word(entry['displayTerm'], spoken)
        if 'wordBreakAfter' in entry:
            tokens=re.findall(r'\[[A-Z]+[012]?\]',spoken)
            k=entry['wordBreakAfter']
            spoken=''.join(tokens[:k])+' '+''.join(tokens[k:])
        if entry.get('boundaryPause') and language.split('-')[0]=='zh':
            marker={'short':'、','comma':'，'}[entry['boundaryPause']]
            left=canonical_text[:start].rstrip()
            right=canonical_text[end:].lstrip()
            if left and left[-1].isalnum():spoken=marker+spoken
            if right and right[0].isalnum():spoken+=marker
        output.append(spoken);cursor=end
        terms.append({k:copy.deepcopy(entry[k]) for k in ['id','displayTerm','asrExpectedForms','forbiddenAsrForms','caseSensitive']})
    output.append(canonical_text[cursor:])
    if context.get('autoSplitEnglish'):
        from .pronunciation_auto_splitter import normalize_mixed_text_for_cosyvoice3
        auto_parts = []
        gap_cursor = 0
        for idx_s, (entry, start, end) in enumerate(sorted(selected, key=lambda row: row[1])):
            gap = canonical_text[gap_cursor:start]
            if gap:
                auto_parts.append(normalize_mixed_text_for_cosyvoice3(gap)['ttsText'])
            auto_parts.append(output[idx_s * 2 + 1])
            gap_cursor = end
        tail_gap = canonical_text[gap_cursor:]
        if tail_gap:
            auto_parts.append(normalize_mixed_text_for_cosyvoice3(tail_gap)['ttsText'])
        tts_out = ''.join(auto_parts)
    else:
        tts_out = ''.join(output)
    return {'displayText':canonical_text,'ttsInputText':tts_out,
            'asrVerificationSpec':{'terms':terms,'language':language,'context':context}}


def compile_mixed_utterance_auto(canonical_text, language='zh-CN', lexicon=None, context=None):
    """Compile canonical mixed CJK+English utterance with automatic CamelCase/compound ARPAbet splitting."""
    ctx = dict(context or {})
    ctx['autoSplitEnglish'] = True
    return compile_utterance_tracks(canonical_text, language, lexicon=lexicon, context=ctx)


def read_lexicon(course_dir):
    path=Path(course_dir)/'pronunciation-lexicon.json'
    return validate_lexicon(json.loads(path.read_text())) if path.exists() else {'schemaVersion':1,'entries':[]}


def write_lexicon(course_dir,value):
    value=validate_lexicon(value);path=Path(course_dir)/'pronunciation-lexicon.json'
    path.parent.mkdir(parents=True,exist_ok=True)
    pending=path.with_suffix('.pending');pending.write_text(json.dumps(value,ensure_ascii=False,indent=2));pending.replace(path)
    return value
