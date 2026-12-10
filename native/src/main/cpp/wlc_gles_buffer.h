#pragma once

#include <GLES2/gl2.h>

#ifdef __cplusplus
extern "C" {
#endif

// Requires the caller's GLES context to be current on the render thread.
GLuint wlc_gles_buffer_create(GLenum target, GLsizeiptr size, const void* data, GLenum usage);
void wlc_gles_buffer_delete(GLuint buffer);
void wlc_gles_buffer_bind(GLenum target, GLuint buffer);
void wlc_gles_buffer_allocate(GLenum target, GLsizeiptr size, const void* data, GLenum usage);
void wlc_gles_buffer_update(GLenum target, GLintptr offset, GLsizeiptr size, const void* data);

#ifdef __cplusplus
}
#endif
