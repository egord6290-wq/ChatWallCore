#pragma once

#include "wlc_renderer_backend.h"

// Composition-root factory. The returned backend is owned by Graphics Core.
WlcRendererBackend* wlc_gles_renderer_create() noexcept;
