/*
 * libexportworld.so
 *
 * WHAT IT ADDS
 * ------------
 * "EXPORT WORLD" in a single-player world's OPTIONS, between Back and Delete.
 * It opens export/moyai/ExportActivity.java for that world.
 *
 * HOW
 * ---
 * LoadWorldUI draws and touches its buttons one by one, each from its own
 * ivar, so a new one needs the same calls passed on to it. It hangs from the
 * menu as an associated object, which goes away with it.
 *
 * The game and lan.c place the rows for the menu without this button. Each
 * time they are about to, the rows go back to where they expect them, and
 * afterwards they move down again. That is why it loads after lan.c.
 */

#include <android/log.h>
#include <dlfcn.h>
#include <jni.h>

#define LOGE(...) __android_log_print(ANDROID_LOG_ERROR, "EXPORTWORLD", __VA_ARGS__)
#define COUNT(a) (int)(sizeof a / sizeof *a)

typedef void *id, *SEL, *IMP;
typedef struct { float x, y; } Point;
typedef struct { float x, y, w, h; } Rect;
typedef union { float m[16]; double align; } Matrix;  /* aligned to 8, like the game's: it goes whole on the stack, not from r3 on */

static id (*getClass)(const char *), (*classOf)(id), (*method)(id, SEL), (*assocGet)(id, const void *);
static IMP (*setImp)(id, IMP);
static SEL (*sel)(const char *);
static signed char (*addMethod)(id, SEL, IMP, const char *);
static void (*assocSet)(id, const void *, id, unsigned long);
static void *msgSend;
#define SEND(ret, ...) ((ret (*)(id, SEL, ##__VA_ARGS__))msgSend)
/* a struct is returned through another function, objc_msgSend_stret */
static void (*msgSendStret)(Rect *, id, SEL);

static int ivState, ivBack, ivCache, ivWindow, ivSave;
static int ivRows[5];
static const char *const ROWS[] = {"deleteWorldButton", "worldNameTextView", "worldNameButton", "hostMultiButton", "migrateToCustomButton"};

static JavaVM *vm;
static jclass exporter, game;
static jmethodID open, activity;

static char BUTTON, MOVED;  /* keys: the button, and whether the rows are moved for it */

static id ivar(id self, int at) { return *(id *)((char *)self + at); }
static int local(id self) { return *(int *)((char *)self + ivState) == 1; }
static id str(const char *s) { return SEND(id, const char *)(getClass("NSString"), sel("stringWithUTF8String:"), s); }

static void move(id view, float x, float y) {
    Rect r;
    if (!view) return;
    msgSendStret(&r, view, sel("frame"));
    r.x += x; r.y += y;
    SEND(void, Rect)(view, sel("setFrame:"), r);
}

/* How the rows move: one down, or with a low screen Back to the left half of its own row. */
static void shift(id self, int tall, int dir) {
    if (tall) for (int i = 0; i < COUNT(ROWS); i++) move(ivar(self, ivRows[i]), 0, -48 * dir);
    else {
        Rect r;
        msgSendStret(&r, ivar(self, ivBack), sel("frame"));
        move(ivar(self, ivBack), -(r.w / 2 + 4) * dir, 0);
    }
}

static void before(id self) {
    long moved = (long)assocGet(self, &MOVED);
    if (moved) shift(self, moved == 1, -1);
    assocSet(self, &MOVED, 0, 0);
}

static id create(id self, Rect r) {
    id cache = ivar(self, ivCache), b;
    id normal = SEND(id, id)(cache, sel("textureNamed:"), str("InventoryButtonBackground.png"));
    id selected = SEND(id, id)(cache, sel("textureNamed:"), str("InventoryButtonBackgroundSelected.png"));
    b = SEND(id)(getClass("MJButton"), sel("alloc"));
    b = SEND(id, Rect, id, void *, id)(b, sel("initWithFrame:cache:windowInfo:title:"), r, cache, ivar(self, ivWindow), str("EXPORT WORLD"));
    if (!b) return 0;
    SEND(void, id)(b, sel("setBackgroundTexture:"), normal);
    SEND(void, id)(b, sel("setBackgroundSelectedTexture:"), selected);
    SEND(void, id, SEL)(b, sel("setTarget:action:"), self, sel("exportWorldButton:"));
    assocSet(self, &BUTTON, b, 1);  /* retained by the menu... */
    SEND(void)(b, sel("release"));  /* ...and only by it */
    return b;
}

static void after(id self) {
    id back = ivar(self, ivBack), b;
    Rect r;
    int tall;
    if (!local(self) || !back) return;
    msgSendStret(&r, back, sel("frame"));
    tall = r.y > 23;  /* the game puts Back at 52, or at -6 when the screen is low */
    if (tall) r.y -= 48;
    else r.x += r.w / 2 + 4;
    b = assocGet(self, &BUTTON);
    if (b) SEND(void, Rect)(b, sel("setFrame:"), r);
    else if (!create(self, r)) return;
    shift(self, tall, 1);
    assocSet(self, &MOVED, (id)(tall ? 1L : 2L), 0);
}

/* The button, while it is on the screen. */
static id shown(id self) { return local(self) && assocGet(self, &MOVED) ? assocGet(self, &BUTTON) : 0; }

static void (*origOptions)(id, SEL, id), (*origBack)(id, SEL, id), (*origWindow)(id, SEL, void *);
static void (*origRender)(id, SEL, float, Matrix), (*origMove)(id, SEL, Point), (*origEnd)(id, SEL, Point);
static signed char (*origStart)(id, SEL, Point);

static void options(id self, SEL s, id from) { before(self); origOptions(self, s, from); after(self); }
static void goBack(id self, SEL s, id from) { before(self); origBack(self, s, from); after(self); }
static void windowChanged(id self, SEL s, void *w) {
    id b = assocGet(self, &BUTTON);
    before(self);
    origWindow(self, s, w);
    if (b) SEND(void, void *)(b, sel("setWindowInfo:"), w);
    after(self);
}
static void render(id self, SEL s, float dt, Matrix m) {
    id b;
    origRender(self, s, dt, m);
    if ((b = shown(self))) SEND(void, float, Matrix)(b, s, dt, m);
}
static signed char startTouch(id self, SEL s, Point p) {
    id b = shown(self);
    if (b && SEND(signed char, Point)(b, s, p)) return 1;
    return origStart(self, s, p);
}
static void moveTouch(id self, SEL s, Point p) {
    id b = shown(self);
    if (b) SEND(void, Point)(b, s, p);
    origMove(self, s, p);
}
static void endTouch(id self, SEL s, Point p) {
    id b = shown(self);
    if (b) SEND(void, Point)(b, s, p);
    origEnd(self, s, p);  /* last: it may close the menu */
}

static void exportWorld(id self, SEL s, id from) {
    id world = SEND(id, id)(ivar(self, ivSave), sel("objectForKey:"), str("saveID"));
    const char *name = world ? SEND(const char *)(world, sel("UTF8String")) : 0;
    JNIEnv *e;
    if (!name || (*vm)->GetEnv(vm, (void **)&e, JNI_VERSION_1_6) != JNI_OK) { LOGE("no world or no Java here"); return; }
    jobject a = (*e)->CallStaticObjectMethod(e, game, activity);
    jstring n = (*e)->NewStringUTF(e, name);
    if (a && n) (*e)->CallStaticVoidMethod(e, exporter, open, a, n);
    if ((*e)->ExceptionCheck(e)) { (*e)->ExceptionDescribe(e); (*e)->ExceptionClear(e); }
    (*e)->DeleteLocalRef(e, n);
    (*e)->DeleteLocalRef(e, a);
}

static int find_ivar(void *app, const char *name, int *at) {
    char symbol[80] = "OBJC_IVAR_$_LoadWorldUI.";
    __builtin_strcat(symbol, name);
    int *p = dlsym(app, symbol);
    if (p) *at = *p;
    else LOGE("%s not found", name);
    return p != 0;
}

/* Nothing changes in the menu unless everything it needs is there. */
static int install(JNIEnv *e) {
    void *app = dlopen("libApplication.so", RTLD_NOW), *sys = dlopen("libSystem.so", RTLD_NOW);
    struct { const char *name; void *to; } f[] = {
        {"objc_getClass", &getClass}, {"object_getClass", &classOf}, {"class_getInstanceMethod", &method}, {"method_setImplementation", &setImp},
        {"sel_registerName", &sel}, {"class_addMethod", &addMethod}, {"objc_getAssociatedObject", &assocGet},
        {"objc_setAssociatedObject", &assocSet}, {"objc_msgSend", &msgSend}, {"objc_msgSend_stret", &msgSendStret}};
    struct { const char *name; void *hook, *orig; } h[] = {
        {"optionsButton:", options, &origOptions}, {"backButton:", goBack, &origBack}, {"windowInfoChanged:", windowChanged, &origWindow},
        {"renderFrame:projectionMatrix:", render, &origRender}, {"startTouch:", startTouch, &origStart},
        {"moveTouch:", moveTouch, &origMove}, {"endTouch:", endTouch, &origEnd}};
    id m[COUNT(h)], ui;
    if (!app || !sys) return 0;
    for (int i = 0; i < COUNT(f); i++) if (!(*(void **)f[i].to = dlsym(sys, f[i].name))) { LOGE("%s not found", f[i].name); return 0; }
    if (!find_ivar(app, "state", &ivState) || !find_ivar(app, "backButton", &ivBack) || !find_ivar(app, "cache", &ivCache) ||
        !find_ivar(app, "windowInfo", &ivWindow) || !find_ivar(app, "gameSave", &ivSave)) return 0;
    for (int i = 0; i < COUNT(ROWS); i++) if (!find_ivar(app, ROWS[i], &ivRows[i])) return 0;

    jclass c = (*e)->FindClass(e, "moyai/ExportActivity"), g = c ? (*e)->FindClass(e, "com/apportable/activity/VerdeActivity") : 0;
    if (!g) return 0;
    open = (*e)->GetStaticMethodID(e, c, "open", "(Landroid/app/Activity;Ljava/lang/String;)V");
    activity = open ? (*e)->GetStaticMethodID(e, g, "getActivity", "()Lcom/apportable/activity/VerdeActivity;") : 0;
    if (!activity) return 0;
    exporter = (*e)->NewGlobalRef(e, c);
    game = (*e)->NewGlobalRef(e, g);

    ui = getClass("LoadWorldUI");
    for (int i = 0; i < COUNT(h); i++) if (!ui || !(m[i] = method(ui, sel(h[i].name)))) { LOGE("%s not found", h[i].name); return 0; }
    addMethod(ui, sel("exportWorldButton:"), exportWorld, "v12@0:4@8");
    for (int i = 0; i < COUNT(h); i++) *(IMP *)h[i].orig = setImp(m[i], h[i].hook);
    return 1;
}

JNIEXPORT jint JNI_OnLoad(JavaVM *v, void *reserved) {
    JNIEnv *e;
    vm = v;
    if ((*v)->GetEnv(v, (void **)&e, JNI_VERSION_1_6) != JNI_OK) return JNI_ERR;
    if (!install(e)) LOGE("no button to export worlds");
    if ((*e)->ExceptionCheck(e)) { (*e)->ExceptionDescribe(e); (*e)->ExceptionClear(e); }
    return JNI_VERSION_1_6;
}
