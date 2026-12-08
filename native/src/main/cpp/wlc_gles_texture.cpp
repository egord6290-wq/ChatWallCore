#include "wlc_gles_texture.h"

extern "C" GLuint wlc_gles_texture_create(GLint min_filter, GLint mag_filter,
                                           GLint wrap_s, GLint wrap_t) {
    GLuint texture = 0;
    glGenTextures(1, &texture);
    if (texture == 0) return 0;
    glBindTexture(GL_TEXTURE_2D, texture);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, min_filter);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, mag_filter);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, wrap_s);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, wrap_t);
    return texture;
}

extern "C" void wlc_gles_texture_bind(GLenum target, GLuint texture) {
    glBindTexture(target, texture);
}

extern "C" void wlc_gles_texture_set_parameter(GLenum target, GLenum parameter,
                                                  GLint value) {
    glTexParameteri(target, parameter, value);
}

extern "C" void wlc_gles_texture_delete(GLuint texture) {
    if (texture != 0) glDeleteTextures(1, &texture);
}

extern "C" void wlc_gles_texture_allocate(GLint internal_format,
                                           GLsizei width, GLsizei height,
                                           GLenum external_format, GLenum type,
                                           const void* pixels) {
    glTexImage2D(GL_TEXTURE_2D, 0, internal_format, width, height, 0,
                 external_format, type, pixels);
}

extern "C" void wlc_gles_texture_update(GLint x, GLint y,
                                         GLsizei width, GLsizei height,
                                         GLenum external_format, GLenum type,
                                         const void* pixels) {
    glTexSubImage2D(GL_TEXTURE_2D, 0, x, y, width, height,
                    external_format, type, pixels);
}
