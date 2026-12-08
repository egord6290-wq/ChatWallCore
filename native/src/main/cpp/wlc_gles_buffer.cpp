#include "wlc_gles_buffer.h"

extern "C" GLuint wlc_gles_buffer_create(GLenum target, GLsizeiptr size,
                                          const void* data, GLenum usage) {
    GLuint buffer = 0;
    glGenBuffers(1, &buffer);
    if (buffer == 0) return 0;
    glBindBuffer(target, buffer);
    glBufferData(target, size, data, usage);
    return buffer;
}

extern "C" void wlc_gles_buffer_delete(GLuint buffer) {
    if (buffer != 0) glDeleteBuffers(1, &buffer);
}

extern "C" void wlc_gles_buffer_bind(GLenum target, GLuint buffer) {
    glBindBuffer(target, buffer);
}

extern "C" void wlc_gles_buffer_allocate(GLenum target, GLsizeiptr size,
                                          const void* data, GLenum usage) {
    glBufferData(target, size, data, usage);
}

extern "C" void wlc_gles_buffer_update(GLenum target, GLintptr offset,
                                        GLsizeiptr size, const void* data) {
    glBufferSubData(target, offset, size, data);
}
