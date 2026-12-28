/*
 * liblan.so
 *
 * THE BUG
 * -------
 * The game can host and join worlds on the local network, but on Android the
 * two buttons that lead there are never made, and its search for other players
 * never finds any: it relies on a part of iOS that isn't in the Android version.
 *
 * THE FIX
 * -------
 * The buttons are made, for menus the game already has. Android's own service
 * discovery (export/moyai/Lan.java) announces the world and finds the others,
 * under the name iPhones use. From there on it is the game's code: its list of
 * worlds, and its connection.
 */
#define TAG "LAN"
#include "objc.h"
#include <stdlib.h>
#include <string.h>

static jclass lan;
static jmethodID publish, unpublish, search, found, stop;

static void java(jmethodID m) {
    JNIEnv *e = jenv();
    if (e) { (*e)->CallStaticVoidMethod(e, lan, m); jdone(e); }
}

/* --- hosting */

static int ivPort, ivService;
static BOOL (*origServe)(id, SEL);
static BOOL serve(id self, SEL s) {
    BOOL ok = origServe(self, s);
    JNIEnv *e = ok ? jenv() : 0;
    if (!e) return ok;
    jstring name = (*e)->NewStringUTF(e, utf8(SEND(id)(IVAR(id, self, ivService), sel("name"))));
    if (name) (*e)->CallStaticVoidMethod(e, lan, publish, name, (jint)IVAR(unsigned short, self, ivPort));
    jdone(e);
    (*e)->DeleteLocalRef(e, name);
    return ok;
}
static void (*origStop)(id, SEL);
static void server_stop(id self, SEL s) { java(unpublish); origStop(self, s); }

/* The welcome page is another screen for Android, and in the background the game stops hosting: as soon as it had started.
   It makes an exception for those who join; this is the same for the host. */
static int ivServer, ivWelcome;
static void (*origBackground)(id, SEL);
static void background(id self, SEL s) {
    id server = IVAR(id, self, ivServer);
    BOOL keep = server && IVAR(BOOL, self, ivWelcome);
    if (keep) IVAR(id, self, ivServer) = 0;
    origBackground(self, s);
    if (keep) IVAR(id, self, ivServer) = server;
}

/* --- searching: every half second, while the game waits for a world to be chosen, new ones go to its list */

static int ivSearching, ivHosts, ivDelegate;
static void look_again(id self) { SEND(void, SEL, id, double)(self, sel("performSelector:withObject:afterDelay:"), sel("moyaiLook"), 0, 0.5); }

static void look(id self, SEL s) {
    id list = IVAR(id, self, ivHosts), to = IVAR(id, self, ivDelegate);
    if (!IVAR(BOOL, self, ivSearching) || !to) { java(stop); return; }
    JNIEnv *e = jenv();
    jobjectArray a = e ? (*e)->CallStaticObjectMethod(e, lan, found) : 0;  /* address, port and name, one after the other */
    int n = a ? (*e)->GetArrayLength(e, a) / 3 : 0, had = SEND(int)(list, sel("count"));
    for (int i = had; i < n; i++) {
        static const char *const KEYS[] = {"host", "port", "name"};
        id world = SEND(id)(getClass("NSMutableDictionary"), sel("dictionary"));
        for (int k = 0; k < 3; k++) {
            jstring j = (*e)->GetObjectArrayElement(e, a, i * 3 + k);
            const char *c = (*e)->GetStringUTFChars(e, j, 0);
            SEND(void, id, id)(world, sel("setObject:forKey:"), str(c), str(KEYS[k]));
            (*e)->ReleaseStringUTFChars(e, j, c);
            (*e)->DeleteLocalRef(e, j);
        }
        SEND(void, id)(list, sel("addObject:"), world);
    }
    if (e) { (*e)->DeleteLocalRef(e, a); jdone(e); }
    if (n > had) SEND(void, id, id)(to, sel("multipleWorldsFoundForClientMatch:options:"), self, SEND(id, id)(list, sel("valueForKey:"), str("name")));
    look_again(self);
}
static void start_search(id self, SEL s) {
    if (IVAR(BOOL, self, ivSearching)) return;
    IVAR(BOOL, self, ivSearching) = 1;
    if (!IVAR(id, self, ivHosts)) IVAR(id, self, ivHosts) = SEND(id)(SEND(id)(getClass("NSMutableArray"), sel("alloc")), sel("init"));
    java(search);
    look_again(self);
}

/* --- the buttons */

typedef struct { int button, cache, window; } Menu;

static void add_button(id self, const Menu *m, Rect r, const char *title, const char *action) {
    id cache = IVAR(id, self, m->cache), b = SEND(id)(getClass("MJButton"), sel("alloc"));
    b = SEND(id, Rect, id, void *, id)(b, sel("initWithFrame:cache:windowInfo:title:"), r, cache, IVAR(void *, self, m->window), str(title));
    if (!b) return;
    SEND(void, id)(b, sel("setBackgroundTexture:"), SEND(id, id)(cache, sel("textureNamed:"), str("InventoryButtonBackground.png")));
    SEND(void, id)(b, sel("setBackgroundSelectedTexture:"), SEND(id, id)(cache, sel("textureNamed:"), str("InventoryButtonBackgroundSelected.png")));
    SEND(void, id, SEL)(b, sel("setTarget:action:"), self, sel(action));
    IVAR(id, self, m->button) = b;  /* the menu draws it, touches it and releases it */
}

static Menu load, join;
static float half_height(char *window) { return *(float *)(window + 12); }  /* 0 is the middle */
static int ivMigrate, ivTable, ivBack, ivOnline, ivSearch;

static void (*origOptions)(id, SEL, id), (*origLoadWindow)(id, SEL, void *);
static void load_window(id self, SEL s, void *w) {
    id host = IVAR(id, self, load.button), migrate = IVAR(id, self, ivMigrate);
    Rect r;
    origLoadWindow(self, s, w);
    if (!host || !migrate) return;
    msgSendStret(&r, migrate, sel("frame"));  /* the game puts both in the same place */
    if (r.y - 96 > -half_height(w)) r.y -= 48;  /* one more, for the export button's */
    else {
        r.x -= 117;
        SEND(void, Rect)(migrate, sel("setFrame:"), r);
        r.x += 234;
    }
    SEND(void, Rect)(host, sel("setFrame:"), r);
}
static void options(id self, SEL s, id from) {
    origOptions(self, s, from);
    if (IVAR(id, self, load.button)) return;
    add_button(self, &load, (Rect){-113, 0, 226, 40}, "HOST LAN GAME...", "hostMultiButton:");
    load_window(self, sel("windowInfoChanged:"), IVAR(void *, self, load.window));  /* not by its name, or the export button would move twice */
}

/* The game has no place for this one: the row under the others or, if the window ends there, theirs go up one. */
static void place(id self) {
    const int others[] = {ivBack, ivOnline, ivSearch};
    Rect r[3], mine;
    for (int i = 0; i < 3; i++) {
        msgSendStret(&r[i], IVAR(id, self, others[i]), sel("frame"));
        if (!i || r[i].y < mine.y) mine = r[i];
    }
    if (mine.y - 48 > -half_height(IVAR(void *, self, join.window))) mine.y -= 48;
    else for (int i = 0; i < 3; i++) {
        r[i].y += 48;
        SEND(void, Rect)(IVAR(id, self, others[i]), sel("setFrame:"), r[i]);
    }
    SEND(void, Rect)(IVAR(id, self, join.button), sel("setFrame:"), mine);
}
static void (*origAdvanced)(id, SEL, id), (*origJoinWindow)(id, SEL, void *);
static void advanced(id self, SEL s, id from) {
    origAdvanced(self, s, from);
    if (IVAR(id, self, join.button)) return;
    add_button(self, &join, (Rect){-113, 0, 226, 40}, "LOCAL NETWORK...", "advancedLocalNetworkButton:");
    place(self);
}
static void join_window(id self, SEL s, void *w) {
    origJoinWindow(self, s, w);
    if (IVAR(id, self, join.button)) place(self);
}

/* The list of worlds, which nobody had seen on Android. */
static id (*origStretch)(id, SEL, int, int);
static id stretch(id self, SEL s, int left, int top) {  /* 0 is "don't stretch", here it repeated the first column: a white border */
    Size z;
    msgSendStret(&z, self, sel("size"));
    return origStretch(self, s, left ? left : z.w / 2, top ? top : z.h / 2);
}
static void (*origShow)(id, SEL);
static void show_list(id self, SEL s) {
    origShow(self, s);
    id table = IVAR(id, self, ivTable), frame = SEND(id)(SEND(id)(table, sel("backgroundView")), sel("retain")), all = SEND(id)(self, sel("view"));
    Rect r;
    msgSendStret(&r, table, sel("frame"));  /* the frame was placed inside the table as if it were outside: so, outside */
    SEND(void, id)(table, sel("setBackgroundView:"), 0);
    SEND(void, Rect)(frame, sel("setFrame:"), r);
    SEND(void, id, id)(all, sel("insertSubview:belowSubview:"), frame, table);
    SEND(void)(frame, sel("release"));
    id views = SEND(id)(all, sel("subviews")), font = SEND(id, id, float)(getClass("UIFont"), sel("fontWithName:size:"), str("BlockheadsFont-Regular"), 16);
    for (int i = SEND(int)(views, sel("count")); i--;) {
        id v = SEND(id, int)(views, sel("objectAtIndex:"), i);
        if (SEND(BOOL, id)(v, sel("isKindOfClass:"), getClass("UIButton"))) SEND(void, id)(v, sel("setFont:"), font);
    }
}
static id (*origCell)(id, SEL, id, id);
static id cell(id self, SEL s, id table, id at) {
    id c = origCell(self, s, table, at);
    id label = SEND(id)(c, sel("textLabel"));
    SEND(void, id)(label, sel("setText:"), SEND(id, id)(str("  "), sel("stringByAppendingString:"), SEND(id)(label, sel("text"))));  /* off the border */
    return c;
}

JNIEXPORT jint JNI_OnLoad(JavaVM *v, void *reserved) {
    static const Hook h[] = {
        {"BHNetServerMatch", "startServer", serve, &origServe}, {"BHNetServerMatch", "disconnect", server_stop, &origStop},
        {"GameView", "didEnterBackground", background, &origBackground}, {"BHNetClientMatch", "startSearchForServers", start_search, 0},
        {"UIImage", "stretchableImageWithLeftCapWidth:topCapHeight:", stretch, &origStretch},
        {"TableSelectionAlertView", "showNow", show_list, &origShow}, {"TableSelectionAlertView", "tableView:cellForRowAtIndexPath:", cell, &origCell},
        {"LoadWorldUI", "optionsButton:", options, &origOptions}, {"LoadWorldUI", "windowInfoChanged:", load_window, &origLoadWindow},
        {"JoinWorldUI", "advancedButton:", advanced, &origAdvanced}, {"JoinWorldUI", "windowInfoChanged:", join_window, &origJoinWindow}};
    static const Ivar iv[] = {
        {"GameView", "bhServer", &ivServer}, {"GameView", "welcomeMessageShowing", &ivWelcome}, {"BHNetServerMatch", "serverPort", &ivPort}, {"BHNetServerMatch", "reliableServerService", &ivService},
        {"BHNetClientMatch", "searching", &ivSearching}, {"BHNetClientMatch", "foundHosts", &ivHosts}, {"BHNetClientMatch", "searchDelegate", &ivDelegate},
        {"LoadWorldUI", "migrateToCustomButton", &ivMigrate}, {"LoadWorldUI", "hostMultiButton", &load.button}, {"LoadWorldUI", "cache", &load.cache}, {"LoadWorldUI", "windowInfo", &load.window},
        {"JoinWorldUI", "advancedLocalNetworkButton", &join.button}, {"JoinWorldUI", "cache", &join.cache}, {"JoinWorldUI", "windowInfo", &join.window},
        {"TableSelectionAlertView", "tableView", &ivTable}, {"JoinWorldUI", "advancedCancelButton", &ivBack}, {"JoinWorldUI", "advancedOnlineButton", &ivOnline}, {"JoinWorldUI", "advancedSearchButton", &ivSearch}};
    if (!start(v)) return JNI_VERSION_1_6;
    JNIEnv *e = jenv();
    jclass c = e ? (*e)->FindClass(e, "moyai/Lan") : 0;
    struct { jmethodID *to; const char *name, *sig; } m[] = {{&publish, "publish", "(Ljava/lang/String;I)V"}, {&unpublish, "unpublish", "()V"},
        {&search, "search", "()V"}, {&found, "found", "()[Ljava/lang/String;"}, {&stop, "stop", "()V"}};
    int ok = c != 0;
    for (int i = 0; ok && i < COUNT(m); i++) ok = (*m[i].to = (*e)->GetStaticMethodID(e, c, m[i].name, m[i].sig)) != 0;
    if (ok) {
        lan = (*e)->NewGlobalRef(e, c);
        addMethod(getClass("BHNetClientMatch"), sel("moyaiLook"), look, "v8@0:4");
        INSTALL("lan", h, iv);
    } else LOGE("no Java side");
    if (e) jdone(e);
    return JNI_VERSION_1_6;
}
