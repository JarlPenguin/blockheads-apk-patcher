#include "rt.h"
#include <errno.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>
#include <map>
#include <mutex>
#include <unordered_map>

uint8_t* g_base;
static std::recursive_mutex mu;
static u32 host_page;
static std::vector<uint8_t> used(1 << 20);  // by 4 KiB guest page: 1 mapped, 2 executable, 4 shared file
static std::map<u32, std::pair<u32, std::string>> names;
static std::vector<std::pair<u32, u32>> fresh_code;
enum { LOW = 0x10000 >> 12, TOP = 0xff000000u >> 12 };
static u32 hint = 0x20000000 >> 12;

void mem_init() {
    host_page = (u32)sysconf(_SC_PAGESIZE);
    void* p = mmap(nullptr, (1ull << 32) + (4ull << 20), PROT_NONE, MAP_PRIVATE | MAP_ANONYMOUS | MAP_NORESERVE, -1, 0);
    if (p == MAP_FAILED) { LOGE("no address space for the guest: %s", strerror(errno)); abort(); }
    g_base = (uint8_t*)(((uintptr_t)p + (2 << 20) - 1) & ~(uintptr_t)((2 << 20) - 1));
}

// In use, or the rest of a host page that shows a shared file: writing there would reach the file, or fail.
static bool taken(u32 page) {
    if (used[page]) return true;
    u32 per = host_page >> 12, first = page & ~(per - 1);
    for (u32 i = 0; i < per; i++) if (used[first + i] & 4) return true;
    return false;
}

static bool free_run(u32 page, u32 n) {
    if (page < LOW || (u64)page + n > TOP) return false;
    for (u32 i = 0; i < n; i++) if (taken(page + i)) return false;
    return true;
}

static u32 find(u32 n, u32 align) {
    for (int pass = 0; pass < 2; pass++) {
        u32 p = pass ? LOW : hint;
        p = (p + align - 1) & ~(align - 1);
        while ((u64)p + n <= TOP) {
            u32 i = 0;
            while (i < n && !taken(p + i)) i++;
            if (i == n) { hint = p + n; return p; }
            p = (p + i + align) & ~(align - 1);
        }
    }
    return 0;
}

// Readable, writable and zeroed, whatever the size of the host's pages: the ones shared with
// a neighbour are only opened and cleared by hand.
static bool commit(u32 a, u32 len) {
    u64 end = (u64)a + len, lo = ((u64)a + host_page - 1) & ~(u64)(host_page - 1), hi = end & ~(u64)(host_page - 1);
    auto edge = [&](u64 from, u64 to) {
        u64 pg = from & ~(u64)(host_page - 1);
        if (mprotect(g_base + pg, host_page, PROT_READ | PROT_WRITE)) return false;
        memset(g_base + from, 0, to - from);
        return true;
    };
    if (lo >= hi) {  // it all lies in one or two host pages, neither of them whole
        if (lo > a && lo < end) return edge(a, lo) && edge(lo, end);
        return edge(a, end);
    }
    if (lo > a && !edge(a, lo)) return false;
    if (hi < end && !edge(hi, end)) return false;
    return mmap(g_base + lo, hi - lo, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS | MAP_FIXED | MAP_NORESERVE, -1, 0) != MAP_FAILED;
}

u32 mem_map(u32 addr, u32 len, int prot, int flags, int fd, u64 off) {
    if (!len || !(flags & (MAP_SHARED | MAP_PRIVATE))) return -EINVAL;  // the game relies on the second one
    std::lock_guard<std::recursive_mutex> l(mu);
    u32 n = (u32)(((u64)len + 4095) >> 12), page = addr >> 12;
    bool fixed = flags & MAP_FIXED, anon = flags & MAP_ANONYMOUS, shared = (flags & MAP_SHARED) && !anon;
    if (addr & 4095) { if (fixed) return -EINVAL; page = 0; }
    if (fixed) {
        if (page < LOW || (u64)page + n > (1 << 20)) return -ENOMEM;
        bool code = false;
        for (u32 i = 0; i < n; i++) code |= used[page + i] & 2;
        if (code) cpu_invalidate(addr, n << 12);
    } else if (!anon || !page || !free_run(page, n)) {
        // whole host pages, first to last, when a file is mapped, so the real thing can be used
        u32 per = anon ? 1 : host_page >> 12;
        page = find((n + per - 1) & ~(per - 1), per);
        if (!page) return -ENOMEM;
    }
    addr = page << 12;
    bool real = !anon && !(addr % host_page) && !(off % host_page) && (!fixed || !((n << 12) % host_page));
    if (real) {
        int hp = shared ? (prot & (PROT_READ | PROT_WRITE)) | PROT_READ : PROT_READ | PROT_WRITE;
#ifdef BHRT_DEBUG
        // The x86 emulator only imitates 16 KB pages, and what a file grows inside its last one never shows in the
        // map (a real 16 KB kernel shows it): map it at a round size, then give it its own back.
        struct stat st;
        bool odd = shared && !fstat(fd, &st) && st.st_size % host_page && !ftruncate(fd, (st.st_size / host_page + 1) * host_page);
#endif
        void* r = mmap(g_base + addr, len, hp, (shared ? MAP_SHARED : MAP_PRIVATE) | MAP_FIXED, fd, (off_t)off);
#ifdef BHRT_DEBUG
        if (odd) ftruncate(fd, st.st_size);
#endif
        if (r == MAP_FAILED) return -errno;
    } else {
        if (shared && (prot & PROT_WRITE)) LOGE("shared file mapping at an odd offset: writes won't reach the file");
        if (!commit(addr, n << 12)) return -errno;
        for (u32 got = 0; !anon && got < len;) {
            ssize_t k = pread64(fd, g_base + addr + got, len - got, (off64_t)(off + got));
            if (k < 0 && errno == EINTR) continue;
            if (k < 0) return -errno;
            if (!k) break;
            got += (u32)k;
        }
    }
    if (!anon && (prot & PROT_EXEC)) fresh_code.push_back({addr, n << 12});
    memset(&used[page], 1 | (prot & PROT_EXEC ? 2 : 0) | (shared ? 4 : 0), n);
    return addr;
}

int mem_unmap(u32 addr, u32 len) {
    if (addr & 4095 || !len) return -EINVAL;
    std::lock_guard<std::recursive_mutex> l(mu);
    u32 page = addr >> 12, n = (u32)(((u64)len + 4095) >> 12), per = host_page >> 12;
    if ((u64)page + n > (1 << 20)) return -EINVAL;
    bool code = false;
    for (u32 i = 0; i < n; i++) code |= used[page + i] & 2, used[page + i] = 0;
    if (code) cpu_invalidate(addr, n << 12);
    // give back the host pages nobody uses any more
    for (u32 p = page / per * per; p < page + n;) {
        u32 q = p;
        for (; q < page + n; q += per) {
            bool busy = false;
            for (u32 i = 0; i < per; i++) busy |= used[q + i];
            if (busy) break;
        }
        if (q > p) mmap(g_base + ((u64)p << 12), (u64)(q - p) << 12, PROT_NONE, MAP_PRIVATE | MAP_ANONYMOUS | MAP_FIXED | MAP_NORESERVE, -1, 0);
        p = q > p ? q : p + per;
    }
    auto it = names.lower_bound(addr);
    while (it != names.end() && it->first < addr + len) it = names.erase(it);
    return 0;
}

u32 mem_remap(u32 addr, u32 old_len, u32 new_len, int flags, u32 to) {
    std::lock_guard<std::recursive_mutex> l(mu);
    u32 o = (old_len + 4095) >> 12, n = (new_len + 4095) >> 12, page = addr >> 12;
    if (flags & 2) return -EINVAL;  // MREMAP_FIXED: nothing here uses it
    (void)to;
    if (n <= o) { if (n < o) mem_unmap(addr + (n << 12), (o - n) << 12); return addr; }
    if (used[page] & 4) return -ENOMEM;  // a file's pages past the old end aren't at hand
    if (free_run(page + o, n - o)) {
        if (!commit(addr + (o << 12), (n - o) << 12)) return -errno;
        memset(&used[page + o], used[page], n - o);
        return addr;
    }
    if (!(flags & 1)) return -ENOMEM;
    u32 at = mem_map(0, new_len, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (at >= 0xfffff000u) return at;
    memcpy(g_base + at, g_base + addr, o << 12);
    mem_unmap(addr, old_len);
    return at;
}

int mem_advise(u32 addr, u32 len, int advice) {
    u64 lo = ((u64)addr + host_page - 1) & ~(u64)(host_page - 1), hi = ((u64)addr + len) & ~(u64)(host_page - 1);
    if (advice == MADV_DONTNEED) {  // the guest counts on reading zeros afterwards
        std::lock_guard<std::recursive_mutex> l(mu);
        if (used[addr >> 12] & 4) return 0;
        if (lo >= hi) { memset(g_base + addr, 0, len); return 0; }
        memset(g_base + addr, 0, lo - addr);
        memset(g_base + hi, 0, (u64)addr + len - hi);
    }
    if (lo < hi && advice <= 4) madvise(g_base + lo, hi - lo, advice);
    return 0;
}

bool mem_mapped(u32 a) { return used[a >> 12]; }

void mem_name(u32 a, u32 len, const char* name) {
    std::lock_guard<std::recursive_mutex> l(mu);
    names[a] = {len, name};
}

void mem_name_code(const char* name) {
    std::lock_guard<std::recursive_mutex> l(mu);
    for (auto& f : fresh_code) if (used[f.first >> 12]) names[f.first] = {f.second, name};
    fresh_code.clear();
}

std::string mem_where(u32 a) {
    std::lock_guard<std::recursive_mutex> l(mu);
    auto it = names.upper_bound(a);
    char b[300];
    if (it != names.begin() && a < (--it)->first + it->second.first) snprintf(b, sizeof b, "%s+0x%x", it->second.second.c_str(), a - it->first);
    else snprintf(b, sizeof b, "0x%08x", a);
    return b;
}

// Power-of-two blocks, each with its size class in the 16 bytes before it.
static std::mutex bmu;
static std::vector<u32> spare[33];
static u32 chunk, chunk_end;
u32 bmalloc(u32 n) {
    int k = 5;
    while (k < 31 && (1u << k) < n + 16) k++;
    std::lock_guard<std::mutex> l(bmu);
    u32 p;
    if (!spare[k].empty()) p = spare[k].back(), spare[k].pop_back();
    else if (k >= 20) {
        p = mem_map(0, 1u << k, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
        if (p >= 0xfffff000u) return 0;
    } else {
        if (chunk + (1u << k) > chunk_end) {
            chunk = mem_map(0, 4 << 20, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
            if (chunk >= 0xfffff000u) { chunk = chunk_end = 0; return 0; }
            chunk_end = chunk + (4 << 20);
        }
        p = chunk, chunk += 1u << k;
    }
    *G<u32>(p) = (u32)k;
    return p + 16;
}
void bfree(u32 p) {
    if (!p) return;
    p -= 16;
    u32 k = *G<u32>(p);
    std::lock_guard<std::mutex> l(bmu);
    if (k >= 20) mem_unmap(p, 1u << k);
    else spare[k].push_back(p);
}
