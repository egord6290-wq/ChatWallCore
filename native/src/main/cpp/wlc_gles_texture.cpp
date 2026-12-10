#include "wlc_gles_texture.h"
#include "wlc_gles_texture_sampling_adapter.h"

extern "C" GLuint wlc_gles_texture_create(const WlcTextureSampling& sampling) {
    WlcGlesTextureSampling resolved{};
    if (!wlc_gles_texture_sampling_resolve(sampling, &resolved)) return 0;
    GLuint texture = 0;
    glGenTextures(1, &texture);
    if (texture == 0) return 0;
    glBindTexture(GL_TEXTURE_2D, texture);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, resolved.minFilter);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, resolved.magFilter);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, resolved.wrapS);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, resolved.wrapT);
    return texture;
}

extern "C" void wlc_gles_texture_bind(GLenum target, GLuint texture) {
    glBindTexture(target, texture);
}

extern "C" void wlc_gles_texture_set_parameter(GLenum target, GLenum parameter,
                                                  GLint value) {
    glTexParameteri(target, parameter, value);
}

extern "C" bool wlc_gles_texture_apply_sampling(
        GLenum target, const WlcTextureSampling& sampling) {
    WlcGlesTextureSampling resolved{};
    if (!wlc_gles_texture_sampling_resolve(sampling, &resolved)) return false;
    glTexParameteri(target, GL_TEXTURE_MIN_FILTER, resolved.minFilter);
    glTexParameteri(target, GL_TEXTURE_MAG_FILTER, resolved.magFilter);
    glTexParameteri(target, GL_TEXTURE_WRAP_S, resolved.wrapS);
    glTexParameteri(target, GL_TEXTURE_WRAP_T, resolved.wrapT);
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
