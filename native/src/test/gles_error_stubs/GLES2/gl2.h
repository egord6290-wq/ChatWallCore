#pragma once

typedef unsigned int GLenum;
#define GL_NO_ERROR 0
#define GL_CONTEXT_LOST 0x0507

#ifdef __cplusplus
extern "C" {
#endif
GLenum glGetError(void);
#ifdef __cplusplus
}
#endif
