/*
 * libdisplay.so
 *
 * THE BUG
 * -------
 * The game believes it runs on an iPhone from 2010. It measures the whole
 * display, not its window, and draws at a fixed scale; it chooses the
 * orientation itself from the accelerometer and asks Android to follow. So the
 * picture is blurred, stretched in split screen, and stuck sideways when the
 * phone lies flat, and nothing keeps the buttons away from the camera.
 *
 * THE FIX
 * -------
 * The other way round: Android decides and the game follows. Each time the
 * window's layout changes, export/moyai/Screen.java measures it and the game
 * gets that size in pixels, the scale of the phone, the orientation that goes
 * with the shape, and the margins of the camera. The game's own setting that
 * locks the rotation is passed on to Android. The accelerometer is no longer
 * read for this.
 */
#define TAG "DISPLAY"
#include "objc.h"
#include <stdlib.h>

typedef struct { int w, h, orientation, top, sides, bottom, dpi; } Window;  /* pixels; as Screen.measure() gives it */
typedef struct { float top, left, bottom, right; } Insets;

static Window now;          /* only the game's thread touches it once it draws */
static float scale = 1;     /* pixels per point */
static int drawing;         /* there is a view to resize */
static BOOL turning;        /* Android has turned the window: the game can't say no */
static id view;             /* the game's EAGLView */

static jclass screen;
static jmethodID measure, turns;
static float *pixelScale;
static void *mainQueue;
static void (*dispatchAsync)(void *, void *, void (*)(void *));
static void (*bindRenderbuffer)(unsigned, unsigned), (*storage)(unsigned, unsigned, int, int);
static int ivWidth, ivHeight, ivColor, ivDepth, ivOrientation, ivAllowed;

static float min(float a, float b) { return a < b ? a : b; }
static float max(float a, float b) { return a > b ? a : b; }

/* The menus need 320 x 480 points, and from 415 on they become the tablet's, too small on a phone. */
static float scale_for(const Window *w) {
    float small = min(w->w, w->h), large = max(w->w, w->h), s = w->dpi / 160.0f;
    if (small / s < 600) s = max(s, small / 414);
    return min(s, min(small / 320, large / 480));
}

static int read_window(Window *w) {
    JNIEnv *e = jenv();
    jintArray a = e ? (*e)->CallStaticObjectMethod(e, screen, measure) : 0;
    if (a) (*e)->GetIntArrayRegion(e, a, 0, sizeof *w / sizeof(jint), (jint *)w);
    if (e) { (*e)->DeleteLocalRef(e, a); jdone(e); }
    return a && w->w > 0 && w->h > 0;
}

static void use(const Window *w) { now = *w; scale = scale_for(w); }

/* Before there is anything to turn. The game guessed the orientation from a window that had no size yet: sideways. */
static void begin(const Window *w) {
    id device = SEND(id)(getClass("UIDevice"), sel("currentDevice"));
    use(w);
    IVAR(int, device, ivOrientation) = now.orientation;
    IVAR(char, device, ivAllowed) = 15;  /* all four */
}

/* On the game's thread. */
static void apply(void *p) {
    id device = SEND(id)(getClass("UIDevice"), sel("currentDevice"));
    use(p);
    free(p);
    SEND(void, int)(SEND(id)(getClass("UIApplication"), sel("sharedApplication")), sel("setStatusBarOrientation:"), now.orientation);  /* the dialogs go by it */
    turning = 1;
    SEND(void, int, BOOL)(device, sel("_setOrientation:changed:"), now.orientation, 1);
    turning = 0;
    SEND(void)(SEND(id)(getClass("UIScreen"), sel("mainScreen")), sel("_applyMode"));
    if (view) {
        *pixelScale = scale;
        SEND(void)(view, sel("setNeedsLayout"));  /* drops the framebuffer; the next frame makes another */
    }
}

/* On Android's thread, after each layout of the window. */
static void layout_changed(void) {
    static Window last;
    Window w;
    if (!read_window(&w) || !__builtin_memcmp(&w, &last, sizeof w)) return;
    last = w;
    Window *copy = malloc(sizeof w);
    if (!copy) return;
    *copy = w;
    dispatchAsync(mainQueue, copy, apply);
}

/* Whichever iPhone's screen it chose to imitate, it is this one. Always as if upright, the game turns it itself. */
static void mode_size(Size *r, id self, SEL s) {
    Window w;
    if (!drawing && read_window(&w)) begin(&w);  /* it may have changed while the game loaded */
    r->w = min(now.w, now.h);
    r->h = max(now.w, now.h);
}
static float mode_scale(id self, SEL s) { return scale; }

/* The game turns itself as it starts, and each time it comes back. */
static void (*origTurn)(id, SEL, int, BOOL);
static void turn(id self, SEL s, int to, BOOL changed) {
    if (turning) origTurn(self, s, to, changed);
}
static int get_orientation(id self, SEL s) { return now.orientation; }
static void nothing(id self, SEL s) {}

static BOOL (*origMayTurn)(id, SEL, int);
static BOOL may_turn(id self, SEL s, int to) { return turning || origMayTurn(self, s, to); }

static void (*origFrame)(id, SEL);
static void draw_frame(id self, SEL s) {
    static int frames, last = -1;
    origFrame(self, s);
    if (frames++ % 30) return;
    int may = origMayTurn(self, sel("shouldAutorotateToInterfaceOrientation:"), 1) != 0;
    JNIEnv *e;
    if (may == last || !(e = jenv())) return;
    last = may;
    (*e)->CallStaticVoidMethod(e, screen, turns, (jboolean)may);
    jdone(e);
}

static void (*origResize)(id, SEL, Size, Insets);
static void resize(id self, SEL s, Size size, Insets in) {
    size.w = now.w; size.h = now.h;
    in.top = now.top / scale; in.bottom = now.bottom / scale;
    in.left = in.right = now.sides / scale;
    origResize(self, s, size, in);
}

/* The game goes through whole points, and loses the pixels that don't fill one. */
static void (*origFramebuffer)(id, SEL);
static void framebuffer(id self, SEL s) {
    int *w = &IVAR(int, self, ivWidth), *h = &IVAR(int, self, ivHeight);
    view = self;
    drawing = 1;
    if (IVAR(int, self, ivColor)) return;
    *pixelScale = scale;
    *w = *h = 0;  /* so that it always calls resize:insets:, the margins may be all that changed */
    origFramebuffer(self, s);
    if (!IVAR(int, self, ivColor) || (*w == now.w && *h == now.h)) return;
    *w = now.w; *h = now.h;
    bindRenderbuffer(0x8d41, IVAR(int, self, ivDepth));
    storage(0x8d41, 0x81a5, now.w, now.h);
}

JNIEXPORT jint JNI_OnLoad(JavaVM *v, void *reserved) {
    static const Hook h[] = {
        {"UIScreenMode", "size", mode_size, 0}, {"UIScreenMode", "scale", mode_scale, 0}, {"UINativeScreenMode", "size", mode_size, 0},
        {"UIDevice", "_setOrientation:changed:", turn, &origTurn}, {"UIDevice", "_platform_setOrientation:", nothing, 0}, {"UIDevice", "_platform_getOrientation", get_orientation, 0},
        {"UIDevice", "_platform_beginOrientationMonitoring", nothing, 0},
        {"EvolutionViewController", "shouldAutorotateToInterfaceOrientation:", may_turn, &origMayTurn},
        {"EvolutionViewController", "drawFrame", draw_frame, &origFrame},
        {"GameView", "resize:insets:", resize, &origResize}, {"EAGLView", "createFramebuffer", framebuffer, &origFramebuffer}};
    static const Ivar iv[] = {{"EAGLView", "framebufferWidth", &ivWidth}, {"EAGLView", "framebufferHeight", &ivHeight},
        {"EAGLView", "colorRenderbuffer", &ivColor}, {"EAGLView", "depthRenderbuffer", &ivDepth},
        {"UIDevice", "_orientation", &ivOrientation}, {"UIDevice", "_supportedOrientations", &ivAllowed}};
    void *gl = dlopen("libgles_apportable.so", RTLD_NOW);
    if (!start(v)) return JNI_VERSION_1_6;
    void (**changed)(void) = dlsym(app, "VerdeGeometryChangedHandler");
    pixelScale = dlsym(app, "PIXEL_SCALE");
    mainQueue = dlsym(sys, "_dispatch_main_q");
    dispatchAsync = dlsym(sys, "dispatch_async_f");
    bindRenderbuffer = gl ? dlsym(gl, "__wrap_glBindRenderbuffer") : 0;
    storage = gl ? dlsym(gl, "__wrap_glRenderbufferStorage") : 0;
    JNIEnv *e = jenv();
    jclass c = e ? (*e)->FindClass(e, "moyai/Screen") : 0;
    measure = c ? (*e)->GetStaticMethodID(e, c, "measure", "()[I") : 0;
    turns = measure ? (*e)->GetStaticMethodID(e, c, "turns", "(Z)V") : 0;
    if (turns) screen = (*e)->NewGlobalRef(e, c);
    Window w;
    if (!changed || !pixelScale || !mainQueue || !dispatchAsync || !bindRenderbuffer || !storage || !screen || !read_window(&w)) LOGE("something is missing");
    else if (INSTALL("display", h, iv)) {
        begin(&w);
        *changed = layout_changed;
    }
    if (e) jdone(e);
    return JNI_VERSION_1_6;
}
