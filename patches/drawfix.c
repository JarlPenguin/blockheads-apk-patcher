/*
 * libdrawfix.so
 *
 * THE BUG
 * -------
 * The world renderer switches vertex array 3 (paintColor) on for the painted
 * blocks and leaves it on for the draws that follow, whose shaders do not
 * use it. Its pointer then outlives the vertices it pointed to. A phone's
 * driver only reads the arrays the shader uses, but the emulators' copies
 * every array that is on: past the end of the freed vertices, SIGSEGV when
 * entering a world, always 0x3c bytes into a 1 MB block.
 *
 * THE FIX
 * -------
 * libApplication's imports of the calls involved lead here. Arrays that are
 * on and that the current program does not use are off during the draw, and
 * back on after it. When there are none, a draw costs one comparison more.
 */

#include <dlfcn.h>
#include <stdint.h>
#include <GLES2/gl2.h>
#include <android/log.h>

#define LOGE(...) __android_log_print(ANDROID_LOG_ERROR, "DRAWFIX", __VA_ARGS__)

static void (*useProgram)(GLuint), (*linkProgram)(GLuint), (*enable)(GLuint), (*disable)(GLuint);
static void (*drawElements)(GLenum, GLsizei, GLenum, const void *), (*drawArrays)(GLenum, GLint, GLsizei);
static void (*getProgramiv)(GLuint, GLenum, GLint *);
static void (*getActiveAttrib)(GLuint, GLuint, GLsizei, GLsizei *, GLint *, GLenum *, GLchar *);
static GLint (*getAttribLocation)(GLuint, const GLchar *);

/* All the drawing is done by one thread. */
static uint32_t on;               /* arrays switched on */
static uint32_t used = ~0u;       /* arrays the current program uses */
static uint32_t cache[256];       /* the same by program, 0 = not asked yet */

static uint32_t arrays_of(GLuint program) {
    uint32_t mask = 1u << 31;     /* never 0; there is no array 31 */
    GLint n = 0;
    if (!program || program >= 256) return ~0u;
    if (cache[program]) return cache[program];
    getProgramiv(program, GL_ACTIVE_ATTRIBUTES, &n);
    if (n <= 0) return ~0u;
    for (GLint i = 0; i < n; i++) {
        GLchar name[64]; GLint size, at; GLenum type;
        getActiveAttrib(program, i, sizeof name, 0, &size, &type, name);
        at = getAttribLocation(program, name);
        /* a matrix takes several arrays: leave such a program alone */
        if (type == GL_FLOAT_MAT2 || type == GL_FLOAT_MAT3 || type == GL_FLOAT_MAT4) return cache[program] = ~0u;
        if (at >= 0) mask |= 1u << at;
    }
    return cache[program] = mask;
}

static void use_program(GLuint p) { useProgram(p); used = arrays_of(p); }
static void link_program(GLuint p) { if (p < 256) cache[p] = 0; linkProgram(p); }
static void enable_array(GLuint i) { if (i < 31) on |= 1u << i; enable(i); }
static void disable_array(GLuint i) { if (i < 31) on &= ~(1u << i); disable(i); }

static void each(uint32_t mask, void (*f)(GLuint)) {
    for (; mask; mask &= mask - 1) f(__builtin_ctz(mask));
}

static void draw_elements(GLenum mode, GLsizei n, GLenum type, const void *indices) {
    uint32_t extra = on & ~used;
    each(extra, disable); drawElements(mode, n, type, indices); each(extra, enable);
}

static void draw_arrays(GLenum mode, GLint first, GLsizei n) {
    uint32_t extra = on & ~used;
    each(extra, disable); drawArrays(mode, first, n); each(extra, enable);
}

__attribute__((constructor)) static void install(void) {
    /* where libApplication 1.7.6 keeps each imported address */
    static const struct { const char *name; uint32_t slot; void *hook, **orig; } h[] = {
        {"__wrap_glUseProgram", 0x105fccc, use_program, (void **)&useProgram},
        {"__wrap_glLinkProgram", 0x105fcc0, link_program, (void **)&linkProgram},
        {"__wrap_glEnableVertexAttribArray", 0x105fcd8, enable_array, (void **)&enable},
        {"__wrap_glDisableVertexAttribArray", 0x106022c, disable_array, (void **)&disable},
        {"__wrap_glDrawElements", 0x105fd0c, draw_elements, (void **)&drawElements},
        {"__wrap_glDrawArrays", 0x105fca8, draw_arrays, (void **)&drawArrays},
    };
    enum { N = sizeof h / sizeof *h };
    void *app = dlopen("libApplication.so", RTLD_NOW), *gl = dlopen("libgles_apportable.so", RTLD_NOW);
    void *known = app ? dlsym(app, "UIApplicationMain") : 0;
    Dl_info info;
    if (!known || !gl || !dladdr(known, &info)) { LOGE("libraries not found"); return; }
    getProgramiv = dlsym(gl, "__wrap_glGetProgramiv");
    getActiveAttrib = dlsym(gl, "__wrap_glGetActiveAttrib");
    getAttribLocation = dlsym(gl, "__wrap_glGetAttribLocation");
    if (!getProgramiv || !getActiveAttrib || !getAttribLocation) { LOGE("GL functions not found"); return; }
    /* all or nothing: half of them would lose count of what is on */
    for (int i = 0; i < N; i++) {
        *h[i].orig = dlsym(gl, h[i].name);
        if (!*h[i].orig || *(void **)((char *)info.dli_fbase + h[i].slot) != *h[i].orig) { LOGE("%s is not where expected", h[i].name); return; }
    }
    for (int i = 0; i < N; i++) *(void **)((char *)info.dli_fbase + h[i].slot) = h[i].hook;
}
