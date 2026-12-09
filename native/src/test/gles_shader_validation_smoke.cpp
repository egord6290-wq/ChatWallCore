#include "wlc_gles_shader_validation.h"

int main() {
    const int32_t valid[] = {0, 1, 7, 12};
    if (!wlc_gles_shader_locations_valid(valid, 4)) return 1;

    const int32_t zeroIsValid[] = {0};
    if (!wlc_gles_shader_locations_valid(zeroIsValid, 1)) return 2;

    const int32_t invalidFirst[] = {-1, 1, 2};
    if (wlc_gles_shader_locations_valid(invalidFirst, 3)) return 3;

    const int32_t invalidMiddle[] = {0, -1, 2};
    if (wlc_gles_shader_locations_valid(invalidMiddle, 3)) return 4;

    const int32_t invalidLast[] = {0, 1, -1};
    if (wlc_gles_shader_locations_valid(invalidLast, 3)) return 5;

    if (wlc_gles_shader_locations_valid(nullptr, 1)) return 6;
    if (wlc_gles_shader_locations_valid(valid, 0)) return 7;
    return 0;
}
