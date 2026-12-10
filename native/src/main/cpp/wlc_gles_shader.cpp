#include "wlc_gles_shader.h"

#include "wlc_gles_shader_manager.h"

#include <cstdio>

namespace {

void writeError(char* output, size_t capacity, const char* message) {
    if (output == nullptr || capacity == 0) return;
    std::snprintf(output, capacity, "%s",
                  message == nullptr ? "Unknown shader error" : message);
}

GLuint compile(GLenum type, const char* source, char* error, size_t capacity) {
    const GLuint shader = glCreateShader(type);
    if (shader == 0) {
        writeError(error, capacity, "glCreateShader failed");
        return 0;
    }
    glShaderSource(shader, 1, &source, nullptr);
    glCompileShader(shader);
    GLint compiled = GL_FALSE;
    glGetShaderiv(shader, GL_COMPILE_STATUS, &compiled);
    if (compiled != GL_TRUE) {
        char log[384] = {};
        glGetShaderInfoLog(shader, static_cast<GLsizei>(sizeof(log)), nullptr, log);
        char message[448] = {};
        std::snprintf(message, sizeof(message), "Shader compilation failed: %s", log);
        writeError(error, capacity, message);
        glDeleteShader(shader);
        return 0;
    }
    return shader;
}

}  // namespace

extern "C" GLuint wlc_gles_build_program_with_attributes(
        const char* vertex_source, const char* fragment_source,
        const WlcGlesShaderAttributeDesc* attributes,
        unsigned int attribute_count, char* error_output, size_t error_capacity) {
    if (vertex_source == nullptr || fragment_source == nullptr
            || (attribute_count > 0 && attributes == nullptr)) {
        writeError(error_output, error_capacity, "Shader source or attribute list is null");
        return 0;
    }
    for (unsigned int i = 0; i < attribute_count; ++i) {
        if (attributes[i].name == nullptr || attributes[i].location < 0) {
            writeError(error_output, error_capacity, "Invalid shader attribute binding");
            return 0;
        }
    }
    const GLuint vertex = compile(GL_VERTEX_SHADER, vertex_source,
                                  error_output, error_capacity);
    if (vertex == 0) return 0;
    const GLuint fragment = compile(GL_FRAGMENT_SHADER, fragment_source,
                                    error_output, error_capacity);
    if (fragment == 0) {
        glDeleteShader(vertex);
        return 0;
    }
    const GLuint program = glCreateProgram();
    if (program == 0) {
        glDeleteShader(vertex);
        glDeleteShader(fragment);
        writeError(error_output, error_capacity, "glCreateProgram failed");
        return 0;
    }
    glAttachShader(program, vertex);
    glAttachShader(program, fragment);
    for (unsigned int i = 0; i < attribute_count; ++i) {
        glBindAttribLocation(program, static_cast<GLuint>(attributes[i].location),
                              attributes[i].name);
    }
    glLinkProgram(program);
    glDeleteShader(vertex);
    glDeleteShader(fragment);
    GLint linked = GL_FALSE;
    glGetProgramiv(program, GL_LINK_STATUS, &linked);
    if (linked != GL_TRUE) {
        char log[384] = {};
        glGetProgramInfoLog(program, static_cast<GLsizei>(sizeof(log)), nullptr, log);
        char message[448] = {};
        std::snprintf(message, sizeof(message), "Shader link failed: %s", log);
        writeError(error_output, error_capacity, message);
        glDeleteProgram(program);
        return 0;
    }
    if (error_output != nullptr && error_capacity > 0) error_output[0] = '\0';
    return program;
}

extern "C" GLuint wlc_gles_build_program(const char* vertex_source,
        const char* fragment_source, char* error_output, size_t error_capacity) {
    static const WlcGlesShaderAttributeDesc attributes[] = {
        {"aPosition", 0, true},
        {"aTexCoord", 1, true}
    };
    return wlc_gles_build_program_with_attributes(vertex_source, fragment_source,
            attributes, 2, error_output, error_capacity);
}
