// OpenGL ES: the game's calls go to the phone's driver. Every parameter is 32 bits on the
// guest's side (floats too: softfp), so the host prototypes say how to read each one.
#include "rt.h"
#define GL_GLEXT_PROTOTYPES
#include <EGL/egl.h>
#include <GLES/gl.h>
#include <GLES/glext.h>
#include <GLES2/gl2.h>
#include <GLES2/gl2ext.h>
#include <dlfcn.h>
#include <map>
#include <mutex>

static void* find(const char* name) {
    static void* v2 = dlopen("libGLESv2.so", RTLD_NOW);
    static void* v1 = dlopen("libGLESv1_CM.so", RTLD_NOW);
    void* p = dlsym(v2, name);
    if (!p) p = dlsym(v1, name);
    if (!p) p = (void*)eglGetProcAddress(name);
    return p;
}

// Buffers bound right now on this thread's context: with one bound, a "pointer" is an offset.
static thread_local GLuint t_array, t_element;

template <class T> static T take(u32 v) {
    if constexpr (std::is_pointer_v<T>) return (T)G(v);
    else if constexpr (std::is_same_v<T, float>) { float f; memcpy(&f, &v, 4); return f; }
    else if constexpr (std::is_signed_v<T>) return (T)(int32_t)v;
    else return (T)v;
}
template <class R, class... A, size_t... I>
static void invoke(Cpu* c, R (*fn)(A...), std::index_sequence<I...>) {
    if constexpr (std::is_void_v<R>) fn(take<A>(c->arg((int)I))...);
    else if constexpr (std::is_pointer_v<R>) { fn(take<A>(c->arg((int)I))...); c->r(0) = 0; }
    else c->r(0) = (u32)fn(take<A>(c->arg((int)I))...);
}
template <auto* Proto, int Id> struct Wrap;
template <class R, class... A, R (*Proto)(A...), int Id> struct Wrap<Proto, Id> {
    static inline R (*fn)(A...) = nullptr;
    static void run(Cpu* c) {
        if (!fn) { c->r(0) = 0; return; }  // an extension this driver doesn't have
        invoke(c, fn, std::index_sequence_for<A...>());
    }
};

enum {
#define X(n) ID_##n,
#include "gl_names.h"
#undef X
    ID_COUNT
};
static_assert(ID_COUNT < TRAP_END - TRAP_GL);

#define HOST(n) (Wrap<n, ID_##n>::fn)

static void bind_buffer(Cpu* c) {
    if (c->arg(0) == GL_ARRAY_BUFFER) t_array = c->arg(1);
    if (c->arg(0) == GL_ELEMENT_ARRAY_BUFFER) t_element = c->arg(1);
    HOST(glBindBuffer)(c->arg(0), c->arg(1));
}
static void delete_buffers(Cpu* c) {
    auto p = G<GLuint>(c->arg(1));
    for (int i = 0; p && i < (int)c->arg(0); i++) { if (p[i] == t_array) t_array = 0; if (p[i] == t_element) t_element = 0; }
    HOST(glDeleteBuffers)((GLsizei)c->arg(0), p);
}
static void bind_vao(Cpu* c) {
    if (!HOST(glBindVertexArrayOES)) return;
    HOST(glBindVertexArrayOES)(c->arg(0));
    GLint e = 0;
    HOST(glGetIntegerv)(GL_ELEMENT_ARRAY_BUFFER_BINDING, &e);  // part of the vertex array's state
    t_element = (GLuint)e;
}
static const void* array_ptr(u32 v) { return t_array ? (const void*)(uintptr_t)v : G(v); }
static const void* index_ptr(u32 v) { return t_element ? (const void*)(uintptr_t)v : G(v); }
static void vertex_attrib_pointer(Cpu* c) { HOST(glVertexAttribPointer)(c->arg(0), (GLint)c->arg(1), c->arg(2), (GLboolean)c->arg(3), (GLsizei)c->arg(4), array_ptr(c->arg(5))); }
static void draw_elements(Cpu* c) { HOST(glDrawElements)(c->arg(0), (GLsizei)c->arg(1), c->arg(2), index_ptr(c->arg(3))); }
static void vertex_pointer(Cpu* c) { HOST(glVertexPointer)((GLint)c->arg(0), c->arg(1), (GLsizei)c->arg(2), array_ptr(c->arg(3))); }
static void color_pointer(Cpu* c) { HOST(glColorPointer)((GLint)c->arg(0), c->arg(1), (GLsizei)c->arg(2), array_ptr(c->arg(3))); }
static void texcoord_pointer(Cpu* c) { HOST(glTexCoordPointer)((GLint)c->arg(0), c->arg(1), (GLsizei)c->arg(2), array_ptr(c->arg(3))); }
static void normal_pointer(Cpu* c) { HOST(glNormalPointer)(c->arg(0), (GLsizei)c->arg(1), array_ptr(c->arg(2))); }
static void multi_draw_elements(Cpu* c) {
    auto counts = G<GLsizei>(c->arg(1)); auto offs = G<u32>(c->arg(3));
    for (int i = 0; i < (int)c->arg(4); i++) HOST(glDrawElements)(c->arg(0), counts[i], c->arg(2), index_ptr(offs[i]));
}
static void shader_source(Cpu* c) {
    int n = (int)c->arg(1);
    std::vector<const char*> s((size_t)std::max(n, 0));
    for (int i = 0; i < n; i++) s[i] = G<char>(G<u32>(c->arg(2))[i]);
    HOST(glShaderSource)(c->arg(0), n, s.data(), G<GLint>(c->arg(3)));
}
static void get_string(Cpu* c) {
    static std::mutex mu;
    static std::map<std::string, u32> kept;
    const char* s = (const char*)HOST(glGetString)(c->arg(0));
    if (!s) { c->r(0) = 0; return; }
    std::lock_guard<std::mutex> l(mu);
    u32& p = kept[s];
    if (!p) p = bmalloc((u32)strlen(s) + 1), strcpy(G<char>(p), s);
    c->r(0) = p;
}

// A mapped buffer lives in the driver's memory, out of the guest's reach: it writes to a copy
// that's uploaded when it unmaps. The mapping is write-only in ES 2, so there's nothing to read.
struct Mapped { u32 p; GLint size; };
static thread_local std::map<GLenum, Mapped> t_mapped;
static void map_buffer(Cpu* c) {
    GLint n = 0;
    HOST(glGetBufferParameteriv)(c->arg(0), GL_BUFFER_SIZE, &n);
    u32 p = n > 0 ? bmalloc((u32)n) : 0;
    if (p) t_mapped[c->arg(0)] = {p, n};
    c->r(0) = p;
}
static void unmap_buffer(Cpu* c) {
    auto it = t_mapped.find(c->arg(0));
    if (it == t_mapped.end()) { c->r(0) = GL_FALSE; return; }
    HOST(glBufferSubData)(it->first, 0, it->second.size, G(it->second.p));
    bfree(it->second.p);
    t_mapped.erase(it);
    c->r(0) = GL_TRUE;
}
static void buffer_pointer(Cpu* c) {
    auto it = t_mapped.find(c->arg(0));
    *G<u32>(c->arg(2)) = it == t_mapped.end() ? 0 : it->second.p;
}
static void attrib_pointer(Cpu* c) {
    void* p = nullptr;
    HOST(glGetVertexAttribPointerv)(c->arg(0), c->arg(1), &p);
    *G<u32>(c->arg(2)) = in_arena(p) ? H2G(p) : (u32)(uintptr_t)p;
}
static void get_pointer(Cpu* c) {
    void* p = nullptr;
    HOST(glGetPointerv)(c->arg(0), &p);
    *G<u32>(c->arg(1)) = in_arena(p) ? H2G(p) : (u32)(uintptr_t)p;
}
static void egl_context(Cpu* c) {  // only compared, never used
    uintptr_t p = (uintptr_t)eglGetCurrentContext();
    c->r(0) = p ? (u32)(p ^ (p >> 32)) | 1 : 0;
}

void gles_init() {
#define X(n) Wrap<n, ID_##n>::fn = (decltype(&n))find(#n); trap_set(TRAP_GL + ID_##n, Wrap<n, ID_##n>::run, true);
#include "gl_names.h"
#undef X
#define SPECIAL(n, f) trap_set(TRAP_GL + ID_##n, f, true)
    SPECIAL(glBindBuffer, bind_buffer);
    SPECIAL(glDeleteBuffers, delete_buffers);
    SPECIAL(glBindVertexArrayOES, bind_vao);
    SPECIAL(glVertexAttribPointer, vertex_attrib_pointer);
    SPECIAL(glDrawElements, draw_elements);
    SPECIAL(glVertexPointer, vertex_pointer);
    SPECIAL(glColorPointer, color_pointer);
    SPECIAL(glTexCoordPointer, texcoord_pointer);
    SPECIAL(glNormalPointer, normal_pointer);
    SPECIAL(glMultiDrawElementsEXT, multi_draw_elements);
    SPECIAL(glShaderSource, shader_source);
    SPECIAL(glGetString, get_string);
    SPECIAL(glMapBufferOES, map_buffer);
    SPECIAL(glUnmapBufferOES, unmap_buffer);
    SPECIAL(glGetBufferPointervOES, buffer_pointer);
    SPECIAL(glGetVertexAttribPointerv, attrib_pointer);
    SPECIAL(glGetPointerv, get_pointer);
    trap_set(TRAP_EGL_CONTEXT, egl_context, true);
}
