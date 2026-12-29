"""Linux kernel restrictions for model-authored asset and Manim programs."""
from __future__ import annotations

import ctypes
import os
import platform
import sys
from pathlib import Path


def restrict_to_workspace(workspace, read_paths=()):
    """Run in the child before exec; confine writes, TCP and external signals."""
    if platform.system() != 'Linux' or platform.machine() not in {'x86_64', 'aarch64'}:
        raise RuntimeError('模型代码执行需要支持工作目录限制的 Linux 运行环境。')
    libc = ctypes.CDLL(None, use_errno=True)
    abi = libc.syscall(444, 0, 0, 1)
    if abi < 6:
        raise RuntimeError('当前内核不能隔离模型代码的文件写入、网络与外部信号。')

    class Ruleset(ctypes.Structure):
        _fields_ = [('handled_access_fs',ctypes.c_uint64), ('handled_access_net',ctypes.c_uint64),
                    ('scoped',ctypes.c_uint64)]

    class PathRule(ctypes.Structure):
        _pack_ = 1
        _fields_ = [('allowed_access',ctypes.c_uint64), ('parent_fd',ctypes.c_int32)]

    handled = (1<<16)-1
    rule = Ruleset(handled, 3, 3)
    descriptor = libc.syscall(444, ctypes.byref(rule), ctypes.sizeof(rule), 0)
    if descriptor < 0:raise OSError(ctypes.get_errno(), 'Cannot create model-code workspace rules')
    read = (1<<0)|(1<<2)|(1<<3)
    allowed = [(Path(workspace).resolve(), handled)]
    for entry in [*read_paths, sys.prefix, sys.base_prefix, '/usr', '/lib', '/lib64', '/bin', '/sbin',
                  '/etc/fonts', '/etc/ld.so.cache', '/etc/ssl/certs', '/proc/cpuinfo', '/proc/meminfo',
                  '/proc/self', '/sys/devices/system/cpu', '/sys/devices/system/node']:
        path=Path(entry)
        if path.exists():allowed.append((path.resolve(),read))
    for entry in ['/dev/null','/dev/urandom','/dev/random']:
        path=Path(entry)
        if path.exists():allowed.append((path,(1<<1)|(1<<2)))
    try:
        for path, access in allowed:
            if path.is_file() or not path.is_dir():access &= ~((1<<3)|(1<<4)|(1<<5)|(1<<6)|(1<<7)|(1<<8)|(1<<9)|(1<<10)|(1<<11)|(1<<12)|(1<<13))
            fd=os.open(path,os.O_PATH|os.O_CLOEXEC)
            try:
                entry=PathRule(access,fd)
                if libc.syscall(445,descriptor,1,ctypes.byref(entry),0)<0:
                    raise OSError(ctypes.get_errno(),'Cannot add model-code path rule: '+str(path))
            finally:os.close(fd)
        if libc.prctl(38,1,0,0,0)<0 or libc.syscall(446,descriptor,0)<0:
            raise OSError(ctypes.get_errno(),'Cannot enforce model-code workspace rules')
    finally:os.close(descriptor)


def child_workspace_restriction(workspace, read_paths=()):
    def apply():
        restrict_to_workspace(workspace, read_paths)
    return apply


def main():
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument('--workspace',required=True)
    parser.add_argument('--read-path',action='append',default=[])
    parser.add_argument('command',nargs=argparse.REMAINDER)
    args=parser.parse_args()
    command=args.command[1:] if args.command[:1]==['--'] else args.command
    if not command:raise ValueError('Missing model-code command')
    import re
    joined = ' '.join(command)
    for relative in re.findall(r'[A-Za-z0-9_./-]+[.]py', joined):
        program = (Path(args.workspace)/relative).resolve()
        if not program.is_relative_to(Path(args.workspace).resolve()) or not program.is_file():
            continue
        source = program.read_text(errors='replace')
        if 'ImageDraw' in source and re.search(r'def\s+(?:create|generate|render)_slide',source):
            raise ValueError('PIL整页位图生成不符合正式可编辑PPT要求。请由DeepPresenter修订真实HTML/CSS与素材路径，并通过inspect_slide；1280×720为官方HTML画布，1920×1080是最终实际PPTX渲染图。')
    from .runtime_fonts import configure_pillow_fonts
    configure_pillow_fonts(os.environ,args.workspace)
    restrict_to_workspace(args.workspace,args.read_path)
    os.chdir(args.workspace)
    os.execvpe(command[0],command,os.environ)


if __name__ == '__main__':main()
