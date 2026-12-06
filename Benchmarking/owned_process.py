"""Own exactly the launched Windows CLI tree, including npm command shims.

The child starts suspended, joins a kill-on-close Job, then resumes. It cannot
spawn an escaping helper before assignment. Existing Fusion is never in this Job.
Win32 contracts: https://learn.microsoft.com/windows/win32/procthread/job-objects
https://learn.microsoft.com/windows/win32/toolhelp/traversing-the-thread-list
"""
import os
import subprocess
import sys
import time
import uuid


class DesktopProcess(subprocess.Popen):
    """Popen pipes/wait semantics with a real Win32 desktop assignment.

    CPython's Windows STARTUPINFO wrapper omits lpDesktop. Use CreateProcessW
    with STARTUPINFOEX and a restricted inherited-handle list, rather than an
    ignored Python attribute or a shell wrapper. Only used on Windows.
    """
    def _execute_child(self, args, executable, preexec_fn, close_fds, pass_fds,
                       cwd, env, startupinfo, creationflags, shell,
                       p2cread, p2cwrite, c2pread, c2pwrite, errread, errwrite, *unused):
        import ctypes as c
        from ctypes import wintypes as w
        if shell or preexec_fn or pass_fds:
            raise ValueError('Owned desktop processes require direct argv and standard pipes.')
        class Startup(c.Structure):
            _fields_=[('cb',w.DWORD),('reserved',w.LPWSTR),('desktop',w.LPWSTR),('title',w.LPWSTR),
                *[(name,w.DWORD) for name in ('x','y','width','height','chars_x','chars_y','fill','flags')],
                ('show',w.WORD),('reserved_count',w.WORD),('reserved_bytes',c.c_void_p),
                ('stdin',w.HANDLE),('stdout',w.HANDLE),('stderr',w.HANDLE)]
        class Extended(c.Structure):
            _fields_=[('startup',Startup),('attributes',c.c_void_p)]
        class Process(c.Structure):
            _fields_=[('process',w.HANDLE),('thread',w.HANDLE),('pid',w.DWORD),('tid',w.DWORD)]
        k=c.WinDLL('kernel32',use_last_error=True)
        k.InitializeProcThreadAttributeList.argtypes=[c.c_void_p,w.DWORD,w.DWORD,c.POINTER(c.c_size_t)]
        k.UpdateProcThreadAttribute.argtypes=[c.c_void_p,w.DWORD,c.c_size_t,c.c_void_p,c.c_size_t,c.c_void_p,c.c_void_p]
        k.DeleteProcThreadAttributeList.argtypes=[c.c_void_p]
        k.CreateProcessW.argtypes=[w.LPCWSTR,w.LPWSTR,c.c_void_p,c.c_void_p,w.BOOL,w.DWORD,
                                  c.c_void_p,w.LPCWSTR,c.POINTER(Extended),c.POINTER(Process)]
        k.CreateProcessW.restype=w.BOOL
        k.CloseHandle.argtypes=[w.HANDLE]
        info=Extended();info.startup.cb=c.sizeof(info)
        info.startup.desktop=startupinfo.lpDesktop
        info.startup.flags=startupinfo.dwFlags
        info.startup.show=startupinfo.wShowWindow
        handles=[int(handle) for handle in (p2cread,c2pwrite,errwrite) if handle not in (None,-1)]
        if len(handles)==3:
            info.startup.flags |= subprocess.STARTF_USESTDHANDLES
            info.startup.stdin,info.startup.stdout,info.startup.stderr=map(int,(p2cread,c2pwrite,errwrite))
        size=c.c_size_t()
        attributes=None
        try:
            if handles:
                k.InitializeProcThreadAttributeList(None,1,0,c.byref(size))
                attributes=c.create_string_buffer(size.value)
                if not k.InitializeProcThreadAttributeList(attributes,1,0,c.byref(size)):
                    raise c.WinError(c.get_last_error())
                info.attributes=c.cast(attributes,c.c_void_p)
                inherited=(w.HANDLE*len(set(handles)))(*sorted(set(handles)))
                if not k.UpdateProcThreadAttribute(info.attributes,0,0x20002,inherited,c.sizeof(inherited),None,None):
                    raise c.WinError(c.get_last_error())
            command=c.create_unicode_buffer(subprocess.list2cmdline(args) if not isinstance(args,str) else args)
            environment=None if env is None else c.create_unicode_buffer('\0'.join(
                key+'='+value for key,value in sorted(env.items(),key=lambda item:item[0].upper()))+'\0\0')
            process=Process()
            sys.audit('subprocess.Popen',executable,args,cwd,env)
            if not k.CreateProcessW(executable,command,None,None,bool(handles),creationflags|0x400|0x80000,
                                    environment,os.fspath(cwd) if cwd is not None else None,c.byref(info),c.byref(process)):
                raise c.WinError(c.get_last_error())
            self._child_created=True
            self._handle=subprocess.Handle(process.process)
            self.pid=process.pid
            k.CloseHandle(process.thread)
        finally:
            if info.attributes:k.DeleteProcThreadAttributeList(info.attributes)
            self._close_pipe_fds(p2cread,p2cwrite,c2pread,c2pwrite,errread,errwrite)


class OwnedProcess:
    def __init__(self):
        self.process = None
        self.job = None
        self.desktop = None
        if os.name == 'nt':
            self._initialize_windows()

    def _initialize_windows(self):
        import ctypes
        from ctypes import wintypes as w
        self.ctypes = ctypes
        class Limits(ctypes.Structure):
            _fields_ = [('process_time',ctypes.c_longlong),('job_time',ctypes.c_longlong),('flags',w.DWORD),
                ('min_working',ctypes.c_size_t),('max_working',ctypes.c_size_t),('active_limit',w.DWORD),
                ('affinity',ctypes.c_size_t),('priority',w.DWORD),('scheduling',w.DWORD)]
        class IO(ctypes.Structure):
            _fields_ = [(name,ctypes.c_ulonglong) for name in ('read_ops','write_ops','other_ops','read_bytes','write_bytes','other_bytes')]
        class Extended(ctypes.Structure):
            _fields_ = [('limits',Limits),('io',IO),('process_memory',ctypes.c_size_t),('job_memory',ctypes.c_size_t),
                       ('peak_process',ctypes.c_size_t),('peak_job',ctypes.c_size_t)]
        class ThreadEntry(ctypes.Structure):
            _fields_ = [('size',w.DWORD),('usage',w.DWORD),('id',w.DWORD),('owner',w.DWORD),
                       ('base_priority',w.LONG),('delta_priority',w.LONG),('flags',w.DWORD)]
        self.ThreadEntry = ThreadEntry
        class Accounting(ctypes.Structure):
            _fields_=[(name,ctypes.c_longlong) for name in ('user','kernel','period_user','period_kernel')]+[
                ('faults',w.DWORD),('total',w.DWORD),('active',w.DWORD),('terminated',w.DWORD)]
        self.Accounting = Accounting
        k = ctypes.WinDLL('kernel32',use_last_error=True)
        signatures = {
            'CreateJobObjectW':([ctypes.c_void_p,w.LPCWSTR],w.HANDLE),
            'SetInformationJobObject':([w.HANDLE,ctypes.c_int,ctypes.c_void_p,w.DWORD],w.BOOL),
            'QueryInformationJobObject':([w.HANDLE,ctypes.c_int,ctypes.c_void_p,w.DWORD,ctypes.c_void_p],w.BOOL),
            'AssignProcessToJobObject':([w.HANDLE,w.HANDLE],w.BOOL),
            'CreateToolhelp32Snapshot':([w.DWORD,w.DWORD],w.HANDLE),
            'Thread32First':([w.HANDLE,ctypes.POINTER(ThreadEntry)],w.BOOL),
            'Thread32Next':([w.HANDLE,ctypes.POINTER(ThreadEntry)],w.BOOL),
            'OpenThread':([w.DWORD,w.BOOL,w.DWORD],w.HANDLE),
            'ResumeThread':([w.HANDLE],w.DWORD),
            'CloseHandle':([w.HANDLE],w.BOOL)}
        for name,(arguments,result) in signatures.items():
            function=getattr(k,name);function.argtypes=arguments;function.restype=result
        self.kernel = k
        u = ctypes.WinDLL('user32', use_last_error=True)
        u.CreateDesktopW.argtypes = [w.LPCWSTR, w.LPCWSTR, ctypes.c_void_p, w.DWORD, w.DWORD, ctypes.c_void_p]
        u.CreateDesktopW.restype = w.HANDLE
        u.CloseDesktop.argtypes = [w.HANDLE]
        u.CloseDesktop.restype = w.BOOL
        self.user = u
        self.job = k.CreateJobObjectW(None,None)
        if not self.job:
            raise ctypes.WinError(ctypes.get_last_error())
        limits = Extended(); limits.limits.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not k.SetInformationJobObject(self.job,9,ctypes.byref(limits),ctypes.sizeof(limits)):
            error=ctypes.get_last_error();self.close();raise ctypes.WinError(error)
        # Keep this Job free of UI restrictions: native Windows sandboxes need
        # nested child Jobs, which Windows cannot nest below a UI-restricted Job.
        # The private desktop contains windows; Fusion remains outside this Job.
        self.desktop_name = 'AgenticFusionBenchmark-' + uuid.uuid4().hex
        # Restricted Windows tokens retain the logon SID. Explicitly grant that
        # SID on this new private object, as native Windows sandboxes do; a
        # default user-only desktop ACL can deadlock USER32 initialization.
        adv = ctypes.WinDLL('advapi32',use_last_error=True)
        class Group(ctypes.Structure):
            _fields_=[('sid',ctypes.c_void_p),('attributes',w.DWORD)]
        class Groups(ctypes.Structure):
            _fields_=[('count',w.DWORD),('groups',Group*1)]
        class Security(ctypes.Structure):
            _fields_=[('size',w.DWORD),('descriptor',ctypes.c_void_p),('inherit',w.BOOL)]
        adv.OpenProcessToken.argtypes=[w.HANDLE,w.DWORD,ctypes.POINTER(w.HANDLE)]
        adv.GetTokenInformation.argtypes=[w.HANDLE,ctypes.c_int,ctypes.c_void_p,w.DWORD,ctypes.POINTER(w.DWORD)]
        adv.ConvertSidToStringSidW.argtypes=[ctypes.c_void_p,ctypes.POINTER(w.LPWSTR)]
        adv.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes=[w.LPCWSTR,w.DWORD,ctypes.POINTER(ctypes.c_void_p),ctypes.c_void_p]
        k.GetCurrentProcess.restype=w.HANDLE
        k.LocalFree.argtypes=[ctypes.c_void_p]
        token=w.HANDLE();descriptor=ctypes.c_void_p()
        try:
            if not adv.OpenProcessToken(k.GetCurrentProcess(),8,ctypes.byref(token)):
                raise ctypes.WinError(ctypes.get_last_error())
            size=w.DWORD();adv.GetTokenInformation(token,2,None,0,ctypes.byref(size))
            data=ctypes.create_string_buffer(size.value)
            if not adv.GetTokenInformation(token,2,data,size,ctypes.byref(size)):
                raise ctypes.WinError(ctypes.get_last_error())
            entries=ctypes.cast(ctypes.addressof(data)+Groups.groups.offset,ctypes.POINTER(Group))
            count=ctypes.cast(data,ctypes.POINTER(w.DWORD)).contents.value
            sid_text=w.LPWSTR()
            for index in range(count):
                if entries[index].attributes & 0xc0000000 == 0xc0000000:
                    if not adv.ConvertSidToStringSidW(entries[index].sid,ctypes.byref(sid_text)):
                        raise ctypes.WinError(ctypes.get_last_error())
                    break
            if not sid_text:raise OSError('No Windows logon SID for a compatible private desktop.')
            try:
                sddl='D:(A;;GA;;;SY)(A;;GA;;;'+sid_text.value+')'
                if not adv.ConvertStringSecurityDescriptorToSecurityDescriptorW(sddl,1,ctypes.byref(descriptor),None):
                    raise ctypes.WinError(ctypes.get_last_error())
            finally:k.LocalFree(ctypes.cast(sid_text,ctypes.c_void_p))
            security=Security(ctypes.sizeof(Security),descriptor,False)
            self.desktop = u.CreateDesktopW(self.desktop_name,None,None,0,0x01ff,ctypes.byref(security))
        except Exception:
            self.close();raise
        finally:
            if token:k.CloseHandle(token)
            if descriptor:k.LocalFree(descriptor)
        if not self.desktop:
            error=ctypes.get_last_error();self.close();raise ctypes.WinError(error)

    def _resume(self):
        c,k=self.ctypes,self.kernel
        if not k.AssignProcessToJobObject(self.job,int(self.process._handle)):
            raise c.WinError(c.get_last_error())
        snapshot=k.CreateToolhelp32Snapshot(4,0)  # TH32CS_SNAPTHREAD
        if snapshot in (None,c.c_void_p(-1).value):
            raise c.WinError(c.get_last_error())
        try:
            entry=self.ThreadEntry();entry.size=c.sizeof(entry)
            found=k.Thread32First(snapshot,c.byref(entry))
            while found:
                if entry.owner==self.process.pid:
                    thread=k.OpenThread(2,False,entry.id)  # THREAD_SUSPEND_RESUME
                    if not thread:
                        raise c.WinError(c.get_last_error())
                    try:
                        previous=k.ResumeThread(thread)
                        if previous!=1:
                            raise OSError('Owned primary thread did not resume from its initial suspended state.')
                        return
                    finally:k.CloseHandle(thread)
                found=k.Thread32Next(snapshot,c.byref(entry))
            raise OSError('The owned suspended CLI thread could not be identified.')
        finally:k.CloseHandle(snapshot)

    def start(self, command, **kwargs):
        if self.job:
            # A hidden console on the private desktop lets native Windows
            # sandbox children inherit a usable console. CREATE_NO_WINDOW can
            # strand their console-host startup on recent native CLIs.
            kwargs['creationflags']=(kwargs.get('creationflags',0) & ~subprocess.CREATE_NO_WINDOW) | 4 | subprocess.CREATE_NEW_CONSOLE
            startup = kwargs.get('startupinfo') or subprocess.STARTUPINFO()
            startup.lpDesktop = 'WinSta0\\' + self.desktop_name
            startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            startup.wShowWindow = 0
            kwargs['startupinfo'] = startup
        try:
            self.process=(DesktopProcess if self.job else subprocess.Popen)(command,**kwargs)
            if self.job:
                self._resume()
            return self.process
        except Exception:
            self.close()
            if self.process:
                self.process.wait(timeout=5)
            raise

    def close(self):
        if self.job:
            self.kernel.CloseHandle(self.job)
            self.job=None
        if self.process and self.process.poll() is None:
            self.process.terminate()
        if self.desktop:
            self.user.CloseDesktop(self.desktop)
            self.desktop = None

    def wait_for_children(self, timeout=1):
        if not self.job:
            return True
        deadline=time.monotonic()+timeout
        while True:
            info=self.Accounting()
            if not self.kernel.QueryInformationJobObject(self.job,1,self.ctypes.byref(info),self.ctypes.sizeof(info),None):
                raise self.ctypes.WinError(self.ctypes.get_last_error())
            if info.active==0:
                return True
            if time.monotonic()>=deadline:
                return False
            time.sleep(.02)
