/*
 * libcompactmenu.so
 *
 * When a window is >=415 points in both dimensions, stock LoadWorldUI uses its
 * wide layout with Play at y=-324, which clips on short windows or with bottom
 * safe margins. Loaded after fixes and before lan (so lan.c's direct
 * load_window call from options() still runs through this hook), this wraps
 * LoadWorldUI init/world-change/window-change (ARM 1.7.6: 0x7ec070, 0x7f36d0,
 * 0x7ee100). Each calls its predecessor once, then repositions only the five
 * world-card views when stock wide would clip past the bottom safe edge.
 */
#define TAG "COMPACTMENU"
#include "objc.h"
#include <limits.h>

typedef struct {
    float width, height, halfWidth, halfHeight;
    float left, right, top, bottom;
} WindowInfo;

typedef struct {
    Rect play, options, names;
    float previewX, previewY, previewSize, previewStep;
} Layout;

static const Layout STACKED = {
    .play = {-113.0f, -232.0f, 226.0f, 40.0f},
    .options = {-113.0f, -184.0f, 226.0f, 40.0f},
    .names = {0.0f, -136.0f, 400.0f, 48.0f},
    .previewX = -110.0f, .previewY = -100.0f, .previewSize = 220.0f, .previewStep = 80.0f,
};

static const Layout SIDE_BY_SIDE = {
    .play = {4.0f, -156.0f, 226.0f, 40.0f},
    .options = {-230.0f, -156.0f, 226.0f, 40.0f},
    .names = {0.0f, -108.0f, 400.0f, 48.0f},
    .previewX = -120.0f, .previewY = -160.0f, .previewSize = 240.0f, .previewStep = 90.0f,
};

static int ivWindow, ivPlay, ivOptions, ivDisabled, ivNames, ivPreviews;
static id (*origInit)(id, SEL, id, void *, id, id);
static void (*origWorldChanged)(id, SEL, id);
static void (*origWindowChanged)(id, SEL, void *);

static const Layout *choose_layout(const WindowInfo *w) {
    if (!w || w->width < 415.0f || w->height < 415.0f) return 0;
    float safeBottom = -w->halfHeight + w->bottom;
    if (safeBottom <= -324.0f) return 0;
    if (safeBottom <= -232.0f) return &STACKED;
    if (w->halfWidth - w->left >= 230.0f && w->halfWidth - w->right >= 230.0f && safeBottom <= -160.0f)
        return &SIDE_BY_SIDE;
    return &STACKED;
}

static void set_frame(id view, Rect r) {
    if (view) SEND(void, Rect)(view, sel("setFrame:"), r);
}

static void adjust(id self) {
    const Layout *layout = choose_layout(IVAR(const WindowInfo *, self, ivWindow));
    if (!layout) return;
    set_frame(IVAR(id, self, ivPlay), layout->play);
    set_frame(IVAR(id, self, ivOptions), layout->options);
    set_frame(IVAR(id, self, ivDisabled), (Rect){0.0f, layout->options.y, 226.0f, 40.0f});
    set_frame(IVAR(id, self, ivNames), layout->names);
    id previews = IVAR(id, self, ivPreviews);
    if (!previews) return;
    unsigned long count = SEND(unsigned long)(previews, sel("count"));
    if (!count || count > (unsigned long)INT_MAX) return;
    int n = (int)count;
    for (int i = 0; i < n; i++) {
        id preview = SEND(id, unsigned long)(previews, sel("objectAtIndex:"), (unsigned long)i);
        float x = layout->previewX + ((float)i - 0.5f * (float)(n - 1)) * layout->previewStep;
        set_frame(preview, (Rect){x, layout->previewY, layout->previewSize, layout->previewSize});
    }
}

static id init_ui(id self, SEL s, id delegate, void *windowInfo, id cache, id cloud) {
    id ui = origInit(self, s, delegate, windowInfo, cache, cloud);
    if (ui) adjust(ui);
    return ui;
}

static void world_changed(id self, SEL s, id world) {
    origWorldChanged(self, s, world);
    if (self) adjust(self);
}

static void window_changed(id self, SEL s, void *windowInfo) {
    origWindowChanged(self, s, windowInfo);
    if (self) adjust(self);
}

JNIEXPORT jint JNI_OnLoad(JavaVM *v, void *reserved) {
    static const Hook h[] = {
        {"LoadWorldUI", "initWithDelegate:windowInfo:cache:cloudInterface:", init_ui, &origInit},
        {"LoadWorldUI", "currentWorldChanged:", world_changed, &origWorldChanged},
        {"LoadWorldUI", "windowInfoChanged:", window_changed, &origWindowChanged}};
    static const Ivar iv[] = {
        {"LoadWorldUI", "windowInfo", &ivWindow},
        {"LoadWorldUI", "playButton", &ivPlay},
        {"LoadWorldUI", "optionsButton", &ivOptions},
        {"LoadWorldUI", "disabledTextView", &ivDisabled},
        {"LoadWorldUI", "blockheadNamesTextView", &ivNames},
        {"LoadWorldUI", "blockheadPreviews", &ivPreviews}};
    (void)reserved;
    if (!start(v)) return JNI_VERSION_1_6;
    if (!INSTALL("compactmenu", h, iv)) LOGE("compact menu layout not installed");
    return JNI_VERSION_1_6;
}
