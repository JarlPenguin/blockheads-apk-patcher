/* Small host stub for compactmenu.c unit tests (skips upstream objc runtime). */
#pragma once
#include <stdint.h>

#define LOGE(...) ((void)0)
#define JNIEXPORT
#define JNI_VERSION_1_6 0x00010006

typedef int32_t jint;
typedef void JavaVM;
typedef void *id, *SEL, *IMP;
typedef struct { float x, y, w, h; } Rect;
typedef struct { const char *cls, *sel; void *hook, *orig; } Hook;
typedef struct { const char *cls, *name; int *at; } Ivar;

static inline SEL sel(const char *name) { return (SEL)name; }
static inline int start(JavaVM *v) { (void)v; return 1; }
#define INSTALL(what, h, v) ((void)(what), (void)(h), (void)(v), 1)
#define IVAR(type, self, at) (*(type *)((char *)(self) + (at)))

static void mock_setFrame(id, SEL, Rect);
static unsigned long mock_count(id, SEL);
static id mock_objectAtIndex(id, SEL, unsigned long);

#define SEND(ret, ...) _Generic((ret *)0, \
    void *: mock_setFrame, \
    unsigned long *: mock_count, \
    id *: mock_objectAtIndex)
