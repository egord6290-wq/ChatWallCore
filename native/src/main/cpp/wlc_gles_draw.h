#pragma once

#include <GLES2/gl2.h>

#include <cstddef>
#include <cstdint>

typedef struct WlcGlesVertexAttribute {
    GLuint index;
    GLint component_count;
    GLenum type;
    GLboolean normalized;
    GLsizei stride;
    uintptr_t offset;
} WlcGlesVertexAttribute;

// Draws using the currently bound GL_ARRAY_BUFFER. Attribute arrays are
// enabled for the duration of the draw and disabled before returning.
// The caller retains buffer ownership and is responsible for binding state.
bool wlc_gles_draw_arrays(GLenum mode, GLint first, GLsizei count,
                          const WlcGlesVertexAttribute* attributes,
                          size_t attribute_count);
