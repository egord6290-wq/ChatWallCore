#include "wlc_gles_texture_resource_adapter.h"
#include "wlc_gles_state.h"
#include "wlc_gles_texture.h"
#include <chrono>
namespace {
void setError(const WlcGlesTextureResourceContext& c,const char* m){if(c.setError)c.setError(c.userData,m);}
bool checkError(const WlcGlesTextureResourceContext& c,const char* op){return c.checkError&&c.checkError(c.userData,op);}
void deleteCreated(GLuint* ids,uint32_t n){for(uint32_t i=0;i<n;++i)if(ids[i]){wlc_gles_texture_delete(ids[i]);ids[i]=0;}}
}
bool wlc_gles_texture_resource_create_batch(const WlcGlesTextureResourceContext& c,uint32_t n,GLuint* out,GLint minF,GLint magF,GLint s,GLint t,const char* op){
 if(!out||!n){setError(c,"GLES texture-resource adapter received an invalid batch");return false;}
 for(uint32_t i=0;i<n;++i)out[i]=0;
 if(!c.setError||!c.checkError){setError(c,"GLES texture-resource adapter has no GL error callback");return false;}
 for(uint32_t i=0;i<n;++i){out[i]=wlc_gles_texture_create(minF,magF,s,t);if(!out[i]){deleteCreated(out,n);setError(c,"glGenTextures failed during independent texture batch create");return false;}}
 if(!checkError(c,op?op:"Independent texture batch initialization failed")){deleteCreated(out,n);return false;}
 return true;
}
void wlc_gles_texture_resource_delete(GLuint id){wlc_gles_texture_delete(id);}
void wlc_gles_texture_resource_delete_batch(GLuint* ids,uint32_t n){if(ids)deleteCreated(ids,n);}
bool wlc_gles_texture_resource_upload(const WlcGlesTextureResourceContext& c,GLuint id,GLsizei w,GLsizei h,GLint internal,GLenum external,GLenum type,const void* pixels,bool same,const char* updateError,const char* allocationError,double* ms){
 if(ms)*ms=0.0;
 if(!id||w<=0||h<=0||!pixels){setError(c,"Invalid GLES texture-resource upload arguments");return false;}
 if(!c.checkError){setError(c,"GLES texture-resource adapter has no GL error callback");return false;}
 wlc_gles_texture_bind(GL_TEXTURE_2D,id);wlc_gles_pixel_store(GL_UNPACK_ALIGNMENT,1);
 const auto start=std::chrono::steady_clock::now();
 if(same)wlc_gles_texture_update(0,0,w,h,external,type,pixels);else wlc_gles_texture_allocate(internal,w,h,external,type,pixels);
 if(ms)*ms=std::chrono::duration<double,std::milli>(std::chrono::steady_clock::now()-start).count();
 return checkError(c,same?updateError:allocationError);
}
bool wlc_gles_texture_resource_apply_sampling(const WlcGlesTextureResourceContext& c,GLuint id,GLint minF,GLint magF,GLint s,GLint t,const char* invalid,const char* op){
 if(!id){setError(c,invalid);return false;}
 if(!c.checkError){setError(c,"GLES texture-resource adapter has no GL error callback");return false;}
 wlc_gles_texture_bind(GL_TEXTURE_2D,id);
 if(!wlc_gles_texture_apply_sampling(GL_TEXTURE_2D,minF,magF,s,t)){setError(c,invalid);return false;}
 return checkError(c,op);
}
