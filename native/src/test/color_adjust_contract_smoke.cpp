#include "wlc_color_adjust_contract.h"

#include <limits>

#define CHECK(condition) do { if (!(condition)) return __LINE__; } while (0)

int main() {
    float values[] = {0.0f, 1.0f, 1.0f};
    WlcEffectsPass pass{"color_adjust", 1, values, 3, 0};
    CHECK(wlc_color_adjust_pass_valid(pass));

    values[0] = -1.0f; values[1] = 0.0f; values[2] = 0.0f;
    CHECK(wlc_color_adjust_pass_valid(pass));
    values[0] = 1.0f; values[1] = 2.0f; values[2] = 2.0f;
    CHECK(wlc_color_adjust_pass_valid(pass));

    values[0] = -1.001f; CHECK(!wlc_color_adjust_pass_valid(pass));
    values[0] = 1.001f; CHECK(!wlc_color_adjust_pass_valid(pass));
    values[0] = 0.0f; values[1] = -0.001f; CHECK(!wlc_color_adjust_pass_valid(pass));
    values[1] = 2.001f; CHECK(!wlc_color_adjust_pass_valid(pass));
    values[1] = 1.0f; values[2] = -0.001f; CHECK(!wlc_color_adjust_pass_valid(pass));
    values[2] = 2.001f; CHECK(!wlc_color_adjust_pass_valid(pass));

    values[2] = std::numeric_limits<float>::quiet_NaN();
    CHECK(!wlc_color_adjust_pass_valid(pass));
    values[2] = std::numeric_limits<float>::infinity();
    CHECK(!wlc_color_adjust_pass_valid(pass));
    values[2] = 1.0f;

    pass.parameterCount = 2; CHECK(!wlc_color_adjust_pass_valid(pass));
    pass.parameterCount = 3; pass.parameters = nullptr; CHECK(!wlc_color_adjust_pass_valid(pass));
    pass.parameters = values; pass.revision = 2; CHECK(!wlc_color_adjust_pass_valid(pass));
    pass.revision = 1; pass.auxiliaryTargetCount = 1; CHECK(!wlc_color_adjust_pass_valid(pass));
    pass.auxiliaryTargetCount = 0; pass.id = "tint"; CHECK(!wlc_color_adjust_pass_valid(pass));
    return 0;
}
