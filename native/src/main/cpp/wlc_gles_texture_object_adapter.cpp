#include "wlc_gles_texture_object_adapter.h"

namespace {

void setError(const WlcGlesTextureObjectContext& context, const char* message) {
    if (context.setError != nullptr) {
        context.setError(context.userData, message);
    }
}

void deleteCreated(GLuint* textures, uint32_t count) {
    for (uint32_t i = 0; i < count; ++i) {
        if (textures[i] != 0) {
            wlc_gles_texture_delete(textures[i]);
            textures[i] = 0;
        }
    }
}

}  // namespace

bool wlc_gles_texture_object_create_batch(
        const WlcGlesTextureObjectContext& context,
        uint32_t count,
        GLuint* output,
        GLint minFilter, GLint magFilter,
        GLint wrapS, GLint wrapT,
        const char* errorOperation) {
    if (output == nullptr || count == 0) {
        setError(context, "GLES texture-object adapter received an invalid batch");
        return false;
    }
    for (uint32_t i = 0; i < count; ++i) {
        output[i] = 0;
    }
    if (context.setError == nullptr || context.checkError == nullptr) {
        setError(context, "GLES texture-object adapter has no GL error callback");
        return false;
    }

    for (uint32_t i = 0; i < count; ++i) {
        output[i] = wlc_gles_texture_create(minFilter, magFilter, wrapS, wrapT);
        if (output[i] == 0) {
            deleteCreated(output, count);
            setError(context, "glGenTextures failed during independent texture batch create");
            return false;
        }
    }

    const char* operation = errorOperation == nullptr
            ? "Independent texture batch initialization failed" : errorOperation;
    if (!context.checkError(context.userData, operation)) {
        deleteCreated(output, count);
        return false;
    }
    return true;
}

void wlc_gles_texture_object_delete(GLuint texture) {
    wlc_gles_texture_delete(texture);
}

void wlc_gles_texture_object_delete_batch(GLuint* textures, uint32_t count) {
    if (textures == nullptr) return;
    deleteCreated(textures, count);
}
