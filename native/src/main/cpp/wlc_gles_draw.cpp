#include "wlc_gles_draw.h"

bool wlc_gles_draw_arrays(GLenum mode, GLint first, GLsizei count,
                          const WlcGlesVertexAttribute* attributes,
                          size_t attribute_count) {
    if (attributes == nullptr || attribute_count == 0 || attribute_count > 16
            || first < 0 || count <= 0) {
        return false;
    }

    for (size_t i = 0; i < attribute_count; ++i) {
        const WlcGlesVertexAttribute& attribute = attributes[i];
        if (attribute.component_count < 1 || attribute.component_count > 4
                || attribute.stride < 0) {
            return false;
        }
    }

    for (size_t i = 0; i < attribute_count; ++i) {
        const WlcGlesVertexAttribute& attribute = attributes[i];
        glEnableVertexAttribArray(attribute.index);
        glVertexAttribPointer(attribute.index, attribute.component_count,
                              attribute.type, attribute.normalized,
                              attribute.stride,
                              reinterpret_cast<const void*>(attribute.offset));
    }

    glDrawArrays(mode, first, count);

    for (size_t i = 0; i < attribute_count; ++i) {
        glDisableVertexAttribArray(attributes[i].index);
    }
    return true;
}
