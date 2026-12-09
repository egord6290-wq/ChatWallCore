#include "wlc_gles_texture_storage_adapter.h"

#include "wlc_gles_state.h"
#include "wlc_gles_texture.h"

#include <chrono>

namespace {

void setError(const WlcGlesTextureStorageContext& context, const char* message) {
    if (context.setError != nullptr) {
        context.setError(context.userData, message);
    }
}

bool checkError(const WlcGlesTextureStorageContext& context, const char* operation) {
    return context.checkError != nullptr
            && context.checkError(context.userData, operation);
}

}  // namespace

bool wlc_gles_texture_storage_upload(
        const WlcGlesTextureStorageContext& context,
        GLuint texture,
        GLsizei width, GLsizei height,
        GLint internalFormat, GLenum externalFormat, GLenum type,
        const void* pixels, bool sameStorage,
        const char* updateError, const char* allocationError,
        double* uploadMs) {
    if (uploadMs != nullptr) *uploadMs = 0.0;
    if (texture == 0 || width <= 0 || height <= 0 || pixels == nullptr) {
        setError(context, "Invalid GLES texture storage upload arguments");
        return false;
    }
    if (context.checkError == nullptr) {
        setError(context, "GLES texture storage adapter has no GL error callback");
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

bool wlc_gles_texture_storage_apply_sampling(
        const WlcGlesTextureStorageContext& context,
        GLuint texture,
        GLint minFilter, GLint magFilter, GLint wrapS, GLint wrapT,
        const char* invalidDescriptorError, const char* glErrorOperation) {
    if (texture == 0) {
        setError(context, invalidDescriptorError);
        return false;
    }
    if (context.checkError == nullptr) {
        setError(context, "GLES texture storage adapter has no GL error callback");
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
