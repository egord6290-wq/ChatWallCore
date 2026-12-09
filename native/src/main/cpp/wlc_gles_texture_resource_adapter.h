#pragma once
#include <GLES2/gl2.h>
#include <cstdint>

// Unified low-level boundary for independently managed GLES texture resources.
// Handles, registry transactions, budgets, format decisions, and session
// ownership remain in the graphics core. Requires the owning current GL context.
struct WlcGlesTextureResourceContext {
    void* userData = nullptr;
    void (*setError)(void*, const char*) = nullptr;
    bool (*checkError)(void*, const char*) = nullptr;
};
bool wlc_gles_texture_resource_create_batch(const WlcGlesTextureResourceContext&, uint32_t, GLuint*, GLint, GLint, GLint, GLint, const char*);
void wlc_gles_texture_resource_delete(GLuint);
void wlc_gles_texture_resource_delete_batch(GLuint*, uint32_t);
bool wlc_gles_texture_resource_upload(const WlcGlesTextureResourceContext&, GLuint, GLsizei, GLsizei, GLint, GLenum, GLenum, const void*, bool, const char*, const char*, double*);
bool wlc_gles_texture_resource_apply_sampling(const WlcGlesTextureResourceContext&, GLuint, GLint, GLint, GLint, GLint, const char*, const char*);
