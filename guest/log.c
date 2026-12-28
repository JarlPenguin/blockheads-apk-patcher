#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
__attribute__((naked)) static int host_log(int prio, const char* tag, const char* text) { __asm__("svc #0x10002\n bx lr"); }
int __android_log_write(int prio, const char* tag, const char* text) { return host_log(prio, tag, text); }
int __android_log_vprint(int prio, const char* tag, const char* fmt, va_list ap) {
    char b[1024];
    vsnprintf(b, sizeof b, fmt, ap);
    return host_log(prio, tag, b);
}
int __android_log_print(int prio, const char* tag, const char* fmt, ...) {
    va_list ap;
    va_start(ap, fmt);
    int r = __android_log_vprint(prio, tag, fmt, ap);
    va_end(ap);
    return r;
}
void __android_log_assert(const char* cond, const char* tag, const char* fmt, ...) {
    char b[1024] = "";
    va_list ap;
    va_start(ap, fmt);
    if (fmt) vsnprintf(b, sizeof b, fmt, ap);
    host_log(7, tag, fmt ? b : cond);
    abort();
}
