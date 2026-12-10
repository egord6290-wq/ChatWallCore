#ifndef CHATWALL_WLC_GLES_SHADER_H
#define CHATWALL_WLC_GLES_SHADER_H

#include <GLES2/gl2.h>
#include <stddef.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct WlcGlesShaderAttributeDesc WlcGlesShaderAttributeDesc;

GLuint wlc_gles_build_program(const char* vertex_source,
                              const char* fragment_source,
                              char* error_output,
                              size_t error_capacity);
GLuint wlc_gles_build_program_with_attributes(
        const char* vertex_source,
        const char* fragment_source,
        const WlcGlesShaderAttributeDesc* attributes,
        unsigned int attribute_count,
        char* error_output,
        size_t error_capacity);

#ifdef __cplusplus
}
#endif

#endif
