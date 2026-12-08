#include "wlc_gles_program.h"

GLint wlc_gles_program_attribute_location(GLuint program, const char* name) {
    return glGetAttribLocation(program, name);
}

GLint wlc_gles_program_uniform_location(GLuint program, const char* name) {
    return glGetUniformLocation(program, name);
}

void wlc_gles_program_use(GLuint program) {
    glUseProgram(program);
}

void wlc_gles_program_delete(GLuint program) {
    glDeleteProgram(program);
}

void wlc_gles_uniform_1i(GLint location, GLint value) {
    glUniform1i(location, value);
}

void wlc_gles_uniform_1f(GLint location, GLfloat value) {
    glUniform1f(location, value);
}

void wlc_gles_uniform_2f(GLint location, GLfloat x, GLfloat y) {
    glUniform2f(location, x, y);
}

void wlc_gles_uniform_4f(GLint location, GLfloat x, GLfloat y, GLfloat z, GLfloat w) {
    glUniform4f(location, x, y, z, w);
}

void wlc_gles_uniform_1fv(GLint location, GLsizei count, const GLfloat* values) {
    glUniform1fv(location, count, values);
}
