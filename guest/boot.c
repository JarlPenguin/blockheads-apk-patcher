// The 32-bit ARM program the guest's linker starts. It hands the host the few functions it
// needs, and stands in for the two parts of Android 7's libc that talk to system services
// whose private protocols have changed since (properties and name lookup).
#include <dlfcn.h>
#include <errno.h>
#include <netdb.h>
#include <pthread.h>
#include <stdlib.h>
#include <string.h>

__attribute__((naked)) static int host_boot(void* table) { __asm__("svc #0x10001\n bx lr"); }
__attribute__((naked)) static int host_prop(const char* name, char* value) { __asm__("svc #0x10003\n bx lr"); }
__attribute__((naked)) static int host_gai(const char* host, const char* service, const struct addrinfo* hints, void* out) { __asm__("svc #0x10004\n bx lr"); }

int __system_property_get(const char* name, char* value) { return host_prop(name, value); }

struct found { int count; char canon[256]; struct { int flags, family, type, protocol, len; char addr[28]; } a[32]; };
int getaddrinfo(const char* host, const char* service, const struct addrinfo* hints, struct addrinfo** res) {
    struct found* f = calloc(1, sizeof *f);
    if (!f) return EAI_MEMORY;
    int e = host_gai(host, service, hints, f);
    struct addrinfo** next = res;
    *res = 0;
    for (int i = 0; !e && i < f->count; i++) {  // one block each, as libc's freeaddrinfo expects
        struct addrinfo* a = calloc(1, sizeof *a + f->a[i].len);
        if (!a) { freeaddrinfo(*res); *res = 0; e = EAI_MEMORY; break; }
        a->ai_flags = f->a[i].flags, a->ai_family = f->a[i].family, a->ai_socktype = f->a[i].type, a->ai_protocol = f->a[i].protocol;
        a->ai_addrlen = f->a[i].len, a->ai_addr = (struct sockaddr*)(a + 1);
        memcpy(a + 1, f->a[i].addr, f->a[i].len);
        if (!i && f->canon[0]) a->ai_canonname = strdup(f->canon);
        *next = a, next = &a->ai_next;
    }
    free(f);
    return e;
}
struct hostent* gethostbyname2(const char* name, int family) {
    static __thread struct { struct hostent h; char name[256]; char addr[16][16]; char* list[17]; char* alias[1]; } t;
    struct addrinfo hints = {.ai_family = family, .ai_socktype = SOCK_STREAM}, *r = 0;
    if (getaddrinfo(name, 0, &hints, &r)) return 0;
    int n = 0, len = family == AF_INET6 ? 16 : 4;
    for (struct addrinfo* a = r; a && n < 16; a = a->ai_next) {
        memcpy(t.addr[n], (char*)a->ai_addr + (family == AF_INET6 ? 8 : 4), len);
        t.list[n] = t.addr[n], n++;
    }
    freeaddrinfo(r);
    t.list[n] = 0;
    strlcpy(t.name, name, sizeof t.name);
    t.h = (struct hostent){t.name, t.alias, family, len, t.list};
    return n ? &t.h : 0;
}
struct hostent* gethostbyname(const char* name) { return gethostbyname2(name, AF_INET); }

static void* idle(void* p) { return p; }
static int make_thread(void) {  // a stack and a thread block for a Java thread; see cpu_here()
    pthread_t t;
    pthread_attr_t a;
    pthread_attr_init(&a);
    pthread_attr_setstacksize(&a, 4 << 20);
    pthread_attr_setdetachstate(&a, PTHREAD_CREATE_DETACHED);
    return pthread_create(&t, &a, idle, 0);
}

int main(void) {
    void* table[] = {dlopen, dlsym, dlerror, malloc, free, make_thread, setenv};
    return host_boot(table);
}
