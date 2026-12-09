"""Run and clean up subprocess trees used by local evaluation tools."""
from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from time import monotonic


class _WindowsJob:
    """An unnamed, non-breakaway Job Object; only constructed on Windows."""

    def __init__(self):
        import ctypes
        from ctypes import wintypes

        class BasicLimits(ctypes.Structure):
            _fields_ = [("process_time", ctypes.c_longlong), ("job_time", ctypes.c_longlong),
                        ("flags", wintypes.DWORD), ("min_working_set", ctypes.c_size_t),
                        ("max_working_set", ctypes.c_size_t), ("active_limit", wintypes.DWORD),
                        ("affinity", ctypes.c_size_t), ("priority", wintypes.DWORD),
                        ("scheduling", wintypes.DWORD)]

        class ExtendedLimits(ctypes.Structure):
            _fields_ = [("basic", BasicLimits), ("io_counters", ctypes.c_ulonglong * 6),
                        ("process_memory", ctypes.c_size_t), ("job_memory", ctypes.c_size_t),
                        ("peak_process_memory", ctypes.c_size_t), ("peak_job_memory", ctypes.c_size_t)]

        class Accounting(ctypes.Structure):
            _fields_ = [("times", ctypes.c_longlong * 4), ("page_faults", wintypes.DWORD),
                        ("total", wintypes.DWORD), ("active", wintypes.DWORD),
                        ("terminated", wintypes.DWORD)]

        api = ctypes.WinDLL("kernel32", use_last_error=True)
        declarations = {
            "CreateJobObjectW": ([ctypes.c_void_p, wintypes.LPCWSTR], wintypes.HANDLE),
            "SetInformationJobObject": ([wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD], wintypes.BOOL),
            "QueryInformationJobObject": ([wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p,
                                           wintypes.DWORD, ctypes.c_void_p], wintypes.BOOL),
            "AssignProcessToJobObject": ([wintypes.HANDLE, wintypes.HANDLE], wintypes.BOOL),
            "TerminateJobObject": ([wintypes.HANDLE, wintypes.UINT], wintypes.BOOL),
            "OpenProcess": ([wintypes.DWORD, wintypes.BOOL, wintypes.DWORD], wintypes.HANDLE),
            "CloseHandle": ([wintypes.HANDLE], wintypes.BOOL),
        }
        for name, (arguments, result) in declarations.items():
            function = getattr(api, name)
            function.argtypes, function.restype = arguments, result
        self.ctypes, self.api, self.Accounting = ctypes, api, Accounting
        self.handle = api.CreateJobObjectW(None, None)
        if not self.handle:
            raise ctypes.WinError(ctypes.get_last_error())
        limits = ExtendedLimits()
        limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE; no breakaway flags.
        if not api.SetInformationJobObject(self.handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
            error = ctypes.WinError(ctypes.get_last_error())
            self.close()
            raise error

    def assign(self, pid: int) -> None:
        process = self.api.OpenProcess(0x0101, False, pid)  # PROCESS_SET_QUOTA | PROCESS_TERMINATE
        if not process:
            raise self.ctypes.WinError(self.ctypes.get_last_error())
        try:
            if not self.api.AssignProcessToJobObject(self.handle, process):
                raise self.ctypes.WinError(self.ctypes.get_last_error())
        finally:
            self.api.CloseHandle(process)

    def terminate(self) -> None:
        if not self.api.TerminateJobObject(self.handle, 1):
            raise self.ctypes.WinError(self.ctypes.get_last_error())
        deadline = time.monotonic() + 10
        while True:
            accounting = self.Accounting()
            if not self.api.QueryInformationJobObject(self.handle, 1, self.ctypes.byref(accounting),
                                                     self.ctypes.sizeof(accounting), None):
                raise self.ctypes.WinError(self.ctypes.get_last_error())
            if accounting.active == 0:
                return
            if time.monotonic() >= deadline:
                raise RuntimeError("Could not confirm termination of the Windows job")
            time.sleep(.01)

    def close(self) -> None:
        if self.handle:
            self.api.CloseHandle(self.handle)
            self.handle = None


# The wrapper cannot launch the actual CLI until its stdin payload arrives, after
# assignment to the job. This closes the spawn-before-assignment race without
# undocumented thread APIs. The CLI inherits stdout/stderr unchanged.
_WINDOWS_TURN_WRAPPER = (
    "import json,subprocess,sys; p=json.loads(sys.stdin.buffer.read()); "
    "c=subprocess.Popen(p['cmd'],stdin=subprocess.PIPE,creationflags=subprocess.CREATE_NO_WINDOW); "
    "c.communicate(p['prompt'].encode('utf-8')); sys.exit(c.returncode)"
)


def _posix_group_running(pgid: int) -> bool:
    try:
        os.killpg(pgid, 0)
    except ProcessLookupError:
        return False
    if sys.platform.startswith("linux") and Path("/proc").is_dir():
        # Dead grandchildren can remain zombies until their new parent reaps them.
        # They cannot execute or mutate files and must not prevent cleanup forever.
        for path in Path("/proc").glob("[0-9]*/stat"):
            try:
                fields = path.read_text().rsplit(")", 1)[1].split()
                if int(fields[2]) == pgid and fields[0] not in {"Z", "X"}:
                    return True
            except (OSError, ValueError, IndexError):
                continue
        return False
    return True


def _terminate_turn_tree(proc: subprocess.Popen, job: _WindowsJob | None) -> None:
    if job is not None:
        job.terminate()
        proc.wait(timeout=10)
        return
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    proc.wait(timeout=10)
    deadline = time.monotonic() + 10
    while _posix_group_running(proc.pid):
        if time.monotonic() >= deadline:
            raise RuntimeError("Could not confirm termination of the CLI process group")
        time.sleep(.01)


def run_turn(cmd: list[str], prompt: str, env: dict, cwd: Path, timeout: int) -> tuple[int, str, str]:
    """Run a command with UTF-8 input and reap its owned descendants before returning."""
    job = _WindowsJob() if os.name == "nt" else None
    proc = None
    timed_out = False
    try:
        command = [sys.executable, "-c", _WINDOWS_TURN_WRAPPER] if job is not None else cmd
        payload = (json.dumps({"cmd": cmd, "prompt": prompt}).encode("utf-8")
                   if job is not None else prompt.encode("utf-8"))
        proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, env=env, cwd=str(cwd),
                                start_new_session=job is None,
                                creationflags=subprocess.CREATE_NO_WINDOW if job is not None else 0)
        if job is not None:
            job.assign(proc.pid)
        deadline = monotonic() + timeout
        while True:
            try:
                out, err = proc.communicate(payload, timeout=max(0, min(.1, deadline - monotonic())))
                break
            except subprocess.TimeoutExpired:
                # communicate() may still await inherited output pipes after the
                # CLI has exited. Preserve its real status and stop leftover tools.
                payload = None
                if proc.poll() is not None:
                    _terminate_turn_tree(proc, job)
                    out, err = proc.communicate(timeout=10)
                    break
                if monotonic() >= deadline:
                    timed_out = True
                    _terminate_turn_tree(proc, job)
                    out, err = proc.communicate(timeout=10)
                    break
        returncode = -1 if timed_out else proc.returncode
    finally:
        try:
            if proc is not None:
                if job is not None and proc.poll() is None:
                    # Also covers assignment failure: the wrapper still has no payload.
                    proc.kill()
                _terminate_turn_tree(proc, job)
                for pipe in (proc.stdin, proc.stdout, proc.stderr):
                    if pipe is not None:
                        pipe.close()
        finally:
            if job is not None:
                job.close()
    stderr = err.decode("utf-8", "replace")
    if timed_out:
        stderr += f"\n[timeout after {timeout}s; process tree terminated]"
    return returncode, out.decode("utf-8", "replace"), stderr
