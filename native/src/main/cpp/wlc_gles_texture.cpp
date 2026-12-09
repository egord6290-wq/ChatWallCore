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

extern "C" bool wlc_gles_texture_apply_sampling(GLenum target, GLint min_filter,
                                                 GLint mag_filter, GLint wrap_s,
                                                 GLint wrap_t) {
    const bool valid_filter = (min_filter == GL_NEAREST || min_filter == GL_LINEAR)
            && (mag_filter == GL_NEAREST || mag_filter == GL_LINEAR);
    const bool valid_wrap = (wrap_s == GL_CLAMP_TO_EDGE || wrap_s == GL_REPEAT
            || wrap_s == GL_MIRRORED_REPEAT)
            && (wrap_t == GL_CLAMP_TO_EDGE || wrap_t == GL_REPEAT
            || wrap_t == GL_MIRRORED_REPEAT);
    if (!valid_filter || !valid_wrap) return false;

    glTexParameteri(target, GL_TEXTURE_MIN_FILTER, min_filter);
    glTexParameteri(target, GL_TEXTURE_MAG_FILTER, mag_filter);
    glTexParameteri(target, GL_TEXTURE_WRAP_S, wrap_s);
    glTexParameteri(target, GL_TEXTURE_WRAP_T, wrap_t);
    return true;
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
