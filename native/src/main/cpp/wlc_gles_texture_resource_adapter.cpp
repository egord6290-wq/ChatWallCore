#include "wlc_gles_texture_resource_adapter.h"

#include "wlc_gles_state.h"
#include "wlc_gles_texture.h"

#include <chrono>

namespace {

void setError(const WlcGlesTextureResourceContext& context, const char* message) {
    if (context.setError != nullptr) {
        context.setError(context.userData, message);
    }
}

bool checkError(const WlcGlesTextureResourceContext& context, const char* operation) {
    return context.checkError != nullptr
            && context.checkError(context.userData, operation);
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

bool wlc_gles_texture_resource_create_batch(
        const WlcGlesTextureResourceContext& context,
        uint32_t count,
        GLuint* output,
        GLint minFilter,
        GLint magFilter,
        GLint wrapS,
        GLint wrapT,
        const char* errorOperation) {
    if (output == nullptr || count == 0) {
        setError(context, "GLES texture-resource adapter received an invalid batch");
        return false;
    }

    for (uint32_t i = 0; i < count; ++i) {
        output[i] = 0;
    }

    if (context.setError == nullptr || context.checkError == nullptr) {
        setError(context, "GLES texture-resource adapter has no GL error callback");
        return false;
    }

    for (uint32_t i = 0; i < count; ++i) {
        output[i] = wlc_gles_texture_create(minFilter, magFilter, wrapS, wrapT);
        if (output[i] == 0) {
            deleteCreated(output, count);
            setError(context,
                    "glGenTextures failed during independent texture batch create");
            return false;
        }
    }

    const char* operation = errorOperation == nullptr
            ? "Independent texture batch initialization failed"
            : errorOperation;
    if (!checkError(context, operation)) {
        deleteCreated(output, count);
        return false;
    }
    return true;
}

void wlc_gles_texture_resource_delete(GLuint texture) {
    wlc_gles_texture_delete(texture);
}

void wlc_gles_texture_resource_delete_batch(GLuint* textures, uint32_t count) {
    if (textures != nullptr) {
        deleteCreated(textures, count);
    }
}

bool wlc_gles_texture_resource_upload(
        const WlcGlesTextureResourceContext& context,
        GLuint texture,
        GLsizei width,
        GLsizei height,
        GLint internalFormat,
        GLenum externalFormat,
        GLenum type,
        const void* pixels,
        bool sameStorage,
        const char* updateError,
        const char* allocationError,
        double* uploadMs) {
    if (uploadMs != nullptr) {
        *uploadMs = 0.0;
    }
    if (texture == 0 || width <= 0 || height <= 0 || pixels == nullptr) {
        setError(context, "Invalid GLES texture-resource upload arguments");
        return false;
    }
    if (context.checkError == nullptr) {
        setError(context, "GLES texture-resource adapter has no GL error callback");
        return false;
    }

    wlc_gles_texture_bind(GL_TEXTURE_2D, texture);
    wlc_gles_pixel_store(GL_UNPACK_ALIGNMENT, 1);

    const auto uploadStart = std::chrono::steady_clock::now();
    if (sameStorage) {
        wlc_gles_texture_update(0, 0, width, height,
                                externalFormat, type, pixels);
    } else {
        wlc_gles_texture_allocate(internalFormat, width, height,
                                  externalFormat, type, pixels);
    }
    if (uploadMs != nullptr) {
        *uploadMs = std::chrono::duration<double, std::milli>(
                std::chrono::steady_clock::now() - uploadStart).count();
    }

    return checkError(context, sameStorage ? updateError : allocationError);
}

bool wlc_gles_texture_resource_apply_sampling(
        const WlcGlesTextureResourceContext& context,
        GLuint texture,
        GLint minFilter,
        GLint magFilter,
        GLint wrapS,
        GLint wrapT,
        const char* invalidDescriptorError,
        const char* glErrorOperation) {
    if (texture == 0) {
        setError(context, invalidDescriptorError);
        return false;
    }
    if (context.checkError == nullptr) {
        setError(context, "GLES texture-resource adapter has no GL error callback");
        return false;
    }

    wlc_gles_texture_bind(GL_TEXTURE_2D, texture);
    if (!wlc_gles_texture_apply_sampling(GL_TEXTURE_2D, minFilter, magFilter,
                                         wrapS, wrapT)) {
        setError(context, invalidDescriptorError);
        return false;
    }
    return checkError(context, glErrorOperation);
}
