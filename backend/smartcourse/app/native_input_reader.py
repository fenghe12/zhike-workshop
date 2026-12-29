"""Read immutable source text in bounded consecutive pages."""
from pathlib import Path
import fcntl
import json


def reset_source_cursors(state_directory):
    directory=Path(state_directory)
    if not(directory/'cursors.json').is_file():return
    with(directory/'cursor.lock').open('a+')as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        source=directory/'cursors.json'
        if source.is_file():
            history=directory/'completed-reading';history.mkdir(exist_ok=True)
            source.replace(history/f'research-{len(list(history.glob("research-*.json")))+1:03d}.json')


def read_text_page(path,state_directory,offset=None,length=200,character_limit=3500):
    path=Path(path).resolve();directory=Path(state_directory);directory.mkdir(parents=True,exist_ok=True)
    with(directory/'cursor.lock').open('a+')as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        state_file=directory/'cursors.json'
        state=json.loads(state_file.read_text())if state_file.is_file()else{}
        version={'bytes':path.stat().st_size,'modifiedNs':path.stat().st_mtime_ns}
        saved=state.get(str(path),{})
        if offset is None and saved.get('version')==version:
            line,column=saved['line'],saved['column']
        else:line,column=max(0,int(offset or 0)),0
        lines=path.read_text(encoding='utf-8').splitlines(keepends=True)
        line=min(line,len(lines));start=(line,column);parts=[];remaining=character_limit
        last_line=min(len(lines),line+min(1000,max(1,int(length))))
        while line<last_line and remaining:
            current=lines[line][column:];piece=current[:remaining]
            parts.append(piece);remaining-=len(piece);column+=len(piece)
            if column==len(lines[line]):line+=1;column=0
            else:break
        begin=sum(map(len,lines[:start[0]]))+start[1]
        end=sum(map(len,lines[:line]))+column
        ranges=saved.get('readRanges',[])if saved.get('version')==version else[]
        merged=[]
        for first,last in sorted([*ranges,[begin,end]]):
            if last<=first:continue
            if merged and first<=merged[-1][1]:merged[-1][1]=max(last,merged[-1][1])
            else:merged.append([first,last])
        complete=bool(merged and merged[0]==[0,sum(map(len,lines))])
        state[str(path)]={'version':version,'line':line,'column':column,'readRanges':merged,'complete':complete}
        pending=state_file.with_suffix('.pending');pending.write_text(json.dumps(state,ensure_ascii=False,indent=2));pending.replace(state_file)
    return {'text':''.join(parts),'startLine':start[0],'startColumn':start[1],
        'nextLine':line,'nextColumn':column,'totalLines':len(lines),'eof':line==len(lines),'fullyRead':complete}


def has_complete_text_read(path,state_directory):
    path=Path(path).resolve();state_file=Path(state_directory)/'cursors.json'
    if not state_file.is_file():return False
    state=json.loads(state_file.read_text()).get(str(path),{})
    return state.get('complete')is True and state.get('version')=={
        'bytes':path.stat().st_size,'modifiedNs':path.stat().st_mtime_ns}
