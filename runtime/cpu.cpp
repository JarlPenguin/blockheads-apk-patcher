#include "rt.h"
#include <dynarmic/interface/A32/coprocessor.h>
#include <dynarmic/interface/exclusive_monitor.h>
#include <elf.h>
#include <errno.h>
#include <fcntl.h>
#include <linux/futex.h>
#include <pthread.h>
#include <sys/auxv.h>
#include <sys/mman.h>
#include <sys/syscall.h>
#include <sys/system_properties.h>
#include <unistd.h>
#include <atomic>
#include <condition_variable>
#include <mutex>
#include <set>

using namespace Dynarmic;
thread_local Cpu* tl_cpu;
BootTable g_boot;
static constexpr int kSlots = 256;
static ExclusiveMonitor* monitor;
static std::mutex cpus_mu;
static std::set<Cpu*> cpus;
static std::vector<int> free_slots;

static struct { Trap fn; bool fast; } traps[TRAP_END - TRAP_BASE];
static u32 stubs;

void trap_set(int id, Trap fn, bool fast) { traps[id - TRAP_BASE] = {fn, fast}; }
u32 trap_stub(int id) { return stubs + (id - TRAP_BASE) * 8; }

// cp15: the thread pointer, and the old ways of writing a barrier (which x86 and the JIT's
// own ordering already give).
struct Cp15 : A32::Coprocessor {
    u32* tls;
    u32 sink = 0;
    explicit Cp15(u32* t) : tls(t) {}
    using Reg = A32::CoprocReg;
    std::optional<Callback> CompileInternalOperation(bool, unsigned, Reg, Reg, Reg, unsigned) override { return std::nullopt; }
    CallbackOrAccessOneWord CompileSendOneWord(bool two, unsigned opc1, Reg n, Reg m, unsigned opc2) override {
        if (!two && !opc1 && n == Reg::C7) return Callback{[](void*, u32, u32) -> u64 { std::atomic_thread_fence(std::memory_order_seq_cst); return 0; }, std::nullopt};
        if (!two && !opc1 && n == Reg::C13 && m == Reg::C0 && opc2 == 2) return &sink;
        return std::monostate{};
    }
    CallbackOrAccessTwoWords CompileSendTwoWords(bool, unsigned, Reg) override { return std::monostate{}; }
    CallbackOrAccessOneWord CompileGetOneWord(bool two, unsigned opc1, Reg n, Reg m, unsigned opc2) override {
        if (!two && !opc1 && n == Reg::C13 && m == Reg::C0) return opc2 == 3 ? tls : &sink;
        return std::monostate{};
    }
    CallbackOrAccessTwoWords CompileGetTwoWords(bool, unsigned, Reg) override { return std::monostate{}; }
    std::optional<Callback> CompileLoadWords(bool, bool, Reg, std::optional<uint8_t>) override { return std::nullopt; }
    std::optional<Callback> CompileStoreWords(bool, bool, Reg, std::optional<uint8_t>) override { return std::nullopt; }
};

Cpu::Cpu(size_t cache) {
    {
        std::lock_guard<std::mutex> l(cpus_mu);
        if (free_slots.empty()) { LOGE("too many guest threads"); abort(); }
        slot = free_slots.back(), free_slots.pop_back();
    }
    A32::UserConfig cfg;
    cfg.callbacks = this;
    cfg.processor_id = (size_t)slot;
    cfg.global_monitor = monitor;
    cfg.arch_version = A32::ArchVersion::v7;
    cfg.fastmem_pointer = (uintptr_t)g_base;
    cfg.fastmem_exclusive_access = true;
    cfg.coprocessors[15] = std::make_shared<Cp15>(&tls);
    cfg.define_unpredictable_behaviour = true;
    cfg.enable_cycle_counting = false;
    cfg.always_little_endian = true;
    cfg.code_cache_size = cache;
    jit = std::make_unique<A32::Jit>(cfg);
    jit->SetCpsr(0x10);
    std::lock_guard<std::mutex> l(cpus_mu);
    cpus.insert(this);
}
Cpu::~Cpu() {
    std::lock_guard<std::mutex> l(cpus_mu);
    cpus.erase(this);
    monitor->ClearProcessor((size_t)slot);
    free_slots.push_back(slot);
}
void cpu_invalidate(u32 a, u32 len) {
    std::lock_guard<std::mutex> l(cpus_mu);
    for (Cpu* c : cpus) c->jit->InvalidateCacheRange(a, len);
}

// Only reached when the direct access faulted: either another thread has just mapped the
// page, or the guest is using a bad pointer.
template <class T> static T slow_read(Cpu* c, u32 a) {
    if (!mem_mapped(a)) { char b[64]; snprintf(b, sizeof b, "read of 0x%08x", a); guest_crash(c, b); }
    T v; memcpy(&v, g_base + a, sizeof v); return v;
}
template <class T> static void slow_write(Cpu* c, u32 a, T v) {
    if (!mem_mapped(a)) { char b[64]; snprintf(b, sizeof b, "write to 0x%08x", a); guest_crash(c, b); }
    memcpy(g_base + a, &v, sizeof v);
}
uint8_t Cpu::MemoryRead8(u32 a) { return slow_read<uint8_t>(this, a); }
uint16_t Cpu::MemoryRead16(u32 a) { return slow_read<uint16_t>(this, a); }
uint32_t Cpu::MemoryRead32(u32 a) { return slow_read<uint32_t>(this, a); }
uint64_t Cpu::MemoryRead64(u32 a) { return slow_read<uint64_t>(this, a); }
void Cpu::MemoryWrite8(u32 a, uint8_t v) { slow_write(this, a, v); }
void Cpu::MemoryWrite16(u32 a, uint16_t v) { slow_write(this, a, v); }
void Cpu::MemoryWrite32(u32 a, uint32_t v) { slow_write(this, a, v); }
void Cpu::MemoryWrite64(u32 a, uint64_t v) { slow_write(this, a, v); }
template <class T> static bool cas(Cpu* c, u32 a, T v, T e) {
    if (!mem_mapped(a)) guest_crash(c, "exclusive write to a bad address");
    return __atomic_compare_exchange_n((T*)(g_base + a), &e, v, false, __ATOMIC_SEQ_CST, __ATOMIC_SEQ_CST);
}
bool Cpu::MemoryWriteExclusive8(u32 a, uint8_t v, uint8_t e) { return cas(this, a, v, e); }
bool Cpu::MemoryWriteExclusive16(u32 a, uint16_t v, uint16_t e) { return cas(this, a, v, e); }
bool Cpu::MemoryWriteExclusive32(u32 a, uint32_t v, uint32_t e) { return cas(this, a, v, e); }
bool Cpu::MemoryWriteExclusive64(u32 a, uint64_t v, uint64_t e) { return cas(this, a, v, e); }
std::optional<uint32_t> Cpu::MemoryReadCode(u32 a) {
    if (!mem_mapped(a) && a < 0xffff0000u) return std::nullopt;
    u32 v; memcpy(&v, g_base + a, 4); return v;
}
void Cpu::InterpreterFallback(u32 pc, size_t) {
    char b[80]; snprintf(b, sizeof b, "instruction the translator doesn't know at 0x%08x: %08x", pc, *G<u32>(pc & ~3u));
    guest_crash(this, b);
}
void Cpu::ExceptionRaised(u32 pc, A32::Exception e) {
    using X = A32::Exception;
    if (e == X::Yield || e == X::PreloadData || e == X::PreloadDataWithIntentToWrite || e == X::PreloadInstruction ||
        e == X::SendEvent || e == X::SendEventLocal || e == X::WaitForEvent || e == X::WaitForInterrupt) return;
    char b[64]; snprintf(b, sizeof b, "CPU exception %d at 0x%08x", (int)e, pc);
    guest_crash(this, b);
}

void Cpu::CallSVC(u32 swi) {
    if (swi >= TRAP_BASE && swi < TRAP_END && traps[swi - TRAP_BASE].fast) { traps[swi - TRAP_BASE].fn(this); return; }
    pending = swi;
    jit->HaltExecution(HaltReason::UserDefined1);
}

void Cpu::loop() {
    for (;;) {
        jit->Run();
        jit->ClearHalt(HaltReason::UserDefined1);
        if (pending < 0) continue;  // stopped to drop stale code
        u32 swi = (u32)pending;
        pending = -1;
        if (swi == TRAP_RETURN) return;
        if (swi >= TRAP_BASE && swi < TRAP_END && traps[swi - TRAP_BASE].fn) traps[swi - TRAP_BASE].fn(this);
        else if (swi == 0) syscall_guest(this);
        else { char b[64]; snprintf(b, sizeof b, "unknown trap 0x%x", swi); guest_crash(this, b); }
        if (done || swi == TRAP_BOOT) return;
    }
}

// A call into the guest on top of whatever this thread was doing there.
u64 Cpu::call(u32 fn, const u32* args, int n) {
    auto regs = jit->Regs();
    auto ext = jit->ExtRegs();
    u32 cpsr = jit->Cpsr(), fpscr = jit->Fpscr();
    u32 sp = (regs[13] - 256) & ~7u;
    if (n > 4) { sp = (sp - (n - 4) * 4) & ~7u; memcpy(G(sp), args + 4, (n - 4) * 4); }
    for (int i = 0; i < n && i < 4; i++) r(i) = args[i];
    r(13) = sp, r(14) = trap_stub(TRAP_RETURN), r(15) = fn & ~1u;
    jit->SetCpsr(0x10 | (fn & 1 ? 0x20 : 0));
    loop();
    u64 v = r(0) | (u64)r(1) << 32;
    jit->Regs() = regs, jit->ExtRegs() = ext;
    jit->SetCpsr(cpsr), jit->SetFpscr(fpscr);
    return v;
}

void cpu_dump(Cpu* c, const char* why) {
    LOGE("guest: %s (thread %d)", why, gettid());
    LOGE("  pc=%s lr=%s cpsr=%08x tls=%08x", mem_where(c->r(15)).c_str(), mem_where(c->r(14)).c_str(), c->jit->Cpsr(), c->tls);
    for (int i = 0; i < 13; i += 4)
        LOGE("  r%d=%08x r%d=%08x r%d=%08x r%d=%08x", i, c->r(i), i + 1, c->r(i + 1), i + 2, i + 2 < 16 ? c->r(i + 2) : 0, i + 3, i + 3 < 16 ? c->r(i + 3) : 0);
    // anything on the stack that looks like a return address
    int shown = 0;
    for (u32 sp = c->r(13), i = 0; i < 1500 && shown < 28 && mem_mapped(sp + i * 4); i++) {
        u32 v = *G<u32>(sp + i * 4);
        std::string w = v > 0x10000 && mem_mapped(v) ? mem_where(v) : "";
        if (w.find(".so+") != std::string::npos) LOGE("  #%02d sp+%04x %s", shown++, i * 4, w.c_str());
    }
}
#ifdef BHRT_DEBUG
// adb shell setprop debug.bhrt.dump N: where every guest thread is, each time N changes
extern bool g_trace;
void cpu_watch() {
    pthread_t t;
    pthread_create(&t, nullptr, [](void*) -> void* {
        char last[92] = "", v[92];
        for (;; usleep(300000)) {
            __system_property_get("debug.bhrt.dump", v);
            if (!strcmp(last, v)) continue;
            strcpy(last, v);
            if ((g_trace = !strcmp(v, "trace"))) continue;
            JNIEnv* e = nullptr;
            if (g_vm && g_vm->AttachCurrentThread(&e, nullptr) == JNI_OK) {  // Java's side of it
                jclass t = e->FindClass("java/lang/Thread"), en = e->FindClass("java/util/Map$Entry"), se = e->FindClass("java/util/Set"), o = e->FindClass("java/lang/Object");
                jobject m = e->CallStaticObjectMethod(t, e->GetStaticMethodID(t, "getAllStackTraces", "()Ljava/util/Map;"));
                jobject set = e->CallObjectMethod(m, e->GetMethodID(e->FindClass("java/util/Map"), "entrySet", "()Ljava/util/Set;"));
                auto arr = (jobjectArray)e->CallObjectMethod(set, e->GetMethodID(se, "toArray", "()[Ljava/lang/Object;"));
                auto print = [&](const char* pre, jobject x) {
                    auto s = (jstring)e->CallObjectMethod(x, e->GetMethodID(o, "toString", "()Ljava/lang/String;"));
                    const char* u = e->GetStringUTFChars(s, nullptr); LOGE("%s%s", pre, u); e->ReleaseStringUTFChars(s, u); e->DeleteLocalRef(s);
                };
                for (int i = 0; i < e->GetArrayLength(arr); i++) {
                    jobject x = e->GetObjectArrayElement(arr, i);
                    print("java ", e->CallObjectMethod(x, e->GetMethodID(en, "getKey", "()Ljava/lang/Object;")));
                    auto st = (jobjectArray)e->CallObjectMethod(x, e->GetMethodID(en, "getValue", "()Ljava/lang/Object;"));
                    for (int k = 0; k < e->GetArrayLength(st) && k < 14; k++) { jobject f = e->GetObjectArrayElement(st, k); print("   at ", f); e->DeleteLocalRef(f); }
                }
                g_vm->DetachCurrentThread();
            }
            std::lock_guard<std::mutex> l(cpus_mu);
            for (Cpu* c : cpus) { char w[40]; snprintf(w, sizeof w, "thread %u", c->tid); cpu_dump(c, w); }
        }
    }, nullptr);
}
#endif
void guest_crash(Cpu* c, const char* why) { cpu_dump(c, why); abort(); }

// --- threads
struct Start { Cpu* cpu; std::mutex mu; std::condition_variable cv; u32 tid = 0; u32 ptid = 0, ctid = 0, flags = 0; };
static void* thread_main(void* p) {
    Start* s = (Start*)p;
    Cpu* c = s->cpu;
    tl_cpu = c;
    c->tid = (u32)gettid();
    if (s->flags & 0x00100000) *G<u32>(s->ptid) = c->tid;    // CLONE_PARENT_SETTID
    if (s->flags & 0x01000000) *G<u32>(s->ctid) = c->tid;    // CLONE_CHILD_SETTID
    if (s->flags & 0x00200000) c->clear_tid = s->ctid;       // CLONE_CHILD_CLEARTID
    { std::lock_guard<std::mutex> l(s->mu); s->tid = c->tid; s->cv.notify_one(); }
    c->loop();
    JNIEnv* env = nullptr;
    if (g_vm && g_vm->GetEnv((void**)&env, JNI_VERSION_1_6) == JNI_OK) g_vm->DetachCurrentThread();
    u32 clear = c->clear_tid;
    tl_cpu = nullptr;
    delete c;
    if (clear && mem_mapped(clear)) {
        __atomic_store_n(G<u32>(clear), 0, __ATOMIC_SEQ_CST);
        syscall(SYS_futex, G(clear), FUTEX_WAKE, INT32_MAX, nullptr, nullptr, 0);
    }
    return nullptr;
}

struct Adopted { u32 sp, tls; };
static thread_local Adopted* tl_adopt;

u32 clone_thread(Cpu* parent, u32 flags, u32 stack, u32 ptid, u32 tls, u32 ctid) {
    if (tl_adopt) {  // a Java thread wants a guest identity: keep the new thread's, run nothing
        *tl_adopt = {stack, tls};
        u32 tid = (u32)gettid();
        if (flags & 0x00100000) *G<u32>(ptid) = tid;
        return tid;
    }
    if (!(flags & 0x100)) return -ENOSYS;  // no fork
    Start s;
    s.cpu = new Cpu(24 << 20);
    s.cpu->jit->Regs() = parent->jit->Regs();
    s.cpu->jit->ExtRegs() = parent->jit->ExtRegs();
    s.cpu->jit->SetCpsr(parent->jit->Cpsr());
    s.cpu->jit->SetFpscr(parent->jit->Fpscr());
    s.cpu->r(0) = 0;
    s.cpu->r(13) = stack;
    s.cpu->tls = tls;
    s.ptid = ptid, s.ctid = ctid, s.flags = flags;
    pthread_attr_t at;
    pthread_attr_init(&at);
    pthread_attr_setdetachstate(&at, PTHREAD_CREATE_DETACHED);
    pthread_attr_setstacksize(&at, 1 << 20);
    pthread_t t;
    int e = pthread_create(&t, &at, thread_main, &s);
    pthread_attr_destroy(&at);
    if (e) { delete s.cpu; return -EAGAIN; }
    std::unique_lock<std::mutex> l(s.mu);
    s.cv.wait(l, [&] { return s.tid != 0; });
    return s.tid;
}

// Java threads borrow a guest thread's stack and thread pointer. They go back to a pool when
// the Java thread ends.
static std::mutex adopt_mu;
static std::vector<Adopted> pool;
static Cpu* maker;  // makes the others; only used under adopt_mu
static pthread_key_t leave_key;
static u32 pthread_internal(u32 tls) { return *G<u32>(tls + 4); }  // TLS_SLOT_THREAD_ID

Cpu* cpu_here() {
    if (tl_cpu) return tl_cpu;
    Adopted a;
    {
        std::lock_guard<std::mutex> l(adopt_mu);
        if (!pool.empty()) {
            a = pool.back(), pool.pop_back();
            *G<u32>(pthread_internal(a.tls) + 8) = (u32)gettid();
        } else {
            tl_adopt = &a;
            maker->call(g_boot.thread_create, {});
            tl_adopt = nullptr;
        }
    }
    Cpu* c = new Cpu(48 << 20);
    c->tid = (u32)gettid();
    c->tls = a.tls;
    c->r(13) = a.sp - 64;
    pthread_setspecific(leave_key, c);
    return tl_cpu = c;
}
static void leave(void* p) {
    Cpu* c = (Cpu*)p;
    std::lock_guard<std::mutex> l(adopt_mu);
    pool.push_back({c->r(13) + 64, c->tls});
    tl_cpu = nullptr;
    delete c;
}

// --- start: what the kernel does when it runs a dynamic program
static bool load_elf(const char* path, u32* entry, u32* base, u32* phdr, u32* phnum, std::string* err) {
    const SysFile* f = sys_file(path);
    Elf32_Ehdr h;
    memcpy(&h, f->data, sizeof h);
    std::vector<Elf32_Phdr> ph(h.e_phnum);
    memcpy(ph.data(), f->data + h.e_phoff, sizeof(Elf32_Phdr) * h.e_phnum);
    u32 lo = ~0u, hi = 0;
    for (auto& p : ph) if (p.p_type == PT_LOAD) lo = std::min(lo, p.p_vaddr & ~4095u), hi = std::max(hi, (p.p_vaddr + p.p_memsz + 4095) & ~4095u);
    u32 at = mem_map(0, hi - lo, PROT_READ | PROT_WRITE | PROT_EXEC, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (at >= 0xfffff000u) { *err = "no memory for the guest"; return false; }
    *base = at - lo;
    for (auto& p : ph) {
        if (p.p_type == PT_LOAD) memcpy(G(*base + p.p_vaddr), f->data + p.p_offset, p.p_filesz);
        if (p.p_type == PT_LOAD && p.p_offset <= h.e_phoff && h.e_phoff < p.p_offset + p.p_filesz) *phdr = *base + p.p_vaddr + h.e_phoff - p.p_offset;
    }
    mem_name(at, hi - lo, path);
    *entry = *base + h.e_entry, *phnum = h.e_phnum;
    return true;
}

static void on_boot(Cpu* c) { memcpy(&g_boot, G(c->r(0)), sizeof g_boot); }

bool guest_boot(const std::string& libs, std::string* err) {
    monitor = new ExclusiveMonitor(kSlots);
    for (int i = kSlots; i--;) free_slots.push_back(i);
    pthread_key_create(&leave_key, leave);
    // one page with the helpers the ARM kernel offers at fixed addresses
    mprotect(g_base + 0xffff0000ull, 0x10000, PROT_READ | PROT_WRITE);
    static const u32 barrier[] = {0xf57ff05b, 0xe12fff1e};                       // dmb ish; bx lr
    static const u32 cmpxchg[] = {0xe1923f9f, 0xe0533000, 0x01823f91, 0x03330001, // ldrex r3,[r2]; subs r3,r3,r0; strexeq r3,r1,[r2]; teqeq r3,#1
                                  0x0afffffa, 0xe2730000, 0xe12fff1e};           // beq 1b; rsbs r0,r3,#0; bx lr
    static const u32 get_tls[] = {0xee1d0f70, 0xe12fff1e};                       // mrc p15,0,r0,c13,c0,3; bx lr
    memcpy(g_base + 0xffff0fa0ull, barrier, sizeof barrier);
    memcpy(g_base + 0xffff0fc0ull, cmpxchg, sizeof cmpxchg);
    memcpy(g_base + 0xffff0fe0ull, get_tls, sizeof get_tls);
    *(u32*)(g_base + 0xffff0ffcull) = 3;
    stubs = mem_map(0, (TRAP_END - TRAP_BASE) * 8, PROT_READ | PROT_WRITE | PROT_EXEC, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    for (u32 i = 0; i < TRAP_END - TRAP_BASE; i++) G<u32>(stubs)[i * 2] = 0xef000000 | (TRAP_BASE + i), G<u32>(stubs)[i * 2 + 1] = 0xe12fff1e;
    mem_name(stubs, (TRAP_END - TRAP_BASE) * 8, "traps");
    trap_set(TRAP_BOOT, on_boot, false);

    u32 entry, base, phdr = 0, phnum, lentry, lbase, lphdr = 0, lphnum;
    if (!load_elf("/system/bin/app_process32", &entry, &base, &phdr, &phnum, err) || !load_elf("/system/bin/linker", &lentry, &lbase, &lphdr, &lphnum, err)) return false;
    const u32 size = 2 << 20;
    u32 stack = mem_map(0, size, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0), sp = stack + size - 64;
    mem_name(stack, size, "[stack]");
    auto str = [&](const std::string& s) { sp -= (u32)s.size() + 1; memcpy(G(sp), s.c_str(), s.size() + 1); return sp; };
    u32 argv0 = str("/system/bin/app_process32"), e1 = str("LD_LIBRARY_PATH=" + libs), e2 = str("ANDROID_ROOT=/system"), e3 = str("ANDROID_DATA=/data"), e4 = str("PATH=/system/bin"), plat = str("v7l");
    sp = (sp - 16) & ~15u;
    arc4random_buf(G(sp), 16);
    u32 rnd = sp;
    std::vector<u32> v = {1, argv0, 0, e1, e2, e3, e4, 0,
        AT_PHDR, phdr, AT_PHENT, 32, AT_PHNUM, phnum, AT_PAGESZ, 4096, AT_BASE, lbase, AT_FLAGS, 0, AT_ENTRY, entry,
        AT_UID, getuid(), AT_EUID, getuid(), AT_GID, getgid(), AT_EGID, getgid(), AT_SECURE, 0, AT_RANDOM, rnd,
        AT_HWCAP, 0x0007b0d6 /* half thumb fastmult vfp edsp neon vfpv3 tls vfpv4 idiv */, AT_PLATFORM, plat, AT_CLKTCK, 100, AT_EXECFN, argv0, AT_NULL, 0};
    sp = (sp - (u32)v.size() * 4) & ~15u;
    memcpy(G(sp), v.data(), v.size() * 4);
    Cpu* c = maker = new Cpu(24 << 20);
    c->tid = (u32)gettid();
    c->r(13) = sp, c->r(15) = lentry & ~1u;
    c->jit->SetCpsr(0x10 | (lentry & 1 ? 0x20 : 0));
    Cpu* before = tl_cpu;
    tl_cpu = c;
    c->loop();
    tl_cpu = before;
#ifdef BHRT_DEBUG
    cpu_watch();
#endif
    if (c->done || !g_boot.dlopen_) { *err = "the guest's linker didn't get to the program"; return false; }
    return true;
}

static u32 gstr(const char* s) { u32 n = (u32)strlen(s) + 1, p = bmalloc(n); memcpy(G(p), s, n); return p; }
u32 guest_dlopen(const char* path, std::string* err) {
    Cpu* c = cpu_here();
    u32 p = gstr(path), h = (u32)c->call(g_boot.dlopen_, {p, 0});  // RTLD_NOW on 32-bit bionic
    if (!h && err) { u32 e = (u32)c->call(g_boot.dlerror_, {}); *err = e ? G<char>(e) : "dlopen failed"; }
    bfree(p);
    mem_name_code(strrchr(path, '/') ? strrchr(path, '/') + 1 : path);
    return h;
}
u32 guest_dlsym(u32 handle, const char* name) {
    Cpu* c = cpu_here();
    u32 p = gstr(name), a = (u32)c->call(g_boot.dlsym_, {handle, p});
    bfree(p);
    return a;
}
