// What the 64-bit stand-ins of the game's libraries call, and the small host services that
// don't belong anywhere else.
#include "rt.h"
#include <dlfcn.h>
#include <fcntl.h>
#include <netdb.h>
#include <sys/mman.h>
#include <sys/system_properties.h>
#include <unistd.h>
#include <algorithm>
#include <mutex>

void jni_library(u32 handle);
void jni_tables();
u32 jni_on_load(u32 fn);

static void on_log(Cpu* c) {
    __android_log_write((int)c->arg(0), c->arg(1) ? G<char>(c->arg(1)) : "game", c->arg(2) ? G<char>(c->arg(2)) : "");
    c->r(0) = 1;
}
static void on_prop(Cpu* c) {
    // the game asks about itself: it's running on an ARMv7 Android, whatever is underneath
    std::string name = G<char>(c->arg(0));
    char v[PROP_VALUE_MAX] = "";
    if (name == "ro.product.cpu.abi" || name == "ro.product.cpu.abilist" || name == "ro.product.cpu.abilist32") strcpy(v, "armeabi-v7a");
    else if (name != "ro.product.cpu.abi2" && name != "ro.product.cpu.abilist64" && name.compare(0, 5, "libc.") && name.compare(0, 6, "debug.")) __system_property_get(name.c_str(), v);
    strcpy(G<char>(c->arg(1)), v);
    c->r(0) = (u32)strlen(v);
}
static void on_gai(Cpu* c) {
    struct { int flags, family, type, protocol; }* h = G<std::remove_pointer_t<decltype(h)>>(c->arg(2));
    struct Found { int count; char canon[256]; struct { int flags, family, type, protocol, len; char addr[28]; } a[32]; }* f = G<Found>(c->arg(3));
    addrinfo hints = {}, *r = nullptr;
    if (h) hints.ai_flags = h->flags, hints.ai_family = h->family, hints.ai_socktype = h->type, hints.ai_protocol = h->protocol;
    int e = getaddrinfo(G<char>(c->arg(0)), G<char>(c->arg(1)), h ? &hints : nullptr, &r);
    for (addrinfo* a = r; !e && a && f->count < 32; a = a->ai_next) {
        if (a->ai_addrlen > 28) continue;
        if (a->ai_canonname && !f->canon[0]) strlcpy(f->canon, a->ai_canonname, sizeof f->canon);
        auto& o = f->a[f->count++];
        o.flags = a->ai_flags, o.family = a->ai_family, o.type = a->ai_socktype, o.protocol = a->ai_protocol, o.len = (int)a->ai_addrlen;
        memcpy(o.addr, a->ai_addr, a->ai_addrlen);
    }
    if (r) freeaddrinfo(r);
    c->r(0) = (u32)e;
}

static bool start(JavaVM* vm, const std::string& libs, std::string* err) {
    mem_init();
    trap_set(TRAP_LOG, on_log, true);
    trap_set(TRAP_PROP, on_prop, true);
    trap_set(TRAP_GAI, on_gai, false);
    jni_init(vm);
    gles_init();
    if (!guest_boot(libs, err)) return false;
    jni_tables();
    return true;
}

// Called by JNI_OnLoad of each stand-in, in the order the game's Java side loads them.
extern "C" __attribute__((visibility("default"))) jint bhrt_load(JavaVM* vm, const char* name) {
    static std::string dir, err;
    static std::once_flag once;
    std::call_once(once, [&] {
        Dl_info i;
        dladdr((void*)bhrt_load, &i);  // <app>/lib/<abi>/libbhrt.so
        std::string p = i.dli_fname;
        for (int k = 0; k < 3; k++) p.resize(p.rfind('/'));
        dir = p + "/base.apk!/lib/armeabi-v7a";
        if (!start(vm, dir, &err)) LOGE("%s", err.c_str());
    });
    u32 h = err.empty() ? guest_dlopen((dir + "/" + name).c_str(), &err) : 0;
    if (!h) {
        LOGE("%s: %s", name, err.c_str());
        return JNI_ERR;
    }
    jni_library(h);
    u32 f = guest_dlsym(h, "JNI_OnLoad");
    if (f) jni_on_load(f);
    return JNI_VERSION_1_6;
}

#ifdef BHRT_TEST
int main(int argc, char** argv) {  // bhtest <dir with libguesttest.so> [apk]
    std::string err, dir = argv[1];
    if (!start(nullptr, argc > 2 ? std::string(argv[2]) + "!/lib/armeabi-v7a" : dir, &err)) { printf("boot: %s\n", err.c_str()); return 1; }
    u32 h = guest_dlopen((dir + "/libguesttest.so").c_str(), &err);
    if (!h) { printf("dlopen: %s\n", err.c_str()); return 1; }
    u32 f = guest_dlsym(h, "selftest"), p = bmalloc(300);
    strcpy(G<char>(p), dir.c_str());
    int line = (int)cpu_here()->call(f, {p});
    printf(line ? "FAILED at guest/test.c:%d\n" : "self-test OK\n", line);
    return line != 0;
}
#endif
