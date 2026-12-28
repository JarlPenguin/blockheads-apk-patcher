// Self-check that runs inside the guest: returns 0, or the line that failed.
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <math.h>
#include <pthread.h>
#include <semaphore.h>
#include <setjmp.h>
#include <signal.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/epoll.h>
#include <sys/mman.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/time.h>
#include <time.h>
#include <unistd.h>
#include <dirent.h>
#define T(x) do { if (!(x)) return __LINE__; } while (0)

static pthread_mutex_t mu = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t cv = PTHREAD_COND_INITIALIZER;
static int plain, ready;
static atomic_int at;
static atomic_llong at64;
static __thread int local = 7;
static void* work(void* p) {
    local += (int)(long)p;
    for (int i = 0; i < 20000; i++) { pthread_mutex_lock(&mu); plain++; pthread_mutex_unlock(&mu); at++; at64 += 0x100000001ll; }
    pthread_mutex_lock(&mu);
    ready++;
    pthread_cond_broadcast(&cv);
    pthread_mutex_unlock(&mu);
    return (void*)(long)local;
}
static int cmp(const void* a, const void* b) { return *(int*)a - *(int*)b; }

static volatile int usr1;
static void on_usr1(int sig) { usr1 = sig; }
int selftest(const char* dir) {
    char path[300], buf[200];
    snprintf(buf, sizeof buf, "%d %s %.3f %lld", -5, "x", 1.5, 1ll << 40);
    T(!strcmp(buf, "-5 x 1.500 1099511627776"));
    T(fabs(sin(1.0) - 0.8414709848) < 1e-9 && fabsf(sqrtf(2) - 1.41421356f) < 1e-6);
    T((int)strtod("42.9", 0) == 42 && 1000000007u / 13 == 76923077);
    int v[] = {5, 3, 9, 1};
    qsort(v, 4, 4, cmp);
    T(v[0] == 1 && v[3] == 9);

    pthread_t t[8];
    for (long i = 0; i < 8; i++) T(!pthread_create(&t[i], 0, work, (void*)i));
    pthread_mutex_lock(&mu);
    while (ready < 8) pthread_cond_wait(&cv, &mu);
    pthread_mutex_unlock(&mu);
    for (long i = 0; i < 8; i++) { void* r; T(!pthread_join(t[i], &r)); T((long)r == 7 + i); }
    T(plain == 160000 && at == 160000 && at64 == 160000 * 0x100000001ll && local == 7);

    struct timespec a, b;
    clock_gettime(CLOCK_MONOTONIC, &a);
    pthread_mutex_lock(&mu);
    clock_gettime(CLOCK_REALTIME, &b);
    b.tv_nsec += 20000000;
    if (b.tv_nsec >= 1000000000) b.tv_nsec -= 1000000000, b.tv_sec++;
    T(pthread_cond_timedwait(&cv, &mu, &b) == ETIMEDOUT);
    pthread_mutex_unlock(&mu);
    clock_gettime(CLOCK_MONOTONIC, &b);
    long ms = (b.tv_sec - a.tv_sec) * 1000 + (b.tv_nsec - a.tv_nsec) / 1000000;
    T(ms >= 19 && ms < 2000);

    // files, and a shared mapping as the world database uses it
    snprintf(path, sizeof path, "%s/selftest.bin", dir);
    int fd = open(path, O_RDWR | O_CREAT | O_TRUNC, 0600);
    T(fd >= 0 && !ftruncate(fd, 200000));
    char* m = mmap(0, 200000, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    T(m != MAP_FAILED);
    strcpy(m + 150000, "written through the map");
    T(!msync(m, 200000, MS_SYNC));
    T(pread(fd, buf, 24, 150000) == 24 && !strcmp(buf, "written through the map"));
    T(pwrite(fd, "file", 5, 100) == 5 && !strcmp(m + 100, "file"));
    T(!munmap(m, 200000));
    T(mmap(0, 4096, PROT_READ, 0, fd, 0) == MAP_FAILED && errno == EINVAL);
    char* pm = mmap(0, 5000, PROT_READ, MAP_PRIVATE, fd, 4096 * 36);
    T(pm != MAP_FAILED && !strcmp(pm + 150000 - 4096 * 36, "written through the map") && !munmap(pm, 5000));
    struct stat st;
    T(!fstat(fd, &st) && st.st_size == 200000 && S_ISREG(st.st_mode) && !stat(path, &st) && st.st_uid == getuid());
    struct flock lk = {.l_type = F_WRLCK, .l_whence = SEEK_SET, .l_len = 1};
    T(!fcntl(fd, F_SETLK, &lk));
    close(fd);
    FILE* f = fopen(path, "r");
    T(f && !fseek(f, 150000, SEEK_SET) && fread(buf, 1, 7, f) == 7 && !memcmp(buf, "written", 7));
    fclose(f);
    int seen = 0;
    DIR* d = opendir(dir);
    T(d);
    for (struct dirent* e; (e = readdir(d));) seen += !strcmp(e->d_name, "selftest.bin");
    closedir(d);
    T(seen == 1 && !unlink(path) && access(path, F_OK) == -1 && errno == ENOENT);

    // memory: neighbours smaller than a 16 KB page
    char* p = mmap(0, 4096 * 6, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    T(p != MAP_FAILED);
    memset(p, 1, 4096 * 6);
    T(!munmap(p + 4096, 4096) && p[0] == 1 && p[8192] == 1);
    T(mmap(p + 4096, 4096, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS | MAP_FIXED, -1, 0) == p + 4096 && !p[4096] && p[4095] == 1 && p[8192] == 1);
    T(!madvise(p + 8192, 4096, MADV_DONTNEED) && !p[8192] && p[12288] == 1);
    // files and ordinary memory never share one, whichever comes first
    fd = open(path, O_RDWR | O_CREAT | O_TRUNC, 0600);
    memset(buf, 7, 64);
    for (int i = 0; i < 1024; i++) T(write(fd, buf, 64) == 64);
    close(fd);
    fd = open(path, O_RDONLY);
    char *file[32], *mem[32];
    for (int i = 0; i < 32; i++) {
        file[i] = mmap(0, 4096, PROT_READ, i & 1 ? MAP_SHARED : MAP_PRIVATE, fd, i % 4 * 16384);
        mem[i] = mmap(0, 4096, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
        T(file[i] != MAP_FAILED && mem[i] != MAP_FAILED && !mem[i][0]);
        memset(mem[i], i + 100, 4096);
    }
    for (int i = 0; i < 32; i++) T(file[i][0] == 7 && file[i][4095] == 7 && mem[i][0] == i + 100 && mem[i][4095] == i + 100);
    for (int i = 0; i < 32; i++) T(!munmap(file[i], 4096) && !munmap(mem[i], 4096));
    close(fd);
    unlink(path);
    void* big = malloc(3 << 20);
    T(big && (big = realloc(big, 9 << 20)));
    free(big);

    int s = socket(AF_INET, SOCK_STREAM, 0), one = 1;
    struct sockaddr_in sa = {.sin_family = AF_INET, .sin_addr.s_addr = htonl(INADDR_LOOPBACK)};
    socklen_t n = sizeof sa;
    T(s >= 0 && !setsockopt(s, SOL_SOCKET, SO_REUSEADDR, &one, 4) && !bind(s, (void*)&sa, n) && !listen(s, 1) && !getsockname(s, (void*)&sa, &n));
    int c = socket(AF_INET, SOCK_STREAM, 0);
    struct timeval tv = {2, 0};
    T(!setsockopt(c, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof tv) && !connect(c, (void*)&sa, n));
    int q = accept(s, 0, 0), ep = epoll_create(1);
    struct epoll_event ev = {.events = EPOLLIN, .data.u64 = 0x1122334455667788ull}, got;
    T(q >= 0 && !epoll_ctl(ep, EPOLL_CTL_ADD, c, &ev));
    struct iovec io[2] = {{"he", 2}, {"llo", 3}};
    struct msghdr mh = {.msg_iov = io, .msg_iovlen = 2};
    T(sendmsg(q, &mh, 0) == 5 && epoll_wait(ep, &got, 1, 2000) == 1 && got.data.u64 == ev.data.u64);
    fd_set r;
    FD_ZERO(&r);
    FD_SET(c, &r);
    T(select(c + 1, &r, 0, 0, &tv) == 1 && FD_ISSET(c, &r) && recv(c, buf, 10, 0) == 5 && !memcmp(buf, "hello", 5));
    close(c), close(q), close(s), close(ep);

    jmp_buf j;
    volatile int k = 0;
    if (!setjmp(j)) { k = 1; longjmp(j, 1); }
    T(k == 1);
    T(signal(SIGUSR1, on_usr1) == SIG_DFL && !raise(SIGUSR1) && usr1 == SIGUSR1 && signal(SIGUSR1, SIG_DFL) == on_usr1);
    return 0;
}
