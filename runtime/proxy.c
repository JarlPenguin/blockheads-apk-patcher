#include <jni.h>
jint bhrt_load(JavaVM* vm, const char* name);
JNIEXPORT jint JNI_OnLoad(JavaVM* vm, void* reserved) { return bhrt_load(vm, LIB); }
