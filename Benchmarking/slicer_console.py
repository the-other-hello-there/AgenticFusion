"""Capture a GUI-subsystem slicer's CONOUT$ on its inherited hidden console.

Launched only inside the benchmark's owned Job/private desktop. The proxy keeps
that console alive after the slicer exits; no console is attached to the user's
desktop and no foreground/input/clipboard API is used.
"""
import ctypes
from ctypes import wintypes as w
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time


class Coord(ctypes.Structure):
    _fields_=[('x',w.SHORT),('y',w.SHORT)]


class Rect(ctypes.Structure):
    _fields_=[('left',w.SHORT),('top',w.SHORT),('right',w.SHORT),('bottom',w.SHORT)]


class BufferInfo(ctypes.Structure):
    _fields_=[('size',Coord),('cursor',Coord),('attributes',w.WORD),('window',Rect),('maximum',Coord)]


def main():
    if os.name!='nt' or len(sys.argv)<2:raise RuntimeError('Native Windows console proxy requires an explicit slicer command.')
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    kernel.CreateFileW.argtypes=[w.LPCWSTR,w.DWORD,w.DWORD,ctypes.c_void_p,w.DWORD,w.DWORD,w.HANDLE]
    kernel.CreateFileW.restype=w.HANDLE
    kernel.SetConsoleScreenBufferSize.argtypes=[w.HANDLE,Coord]
    kernel.GetConsoleScreenBufferInfo.argtypes=[w.HANDLE,ctypes.POINTER(BufferInfo)]
    kernel.ReadConsoleOutputCharacterW.argtypes=[w.HANDLE,w.LPWSTR,w.DWORD,Coord,ctypes.POINTER(w.DWORD)]
    kernel.CloseHandle.argtypes=[w.HANDLE]
    console=kernel.CreateFileW('CONOUT$',0xC0000000,3,None,3,0,None)
    if console in (None,ctypes.c_void_p(-1).value):raise ctypes.WinError(ctypes.get_last_error())
    try:
        if not kernel.SetConsoleScreenBufferSize(console,Coord(240,20000)):
            raise ctypes.WinError(ctypes.get_last_error())
        capture=Path(os.environ['AF_SLICER_CAPTURE_DIR']);capture.mkdir(parents=True,exist_ok=False)
        with (capture/'stdout.txt').open('wb') as out,(capture/'stderr.txt').open('wb') as err,\
             (capture/'stdout.txt').open('rb') as out_read,(capture/'stderr.txt').open('rb') as err_read:
            # Inherit this private console and the enclosing Job. A slicer's
            # AttachConsole/freopen(CONOUT$) now targets only this hidden buffer.
            process=subprocess.Popen(sys.argv[1:],stdin=subprocess.DEVNULL,stdout=out,stderr=err)
            offset=0;total=0
            with (capture/'console.txt').open('wb') as console_log:
                while True:
                    finished=process.poll() is not None
                    for source,target in ((out_read,sys.stdout.buffer),(err_read,sys.stderr.buffer)):
                        payload=source.read(1_000_000);total+=len(payload);target.write(payload);target.flush()
                    info=BufferInfo()
                    if not kernel.GetConsoleScreenBufferInfo(console,ctypes.byref(info)):
                        raise ctypes.WinError(ctypes.get_last_error())
                    size=info.size.x*info.cursor.y+info.cursor.x
                    if info.cursor.y>=info.size.y-1 or total>8_000_000:
                        raise RuntimeError('Slicer output exceeded its capture bound.')
                    if size<offset:offset=info.size.x*info.cursor.y
                    if size>offset:
                        count=size-offset;buffer=ctypes.create_unicode_buffer(count+1);read=w.DWORD()
                        if not kernel.ReadConsoleOutputCharacterW(console,buffer,count,Coord(offset%info.size.x,offset//info.size.x),ctypes.byref(read)):
                            raise ctypes.WinError(ctypes.get_last_error())
                        contents=buffer[:read.value];parts=[];index=0
                        while index<len(contents):
                            width=min(info.size.x-((offset+index)%info.size.x),len(contents)-index)
                            fragment=contents[index:index+width];index+=width
                            complete=(offset+index)%info.size.x==0
                            parts.append(fragment.rstrip()+'\n' if complete else fragment)
                        payload=''.join(parts).encode('utf-8');total+=len(payload)
                        console_log.write(payload);console_log.flush();sys.stdout.buffer.write(payload);sys.stdout.buffer.flush()
                        offset=size
                    if finished:return process.returncode
                    time.sleep(.1)
    finally:kernel.CloseHandle(console)


if __name__=='__main__':raise SystemExit(main())
