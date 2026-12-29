/* --- Paint mixer: it makes its pictures as soon as it opens, often with no OpenGL at hand: black. They are made again when it draws. */

static char REDO;
static void *(*currentContext)(void);  /* eglGetCurrentContext */
static void (*origMix)(id, SEL), (*origPaint)(id, SEL, float, Point, float);
static void update_mix(id self, SEL s) {
    if (!currentContext()) assocSet(self, &REDO, (id)1, 0);
    origMix(self, s);
}
static void paint(id self, SEL s, float dt, Point at, float zoom) {
    if (assocGet(self, &REDO)) { assocSet(self, &REDO, 0, 0); origMix(self, sel("updateMix")); }
    origPaint(self, s, dt, at, zoom);
}

/* JNI_OnLoad */
    void *egl = dlopen("libEGL.so", RTLD_NOW);
    if (egl && (currentContext = dlsym(egl, "eglGetCurrentContext")))
        FIX("paint", LIST({"PaintMixUI", "updateMix", update_mix, &origMix}, {"PaintMixUI", "render:translation:pinchScale:", paint, &origPaint}), );
