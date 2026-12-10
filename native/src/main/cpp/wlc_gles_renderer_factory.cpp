#include "wlc_gles_renderer_factory.h"

#include "wlc_gles_renderer_session.h"

#include <new>

WlcRendererBackend* wlc_gles_renderer_create() noexcept {
    return new (std::nothrow) WlcGlesRendererSession();
}
