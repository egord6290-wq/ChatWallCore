#pragma once

#include "wlc_gles_texture.h"

#include <cstdint>

struct WlcGlesTextureObjectContext {
    void* userData = nullptr;
    void (*setError)(void* userData, const char* message) = nullptr;
    bool (*checkError)(void* userData, const char* operation) = nullptr;
};

// Creates independently owned texture objects with the requested initial sampler state.
// On failure, every partial object is deleted and all output slots are reset to zero.
bool wlc_gles_texture_object_create_batch(
        const WlcGlesTextureObjectContext& context,
        uint32_t count,
        GLuint* output,
        GLint minFilter, GLint magFilter,
        GLint wrapS, GLint wrapT,
        const char* errorOperation);

// Deletes one object or a batch without changing core-owned registry/accounting state.
void wlc_gles_texture_object_delete(GLuint texture);
void wlc_gles_texture_object_delete_batch(GLuint* textures, uint32_t count);
