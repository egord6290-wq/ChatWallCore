#pragma once

typedef unsigned int GLenum;
#define GL_NO_ERROR 0

#ifdef __cplusplus
extern "C" {
#endif
GLenum glGetError(void);
#ifdef __cplusplus
}
#endif
