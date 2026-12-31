/* Exercise joinlinkfix.c queue hooks with type-safe MSG_* stubs. */
#include <assert.h>
#include <stddef.h>

#define RTLD_NOW 2
#define RTLD_NOLOAD 4
#define __android_log_print(...) ((void)0)
static void *no_open(const char *name, int flags) { (void)name; (void)flags; return NULL; }
static void *no_sym(void *lib, const char *name) { (void)lib; (void)name; return NULL; }
#define dlopen no_open
#define dlsym no_sym
#define dlerror() "stub"

#include "joinlinkfix.c"

enum { EVT_HANDLE = 1, EVT_RELEASE, EVT_ORIG };

struct Obj { int is_copy, refs, copies, releases; struct Obj *src; };
struct Event { int kind; struct Obj *obj; int refs; };
struct Game { unsigned char pad[0x20]; id menu; id world; };

static char selCopy[] = "copy", selRelease[] = "release";
static char selHandle[] = "handleOpenURL:", selDelayed[] = "delayedOpenURLIfNeeded";
static struct Game game;
static int menuObj, worldObj, nextCopy, nEvents;
static struct Obj urls[8], copies[8];
static struct Event events[16];

static void record(int kind, struct Obj *obj) {
    assert(nEvents < (int)(sizeof events / sizeof events[0]));
    events[nEvents++] = (struct Event){kind, obj, obj ? obj->refs : 0};
}

static id stub_id(id obj, SEL sel) {
    struct Obj *src = obj;
    assert(sel == selCopy && src && !src->is_copy && nextCopy < (int)(sizeof copies / sizeof copies[0]));
    struct Obj *copy = &copies[nextCopy++];
    *copy = (struct Obj){.is_copy = 1, .refs = 1, .src = src};
    src->copies++;
    return copy;
}

static void stub_v(id obj, SEL sel) {
    struct Obj *target = obj;
    assert(sel == selRelease && target && target->is_copy && target->refs > 0);
    target->refs--;
    target->releases++;
    record(EVT_RELEASE, target);
}

static char stub_c_id(id obj, SEL sel, id arg) {
    struct Obj *target = arg;
    assert(obj == &game && !game.world && sel == selHandle && target && target->is_copy && target->refs == 1);
    record(EVT_HANDLE, target);
    return 1;
}

static void origDelayed(id self, SEL cmd) {
    assert(self == &game && cmd == selDelayed);
    record(EVT_ORIG, NULL);
}

static void expect_delivered(struct Obj *url) {
    nEvents = 0;
    my_delayedOpenURLIfNeeded(&game, selDelayed);
    assert(nEvents == 3);
    assert(events[0].kind == EVT_HANDLE && events[0].obj == url && events[0].refs == 1);
    assert(events[1].kind == EVT_RELEASE && events[1].obj == url && events[1].refs == 0);
    assert(events[2].kind == EVT_ORIG && !g_pendingURL && url->releases == 1);
    nEvents = 0;
    my_delayedOpenURLIfNeeded(&game, selDelayed);
    assert(nEvents == 1 && events[0].kind == EVT_ORIG && url->releases == 1);
}

static void expect_dropped(struct Obj *url) {
    nEvents = 0;
    my_delayedOpenURLIfNeeded(&game, selDelayed);
    assert(nEvents == 2);
    assert(events[0].kind == EVT_RELEASE && events[0].obj == url && events[0].refs == 0);
    assert(events[1].kind == EVT_ORIG && !g_pendingURL && url->releases == 1);
    nEvents = 0;
    my_delayedOpenURLIfNeeded(&game, selDelayed);
    assert(nEvents == 1 && events[0].kind == EVT_ORIG && url->releases == 1);
}

static void expect_only_orig(void) {
    nEvents = 0;
    my_delayedOpenURLIfNeeded(&game, selDelayed);
    assert(nEvents == 1 && events[0].kind == EVT_ORIG && !g_pendingURL);
}

int main(void) {
    g_selCopy = selCopy;
    g_selRelease = selRelease;
    g_selHandleOpenURL = selHandle;
    g_origDelayedOpen = (IMP)origDelayed;
    g_ivarMainMenuUI = offsetof(struct Game, menu);
    g_ivarWorld = offsetof(struct Game, world);

    /* Replacement releases the previous copy; NULL clears the queue. */
    assert(my_VerdeHandleURI(&urls[0]) == &copies[0] && g_pendingURL == &copies[0]);
    assert(urls[0].copies == 1 && copies[0].src == &urls[0] && !nEvents);
    assert(my_VerdeHandleURI(&urls[1]) == &copies[1] && copies[0].refs == 0);
    assert(nEvents == 1 && events[0].kind == EVT_RELEASE && events[0].obj == &copies[0]);
    nEvents = 0;
    assert(my_VerdeHandleURI(NULL) == NULL && copies[1].refs == 0 && !g_pendingURL);
    assert(nEvents == 1 && events[0].kind == EVT_RELEASE && events[0].obj == &copies[1]);
    expect_only_orig();

    /* Wait while menu and world are nil, deliver once ready, then allow a repeated link. */
    assert(my_VerdeHandleURI(&urls[2]) == &copies[2]);
    for (int i = 0; i < 2; ++i) {
        nEvents = 0;
        my_delayedOpenURLIfNeeded(&game, selDelayed);
        assert(nEvents == 1 && events[0].kind == EVT_ORIG);
        assert(copies[2].refs == 1 && g_pendingURL == &copies[2]);
    }
    game.menu = &menuObj;
    expect_delivered(&copies[2]);
    assert(my_VerdeHandleURI(&urls[3]) == &copies[3] && nEvents == 1);
    expect_delivered(&copies[3]);

    /* World without menu drops on the frame; exiting does not replay it. */
    game.menu = NULL;
    game.world = &worldObj;
    assert(my_VerdeHandleURI(&urls[4]) == &copies[4]);
    expect_dropped(&copies[4]);
    game.world = NULL;
    game.menu = &menuObj;
    expect_only_orig();

    /* World with menu (loading) keeps latest-wins and drops; a new link after exit delivers. */
    game.world = &worldObj;
    assert(my_VerdeHandleURI(&urls[5]) == &copies[5]);
    nEvents = 0;
    assert(my_VerdeHandleURI(&urls[6]) == &copies[6] && copies[5].refs == 0);
    assert(nEvents == 1 && events[0].kind == EVT_RELEASE && events[0].obj == &copies[5]);
    expect_dropped(&copies[6]);
    game.world = NULL;
    expect_only_orig();
    assert(my_VerdeHandleURI(&urls[7]) == &copies[7] && nEvents == 1);
    expect_delivered(&copies[7]);

    assert(nextCopy == 8 && !g_pendingURL);
    for (int i = 0; i < nextCopy; ++i) {
        assert(urls[i].copies == 1);
        assert(copies[i].refs == 0 && copies[i].releases == 1);
    }
    return 0;
}
