#pragma once

// Isolated host-only GLES declarations for the Gaussian blur adapter smoke.
typedef unsigned int GLenum;
typedef unsigned char GLubyte;
typedef unsigned int GLbitfield;
typedef unsigned int GLuint;
typedef int GLint;
typedef int GLsizei;
typedef int GLsizeiptr;
typedef int GLintptr;
typedef unsigned char GLboolean;
typedef float GLfloat;

#define GL_VERSION 0x1F02
#define GL_FALSE 0
#define GL_TRUE 1
#define GL_ARRAY_BUFFER 0x8892
#define GL_DYNAMIC_DRAW 0x88E8
#define GL_STATIC_DRAW 0x88E4
#define GL_FLOAT 0x1406
#define GL_TRIANGLE_STRIP 0x0005
#define GL_TEXTURE_2D 0x0DE1
#define GL_TEXTURE0 0x84C0
#define GL_FRAMEBUFFER 0x8D40
#define GL_FRAMEBUFFER_COMPLETE 0x8CD5
#define GL_RGBA 0x1908
#define GL_UNSIGNED_BYTE 0x1401
#define GL_BLEND 0x0BE2
#define GL_COLOR_BUFFER_BIT 0x00004000

typedef char GLchar;
#define GL_VERTEX_SHADER 0x8B31
#define GL_FRAGMENT_SHADER 0x8B30
#define GL_COMPILE_STATUS 0x8B81
#define GL_LINK_STATUS 0x8B82
#define GL_ACTIVE_UNIFORMS 0x8B86
#define GL_ACTIVE_UNIFORM_MAX_LENGTH 0x8B87
#define GL_INT 0x1404
#define GL_FLOAT_VEC2 0x8B50
#define GL_FLOAT_VEC4 0x8B52
#define GL_SAMPLER_2D 0x8B5E
GLuint glCreateShader(GLenum type);
void glShaderSource(GLuint shader, GLsizei count, const GLchar* const* string, const GLint* length);
void glCompileShader(GLuint shader);
void glGetShaderiv(GLuint shader, GLenum pname, GLint* params);
void glGetShaderInfoLog(GLuint shader, GLsizei maxLength, GLsizei* length, GLchar* infoLog);
void glDeleteShader(GLuint shader);
GLuint glCreateProgram(void);
void glAttachShader(GLuint program, GLuint shader);
void glBindAttribLocation(GLuint program, GLuint index, const GLchar* name);
void glLinkProgram(GLuint program);
void glGetProgramiv(GLuint program, GLenum pname, GLint* params);
void glGetProgramInfoLog(GLuint program, GLsizei maxLength, GLsizei* length, GLchar* infoLog);
inline void glGetActiveUniform(GLuint, GLuint index, GLsizei bufSize,
                               GLsizei* length, GLint* size, GLenum* type, GLchar* name) {
    static const char* names[] = {
        "uTexture", "uTexelSize", "uDirection", "uRadius", "uWeights[0]",
        "uAlpha", "uTint", "uMask", "uMaskEnabled", "uMaskMode",
        "uMask2", "uMask2Enabled", "uMask2Mode", "uMaskCombine",
        "uChannelMode", "uBlendMode", "uAmount"
    };
    static const GLenum types[] = {
        GL_SAMPLER_2D, GL_FLOAT_VEC2, GL_FLOAT_VEC2, GL_FLOAT, GL_FLOAT,
        GL_FLOAT, GL_FLOAT_VEC4, GL_SAMPLER_2D, GL_FLOAT, GL_FLOAT,
        GL_SAMPLER_2D, GL_FLOAT, GL_FLOAT, GL_FLOAT, GL_FLOAT, GL_FLOAT, GL_FLOAT
    };
    static const GLint sizes[] = {
        1, 1, 1, 1, 7, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1
    };
    if (index >= 17 || bufSize <= 0 || name == nullptr) return;
    GLsizei copied = 0;
    while (names[index][copied] != '\0' && copied < bufSize - 1) {
        name[copied] = names[index][copied];
        ++copied;
    }
    name[copied] = '\0';
    if (length != nullptr) *length = copied;
    if (size != nullptr) *size = sizes[index];
    if (type != nullptr) *type = types[index];
}
void glDeleteProgram(GLuint program);

void glEnableVertexAttribArray(GLuint index);
void glDisableVertexAttribArray(GLuint index);
void glVertexAttribPointer(GLuint index, GLint size, GLenum type, GLboolean normalized, GLsizei stride, const void* pointer);
void glDrawArrays(GLenum mode, GLint first, GLsizei count);


const GLubyte* glGetString(GLenum name);
