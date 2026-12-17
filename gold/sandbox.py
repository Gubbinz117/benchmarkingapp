"""Lock the current process down before it runs someone's notebook code.

Uses two kernel features that need no special rights, and can't be undone afterwards:
- Landlock: no file can be opened except the given folders, and those only for reading
- seccomp: no network, new processes, signals or changes to files

Raises SandboxError if the kernel can't do this, so code never runs unprotected.
Only the standard library is used, because this runs before anything else loads.
"""

import ctypes
import os
import platform
import resource
import struct
from errno import ENOSYS, EPERM

ALLOW, ERRNO, KILL = 0x7FFF0000, 0x00050000, 0x80000000
AUDIT_ARCH_X86_64 = 0xC000003E
CLONE_THREAD = 0x00010000

# x86-64 system call numbers
CLONE, PRLIMIT64, CLONE3, FACCESSAT2 = 56, 302, 435, 439
# Everything added to Linux from this number on is refused, except the one above.
RECENT = 424
DENIED = (
    *(41, 42, 43, 44, 46, 49, 50, 53, 288, 307),  # sockets
    *(57, 58, 59, 322),  # fork, vfork, execve, execveat
    *(62, 129, 200, 234, 297),  # kill and other signals
    *(101, 310, 311, 312),  # ptrace, other processes' memory
    *(90, 91, 268, 92, 93, 94, 260),  # chmod, chown
    *(132, 235, 261, 280),  # file times
    *(188, 189, 190, 197, 198, 199),  # extended attributes
    *(29, 30, 31, 64, 65, 66, 68, 69, 70, 71, 220, 240, 241),  # shared memory and queues
    *(141, 142, 144, 203, 251, 314),  # priority and scheduling
    *(155, 161, 165, 166, 272, 308),  # mounts and namespaces
    *(248, 249, 250, 298, 303, 304, 321, 323),  # keys, perf, file handles, bpf, userfaultfd
)

EXECUTE, READ_FILE, READ_DIR = 1 << 0, 1 << 2, 1 << 3
CONNECT = 1 << 1


class SandboxError(Exception):
    pass


libc = ctypes.CDLL(None, use_errno=True)


def call(function, *args) -> int:
    result = function(*args)
    if result < 0:
        raise SandboxError(os.strerror(ctypes.get_errno()))
    return result


def restrict_files(readable: list[str], writable=(), ports=()) -> None:
    """Allow reading (and running) `readable`, anything in `writable`, and TCP to `ports`.

    With no `writable` and `ports`, which is how notebooks use it, nothing can be changed,
    run or connected to.
    """
    version = call(libc.syscall, 444, None, ctypes.c_size_t(0), 1)
    if version < 3:
        raise SandboxError("Landlock is too old")
    every_file_right = (1 << (16 if version >= 5 else 15)) - 1
    tcp = 0b11 if version >= 4 else 0
    run = EXECUTE if writable else 0
    if ports:
        if version < 4:
            raise SandboxError("Landlock is too old to limit the network")
        tcp = CONNECT
    sockets_and_signals = 0b11 if version >= 6 else 0
    attributes = struct.pack("QQQ", every_file_right, tcp, sockets_and_signals)
    size = 24 if version >= 6 else 16 if version >= 4 else 8
    ruleset = call(libc.syscall, 444, attributes, ctypes.c_size_t(size), 0)
    folder_rights = READ_FILE | READ_DIR | run
    allowed = [(path, folder_rights) for path in readable]
    allowed += [(path, every_file_right) for path in writable]
    for path, rights in allowed:
        if not os.path.exists(path):
            continue
        if not os.path.isdir(path):
            rights &= READ_FILE | run
        handle = os.open(path, os.O_PATH | os.O_CLOEXEC)
        call(libc.syscall, 445, ruleset, 1, struct.pack("=Qi", rights, handle), 0)
        os.close(handle)
    for port in ports:
        call(libc.syscall, 445, ruleset, 2, struct.pack("=QQ", CONNECT, port), 0)
    call(libc.syscall, 446, ruleset, 0)
    os.close(ruleset)


def restrict_calls() -> None:
    def load(offset):
        return (0x20, 0, 0, offset)

    def jump(test, value, if_true, if_false):
        return ({"=": 0x15, ">=": 0x35, "&": 0x45}[test], if_true, if_false, value)

    def give(answer):
        return (0x06, 0, 0, answer)

    refuse, missing = ERRNO | EPERM, ERRNO | ENOSYS
    program = [
        load(4),
        jump("=", AUDIT_ARCH_X86_64, 1, 0),
        give(KILL),
        load(0),
        # New threads are fine, new processes aren't.
        jump("=", CLONE, 0, 4),
        load(16),
        jump("&", CLONE_THREAD, 0, 1),
        give(ALLOW),
        give(refuse),
        # Limits can be read and lowered for this process, not for others.
        jump("=", PRLIMIT64, 0, 4),
        load(16),
        jump("=", 0, 0, 1),
        give(ALLOW),
        give(refuse),
        jump("=", FACCESSAT2, 0, 1),
        give(ALLOW),
        jump(">=", RECENT, 0, 1),  # also catches the old x32 calls
        give(missing),
    ]
    for number in DENIED:
        program += [jump("=", number, 0, 1), give(refuse)]
    program.append(give(ALLOW))

    code = ctypes.create_string_buffer(b"".join(struct.pack("HBBI", *line) for line in program))

    class Program(ctypes.Structure):
        _fields_ = [("length", ctypes.c_ushort), ("code", ctypes.c_void_p)]

    call(libc.prctl, 22, 2, ctypes.byref(Program(len(program), ctypes.addressof(code))), 0, 0)


def lock_down(readable: list[str], memory_mb: int, cpu_seconds: int) -> None:
    if platform.machine() != "x86_64":
        raise SandboxError(f"not available on {platform.machine()}")
    for limit, value in (
        (resource.RLIMIT_CORE, 0),
        (resource.RLIMIT_DATA, memory_mb * 1024 * 1024),
        (resource.RLIMIT_CPU, cpu_seconds),
        (resource.RLIMIT_FSIZE, 1024 * 1024),
        (resource.RLIMIT_NOFILE, 256),
    ):
        resource.setrlimit(limit, (value, value))
    call(libc.prctl, 1, 9, 0, 0, 0)  # die with the process that started this one
    call(libc.prctl, 38, 1, 0, 0, 0)  # never gain rights; needed for both steps below
    restrict_files(readable)
    restrict_calls()
