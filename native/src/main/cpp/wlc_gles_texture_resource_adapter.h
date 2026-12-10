#pragma once

#include <GLES2/gl2.h>
#include "wlc_graphics_resource_types.h"

#include <cstdint>

// Unified low-level boundary for independently managed GLES texture resources.
// Handles, registry transactions, budgets, format decisions, and session
// ownership remain in the graphics core. Requires the owning current GL context.
struct WlcGlesTextureResourceContext {
    void* userData = nullptr;
    void (*setError)(void* userData, const char* message) = nullptr;
    bool (*checkError)(void* userData, const char* operation) = nullptr;
};

bool wlc_gles_texture_resource_create_batch(
        const WlcGlesTextureResourceContext& context,
        uint32_t count,
        GLuint* output,
        const WlcTextureSampling& sampling,
        const char* errorOperation);

void wlc_gles_texture_resource_delete(GLuint texture);
void wlc_gles_texture_resource_delete_batch(GLuint* textures, uint32_t count);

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
        double* uploadMs);

bool wlc_gles_texture_resource_apply_sampling(
        const WlcGlesTextureResourceContext& context,
        GLuint texture,
        const WlcTextureSampling& sampling,
        const char* invalidDescriptorError,
        const char* glErrorOperation);
