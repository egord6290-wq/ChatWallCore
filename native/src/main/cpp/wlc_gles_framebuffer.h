#pragma once

#include <GLES2/gl2.h>

#ifdef __cplusplus
extern "C" {
#endif

// Requires the caller's GLES context to be current on the render thread.
GLuint wlc_gles_framebuffer_create(void);
void wlc_gles_framebuffer_delete(GLuint framebuffer);
void wlc_gles_framebuffer_bind(GLuint framebuffer);
void wlc_gles_framebuffer_attach_texture(GLuint texture);
GLenum wlc_gles_framebuffer_status(void);

#ifdef __cplusplus
}
#endif
