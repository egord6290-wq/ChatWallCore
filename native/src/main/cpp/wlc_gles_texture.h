#pragma once

#include <GLES2/gl2.h>

#ifdef __cplusplus
extern "C" {
#endif

// Requires the caller's GLES context to be current on the render thread.
GLuint wlc_gles_texture_create(GLint min_filter, GLint mag_filter,
                               GLint wrap_s, GLint wrap_t);
void wlc_gles_texture_delete(GLuint texture);
void wlc_gles_texture_bind(GLenum target, GLuint texture);
void wlc_gles_texture_set_parameter(GLenum target, GLenum parameter, GLint value);
// Applies a validated sampling descriptor to the currently bound texture.
// Supported filters: NEAREST/LINEAR; wraps: CLAMP_TO_EDGE/REPEAT/MIRRORED_REPEAT.
bool wlc_gles_texture_apply_sampling(GLenum target, GLint min_filter, GLint mag_filter,
                                     GLint wrap_s, GLint wrap_t);
void wlc_gles_texture_allocate(GLint internal_format, GLsizei width, GLsizei height,
                               GLenum external_format, GLenum type, const void* pixels);
void wlc_gles_texture_update(GLint x, GLint y, GLsizei width, GLsizei height,
                             GLenum external_format, GLenum type, const void* pixels);

#ifdef __cplusplus
}
#endif
