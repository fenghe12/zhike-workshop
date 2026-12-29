"""Persistent font configuration for isolated render and asset processes."""
from pathlib import Path
import xml.etree.ElementTree as ET


def configure_fonts(environment,workspace):
    workspace=Path(workspace);directory=workspace/'cache/fontconfig';directory.mkdir(parents=True,exist_ok=True)
    configured=environment.get('FONTCONFIG_FILE');paths=[]
    if configured and Path(configured).is_file():
        source=Path(configured).resolve();tree=ET.parse(source);root=tree.getroot()
        for node in root.iter():
            if node.tag in {'dir','include'} and node.text:
                value=Path(node.text.strip()).expanduser()
                if not value.is_absolute():value=source.parent/value
                if value.exists():
                    value=value.resolve();paths.append(value);node.text=str(value);node.attrib.pop('prefix',None)
        caches=root.findall('cachedir')
        if not caches:caches=[ET.SubElement(root,'cachedir')]
        for cache in caches:cache.text=str(directory);cache.attrib.clear()
        destination=directory/'fonts.conf';tree.write(destination,encoding='utf-8',xml_declaration=True)
        environment['FONTCONFIG_FILE']=str(destination)
    font=environment.get('SMARTCOURSE_CJK_FONT')
    if font and Path(font).is_file():paths.append(Path(font).resolve())
    return list(dict.fromkeys(paths))


def asset_environment(environment):
    """Rendering commands use public dependencies, not service credentials."""
    result={key:value for key,value in environment.items() if not any(part in key.upper()
        for part in ('PASSWORD','SECRET','CREDENTIAL','API_KEY','GW_TOKEN','ACCESS_TOKEN','AUTH_TOKEN','PROXY'))}
    project=environment.get('SMARTCOURSE_ROOT')
    if project:
        base=Path(project)/'software/native-browser-libs'
        libraries=[str(path)for path in (base/'usr/lib/x86_64-linux-gnu',base/'lib/x86_64-linux-gnu')if path.is_dir()]
        if libraries:
            existing=[path for path in result.get('LD_LIBRARY_PATH','').split(':')if path]
            result['LD_LIBRARY_PATH']=':'.join(dict.fromkeys([*libraries,*existing]))
        tools=base/'usr/bin'
        if tools.is_dir():
            result['PATH']=':'.join(dict.fromkeys([str(tools),*[path for path in result.get('PATH','').split(':')if path]]))
    return result


def configure_pillow_fonts(environment,workspace):
    """Expose the installed CJK faces through Pillow's standard XDG lookup."""
    import fcntl
    import json
    import os
    import subprocess
    configured=environment.get('SMARTCOURSE_CJK_FONT')
    if not configured or not Path(configured).is_file():return
    directory=Path(workspace)/'cache/pillow-data';fonts=directory/'fonts'
    fonts.mkdir(parents=True,exist_ok=True)
    with(directory/'font-support.lock').open('a+')as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        record=directory/'font-support.json'
        saved=json.loads(record.read_text())if record.is_file()else{}
        resolved={}
        for style in ('Regular','Bold'):
            result=subprocess.run(['fc-match','-f','%{file}\n%{index}\n',
                'Noto Sans CJK SC:style='+style],env=environment,capture_output=True,text=True,check=True)
            source,index=result.stdout.strip().splitlines()[:2];source=Path(source).resolve()
            details={'source':str(source),'fontIndex':int(index),'bytes':source.stat().st_size,
                'modifiedNs':source.stat().st_mtime_ns}
            target=fonts/('NotoSansCJKsc-'+style+'.otf')
            if saved.get(style)!=details or not target.is_file():
                from fontTools.ttLib import TTFont
                font=TTFont(str(source),fontNumber=int(index),lazy=True)
                try:
                    if 0x4E2D not in(font.getBestCmap()or{}):raise ValueError('已解析的字体不包含中文字符。')
                    pending=target.with_suffix('.pending');font.save(pending);pending.replace(target)
                finally:font.close()
            for extension in ('ttc','ttf','otf'):
                alias=fonts/('NotoSansCJK-'+style+'.'+extension)
                if not alias.is_symlink()or os.readlink(alias)!=target.name:
                    if alias.exists()or alias.is_symlink():alias.unlink()
                    alias.symlink_to(target.name)
            resolved[style]=details
        pending=record.with_suffix('.pending');pending.write_text(json.dumps(resolved,ensure_ascii=False,indent=2));pending.replace(record)
    environment['XDG_DATA_HOME']=str(directory)
    existing=environment.get('XDG_DATA_DIRS','/usr/local/share:/usr/share')
    environment['XDG_DATA_DIRS']=':'.join(dict.fromkeys([str(directory),*existing.split(':')]))
