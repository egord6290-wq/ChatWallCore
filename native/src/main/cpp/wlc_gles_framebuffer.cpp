#include "wlc_gles_framebuffer.h"

extern "C" GLuint wlc_gles_framebuffer_create(void) {
    GLuint framebuffer = 0;
    glGenFramebuffers(1, &framebuffer);
    return framebuffer;
}

extern "C" void wlc_gles_framebuffer_delete(GLuint framebuffer) {
    if (framebuffer != 0) glDeleteFramebuffers(1, &framebuffer);
}

extern "C" void wlc_gles_framebuffer_bind(GLuint framebuffer) {
    glBindFramebuffer(GL_FRAMEBUFFER, framebuffer);
}

extern "C" void wlc_gles_framebuffer_attach_texture(GLuint texture) {
    glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, texture, 0);
}

extern "C" GLenum wlc_gles_framebuffer_status(void) {
    return glCheckFramebufferStatus(GL_FRAMEBUFFER);
}
