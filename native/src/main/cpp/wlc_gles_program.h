#pragma once

#include <GLES2/gl2.h>

// Program and uniform operations require the caller's current GLES context.
// Program handles remain owned by the graphics session.
GLint wlc_gles_program_attribute_location(GLuint program, const char* name);
GLint wlc_gles_program_uniform_location(GLuint program, const char* name);
void wlc_gles_program_use(GLuint program);
void wlc_gles_program_delete(GLuint program);

void wlc_gles_uniform_1i(GLint location, GLint value);
void wlc_gles_uniform_1f(GLint location, GLfloat value);
void wlc_gles_uniform_2f(GLint location, GLfloat x, GLfloat y);
void wlc_gles_uniform_4f(GLint location, GLfloat x, GLfloat y, GLfloat z, GLfloat w);
void wlc_gles_uniform_1fv(GLint location, GLsizei count, const GLfloat* values);
