/*
 * libframes.so
 *
 * THE BUG
 * -------
 * The game draws from a timer set to 30 times a second, which knows nothing
 * about the screen: some frames are shown twice and others late. The network
 * has another such timer: what the player does waits for it on the way out,
 * and what the server says waits for it, and then for a frame, on the way in.
 *
 * THE FIX
 * -------
 * The screen sets the pace, up to 120 times a second: Screen.frame() waits for
 * its next refresh, and then the game's thread is asked for one frame, unless
 * the last one hasn't started yet. Each frame first reads the network, and
 * sends what it leaves right away.
 *
 * While a photo is being chosen there are no frames, and the server dropped the
 * player after a few seconds without a word: the connection is kept alive.
 *
 * What the game counts in frames, and not in seconds, stays at 30 a second:
 * saving, and telling the others about what has changed. So more frames don't
 * mean more data, or more writes.
 */
#define TAG "FRAMES"
#include "objc.h"
#include <pthread.h>
#include <time.h>

static jclass screen;
static jmethodID next;
static void *mainQueue;
static void (*dispatchAsync)(void *, void *, void (*)(void *));
static void (*flush)(void *);  /* enet_host_flush */
static int (*service)(void *, void *, unsigned);  /* enet_host_service */

static int ivInterval, ivPaused, ivSuspended, ivAdaptive, ivCounter, ivHost;

/* --- the pace */

static id link;      /* the game's CADisplayLink while it draws. Only the game's thread touches it */
static int running, queued;
static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t wake = PTHREAD_COND_INITIALIZER;

static void frame(void *x) {
    __atomic_store_n(&queued, 0, __ATOMIC_RELEASE);
    if (link) SEND(void)(link, sel("fire"));
}

static void *pace(void *x) {
    JNIEnv *e;
    JavaVMAttachArgs a = {JNI_VERSION_1_6, "Frames", 0};
    if ((*vm)->AttachCurrentThread(vm, &e, &a) != JNI_OK) return 0;
    for (;;) {
        pthread_mutex_lock(&lock);
        while (!running) pthread_cond_wait(&wake, &lock);
        pthread_mutex_unlock(&lock);
        (*e)->CallStaticVoidMethod(e, screen, next);
        jdone(e);
        if (!__atomic_exchange_n(&queued, 1, __ATOMIC_ACQ_REL)) dispatchAsync(mainQueue, 0, frame);
    }
}

static void run(id with) {
    link = with;
    pthread_mutex_lock(&lock);
    running = link && !IVAR(BOOL, link, ivSuspended);
    pthread_cond_signal(&wake);
    pthread_mutex_unlock(&lock);
}

/* In the background the game asks for two frames a second: those stay with the timer. */
static void (*origTimer)(id, SEL), (*origInvalidate)(id, SEL), (*origSuspend)(id, SEL, id), (*origResume)(id, SEL, id);
static void start_timer(id self, SEL s) {
    int ours = !IVAR(BOOL, self, ivPaused) && IVAR(int, self, ivInterval) < 30;
    if (ours) {
        IVAR(BOOL, self, ivAdaptive) = 0;  /* it would try to slow down a timer that isn't there */
        run(self);
    } else {
        if (link == self) run(0);
        origTimer(self, s);
    }
}
static void invalidate(id self, SEL s) { if (link == self) run(0); origInvalidate(self, s); }
static void suspend(id self, SEL s, id n) { origSuspend(self, s, n); if (link == self) run(self); }
static void resume(id self, SEL s, id n) { origResume(self, s, n); if (link == self) run(self); }

/* --- what counts in frames, 30 times a second */

static BOOL tick = 1;
static float passed;  /* since the last tick, as the game counts it */

static double seconds(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec + t.tv_nsec / 1e9; }

static id match;  /* the connection to a server */
static void (*origPoll)(id, SEL), (*origGone)(id, SEL);
static void poll(id self, SEL s) { match = self; origPoll(self, s); }
static void match_gone(id self, SEL s) { if (match == self) match = 0; origGone(self, s); }

static void (*origFrame)(id, SEL);
static void draw_frame(id self, SEL s) {
    static double due;
    double now = seconds();
    tick = now >= due - 0.004;  /* half a refresh at 120: a tick falls on the frame nearest to it */
    if (tick) due = now - due > 0.1 ? now + 1 / 30.0 : due + 1 / 30.0;
    if (match) origPoll(match, sel("pollNetEvents"));
    origFrame(self, s);
    if (match && IVAR(void *, match, ivHost)) flush(IVAR(void *, match, ivHost));
}

static void (*origPre)(id, SEL, float);
static void pre_update(id self, SEL s, float dt) {
    passed += dt;
    if (!tick) return;
    origPre(self, s, passed);
    passed = 0;
}

JNIEXPORT jboolean JNICALL Java_moyai_Screen_online(JNIEnv *e, jclass c) { return match != 0; }

/* The game's thread, while it waits for a surface to draw on: answers the server, and leaves what it says for the next frame. */
JNIEXPORT void JNICALL Java_moyai_Screen_answer(JNIEnv *e, jclass c) {
    if (match && IVAR(void *, match, ivHost)) service(IVAR(void *, match, ivHost), 0, 0);
}

/* What has changed stays marked until it is sent. New objects, and those about to go, can't wait. */
static void (*origSend)(id, SEL, id, BOOL);
static void send_object(id self, SEL s, id object, BOOL creation) {
    if (tick || creation || SEND(BOOL)(object, sel("needsRemoved"))) origSend(self, s, object, creation);
}
static void (*origWorld)(id, SEL, float, float, BOOL);
static void update_objects(id self, SEL s, float dt, float exact, BOOL simulation) {
    int counter = IVAR(int, self, ivCounter);
    origWorld(self, s, dt, exact, simulation);
    if (!tick && !simulation) IVAR(int, self, ivCounter) = counter;
}

JNIEXPORT jint JNI_OnLoad(JavaVM *v, void *reserved) {
    static const Hook h[] = {
        {"CADisplayLink", "_startTimer", start_timer, &origTimer}, {"CADisplayLink", "invalidate", invalidate, &origInvalidate},
        {"CADisplayLink", "_suspend:", suspend, &origSuspend}, {"CADisplayLink", "_unsuspend:", resume, &origResume},
        {"EvolutionViewController", "drawFrame", draw_frame, &origFrame},
        {"BHNetClientMatch", "pollNetEvents", poll, &origPoll}, {"BHNetClientMatch", "dealloc", match_gone, &origGone},
        {"World", "preUpdate:", pre_update, &origPre},
        {"DynamicWorld", "sendNetDataIfNeededForObject:isCreation:", send_object, &origSend},
        {"DynamicWorld", "update:accurateDT:isSimulation:", update_objects, &origWorld}};
    static const Ivar iv[] = {{"CADisplayLink", "_frameInterval", &ivInterval}, {"CADisplayLink", "_paused", &ivPaused},
        {"CADisplayLink", "_suspended", &ivSuspended}, {"CADisplayLink", "_adaptive", &ivAdaptive},
        {"DynamicWorld", "sendUnreliableCounter", &ivCounter}, {"BHNetClientMatch", "enetClient", &ivHost}};
    pthread_t t;
    if (!start(v)) return JNI_VERSION_1_6;
    mainQueue = dlsym(sys, "_dispatch_main_q");
    dispatchAsync = dlsym(sys, "dispatch_async_f");
    flush = dlsym(app, "enet_host_flush");
    service = dlsym(app, "enet_host_service");
    JNIEnv *e = jenv();
    jclass c = e ? (*e)->FindClass(e, "moyai/Screen") : 0;
    next = c ? (*e)->GetStaticMethodID(e, c, "frame", "()V") : 0;
    if (next) screen = (*e)->NewGlobalRef(e, c);
    if (e) jdone(e);
    if (!mainQueue || !dispatchAsync || !flush || !service || !screen) LOGE("something is missing");
    else if (pthread_create(&t, 0, pace, 0)) LOGE("no thread");
    else INSTALL("frames", h, iv);
    return JNI_VERSION_1_6;
}
