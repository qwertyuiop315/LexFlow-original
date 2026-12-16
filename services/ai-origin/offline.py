"""Linux process guard. Install restrictions before opening any material."""

import ctypes as c
import errno
import os
import resource
import sys

lib = c.CDLL("libseccomp.so.2")
lib.seccomp_init.restype = c.c_void_p
ctx = c.c_void_p(lib.seccomp_init(0x7FFF0000))
if not ctx:
    raise SystemExit(70)
for name in (b"socket", b"connect", b"sendto", b"sendmsg", b"io_uring_setup"):
    number = lib.seccomp_syscall_resolve_name(name)
    if number < 0 or lib.seccomp_rule_add(ctx, 0x50000 | errno.EPERM, number, 0):
        raise SystemExit(70)
if lib.seccomp_load(ctx):
    raise SystemExit(70)
resource.setrlimit(resource.RLIMIT_AS, (1024**3, 1024**3))
resource.setrlimit(resource.RLIMIT_CPU, (20, 20))
os.execve(sys.argv[1], sys.argv[1:], {"LANG": "C.UTF-8", "PATH": "/usr/bin:/bin"})
