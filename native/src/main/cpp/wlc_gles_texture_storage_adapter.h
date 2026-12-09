#pragma once

#include <GLES2/gl2.h>

struct WlcGlesTextureStorageContext {
    void* userData = nullptr;
    void (*setError)(void* userData, const char* message) = nullptr;
    bool (*checkError)(void* userData, const char* operation) = nullptr;
};

// Uploads pixels into an existing texture object. Storage compatibility and GPU
// budget admission remain the caller's responsibility. The adapter owns only
// the GLES bind/pixel-store/allocation-or-update command sequence.
bool wlc_gles_texture_storage_upload(
        const WlcGlesTextureStorageContext& context,
        GLuint texture,
        GLsizei width, GLsizei height,
        GLint internalFormat, GLenum externalFormat, GLenum type,
        const void* pixels, bool sameStorage,
        const char* updateError, const char* allocationError,
        double* uploadMs);

// Applies an already validated resource sampling descriptor to the texture.
bool wlc_gles_texture_storage_apply_sampling(
        const WlcGlesTextureStorageContext& context,
        GLuint texture,
        GLint minFilter, GLint magFilter, GLint wrapS, GLint wrapT,
        const char* invalidDescriptorError, const char* glErrorOperation);
