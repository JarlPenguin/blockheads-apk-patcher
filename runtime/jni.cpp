// The JNI both ways: the JNIEnv the game's native code calls, and the native methods its Java
// side calls (native_call, from the entry points tools/build.py generates).
#include "rt.h"
#include "natives.h"
#include <android/bitmap.h>
#include <pthread.h>
#include <unistd.h>
#include <cmath>
#include <map>
#include <mutex>
#include <unordered_map>

JavaVM* g_vm;
static u32 g_env, g_vmobj;
#ifdef BHRT_DEBUG
bool g_trace;  // adb shell setprop debug.bhrt.dump trace
#endif

static JNIEnv* env_here(bool attach = false) {
    thread_local JNIEnv* e = nullptr;
    if (!e && g_vm->GetEnv((void**)&e, JNI_VERSION_1_6) != JNI_OK) {
        e = nullptr;
        if (attach) {
            char name[16] = {};
            pthread_getname_np(pthread_self(), name, sizeof name);
            JavaVMAttachArgs a = {JNI_VERSION_1_6, name, nullptr};
            if (g_vm->AttachCurrentThread(&e, &a) != JNI_OK) e = nullptr;
        }
    }
    JNIEnv* r = e;
    if (!attach && !r) return nullptr;
    return r;
}

// --- references. Host ones are 64-bit pointers, so the guest gets numbers: (index+1)*4 + kind.
static std::mutex ref_mu;
struct Table { std::vector<jobject> v; std::vector<u32> spare; };
static Table globals, weaks;
static u32 add_local(Cpu* c, jobject o) {
    if (!o) return 0;
    c->locals.push_back(o);
    return (u32)c->locals.size() << 2 | 1;
}
static u32 add_shared(Table& t, u32 kind, jobject o) {
    if (!o) return 0;
    std::lock_guard<std::mutex> l(ref_mu);
    u32 i;
    if (!t.spare.empty()) i = t.spare.back(), t.spare.pop_back(), t.v[i] = o;
    else i = (u32)t.v.size(), t.v.push_back(o);
    return (i + 1) << 2 | kind;
}
static jobject ref(Cpu* c, u32 h) {
    if (!h) return nullptr;
    u32 i = (h >> 2) - 1;
    if ((h & 3) == 1) { if (i < c->locals.size()) return c->locals[i]; }
    else {
        std::lock_guard<std::mutex> l(ref_mu);
        Table& t = (h & 3) == 2 ? globals : weaks;
        if ((h & 3) >= 2 && i < t.v.size()) return t.v[i];
    }
    LOGE("bad reference %08x from %s", h, mem_where(c->r(14)).c_str());
    return nullptr;
}
static jobject drop_shared(Table& t, u32 h) {
    std::lock_guard<std::mutex> l(ref_mu);
    u32 i = (h >> 2) - 1;
    if (!h || i >= t.v.size() || !t.v[i]) return nullptr;
    jobject o = t.v[i];
    t.v[i] = nullptr, t.spare.push_back(i);
    return o;
}

// --- methods and fields: 64-bit too, kept once each with their parameter types
struct Member { void* id; std::string params; char ret; std::string name; };
static std::vector<Member*> members;
static std::unordered_map<void*, u32> member_of;
static std::string params_of(const char* sig, char* ret) {
    std::string out;
    if (*sig != '(') { *ret = *sig; return out; }
    for (sig++; *sig && *sig != ')'; sig++) {
        char k = *sig == '[' ? 'L' : *sig;
        while (*sig == '[') sig++;
        if (*sig == 'L') { k = 'L'; while (*sig && *sig != ';') sig++; }
        out += k;
    }
    *ret = *sig ? (sig[1] == '[' ? 'L' : sig[1]) : 'V';
    return out;
}
static u32 add_member(void* id, const char* name, const char* sig) {
    if (!id) return 0;
    std::lock_guard<std::mutex> l(ref_mu);
    u32& h = member_of[id];
    if (!h) { auto m = new Member{id, "", 0, name}; m->params = params_of(sig, &m->ret); members.push_back(m); h = (u32)members.size() << 2; }
    return h;
}
static Member* member(Cpu* c, u32 h) {
    std::lock_guard<std::mutex> l(ref_mu);
    u32 i = (h >> 2) - 1;
    if (!h || i >= members.size()) guest_crash(c, "JNI call with a method or field that doesn't exist");
    return members[i];
}

// --- arguments, in the three ways C passes them
static std::vector<jvalue> values(Cpu* c, Member* m, int form, int first) {
    std::vector<jvalue> v(m->params.size() + 1);
    u32 list = c->arg(first);
    int reg = first;
    for (size_t i = 0; i < m->params.size(); i++) {
        char k = m->params[i];
        bool wide = k == 'J' || k == 'D' || k == 'F';  // floats travel as doubles in varargs
        u32 lo = 0, hi = 0;
        if (form == 0) {
            if (wide && (reg & 1)) reg++;
            lo = c->arg(reg++);
            if (wide) hi = c->arg(reg++);
        } else if (form == 1) {
            if (wide) list = (list + 7) & ~7u;
            lo = *G<u32>(list), list += 4;
            if (wide) hi = *G<u32>(list), list += 4;
        } else lo = G<u32>(list)[0], hi = G<u32>(list)[1], list += 8;
        u64 w = lo | (u64)hi << 32;
        switch (k) {
        case 'L': v[i].l = ref(c, lo); break;
        case 'Z': v[i].z = (lo & 0xff) != 0; break;
        case 'B': v[i].b = (jbyte)lo; break;
        case 'C': v[i].c = (jchar)lo; break;
        case 'S': v[i].s = (jshort)lo; break;
        case 'I': v[i].i = (jint)lo; break;
        case 'J': v[i].j = (jlong)w; break;
        case 'D': memcpy(&v[i].d, &w, 8); break;
        case 'F': if (form == 2) memcpy(&v[i].f, &lo, 4); else { double d; memcpy(&d, &w, 8); v[i].f = (float)d; } break;
        }
    }
    return v;
}
static void give(Cpu* c, char k, jvalue v) {
    switch (k) {
    case 'V': break;
    case 'L': c->r(0) = add_local(c, v.l); break;
    case 'Z': c->r(0) = v.z; break;
    case 'B': c->r(0) = (u32)(int32_t)v.b; break;
    case 'C': c->r(0) = v.c; break;
    case 'S': c->r(0) = (u32)(int32_t)v.s; break;
    case 'J': case 'D': c->set64((u64)v.j); break;
    default: c->r(0) = (u32)v.i; break;  // int, and a float's bits
    }
}
static const char kTypes[] = "LZBCSIJFDV";

static void call_method(Cpu* c, JNIEnv* e, int type, int form, int kind) {  // kind: 0 virtual, 1 nonvirtual, 2 static
    jobject o = ref(c, c->arg(1));
    int at = kind == 1 ? 3 : 2;
    jclass k = kind == 1 ? (jclass)ref(c, c->arg(2)) : (jclass)o;
    Member* m = member(c, c->arg(at));
    auto v = values(c, m, form, at + 1);
    auto id = (jmethodID)m->id;
    const jvalue* a = v.data();
    jvalue r = {};
#ifdef BHRT_DEBUG
    if (g_trace) LOGI("jni call %s from %s", m->name.c_str(), mem_where(c->r(14)).c_str());
#endif
    if (!o) { LOGE("JNI call on null from %s", mem_where(c->r(14)).c_str()); c->set64(0); return; }
#define T(ch, N, f) case ch: r.f = kind == 0 ? e->Call##N##MethodA(o, id, a) : kind == 1 ? e->CallNonvirtual##N##MethodA(o, k, id, a) : e->CallStatic##N##MethodA(k, id, a); break;
    switch (kTypes[type]) {
    T('L', Object, l) T('Z', Boolean, z) T('B', Byte, b) T('C', Char, c) T('S', Short, s) T('I', Int, i) T('J', Long, j) T('F', Float, f) T('D', Double, d)
    case 'V': kind == 0 ? e->CallVoidMethodA(o, id, a) : kind == 1 ? e->CallNonvirtualVoidMethodA(o, k, id, a) : e->CallStaticVoidMethodA(k, id, a); break;
    }
#undef T
    give(c, kTypes[type], r);
}

static void get_field(Cpu* c, JNIEnv* e, int type, bool is_static) {
    jobject o = ref(c, c->arg(1));
    auto id = (jfieldID)member(c, c->arg(2))->id;
    jvalue r = {};
#define T(ch, N, f) case ch: r.f = is_static ? e->GetStatic##N##Field((jclass)o, id) : e->Get##N##Field(o, id); break;
    switch (kTypes[type]) { T('L', Object, l) T('Z', Boolean, z) T('B', Byte, b) T('C', Char, c) T('S', Short, s) T('I', Int, i) T('J', Long, j) T('F', Float, f) T('D', Double, d) }
#undef T
    give(c, kTypes[type], r);
}
static void set_field(Cpu* c, JNIEnv* e, int type, bool is_static) {
    jobject o = ref(c, c->arg(1));
    auto id = (jfieldID)member(c, c->arg(2))->id;
    u32 lo = c->arg(3);
    u64 w = c->arg(4) | (u64)c->arg(5) << 32;  // 64-bit values are aligned, so they skip r3
    double d; float f;
    memcpy(&d, &w, 8), memcpy(&f, &lo, 4);
#define T(ch, N, v) case ch: is_static ? e->SetStatic##N##Field((jclass)o, id, v) : e->Set##N##Field(o, id, v); break;
    switch (kTypes[type]) { T('L', Object, ref(c, lo)) T('Z', Boolean, (jboolean)((lo & 0xff) != 0)) T('B', Byte, (jbyte)lo) T('C', Char, (jchar)lo) T('S', Short, (jshort)lo) T('I', Int, (jint)lo) T('J', Long, (jlong)w) T('F', Float, f) T('D', Double, d) }
#undef T
}

// --- arrays: the guest works on a copy
static const int kSize[] = {1, 1, 2, 2, 4, 8, 4, 8};  // boolean byte char short int long float double
static void region(JNIEnv* e, int type, jarray a, jsize from, jsize n, void* p, bool set) {
#define T(i, N, t) case i: set ? e->Set##N##ArrayRegion((t##Array)a, from, n, (const t*)p) : e->Get##N##ArrayRegion((t##Array)a, from, n, (t*)p); break;
    switch (type) { T(0, Boolean, jboolean) T(1, Byte, jbyte) T(2, Char, jchar) T(3, Short, jshort) T(4, Int, jint) T(5, Long, jlong) T(6, Float, jfloat) T(7, Double, jdouble) }
#undef T
}
static u32 elements(Cpu* c, JNIEnv* e, int type, jarray a, u32 is_copy) {
    if (!a) return 0;
    jsize n = e->GetArrayLength(a);
    u32 p = bmalloc((u32)n * (u32)kSize[type] + 8);
    if (p && n) region(e, type, a, 0, n, G(p), false);
    if (is_copy) *G<uint8_t>(is_copy) = 1;
    (void)c;
    return p;
}
static void release(JNIEnv* e, int type, jarray a, u32 p, u32 mode) {
    if (!a || !p) return;
    if (mode != JNI_ABORT) region(e, type, a, 0, e->GetArrayLength(a), G(p), true);
    if (mode != JNI_COMMIT) bfree(p);
}
static int array_type(JNIEnv* e, jarray a) {
    static jclass k[8];
    static std::once_flag once;
    std::call_once(once, [&] { const char* n[] = {"[Z", "[B", "[C", "[S", "[I", "[J", "[F", "[D"}; for (int i = 0; i < 8; i++) { jclass l = e->FindClass(n[i]); k[i] = (jclass)e->NewGlobalRef(l); e->DeleteLocalRef(l); } });
    for (int i = 0; i < 8; i++) if (e->IsInstanceOf(a, k[i])) return i;
    return 1;
}

static u32 copy_out(const void* s, u32 n) { u32 p = bmalloc(n + 2); memcpy(G(p), s, n); memset(G<char>(p) + n, 0, 2); return p; }

// Native methods the guest registers by hand instead of exporting them by name.
static std::mutex nat_mu;
static u32 native_fn[NATIVE_COUNT];
static std::vector<u32> libs;
void jni_library(u32 handle) { std::lock_guard<std::mutex> l(nat_mu); libs.push_back(handle); }

static jint register_natives(Cpu* c, JNIEnv* e, jclass k, u32 list, int n) {
    jclass kk = e->FindClass("java/lang/Class");
    auto s = (jstring)e->CallObjectMethod(k, e->GetMethodID(kk, "getName", "()Ljava/lang/String;"));
    const char* u = e->GetStringUTFChars(s, nullptr);
    std::string name = u;
    e->ReleaseStringUTFChars(s, u);
    e->DeleteLocalRef(s), e->DeleteLocalRef(kk);
    (void)c;
    for (int i = 0; i < n; i++) {
        u32* m = G<u32>(list) + i * 3;
        bool found = false;
        for (int j = 0; j < NATIVE_COUNT; j++)
            if (name == g_natives[j].cls && !strcmp(g_natives[j].name, G<char>(m[0])) && !strcmp(g_natives[j].sig, G<char>(m[1]))) native_fn[j] = m[2], found = true;
        if (!found) LOGE("RegisterNatives: %s.%s%s isn't in the dex", name.c_str(), G<char>(m[0]), G<char>(m[1]));
    }
    return JNI_OK;
}

static void jni_trap(Cpu* c, int f) {
    JNIEnv* e = env_here();
    if (!e) { LOGE("JNI function %d on a thread that isn't attached, from %s", f, mem_where(c->r(14)).c_str()); e = env_here(true); }
    auto O = [&](int i) { return ref(c, c->arg(i)); };
    auto S = [&](int i) { return G<char>(c->arg(i)); };
    auto L = [&](jobject o) { c->r(0) = add_local(c, o); };
    if (f >= 34 && f <= 63) return call_method(c, e, (f - 34) / 3, (f - 34) % 3, 0);
    if (f >= 64 && f <= 93) return call_method(c, e, (f - 64) / 3, (f - 64) % 3, 1);
    if (f >= 114 && f <= 143) return call_method(c, e, (f - 114) / 3, (f - 114) % 3, 2);
    if (f >= 95 && f <= 103) return get_field(c, e, f - 95, false);
    if (f >= 104 && f <= 112) return set_field(c, e, f - 104, false);
    if (f >= 145 && f <= 153) return get_field(c, e, f - 145, true);
    if (f >= 154 && f <= 162) return set_field(c, e, f - 154, true);
    if (f >= 183 && f <= 190) { c->r(0) = elements(c, e, f - 183, (jarray)O(1), c->arg(2)); return; }
    if (f >= 191 && f <= 198) return release(e, f - 191, (jarray)O(1), c->arg(2), c->arg(3));
    if (f >= 199 && f <= 214) {
        jsize n = (jsize)c->arg(3);
        return region(e, (f - 199) % 8, (jarray)O(1), (jsize)c->arg(2), n, G(c->arg(4)), f >= 207);
    }
    switch (f) {
    case 4: c->r(0) = JNI_VERSION_1_6; break;
    case 6: L(e->FindClass(S(1))); break;
    case 10: L(e->GetSuperclass((jclass)O(1))); break;
    case 11: c->r(0) = e->IsAssignableFrom((jclass)O(1), (jclass)O(2)); break;
    case 13: c->r(0) = (u32)e->Throw((jthrowable)O(1)); break;
    case 14: c->r(0) = (u32)e->ThrowNew((jclass)O(1), S(2)); break;
    case 15: L(e->ExceptionOccurred()); break;
    case 16: e->ExceptionDescribe(); break;
    case 17: e->ExceptionClear(); break;
    case 18: guest_crash(c, S(1));
    case 19: {  // the marker says where PopLocalFrame has to cut
        c->r(0) = (u32)e->PushLocalFrame((jint)c->arg(1));
        c->locals.push_back((jobject)1);
        break;
    }
    case 20: {
        jobject o = e->PopLocalFrame(O(1));
        while (!c->locals.empty() && c->locals.back() != (jobject)1) c->locals.pop_back();
        if (!c->locals.empty()) c->locals.pop_back();
        L(o);
        break;
    }
    case 21: c->r(0) = add_shared(globals, 2, e->NewGlobalRef(O(1))); break;
    case 22: if (jobject o = drop_shared(globals, c->arg(1))) e->DeleteGlobalRef(o); break;
    case 23: {
        u32 h = c->arg(1), i = (h >> 2) - 1;
        if ((h & 3) != 1 || i >= c->locals.size() || !c->locals[i]) break;
        e->DeleteLocalRef(c->locals[i]);
        c->locals[i] = nullptr;
        while (c->locals.size() > c->frame && !c->locals.back()) c->locals.pop_back();
        break;
    }
    case 24: c->r(0) = e->IsSameObject(O(1), O(2)); break;
    case 25: L(e->NewLocalRef(O(1))); break;
    case 26: c->r(0) = (u32)e->EnsureLocalCapacity((jint)c->arg(1)); break;
    case 27: L(e->AllocObject((jclass)O(1))); break;
    case 28: case 29: case 30: { Member* m = member(c, c->arg(2)); auto v = values(c, m, f - 28, 3); L(e->NewObjectA((jclass)O(1), (jmethodID)m->id, v.data())); break; }
    case 31: L(e->GetObjectClass(O(1))); break;
    case 32: c->r(0) = e->IsInstanceOf(O(1), (jclass)O(2)); break;
    case 33: c->r(0) = add_member(e->GetMethodID((jclass)O(1), S(2), S(3)), S(2), S(3)); break;
    case 94: c->r(0) = add_member(e->GetFieldID((jclass)O(1), S(2), S(3)), S(2), S(3)); break;
    case 113: c->r(0) = add_member(e->GetStaticMethodID((jclass)O(1), S(2), S(3)), S(2), S(3)); break;
    case 144: c->r(0) = add_member(e->GetStaticFieldID((jclass)O(1), S(2), S(3)), S(2), S(3)); break;
    case 163: L(e->NewString(G<jchar>(c->arg(1)), (jsize)c->arg(2))); break;
    case 164: c->r(0) = (u32)e->GetStringLength((jstring)O(1)); break;
    case 165: case 224: {
        auto s = (jstring)O(1);
        const jchar* p = s ? e->GetStringChars(s, nullptr) : nullptr;
        c->r(0) = p ? copy_out(p, (u32)e->GetStringLength(s) * 2) : 0;
        if (p) e->ReleaseStringChars(s, p);
        break;
    }
    case 167: L(e->NewStringUTF(S(1))); break;
    case 168: c->r(0) = (u32)e->GetStringUTFLength((jstring)O(1)); break;
    case 169: {
        auto s = (jstring)O(1);
        u32 is_copy = c->arg(2);
        const char* p = s ? e->GetStringUTFChars(s, nullptr) : nullptr;
        c->r(0) = p ? copy_out(p, (u32)strlen(p)) : 0;
        if (p) e->ReleaseStringUTFChars(s, p);
        if (is_copy) *G<uint8_t>(is_copy) = 1;
        break;
    }
    case 166: case 170: case 225: bfree(c->arg(2)); break;
    case 171: c->r(0) = (u32)e->GetArrayLength((jarray)O(1)); break;
    case 172: L(e->NewObjectArray((jsize)c->arg(1), (jclass)O(2), O(3))); break;
    case 173: L(e->GetObjectArrayElement((jobjectArray)O(1), (jsize)c->arg(2))); break;
    case 174: e->SetObjectArrayElement((jobjectArray)O(1), (jsize)c->arg(2), O(3)); break;
    case 175: L(e->NewBooleanArray((jsize)c->arg(1))); break;
    case 176: L(e->NewByteArray((jsize)c->arg(1))); break;
    case 177: L(e->NewCharArray((jsize)c->arg(1))); break;
    case 178: L(e->NewShortArray((jsize)c->arg(1))); break;
    case 179: L(e->NewIntArray((jsize)c->arg(1))); break;
    case 180: L(e->NewLongArray((jsize)c->arg(1))); break;
    case 181: L(e->NewFloatArray((jsize)c->arg(1))); break;
    case 182: L(e->NewDoubleArray((jsize)c->arg(1))); break;
    case 215: c->r(0) = (u32)register_natives(c, e, (jclass)O(1), c->arg(2), (int)c->arg(3)); break;
    case 216: c->r(0) = 0; break;
    case 217: c->r(0) = (u32)e->MonitorEnter(O(1)); break;
    case 218: c->r(0) = (u32)e->MonitorExit(O(1)); break;
    case 219: *G<u32>(c->arg(1)) = g_vmobj; c->r(0) = 0; break;
    case 220: e->GetStringRegion((jstring)O(1), (jsize)c->arg(2), (jsize)c->arg(3), G<jchar>(c->arg(4))); break;
    case 221: e->GetStringUTFRegion((jstring)O(1), (jsize)c->arg(2), (jsize)c->arg(3), G<char>(c->arg(4))); break;
    case 222: { auto a = (jarray)O(1); c->r(0) = a ? elements(c, e, array_type(e, a), a, c->arg(2)) : 0; break; }
    case 223: { auto a = (jarray)O(1); if (a) release(e, array_type(e, a), a, c->arg(2), c->arg(3)); break; }
    case 226: c->r(0) = add_shared(weaks, 3, e->NewWeakGlobalRef(O(1))); break;
    case 227: if (jobject o = drop_shared(weaks, c->arg(1))) e->DeleteWeakGlobalRef((jweak)o); break;
    case 228: c->r(0) = e->ExceptionCheck(); break;
    case 229: { u64 n = c->arg(2) | (u64)c->arg(3) << 32; L(e->NewDirectByteBuffer(G(c->arg(1)), (jlong)n)); break; }
    case 230: {
        void* p = e->GetDirectBufferAddress(O(1));
        if (p && !in_arena(p)) LOGE("a direct buffer made by Java is out of the guest's reach, from %s", mem_where(c->r(14)).c_str());
        c->r(0) = p && in_arena(p) ? H2G(p) : 0;
        break;
    }
    case 231: c->set64((u64)e->GetDirectBufferCapacity(O(1))); break;
    case 232: c->r(0) = !c->arg(1) ? 0 : c->arg(1) & 3; break;
    default: { char b[48]; snprintf(b, sizeof b, "JNI function %d isn't implemented", f); guest_crash(c, b); }
    }
}
template <int F> static void jni_fn(Cpu* c) { jni_trap(c, F); }
template <int... F> static void set_jni(std::integer_sequence<int, F...>) { (trap_set(TRAP_JNI + F, jni_fn<F>, false), ...); }

template <int F> static void vm_fn(Cpu* c) {
    switch (F) {
    case 4: case 7: { JNIEnv* e = env_here(true); if (e && c->arg(1)) *G<u32>(c->arg(1)) = g_env; c->r(0) = e ? 0 : (u32)JNI_ERR; break; }
    case 5: c->r(0) = 0; break;  // the thread lets go when it ends: detaching here would drop references still in use
    case 6: { JNIEnv* e = env_here(); if (c->arg(1)) *G<u32>(c->arg(1)) = e ? g_env : 0; c->r(0) = e ? 0 : (u32)JNI_EDETACHED; break; }
    default: c->r(0) = (u32)JNI_ERR;
    }
}

// --- bitmaps: the pixels are Java's, so the guest draws on a copy that goes back at unlock
struct Locked { u32 p; void* host; u32 bytes; };
static std::map<std::pair<u32, u32>, Locked> locked;  // by thread and reference
static void bitmap_info(Cpu* c) { c->r(0) = (u32)AndroidBitmap_getInfo(env_here(), ref(c, c->arg(1)), G<AndroidBitmapInfo>(c->arg(2))); }
static void bitmap_lock(Cpu* c) {
    JNIEnv* e = env_here();
    jobject b = ref(c, c->arg(1));
    AndroidBitmapInfo i;
    void* host = nullptr;
    int r = AndroidBitmap_getInfo(e, b, &i);
    if (!r) r = AndroidBitmap_lockPixels(e, b, &host);
    if (!r) {
        u32 n = i.stride * i.height, p = bmalloc(n);
        memcpy(G(p), host, n);
        std::lock_guard<std::mutex> l(ref_mu);
        locked[{(u32)gettid(), c->arg(1)}] = {p, host, n};
        *G<u32>(c->arg(2)) = p;
    }
    c->r(0) = (u32)r;
}
static void bitmap_unlock(Cpu* c) {
    Locked k = {};
    {
        std::lock_guard<std::mutex> l(ref_mu);
        auto it = locked.find({(u32)gettid(), c->arg(1)});
        if (it != locked.end()) k = it->second, locked.erase(it);
    }
    if (k.p) memcpy(k.host, G(k.p), k.bytes), bfree(k.p);
    c->r(0) = (u32)AndroidBitmap_unlockPixels(env_here(), ref(c, c->arg(1)));
}

void jni_init(JavaVM* vm) {
    g_vm = vm;
    set_jni(std::make_integer_sequence<int, 233>());
    trap_set(TRAP_VM + 3, vm_fn<3>, false), trap_set(TRAP_VM + 4, vm_fn<4>, false), trap_set(TRAP_VM + 5, vm_fn<5>, false);
    trap_set(TRAP_VM + 6, vm_fn<6>, false), trap_set(TRAP_VM + 7, vm_fn<7>, false);
    trap_set(TRAP_BITMAP_INFO, bitmap_info, false), trap_set(TRAP_BITMAP_LOCK, bitmap_lock, false), trap_set(TRAP_BITMAP_UNLOCK, bitmap_unlock, false);
}
void jni_tables() {
    u32 t = bmalloc(4 + 233 * 4), v = bmalloc(4 + 8 * 4);
    for (int i = 0; i < 233; i++) G<u32>(t)[1 + i] = i < 4 ? 0 : trap_stub(TRAP_JNI + i);
    for (int i = 0; i < 8; i++) G<u32>(v)[1 + i] = i < 3 ? 0 : trap_stub(TRAP_VM + i);
    G<u32>(t)[0] = t + 4, G<u32>(v)[0] = v + 4;
    g_env = t, g_vmobj = v;
}
u32 jni_on_load(u32 fn) {
    Cpu* c = cpu_here();
    size_t n = c->locals.size(), f = c->frame;
    c->frame = n;
    u32 r = (u32)c->call(fn, {g_vmobj, 0});
    c->locals.resize(n), c->frame = f;
    return r;
}

jvalue native_call(int id, JNIEnv* e, jobject self, const jvalue* a) {
    const Native& m = g_natives[id];
    jvalue r = {};
    u32 fn = native_fn[id];
    if (!fn) {
        std::vector<u32> l;
        { std::lock_guard<std::mutex> g(nat_mu); l = libs; }
        for (u32 h : l) if ((fn = guest_dlsym(h, m.symbol)) || (fn = guest_dlsym(h, m.long_symbol))) break;
        if (!fn) { jclass k = e->FindClass("java/lang/UnsatisfiedLinkError"); e->ThrowNew(k, m.symbol); return r; }
        native_fn[id] = fn;
    }
    Cpu* c = cpu_here();
    size_t base = c->locals.size(), frame = c->frame;
    c->frame = base;
    u32 v[64];
    int n = 0;
    v[n++] = g_env, v[n++] = add_local(c, self);
    for (int i = 0; m.params[i] && n < 62; i++) switch (m.params[i]) {
        case 'L': v[n++] = add_local(c, a[i].l); break;
        case 'J': case 'D': n += n & 1; v[n++] = (u32)a[i].j, v[n++] = (u32)((u64)a[i].j >> 32); break;
        case 'Z': v[n++] = a[i].z; break;
        case 'B': v[n++] = (u32)(int32_t)a[i].b; break;
        case 'C': v[n++] = a[i].c; break;
        case 'S': v[n++] = (u32)(int32_t)a[i].s; break;
        default: v[n++] = (u32)a[i].i;
    }
    u64 w = c->call(fn, v, n);
    if (m.ret == 'L') r.l = ref(c, (u32)w);
    else if (m.ret == 'Z') r.z = (w & 0xff) != 0;
    else r.j = (jlong)w;
    c->locals.resize(base), c->frame = frame;
    return r;
}
