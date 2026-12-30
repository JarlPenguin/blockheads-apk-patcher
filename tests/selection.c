/* Exercise the original constructor and the method it actually installs. */
#include <assert.h>
#include <stdint.h>
#include <string.h>

#define RTLD_NOW 2
#define RTLD_NOLOAD 4
#define __android_log_print(...) ((void)0)
#define dlopen mock_open
#define dlsym mock_symbol
static void *mock_open(const char *, int);
static void *mock_symbol(void *, const char *);

#include "worldselectionfix.c"

static int menuClass, method, installations;
static char selector[] = "selectMostRecentlyPlayedWorld";
static uint32_t offset = 0x158;

static void stock(id self, SEL cmd) { assert(0 && "forwarded the menu reset"); }
static IMP implementation = (IMP)stock;

static id lookup(const char *name) {
    assert(!strcmp(name, "MainMenuUI"));
    return &menuClass;
}
static SEL registerName(const char *name) {
    assert(!strcmp(name, selector));
    return selector;
}
static Method instanceMethod(id cls, SEL sel) {
    assert(cls == &menuClass && sel == selector);
    return &method;
}
static IMP current(Method m) {
    assert(m == &method);
    return implementation;
}
static IMP replace(Method m, IMP next) {
    IMP old = current(m);
    implementation = next;
    installations++;
    return old;
}
static void *mock_open(const char *name, int flags) {
    assert(flags == (RTLD_NOW | RTLD_NOLOAD));
    assert(!strcmp(name, "libSystem.so") || !strcmp(name, "libApplication.so"));
    return (void *)name;
}
static void *mock_symbol(void *library, const char *name) {
    if (!strcmp(library, "libApplication.so")) {
        assert(!strcmp(name, "OBJC_IVAR_$_MainMenuUI.currentWorldIndex"));
        return &offset;
    }
    if (!strcmp(name, "sel_registerName")) return (void *)registerName;
    if (!strcmp(name, "objc_getClass")) return (void *)lookup;
    if (!strcmp(name, "class_getInstanceMethod")) return (void *)instanceMethod;
    if (!strcmp(name, "method_getImplementation")) return (void *)current;
    if (!strcmp(name, "method_setImplementation")) return (void *)replace;
    return NULL;
}

int main(void) {
    assert(installations == 1 && g_origMenuReset == (IMP)stock);
    assert(install() && installations == 1);
    for (int index = -2; index <= 8; ++index) {
        int menu[128], before[128];
        memset(menu, 0x55, sizeof menu);
        menu[offset / sizeof(int)] = index;
        memcpy(before, menu, sizeof menu);
        for (int i = 0; i < 3; ++i)
            ((void (*)(id, SEL))implementation)(menu, selector);
        assert(!memcmp(menu, before, sizeof menu));
    }
}
