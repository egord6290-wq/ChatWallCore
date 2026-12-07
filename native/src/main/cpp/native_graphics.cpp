#include <jni.h>

namespace {

constexpr char kVersion[] = "0.1.0";

}  // namespace

extern "C" JNIEXPORT jstring JNICALL
Java_com_chatwallcore_NativeGraphics_nativeGetVersion(
        JNIEnv* env,
        jclass /* clazz */) {
    return env->NewStringUTF(kVersion);
}
