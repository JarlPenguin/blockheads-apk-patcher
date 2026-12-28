// The Linux system calls 32-bit ARM code makes, done with this process's own 64-bit ones.
// Only what differs is converted: pointers, and the structs whose layout depends on the word size.
#include "rt.h"
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <linux/futex.h>
#include <net/if.h>
#include <poll.h>
#include <sched.h>
#include <signal.h>
#include <sys/epoll.h>
#include <sys/eventfd.h>
#include <sys/file.h>
#include <sys/inotify.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/prctl.h>
#include <sys/resource.h>
#include <sys/select.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/statfs.h>
#include <sys/syscall.h>
#include <sys/sysinfo.h>
#include <sys/time.h>
#include <sys/timerfd.h>
#include <sys/uio.h>
#include <sys/utsname.h>
#include <sys/wait.h>
#include <unistd.h>
#include <atomic>
#include <fstream>
#include <iterator>
#include <set>
#include <string>

typedef int32_t s32;
typedef int64_t s64;

const SysFile* sys_file(const char* p) {
    for (const SysFile* f = g_sys_files; f->path; f++) if (!strcmp(f->path, p)) return f;
    return nullptr;
}
static std::string path_of(u32 a) { return a ? G<char>(a) : ""; }

// ARM's open flags are arm64's; x86 (the emulator) numbers four of them differently.
static int open_flags(u32 f) {
    int o = (int)(f & ~(040000u | 0100000u | 0200000u | 0400000u));
    if (f & 040000) o |= O_DIRECTORY;
    if (f & 0100000) o |= O_NOFOLLOW;
    if (f & 0200000) o |= O_DIRECT;
    return o;
}
static u32 guest_open_flags(int f) {
    u32 o = (u32)f & ~(u32)(O_DIRECTORY | O_NOFOLLOW | O_DIRECT | O_LARGEFILE);
    if ((f & O_DIRECTORY) == O_DIRECTORY) o |= 040000;
    if (f & O_NOFOLLOW) o |= 0100000;
    if (f & O_DIRECT) o |= 0200000;
    return o | 0400000;
}

struct ts32 { s32 sec, nsec; };
static timespec* ts(u32 a, timespec* t) { if (!a) return nullptr; auto g = G<ts32>(a); *t = {g->sec, g->nsec}; return t; }
static void put_ts(u32 a, const timespec& t) { if (a) *G<ts32>(a) = {(s32)t.tv_sec, (s32)t.tv_nsec}; }

static void put_stat(u32 a, const struct stat& s) {
    uint8_t* p = G<uint8_t>(a);
    memset(p, 0, 104);
    auto w = [&](int o, u32 v) { memcpy(p + o, &v, 4); };
    auto q = [&](int o, u64 v) { memcpy(p + o, &v, 8); };
    q(0, s.st_dev), w(12, (u32)s.st_ino), w(16, s.st_mode), w(20, (u32)s.st_nlink), w(24, s.st_uid), w(28, s.st_gid);
    q(32, s.st_rdev), q(48, (u64)s.st_size), w(56, (u32)s.st_blksize), q(64, (u64)s.st_blocks);
    w(72, (u32)s.st_atim.tv_sec), w(76, (u32)s.st_atim.tv_nsec), w(80, (u32)s.st_mtim.tv_sec), w(84, (u32)s.st_mtim.tv_nsec);
    w(88, (u32)s.st_ctim.tv_sec), w(92, (u32)s.st_ctim.tv_nsec), q(96, s.st_ino);
}
static void put_statfs(u32 a, const struct statfs& s) {
    struct __attribute__((packed)) { u32 type, bsize; u64 blocks, bfree, bavail, files, ffree; s32 fsid[2]; u32 namelen, frsize, flags, spare[4]; } g = {};
    g.type = (u32)s.f_type, g.bsize = (u32)s.f_bsize, g.blocks = s.f_blocks, g.bfree = s.f_bfree, g.bavail = s.f_bavail;
    g.files = s.f_files, g.ffree = s.f_ffree, g.namelen = (u32)s.f_namelen, g.frsize = (u32)s.f_frsize, g.flags = (u32)s.f_flags;
    memcpy(&g.fsid, &s.f_fsid, 8);
    memcpy(G(a), &g, sizeof g);
}

struct iov32 { u32 base, len; };
static std::vector<iovec> iov(u32 a, u32 n) {
    std::vector<iovec> v(n > 1024 ? 0 : n);
    for (u32 i = 0; i < v.size(); i++) v[i] = {G(G<iov32>(a)[i].base), G<iov32>(a)[i].len};
    return v;
}
struct msg32 { u32 name; u32 namelen; u32 iov, iovlen, control, controllen; s32 flags; };
static s64 do_msg(int fd, u32 a, int flags, bool send) {
    msg32* g = G<msg32>(a);
    auto v = iov(g->iov, g->iovlen);
    msghdr m = {};
    m.msg_name = G(g->name), m.msg_namelen = g->namelen, m.msg_iov = v.data(), m.msg_iovlen = v.size();
    // control messages: same fields, with a 32-bit length and tighter alignment
    std::vector<char> ctl(g->controllen * 2 + 256);
    if (g->control && send) {
        m.msg_control = ctl.data(), m.msg_controllen = ctl.size();
        cmsghdr* h = CMSG_FIRSTHDR(&m);
        size_t used = 0;
        for (u32 o = 0; o + 12 <= g->controllen && h;) {
            u32* c = G<u32>(g->control + o);
            if (c[0] < 12 || o + c[0] > g->controllen) break;
            h->cmsg_len = CMSG_LEN(c[0] - 12), h->cmsg_level = (int)c[1], h->cmsg_type = (int)c[2];
            memcpy(CMSG_DATA(h), c + 3, c[0] - 12);
            used += CMSG_SPACE(c[0] - 12);
            o += (c[0] + 3) & ~3u;
            h = CMSG_NXTHDR(&m, h);
        }
        m.msg_controllen = used;
    } else if (g->control) m.msg_control = ctl.data(), m.msg_controllen = ctl.size();
    s64 r = send ? sendmsg(fd, &m, flags) : recvmsg(fd, &m, flags);
    if (r >= 0 && !send) {
        g->namelen = m.msg_namelen, g->flags = m.msg_flags;
        u32 o = 0;
        for (cmsghdr* h = g->control ? CMSG_FIRSTHDR(&m) : nullptr; h; h = CMSG_NXTHDR(&m, h)) {
            u32 n = (u32)(h->cmsg_len - CMSG_LEN(0));
            if (o + 12 + n > g->controllen) { g->flags |= MSG_CTRUNC; break; }
            u32* c = G<u32>(g->control + o);
            c[0] = 12 + n, c[1] = (u32)h->cmsg_level, c[2] = (u32)h->cmsg_type;
            memcpy(c + 3, CMSG_DATA(h), n);
            o += (12 + n + 3) & ~3u;
        }
        g->controllen = o;
    }
    return r;
}

static s64 do_futex(Cpu* c) {
    u32 a = c->r(0), op = c->r(1), val = c->r(2), t = c->r(3), a2 = c->r(4), v3 = c->r(5);
    if (!mem_mapped(a)) { errno = EFAULT; return -1; }
    int cmd = op & FUTEX_CMD_MASK;
    timespec h;
    const void* fourth = cmd == FUTEX_WAIT || cmd == FUTEX_WAIT_BITSET || cmd == FUTEX_LOCK_PI ? (void*)ts(t, &h) : (void*)(uintptr_t)t;
    return syscall(SYS_futex, G(a), op, val, fourth, G(a2), v3);
}

// Signals. The guest's handlers are remembered but only run for signals it sends itself.
struct act32 { u32 handler, flags, restorer, mask[2]; };
static act32 handlers[65];
static s64 raise_guest(Cpu* c, int sig) {
    if (sig < 0 || sig > 64) { errno = EINVAL; return -1; }
    if (!sig) return 0;
    u32 h = handlers[sig].handler;
    if (h == 1 || (!h && (sig == SIGCHLD || sig == SIGURG || sig == SIGWINCH || sig == SIGCONT || sig == SIGPIPE))) return 0;
    if (h) {
        u32 info = bmalloc(128), ctx = bmalloc(1024);
        memset(G(info), 0, 128), memset(G(ctx), 0, 1024);
        G<s32>(info)[0] = sig;
        c->call(h, {(u32)sig, info, ctx});
        bfree(info), bfree(ctx);
        return 0;
    }
    char b[48]; snprintf(b, sizeof b, "killed by its own signal %d", sig);
    guest_crash(c, b);
}

static s64 do_ioctl(int fd, u32 req, u32 a) {
    struct ifreq32 { char name[16]; char u[16]; };
    if (req == SIOCGIFCONF) {
        u32* g = G<u32>(a);
        ifconf f;
        std::vector<ifreq> v(g[0] / sizeof(ifreq32) + 1);
        f.ifc_len = (int)(v.size() * sizeof(ifreq)), f.ifc_req = v.data();
        if (ioctl(fd, req, &f) < 0) return -1;
        u32 n = std::min((u32)(f.ifc_len / sizeof(ifreq)), (u32)(g[0] / sizeof(ifreq32)));
        for (u32 i = 0; i < n && g[1]; i++) memcpy(G<ifreq32>(g[1]) + i, &v[i], sizeof(ifreq32));
        g[0] = n * sizeof(ifreq32);
        return 0;
    }
    if (req >= 0x8910 && req <= 0x8950) {
        ifreq f = {};
        memcpy(&f, G(a), sizeof(ifreq32));
        int r = ioctl(fd, req, &f);
        if (r >= 0) memcpy(G(a), &f, sizeof(ifreq32));
        return r;
    }
    if (((req >> 8) & 0xff) == 0x77) {  // ashmem: the size is a size_t in the request itself
        if ((req & 0xff) == 3) return ioctl(fd, _IOW(0x77, 3, size_t), (size_t)a);
        if ((req & 0xff) == 5) return ioctl(fd, _IOW(0x77, 5, unsigned long), (unsigned long)a);
    }
    return ioctl(fd, req, a && mem_mapped(a) ? G(a) : (void*)(uintptr_t)a);
}

// Newer Android's font list has line breaks around the names, which the game keeps (no font found: crash), and names
// one variable font dozens of times, which costs it seconds: trimmed, and "-" (no such file) for the repeats.
static std::string fonts_xml(const std::string& path) {
    std::ifstream in(path);
    std::string s((std::istreambuf_iterator<char>(in)), {}), out;
    std::set<std::string> seen;
    size_t at = 0;
    for (size_t tag; (tag = s.find("<font ", at)) != std::string::npos;) {
        size_t a = s.find('>', tag), b = a == std::string::npos ? a : s.find('<', a);
        if (b == std::string::npos) break;
        std::string name = s.substr(a + 1, b - a - 1);
        std::erase_if(name, [](char c) { return isspace((unsigned char)c); });
        out.append(s, at, a + 1 - at);
        out += !name.empty() && seen.insert(name).second ? name : "-";
        at = b;
    }
    return out.append(s, at);
}

// Files whose real contents would describe a 64-bit machine.
static int fake_file(const std::string& p) {
    std::string text;
    if (auto f = sys_file(p.c_str())) text.assign((const char*)f->data, (size_t)(f->end - f->data));
    else if (p == "/system/etc/fonts.xml") text = fonts_xml(p);
    else if (p == "/proc/cpuinfo") {
        long n = sysconf(_SC_NPROCESSORS_CONF);
        for (long i = 0; i < n; i++) text += "processor\t: " + std::to_string(i) + "\nmodel name\t: ARMv7 Processor rev 4 (v7l)\nBogoMIPS\t: 38.40\nFeatures\t: half thumb fastmult vfp edsp neon vfpv3 tls vfpv4\nCPU implementer\t: 0x41\nCPU architecture: 7\nCPU variant\t: 0x0\nCPU part\t: 0xd03\nCPU revision\t: 4\n\n";
        text += "Hardware\t: Generic\nRevision\t: 0000\nSerial\t\t: 0000000000000000\n";
    } else return -2;
    int fd = (int)syscall(SYS_memfd_create, "f", MFD_CLOEXEC);
    if (fd >= 0) { write(fd, text.data(), text.size()); lseek(fd, 0, SEEK_SET); }
    return fd;
}

static s64 do_select(Cpu* c, timespec* t) {
    int n = (int)c->r(0);
    fd_set s[3];
    fd_set* p[3];
    size_t bytes = (size_t)(std::min(std::max(n, 0), 1024) + 31) / 32 * 4;
    for (int i = 0; i < 3; i++) {
        u32 a = c->r(1 + i);
        FD_ZERO(&s[i]);
        if (a) memcpy(&s[i], G(a), bytes);
        p[i] = a ? &s[i] : nullptr;
    }
    int r = pselect(std::min(n, 1024), p[0], p[1], p[2], t, nullptr);
    if (r >= 0) for (int i = 0; i < 3; i++) if (c->r(1 + i)) memcpy(G(c->r(1 + i)), &s[i], bytes);
    return r;
}

static s64 do_epoll_wait(Cpu* c) {
    int n = std::min((int)c->r(2), 256);
    if (n <= 0) { errno = EINVAL; return -1; }
    std::vector<epoll_event> e((size_t)n);
    int r = epoll_wait((int)c->r(0), e.data(), n, (int)c->r(3));
    for (int i = 0; i < r; i++) { uint8_t* g = G<uint8_t>(c->r(1)) + i * 16; u32 ev = e[i].events; u64 d = e[i].data.u64; memcpy(g, &ev, 4); memcpy(g + 8, &d, 8); }
    return r;
}
static int do_epoll_ctl(Cpu* c) {
    epoll_event e = {};
    if (c->r(3)) { u32 ev; u64 d; memcpy(&ev, G<uint8_t>(c->r(3)), 4); memcpy(&d, G<uint8_t>(c->r(3)) + 8, 8); e.events = ev, e.data.u64 = d; }
    return epoll_ctl((int)c->r(0), (int)c->r(1), (int)c->r(2), c->r(3) ? &e : nullptr);
}

static s64 do_fcntl(int fd, int cmd, u32 a) {
    switch (cmd) {
    case F_GETFL: { int r = fcntl(fd, cmd); return r < 0 ? r : (s64)guest_open_flags(r); }
    case F_SETFL: return fcntl(fd, cmd, open_flags(a));
    case 5: case 6: case 7: {  // struct flock with 32-bit offsets
        struct { int16_t type, whence; s32 start, len, pid; }* g = G<std::remove_pointer_t<decltype(g)>>(a);
        struct flock f = {};
        f.l_type = g->type, f.l_whence = g->whence, f.l_start = g->start, f.l_len = g->len;
        int r = fcntl(fd, cmd == 5 ? F_GETLK : cmd == 6 ? F_SETLK : F_SETLKW, &f);
        if (!r && cmd == 5) g->type = f.l_type, g->whence = f.l_whence, g->start = (s32)f.l_start, g->len = (s32)f.l_len, g->pid = f.l_pid;
        return r;
    }
    case 12: case 13: case 14: {  // struct flock64
        struct { int16_t type, whence; s32 pad; s64 start, len; s32 pid; }* g = G<std::remove_pointer_t<decltype(g)>>(a);
        struct flock f = {};
        f.l_type = g->type, f.l_whence = g->whence, f.l_start = g->start, f.l_len = g->len;
        int r = fcntl(fd, cmd == 12 ? F_GETLK : cmd == 13 ? F_SETLK : F_SETLKW, &f);
        if (!r && cmd == 12) g->type = f.l_type, g->whence = f.l_whence, g->start = f.l_start, g->len = f.l_len, g->pid = f.l_pid;
        return r;
    }
    default: return fcntl(fd, cmd, (long)a);
    }
}


void syscall_guest(Cpu* c) {
    u32 nr = c->r(7);
    auto A = [&](int i) { return c->r(i); };  // system calls take every argument in registers
    auto fd = [&](int i) { return (int)A(i); };
    auto o64 = [&](int i) { return (s64)((u64)A(i) | (u64)A(i + 1) << 32); };
    errno = 0;
    s64 r = -1;
    timespec t, t2;
    struct stat st;
    struct statfs sf;
    bool raw = false;  // r is already a result or -errno
    switch (nr) {
    case 1: c->done = true; return;                                                     // exit
    case 248: LOGI("guest exit_group(%d)", fd(0)); cpu_dump(c, "exit"); _exit(fd(0));
    case 3: r = read(fd(0), G(A(1)), A(2)); break;
    case 4: r = write(fd(0), G(A(1)), A(2)); break;
    case 5: case 322: {                                                                 // open, openat
        int at = nr == 5 ? AT_FDCWD : fd(0), k = nr == 5 ? 0 : 1;
        std::string p = path_of(A(k));
        // CoreText reads every system font when it loads; this one took half the time and NotoSansCJK has the same characters
        if (p == "/system/fonts/NotoSerifCJK-Regular.ttc") { r = -1, errno = ENOENT; break; }
        int f = fake_file(p);
        r = f != -2 ? f : openat(at, p.c_str(), open_flags(A(k + 1)), A(k + 2));
        break;
    }
    case 6: r = close(fd(0)); break;
    case 10: r = unlink(path_of(A(0)).c_str()); break;
    case 12: r = chdir(path_of(A(0)).c_str()); break;
    case 19: r = lseek(fd(0), (s32)A(1), fd(2)); break;
    case 20: r = getpid(); break;
    case 26: errno = EPERM; break;                                                      // ptrace
    case 33: r = access(path_of(A(0)).c_str(), fd(1)); break;
    case 37: r = fd(0) == getpid() || !fd(0) ? raise_guest(c, fd(1)) : kill(fd(0), fd(1)); break;
    case 238: case 268: {                                                               // tkill, tgkill
        int tid = nr == 238 ? fd(0) : fd(1), sig = nr == 238 ? fd(1) : fd(2);
        if (tid == gettid()) r = raise_guest(c, sig);
        else { LOGI("signal %d to thread %d ignored", sig, tid); r = 0; }
        break;
    }
    case 38: r = rename(path_of(A(0)).c_str(), path_of(A(1)).c_str()); break;
    case 39: r = mkdir(path_of(A(0)).c_str(), A(1)); break;
    case 40: r = rmdir(path_of(A(0)).c_str()); break;
    case 41: r = dup(fd(0)); break;
    case 42: r = pipe(G<int>(A(0))); break;
    case 45: r = 0x10000; raw = true; break;                                             // brk: never grows
    case 54: r = do_ioctl(fd(0), A(1), A(2)); break;
    case 55: case 221: r = do_fcntl(fd(0), fd(1), A(2)); break;
    case 57: r = setpgid(fd(0), fd(1)); break;
    case 60: r = umask(A(0)); break;
    case 63: r = dup3(fd(0), fd(1), 0); if (r < 0 && fd(0) == fd(1)) r = fd(1); break;
    case 64: r = getppid(); break;
    case 65: r = getpgrp(); break;
    case 75: case 76: case 191: case 369: {                                             // rlimits
        rlimit l;
        if (nr == 75 || (nr == 369 && A(2))) { r = 0; break; }                          // the host's own limits stay
        r = getrlimit(nr == 369 ? fd(1) : fd(0), &l);
        if (!r && nr == 369) { if (A(3)) G<u64>(A(3))[0] = l.rlim_cur, G<u64>(A(3))[1] = l.rlim_max; }
        else if (!r) G<u32>(A(1))[0] = (u32)std::min<u64>(l.rlim_cur, ~0u), G<u32>(A(1))[1] = (u32)std::min<u64>(l.rlim_max, ~0u);
        break;
    }
    case 77: {                                                                          // getrusage
        rusage u; r = getrusage(fd(0), &u);
        if (!r) { s32* g = G<s32>(A(1)); g[0] = (s32)u.ru_utime.tv_sec, g[1] = (s32)u.ru_utime.tv_usec, g[2] = (s32)u.ru_stime.tv_sec, g[3] = (s32)u.ru_stime.tv_usec; long* l = &u.ru_maxrss; for (int i = 0; i < 14; i++) g[4 + i] = (s32)l[i]; }
        break;
    }
    case 78: { timeval v; struct timezone z; r = gettimeofday(&v, &z); if (A(0)) *G<ts32>(A(0)) = {(s32)v.tv_sec, (s32)v.tv_usec}; if (A(1)) memcpy(G(A(1)), &z, sizeof z); break; }
    case 83: r = symlink(G<char>(A(0)), path_of(A(1)).c_str()); break;
    case 85: r = readlink(path_of(A(0)).c_str(), G<char>(A(1)), A(2)); break;
    case 91: r = mem_unmap(A(0), A(1)); raw = true; break;
    case 92: r = truncate(path_of(A(0)).c_str(), (s32)A(1)); break;
    case 93: r = ftruncate(fd(0), (s32)A(1)); break;
    case 94: r = fchmod(fd(0), A(1)); break;
    case 15: r = chmod(path_of(A(0)).c_str(), A(1)); break;
    case 95: case 207: r = 0; break;                                                    // fchown: an app only owns its own
    case 96: r = 20 - getpriority(A(0), A(1)); break;
    case 97: r = setpriority(A(0), A(1), fd(2)); break;
    case 104: case 105: r = 0; break;                                                   // setitimer: would send signals
    case 114: errno = ECHILD; break;
    case 116: { struct sysinfo i; r = sysinfo(&i); if (!r) { u32* g = G<u32>(A(0)); u64 k = i.mem_unit; auto m = [&](u64 v) { return (u32)std::min<u64>(v * k, 0x7ffff000); }; memset(g, 0, 64); g[0] = (u32)i.uptime; for (int j = 0; j < 3; j++) g[1 + j] = (u32)i.loads[j]; g[4] = m(i.totalram), g[5] = m(i.freeram), g[6] = m(i.sharedram), g[7] = m(i.bufferram), g[8] = m(i.totalswap), g[9] = m(i.freeswap); *(uint16_t*)(g + 10) = i.procs; g[13] = 1; } break; }
    case 118: r = fsync(fd(0)); break;
    case 148: r = fdatasync(fd(0)); break;
    case 120: r = (s32)clone_thread(c, A(0), A(1), A(2), A(3), A(4)); raw = true; break;
    case 122: { utsname* u = G<utsname>(A(0)); r = uname(u); if (!r) strcpy(u->machine, "armv7l"); break; }
    case 125: {                                                                         // mprotect
        if (A(2) & PROT_EXEC) cpu_invalidate(A(0), A(1));
        r = 0; break;
    }
    case 132: r = getpgid(fd(0)); break;
    case 133: r = fchdir(fd(0)); break;
    case 136: r = 8; break;                                                             // personality: PER_LINUX32
    case 140: { off64_t p = lseek64(fd(0), (off64_t)((u64)A(1) << 32 | A(2)), fd(4)); r = p < 0 ? -1 : 0; if (p >= 0) *G<s64>(A(3)) = p; break; }  // _llseek
    case 142: if (A(4)) t = {G<ts32>(A(4))->sec, G<ts32>(A(4))->nsec * 1000L}; r = do_select(c, A(4) ? &t : nullptr); break;
    case 335: r = do_select(c, ts(A(4), &t)); break;
    case 143: r = flock(fd(0), fd(1)); break;
    case 144: r = msync(G(A(0) & ~((u32)getpagesize() - 1)), A(1) + (A(0) & ((u32)getpagesize() - 1)), fd(2)); break;
    case 145: { auto v = iov(A(1), A(2)); r = readv(fd(0), v.data(), (int)v.size()); break; }
    case 146: { auto v = iov(A(1), A(2)); r = writev(fd(0), v.data(), (int)v.size()); break; }
    case 150: case 151: case 152: case 153: r = 0; break;                               // mlock
    case 154: case 156: r = 0; break;                                                   // sched_set*: not allowed to apps anyway
    case 155: { sched_param p = {}; r = sched_getparam(0, &p); if (!r) *G<s32>(A(1)) = p.sched_priority; break; }
    case 157: r = sched_getscheduler(0); break;
    case 158: r = sched_yield(); break;
    case 159: r = sched_get_priority_max(fd(0)); break;
    case 160: r = sched_get_priority_min(fd(0)); break;
    case 162: r = nanosleep(ts(A(0), &t), &t2); if (r) put_ts(A(1), t2); break;
    case 163: r = (s32)mem_remap(A(0), A(1), A(2), fd(3), A(4)); raw = true; if ((u32)r < 0xfffff000u) r = (u32)r; break;
    case 168: r = poll(G<pollfd>(A(0)), A(1), fd(2)); break;
    case 336: r = ppoll(G<pollfd>(A(0)), A(1), ts(A(2), &t), nullptr); break;
    case 172:                                                                           // prctl
        if (A(0) == PR_SET_NAME) r = prctl(PR_SET_NAME, G(A(1)));
        else if (A(0) == PR_GET_NAME) r = prctl(PR_GET_NAME, G(A(1)));
        else if (A(0) == 0x53564d41) { if (A(4) && mem_mapped(A(4))) mem_name(A(2), A(3), G<char>(A(4))); r = 0; }  // PR_SET_VMA
        else r = 0;
        break;
    case 67: case 174: {                                                                // sigaction, rt_sigaction
        int s = fd(0);
        if (s < 1 || s > 64) { errno = EINVAL; break; }
        u32 *in = G<u32>(A(1)), *out = G<u32>(A(2));                                     // may be the same
        act32 was = handlers[s];
        if (nr == 67) {                                                                  // from signal(): handler, mask, flags, restorer
            if (in) handlers[s] = {in[0], in[2], in[3], {in[1], 0}};
            if (out) out[0] = was.handler, out[1] = was.mask[0], out[2] = was.flags, out[3] = was.restorer;
        } else {
            if (in) handlers[s] = *(act32*)in;
            if (out) *(act32*)out = was;
        }
        r = 0; break;
    }
    case 126: case 175: if (A(2)) memset(G(A(2)), 0, nr == 126 ? 4 : A(3)); r = 0; break;  // sigprocmask
    case 176: if (A(0)) memset(G(A(0)), 0, A(1)); r = 0; break;
    case 72: case 179: r = pause(); break;
    case 177: { r = nanosleep(ts(A(2), &t), nullptr); r = -1; errno = EAGAIN; break; }  // sigtimedwait
    case 186: if (A(1)) memset(G(A(1)), 0, 12), G<s32>(A(1))[1] = 2; r = 0; break;      // sigaltstack
    case 180: r = pread64(fd(0), G(A(1)), A(2), o64(4)); break;
    case 181: r = pwrite64(fd(0), G(A(1)), A(2), o64(4)); break;
    case 183: { char* p = getcwd(G<char>(A(0)), A(1)); r = p ? (s64)strlen(p) + 1 : -1; break; }
    case 187: r = -1; errno = EINVAL; break;                                            // sendfile: callers fall back to a loop
    case 192: r = mem_map(A(0), A(1), fd(2), (int)A(3), fd(4), (u64)A(5) << 12); raw = true; if ((u32)r >= 0xfffff000u) r = (s32)r; break;
    case 193: r = truncate64(path_of(A(0)).c_str(), o64(2)); break;
    case 194: r = ftruncate64(fd(0), o64(2)); break;
    case 195: r = stat(path_of(A(0)).c_str(), &st); if (!r) put_stat(A(1), st); break;
    case 196: r = lstat(path_of(A(0)).c_str(), &st); if (!r) put_stat(A(1), st); break;
    case 197: r = fstat(fd(0), &st); if (!r) put_stat(A(1), st); break;
    case 327: r = fstatat(fd(0), path_of(A(1)).c_str(), &st, fd(3)); if (!r) put_stat(A(2), st); break;
    case 199: r = getuid(); break;
    case 200: r = getgid(); break;
    case 201: r = geteuid(); break;
    case 202: r = getegid(); break;
    case 205: r = getgroups(fd(0), G<gid_t>(A(1))); break;
    case 212: r = 0; break;                                                             // chown
    case 217: r = syscall(SYS_getdents64, fd(0), G(A(1)), A(2)); break;
    case 219: r = -1; errno = ENOSYS; break;                                            // mincore
    case 220: r = mem_advise(A(0), A(1), fd(2)); raw = true; break;
    case 224: r = gettid(); break;
    case 240: r = do_futex(c); break;
    case 241: r = 0; break;                                                             // sched_setaffinity
    case 242: { cpu_set_t s; CPU_ZERO(&s); r = sched_getaffinity(0, sizeof s, &s); u32 n = std::min<u32>(A(1), sizeof s); if (r >= 0 && !r) { memcpy(G(A(2)), &s, n); r = n; } break; }
    case 250: r = epoll_create1(0); break;
    case 357: r = epoll_create1(fd(0)); break;
    case 251: r = do_epoll_ctl(c); break;
    case 252: case 346: r = do_epoll_wait(c); break;
    case 256: c->clear_tid = A(0); r = gettid(); break;                                 // set_tid_address
    case 262: r = clock_settime(fd(0), ts(A(1), &t)); break;
    case 263: r = clock_gettime(fd(0), &t); if (!r) put_ts(A(1), t); break;
    case 264: r = clock_getres(fd(0), &t); if (!r) put_ts(A(1), t); break;
    case 265: r = clock_nanosleep(fd(0), fd(1), ts(A(2), &t), &t2); if (r) { put_ts(A(3), t2); errno = (int)r; r = -1; } break;
    case 266: r = statfs(path_of(A(0)).c_str(), &sf); if (!r) put_statfs(A(2), sf); break;
    case 267: r = fstatfs(fd(0), &sf); if (!r) put_statfs(A(2), sf); break;
    case 269: { timeval v[2]; if (A(1)) for (int i = 0; i < 2; i++) v[i] = {G<ts32>(A(1))[i].sec, G<ts32>(A(1))[i].nsec}; r = utimes(path_of(A(0)).c_str(), A(1) ? v : nullptr); break; }
    case 348: { timespec v[2]; if (A(2)) for (int i = 0; i < 2; i++) v[i] = {G<ts32>(A(2))[i].sec, G<ts32>(A(2))[i].nsec}; std::string p = path_of(A(1)); r = A(1) ? utimensat(fd(0), p.c_str(), A(2) ? v : nullptr, fd(3)) : futimens(fd(0), A(2) ? v : nullptr); break; }
    case 270: r = posix_fadvise64(fd(0), o64(2), o64(4), fd(1)); if (r > 0) { errno = (int)r; r = -1; } break;
    case 281: r = socket(fd(0), fd(1), fd(2)); break;
    case 282: r = bind(fd(0), G<sockaddr>(A(1)), A(2)); break;
    case 283: r = connect(fd(0), G<sockaddr>(A(1)), A(2)); break;
    case 284: r = listen(fd(0), fd(1)); break;
    case 285: r = accept(fd(0), G<sockaddr>(A(1)), G<socklen_t>(A(2))); break;
    case 366: r = accept4(fd(0), G<sockaddr>(A(1)), G<socklen_t>(A(2)), fd(3)); break;
    case 286: r = getsockname(fd(0), G<sockaddr>(A(1)), G<socklen_t>(A(2))); break;
    case 287: r = getpeername(fd(0), G<sockaddr>(A(1)), G<socklen_t>(A(2))); break;
    case 288: r = socketpair(fd(0), fd(1), fd(2), G<int>(A(3))); break;
    case 289: r = send(fd(0), G(A(1)), A(2), fd(3)); break;
    case 290: r = sendto(fd(0), G(A(1)), A(2), fd(3), G<sockaddr>(A(4)), A(5)); break;
    case 291: r = recv(fd(0), G(A(1)), A(2), fd(3)); break;
    case 292: r = recvfrom(fd(0), G(A(1)), A(2), fd(3), G<sockaddr>(A(4)), G<socklen_t>(A(5))); break;
    case 293: r = shutdown(fd(0), fd(1)); break;
    case 294: case 295: {                                                               // set/getsockopt
        int lv = fd(1), op = fd(2);
        bool tv = lv == SOL_SOCKET && (op == 20 || op == 21);                           // SO_RCVTIMEO, SO_SNDTIMEO
        if (tv) {
            timeval v = {}; socklen_t n = sizeof v;
            if (nr == 294) { v = {G<ts32>(A(3))->sec, G<ts32>(A(3))->nsec}; r = setsockopt(fd(0), lv, op, &v, n); }
            else { r = getsockopt(fd(0), lv, op, &v, &n); if (!r) *G<ts32>(A(3)) = {(s32)v.tv_sec, (s32)v.tv_usec}, *G<u32>(A(4)) = 8; }
        } else r = nr == 294 ? setsockopt(fd(0), lv, op, G(A(3)), A(4)) : getsockopt(fd(0), lv, op, G(A(3)), G<socklen_t>(A(4)));
        break;
    }
    case 296: r = do_msg(fd(0), A(1), fd(2), true); break;
    case 297: r = do_msg(fd(0), A(1), fd(2), false); break;
    case 316: r = inotify_init(); break;
    case 360: r = inotify_init1(fd(0)); break;
    case 317: r = inotify_add_watch(fd(0), path_of(A(1)).c_str(), A(2)); break;
    case 318: r = inotify_rm_watch(fd(0), fd(1)); break;
    case 323: r = mkdirat(fd(0), path_of(A(1)).c_str(), A(2)); break;
    case 325: case 326: r = 0; break;
    case 328: r = unlinkat(fd(0), path_of(A(1)).c_str(), fd(2)); break;
    case 329: r = renameat(fd(0), path_of(A(1)).c_str(), fd(2), path_of(A(3)).c_str()); break;
    case 331: r = symlinkat(G<char>(A(0)), fd(1), path_of(A(2)).c_str()); break;
    case 332: r = readlinkat(fd(0), path_of(A(1)).c_str(), G<char>(A(2)), A(3)); break;
    case 333: r = fchmodat(fd(0), path_of(A(1)).c_str(), A(2), 0); break;
    case 334: r = faccessat(fd(0), path_of(A(1)).c_str(), fd(2), 0); break;
    case 345: { unsigned cpu = (unsigned)std::max(sched_getcpu(), 0); if (A(0)) *G<u32>(A(0)) = cpu; if (A(1)) *G<u32>(A(1)) = 0; r = 0; break; }
    case 350: r = timerfd_create(fd(0), fd(1)); break;
    case 353: { itimerspec n, o; auto g = G<ts32>(A(2)); n = {{g[0].sec, g[0].nsec}, {g[1].sec, g[1].nsec}}; r = timerfd_settime(fd(0), fd(1), &n, &o); if (!r && A(3)) put_ts(A(3), o.it_interval), put_ts(A(3) + 8, o.it_value); break; }
    case 351: r = eventfd(A(0), 0); break;
    case 356: r = eventfd(A(0), fd(1)); break;
    case 358: r = dup3(fd(0), fd(1), fd(2)); break;
    case 359: r = pipe2(G<int>(A(0)), open_flags(A(1))); break;
    case 384: r = syscall(SYS_getrandom, G(A(0)), A(1), A(2)); break;
    case 0xf0002: cpu_invalidate(A(0), A(1) - A(0)); r = 0; break;                      // cacheflush
    case 0xf0005: c->tls = A(0); r = 0; break;                                          // set_tls
    default:
        LOGE("system call %u not supported (%08x %08x %08x) from %s", nr, A(0), A(1), A(2), mem_where(c->r(14)).c_str());
        errno = ENOSYS;
    }
#ifdef BHRT_DEBUG
    extern bool g_trace;
    if (g_trace) LOGI("sys %u(%x %x %x %x %x) = %lld errno %d", nr, A(0), A(1), A(2), A(3), A(4), (long long)r, errno);
#endif
    c->r(0) = raw ? (u32)r : r == -1 && errno ? (u32)-errno : (u32)r;
}
