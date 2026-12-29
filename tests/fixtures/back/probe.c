#include <jni.h>

static volatile int state;

__attribute__((constructor)) static void init(void) {
    state = 1;
}

JNIEXPORT jint JNICALL JNI_OnLoad(JavaVM *vm, void *reserved) {
    if (state == 1) state = 2;
    return JNI_VERSION_1_6;
}

JNIEXPORT jboolean JNICALL Java_fixture_BackFixture_ready(JNIEnv *env, jclass cls) {
    return state == 2;
}
