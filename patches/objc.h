/* What the libraries in this folder share: the game's Objective-C runtime, looked up by name, and Java. */
#pragma once
#include <android/log.h>
#include <dlfcn.h>
#include <jni.h>

#define LOGE(...) __android_log_print(ANDROID_LOG_ERROR, TAG, __VA_ARGS__)
#define COUNT(a) (int)(sizeof a / sizeof *a)

typedef void *id, *SEL, *IMP;
typedef signed char BOOL;
typedef struct { float x, y; } Point;
typedef struct { float w, h; } Size;
typedef struct { float x, y, w, h; } Rect;

static void *app, *sys;                       /* libApplication (the game and UIKit) and libSystem */
static id (*getClass)(const char *), (*method)(id, SEL), (*getIvar)(id, const char *), (*assocGet)(id, const void *);
static IMP (*getImp)(id), (*setImp)(id, IMP);
static const char *(*types)(id);
static SEL (*sel)(const char *);
static int (*offsetOf)(id);
static BOOL (*addMethod)(id, SEL, IMP, const char *);
static void (*assocSet)(id, const void *, id, unsigned long);
static void *msgSend;
static void (*msgSendStret)(void *, id, SEL);  /* for methods that return a struct */
static JavaVM *vm;

#define SEND(ret, ...) ((ret (*)(id, SEL, ##__VA_ARGS__))msgSend)
#define IVAR(type, self, at) (*(type *)((char *)(self) + (at)))

static inline id str(const char *s) { return SEND(id, const char *)(getClass("NSString"), sel("stringWithUTF8String:"), s); }
static inline const char *utf8(id s) { return s ? SEND(const char *)(s, sel("UTF8String")) : ""; }

/* Java here, or 0. A pending exception would break the next call: jdone() says what it was and drops it. */
static inline JNIEnv *jenv(void) { JNIEnv *e; return (*vm)->GetEnv(vm, (void **)&e, JNI_VERSION_1_6) == JNI_OK ? e : 0; }
static inline void jdone(JNIEnv *e) { if ((*e)->ExceptionCheck(e)) { (*e)->ExceptionDescribe(e); (*e)->ExceptionClear(e); } }

typedef struct { const char *cls, *sel; void *hook, *orig; } Hook;  /* orig: a pointer to a function pointer, or 0 */
typedef struct { const char *cls, *name; int *at; } Ivar;

/* Everything is looked up before anything changes: a fix goes in whole or not at all. */
static int install(const char *what, const Hook *h, int hooks, const Ivar *v, int ivars) {
    for (int i = 0; i < ivars; i++) {
        id c = getClass(v[i].cls), iv = c ? getIvar(c, v[i].name) : 0;
        if (!iv) { LOGE("%s: %s.%s not found", what, v[i].cls, v[i].name); return 0; }
        *v[i].at = offsetOf(iv);
    }
    for (int i = 0; i < hooks; i++) {
        id c = getClass(h[i].cls);
        if (!c || !method(c, sel(h[i].sel))) { LOGE("%s: -[%s %s] not found", what, h[i].cls, h[i].sel); return 0; }
    }
    for (int i = 0; i < hooks; i++) {
        id c = getClass(h[i].cls), m = method(c, sel(h[i].sel));
        IMP old = getImp(m);
        if (h[i].orig) *(IMP *)h[i].orig = old;
        /* a method it inherits is added to it, so that the other classes keep theirs */
        if (!addMethod(c, sel(h[i].sel), h[i].hook, types(m))) setImp(m, h[i].hook);
    }
    return 1;
}
#define INSTALL(what, h, v) install(what, h, COUNT(h), v, COUNT(v))

static int start(JavaVM *v) {
    struct { const char *name; void *to; } f[] = {
        {"objc_getClass", &getClass}, {"class_getInstanceMethod", &method}, {"objc_getAssociatedObject", &assocGet},
        {"class_getInstanceVariable", &getIvar}, {"ivar_getOffset", &offsetOf},
        {"method_getImplementation", &getImp}, {"method_setImplementation", &setImp}, {"method_getTypeEncoding", &types},
        {"sel_registerName", &sel}, {"class_addMethod", &addMethod}, {"objc_setAssociatedObject", &assocSet},
        {"objc_msgSend", &msgSend}, {"objc_msgSend_stret", &msgSendStret}};
    vm = v;
    app = dlopen("libApplication.so", RTLD_NOW);
    sys = dlopen("libSystem.so", RTLD_NOW);
    if (!app || !sys) { LOGE("libraries not found"); return 0; }
    for (int i = 0; i < COUNT(f); i++) if (!(*(void **)f[i].to = dlsym(sys, f[i].name))) { LOGE("%s not found", f[i].name); return 0; }
    return 1;
}
