"""Bounded trusted Linux worker transport. No shell or arbitrary task argv."""
from __future__ import annotations
import math
import os
from pathlib import Path
import resource
import selectors
import signal
import subprocess
import time

from .contracts import JobError

def run(argv,base,limits,*,scratch_mib=0):
    seconds=limits["seconds"]
    def restricted():
        os.umask(0o077)
        n=limits["memory_mib"]<<20
        resource.setrlimit(resource.RLIMIT_AS,(n,n))
        n=max(limits["artifact_mib"],scratch_mib)<<20
        resource.setrlimit(resource.RLIMIT_FSIZE,(n,n))
        n=math.ceil(seconds)+2
        resource.setrlimit(resource.RLIMIT_CPU,(n,n))
        resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    env={"HOME":str(base),"TMPDIR":str(base),"PATH":"/usr/bin:/bin","LC_ALL":"C.UTF-8",
         "QT_QPA_PLATFORM":"offscreen","OMP_NUM_THREADS":"2","OPENBLAS_NUM_THREADS":"1",
         "PYTHONNOUSERSITE":"1","PYTHONDONTWRITEBYTECODE":"1"}
    start=time.monotonic()
    try:
        p=subprocess.Popen([*map(str,argv)],cwd=base,env=env,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT,start_new_session=True,preexec_fn=restricted)
    except (OSError,subprocess.SubprocessError):
        raise JobError("blocked","WORKER_LAUNCH") from None
    captured=bytearray()
    assert p.stdout is not None
    end=start+seconds
    timed=False
    try:
        with selectors.DefaultSelector() as loop:
            loop.register(p.stdout,selectors.EVENT_READ)
            while time.monotonic()<end:
                if not loop.get_map() and os.waitid(os.P_PID,p.pid,os.WEXITED|os.WNOHANG|os.WNOWAIT):
                    break
                for key,_ in loop.select(min(.025,max(0,end-time.monotonic()))):
                    data=os.read(key.fd,4096)
                    if not data:
                        loop.unregister(key.fileobj)
                    elif len(captured)<32768:
                        captured.extend(data[:32768-len(captured)])
            else:
                timed=True
    finally:
        try:
            os.killpg(p.pid,signal.SIGKILL)
        except ProcessLookupError:
            pass
        finally:
            p.stdout.close()
            _,status,usage=os.wait4(p.pid,0)
            p.returncode=os.waitstatus_to_exitcode(status)
    output=captured.decode("utf8","replace").replace(str(base),"<job>")
    return {"exit":p.returncode,"timed_out":timed,"seconds":round(time.monotonic()-start,4),
            "peak_rss_kib":usage.ru_maxrss,"log":output,"log_at_limit":len(captured)==32768}
