// Runs the game's 32-bit ARM libraries inside a 64-bit process: guest memory is one 4 GiB
// block (guest address + g_base = host address), guest code goes through Dynarmic, and
// whatever leaves the guest does it through an SVC with the number of a host function.
#pragma once
#include <android/log.h>
#include <dynarmic/interface/A32/a32.h>
#include <jni.h>
#include <cstdint>
#include <cstring>
#include <functional>
#include <memory>
#include <string>
#include <vector>

typedef uint32_t u32;
typedef uint64_t u64;
#define LOGI(...) __android_log_print(ANDROID_LOG_INFO, "bhrt", __VA_ARGS__)
#define LOGE(...) __android_log_print(ANDROID_LOG_ERROR, "bhrt", __VA_ARGS__)

extern uint8_t* g_base;
template <class T = void> static inline T* G(u32 a) { return a ? (T*)(g_base + a) : nullptr; }
static inline u32 H2G(const void* p) { return p ? (u32)((const uint8_t*)p - g_base) : 0; }
static inline bool in_arena(const void* p) { return (const uint8_t*)p >= g_base && (const uint8_t*)p < g_base + (1ull << 32); }

// --- guest memory (mem.cpp)
void mem_init();
u32 mem_map(u32 addr, u32 len, int prot, int guest_flags, int fd, u64 off);  // address or -errno
int mem_unmap(u32 addr, u32 len);
u32 mem_remap(u32 addr, u32 old_len, u32 new_len, int flags, u32 to);
int mem_advise(u32 addr, u32 len, int advice);
bool mem_mapped(u32 addr);
void mem_name(u32 addr, u32 len, const char* name);  // for crash reports
std::string mem_where(u32 addr);
void mem_name_code(const char* name);          // names the code mapped from files since the last call
u32 bmalloc(u32 n);  // memory the bridge hands to the guest (strings, arrays...)
void bfree(u32 p);

// --- guest threads (cpu.cpp)
struct Cpu : Dynarmic::A32::UserCallbacks {
    std::unique_ptr<Dynarmic::A32::Jit> jit;
    u32 tls = 0, tid = 0, clear_tid = 0;
    int slot = 0;
    int64_t pending = -1;     // trap to serve once the JIT has stopped
    bool done = false;        // the thread called exit
    std::vector<jobject> locals;  // host local references this thread has given out
    size_t frame = 0;
    explicit Cpu(size_t cache);
    ~Cpu();
    u32& r(int i) { return jit->Regs()[i]; }
    u32 arg(int i) { return i < 4 ? r(i) : *G<u32>(r(13) + (i - 4) * 4); }
    void set64(u64 v) { r(0) = (u32)v; r(1) = (u32)(v >> 32); }
    void loop();              // until the current call returns or the thread ends
    u64 call(u32 fn, const u32* args, int n);
    u64 call(u32 fn, std::initializer_list<u32> a) { return call(fn, a.begin(), (int)a.size()); }

    uint8_t MemoryRead8(u32 a) override;
    uint16_t MemoryRead16(u32 a) override;
    uint32_t MemoryRead32(u32 a) override;
    uint64_t MemoryRead64(u32 a) override;
    void MemoryWrite8(u32 a, uint8_t v) override;
    void MemoryWrite16(u32 a, uint16_t v) override;
    void MemoryWrite32(u32 a, uint32_t v) override;
    void MemoryWrite64(u32 a, uint64_t v) override;
    bool MemoryWriteExclusive8(u32 a, uint8_t v, uint8_t e) override;
    bool MemoryWriteExclusive16(u32 a, uint16_t v, uint16_t e) override;
    bool MemoryWriteExclusive32(u32 a, uint32_t v, uint32_t e) override;
    bool MemoryWriteExclusive64(u32 a, uint64_t v, uint64_t e) override;
    std::optional<uint32_t> MemoryReadCode(u32 a) override;
    void InterpreterFallback(u32 pc, size_t n) override;
    void CallSVC(u32 swi) override;
    void ExceptionRaised(u32 pc, Dynarmic::A32::Exception e) override;
    void AddTicks(u64) override {}
    u64 GetTicksRemaining() override { return 1 << 30; }
};
extern thread_local Cpu* tl_cpu;
Cpu* cpu_here();  // this host thread's guest context, made the first time
void cpu_invalidate(u32 addr, u32 len);
void cpu_dump(Cpu* c, const char* why);
[[noreturn]] void guest_crash(Cpu* c, const char* why);
bool guest_boot(const std::string& libs, std::string* error);
u32 guest_dlopen(const char* path, std::string* error);
u32 guest_dlsym(u32 handle, const char* name);
u32 clone_thread(Cpu* parent, u32 flags, u32 stack, u32 ptid, u32 tls, u32 ctid);
struct BootTable { u32 dlopen_, dlsym_, dlerror_, malloc_, free_, thread_create, setenv_; };
extern BootTable g_boot;

// --- traps. Fast ones run inside the JIT and can't call back into the guest.
typedef void (*Trap)(Cpu*);
enum { TRAP_BASE = 0x10000, TRAP_RETURN = TRAP_BASE, TRAP_BOOT, TRAP_LOG, TRAP_PROP, TRAP_GAI,
       TRAP_BITMAP_INFO, TRAP_BITMAP_LOCK, TRAP_BITMAP_UNLOCK, TRAP_EGL_CONTEXT,
       TRAP_JNI = TRAP_BASE + 0x100, TRAP_VM = TRAP_BASE + 0x200, TRAP_GL = TRAP_BASE + 0x1000, TRAP_END = TRAP_BASE + 0x2000 };
void trap_set(int id, Trap fn, bool fast);
u32 trap_stub(int id);  // guest function that raises it

void syscall_guest(Cpu* c);  // syscalls.cpp
struct SysFile { const char* path; const uint8_t *data, *end; };
extern const SysFile g_sys_files[];  // Android's own ARM libraries, carried inside this one
const SysFile* sys_file(const char* path);
void gles_init();            // gles.cpp
void jni_init(JavaVM* vm);   // jni.cpp
extern JavaVM* g_vm;
