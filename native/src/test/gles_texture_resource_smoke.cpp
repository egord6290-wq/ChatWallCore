#include "wlc_gles_texture_resource_adapter.h"
#include "wlc_gles_texture.h"
#include "wlc_gles_state.h"
#ifdef NDEBUG
#undef NDEBUG
#endif
#include <cassert>
#include <string>
#include <vector>
namespace {struct G{std::vector<std::string> calls;GLuint next=1;uint32_t count=0,fail=0;bool sampling=true;};struct S{std::vector<std::string> checks;std::string error;bool result=true;};G* g=nullptr;void err(void*p,const char*m){static_cast<S*>(p)->error=m?m:"";}bool check(void*p,const char*o){auto*s=static_cast<S*>(p);s->checks.emplace_back(o?o:"");if(!s->result)s->error="GL error";return s->result;}}
GLuint wlc_gles_texture_create(GLint a,GLint b,GLint c,GLint d){g->calls.emplace_back("create:"+std::to_string(a)+":"+std::to_string(b)+":"+std::to_string(c)+":"+std::to_string(d));++g->count;if(g->fail&&g->count==g->fail)return 0;return g->next++;}
void wlc_gles_texture_delete(GLuint id){g->calls.emplace_back("delete:"+std::to_string(id));}
void wlc_gles_texture_bind(GLenum,GLuint id){g->calls.emplace_back("bind:"+std::to_string(id));}
void wlc_gles_pixel_store(GLenum,GLint v){g->calls.emplace_back("pixel:"+std::to_string(v));}
void wlc_gles_texture_update(GLint,GLint,GLsizei w,GLsizei h,GLenum,GLenum,const void*){g->calls.emplace_back("update:"+std::to_string(w)+"x"+std::to_string(h));}
void wlc_gles_texture_allocate(GLint,GLsizei w,GLsizei h,GLenum,GLenum,const void*){g->calls.emplace_back("allocate:"+std::to_string(w)+"x"+std::to_string(h));}
bool wlc_gles_texture_apply_sampling(GLenum,GLint,GLint,GLint,GLint){g->calls.emplace_back("sampling");return g->sampling;}
int main(){G x;S s;g=&x;WlcGlesTextureResourceContext c{&s,err,check};GLuint ids[3]={9,9,9};
 assert(wlc_gles_texture_resource_create_batch(c,3,ids,1,2,3,4,"create"));assert(ids[0]==1&&ids[2]==3&&s.checks.back()=="create");
 wlc_gles_texture_resource_delete_batch(ids,3);assert(ids[0]==0&&x.calls.back()=="delete:3");
 x.calls.clear();x.count=0;x.next=10;x.fail=2;assert(!wlc_gles_texture_resource_create_batch(c,3,ids,1,2,3,4,"unused"));assert(ids[0]==0&&x.calls.back()=="delete:10");
 x.fail=0;x.calls.clear();unsigned char px[4]={};assert(wlc_gles_texture_resource_upload(c,7,2,2,4,5,6,px,false,"upd","alloc",nullptr));assert(x.calls[0]=="bind:7"&&x.calls[1]=="pixel:1"&&x.calls[2]=="allocate:2x2");
 x.calls.clear();assert(wlc_gles_texture_resource_upload(c,7,2,2,4,5,6,px,true,"upd","alloc",nullptr));assert(x.calls[2]=="update:2x2");
 x.calls.clear();assert(wlc_gles_texture_resource_apply_sampling(c,7,1,2,3,4,"invalid","sample"));assert(x.calls[1]=="sampling");
 x.sampling=false;s.error.clear();assert(!wlc_gles_texture_resource_apply_sampling(c,7,1,2,3,4,"invalid","sample"));assert(s.error=="invalid");
 x.calls.clear();assert(!wlc_gles_texture_resource_upload(c,0,2,2,4,5,6,px,false,"u","a",nullptr));assert(x.calls.empty());
 WlcGlesTextureResourceContext missing{&s,err,nullptr};assert(!wlc_gles_texture_resource_apply_sampling(missing,7,1,2,3,4,"bad","err"));assert(s.error=="GLES texture-resource adapter has no GL error callback");return 0;}
