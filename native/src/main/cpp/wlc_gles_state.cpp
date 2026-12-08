#include "wlc_gles_state.h"

void wlc_gles_viewport(GLint x, GLint y, GLsizei width, GLsizei height) {
    glViewport(x, y, width, height);
}
void wlc_gles_pixel_store(GLenum parameter, GLint value) {
    glPixelStorei(parameter, value);
}
void wlc_gles_active_texture(GLenum texture_unit) {
    glActiveTexture(texture_unit);
}
void wlc_gles_enable(GLenum capability) {
    glEnable(capability);
}
void wlc_gles_disable(GLenum capability) {
    glDisable(capability);
}
void wlc_gles_clear_color(GLfloat red, GLfloat green, GLfloat blue, GLfloat alpha) {
    glClearColor(red, green, blue, alpha);
}
void wlc_gles_clear(GLbitfield mask) {
    glClear(mask);
}
void wlc_gles_blend_func(GLenum source_factor, GLenum destination_factor) {
    glBlendFunc(source_factor, destination_factor);
}
