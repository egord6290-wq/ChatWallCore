#pragma once

#include <GLES2/gl2.h>

// Fixed-function GLES state commands. Caller must own the current render context.
void wlc_gles_viewport(GLint x, GLint y, GLsizei width, GLsizei height);
void wlc_gles_pixel_store(GLenum parameter, GLint value);
void wlc_gles_active_texture(GLenum texture_unit);
void wlc_gles_enable(GLenum capability);
void wlc_gles_disable(GLenum capability);
void wlc_gles_clear_color(GLfloat red, GLfloat green, GLfloat blue, GLfloat alpha);
void wlc_gles_clear(GLbitfield mask);
void wlc_gles_blend_func(GLenum source_factor, GLenum destination_factor);
void wlc_gles_blend_func_separate(GLenum source_color_factor, GLenum destination_color_factor,
                                  GLenum source_alpha_factor, GLenum destination_alpha_factor);
