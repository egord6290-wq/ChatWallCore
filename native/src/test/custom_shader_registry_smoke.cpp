#include "wlc_custom_shader_registry.h"

#ifdef NDEBUG
#undef NDEBUG
#endif
#include <cassert>
#include <cmath>
#include <limits>
#include <string>

namespace {

WlcCustomShaderDescriptor makeDescriptor() {
    WlcCustomShaderDescriptor descriptor;
    descriptor.id = "custom.demo.invert";
    descriptor.revision = 1;
    descriptor.gles2FragmentSource =
            "precision mediump float; varying vec2 vTexCoord; uniform sampler2D uTexture;"
            "void main(){ gl_FragColor=vec4(1.0)-texture2D(uTexture,vTexCoord); }";
    descriptor.gles3FragmentSource =
            "#version 300 es\nprecision mediump float; in vec2 vTexCoord;"
            "uniform sampler2D uTexture; out vec4 color;"
            "void main(){ color=vec4(1.0)-texture(uTexture,vTexCoord); }";

    WlcCustomShaderParameter brightness;
    brightness.name = "brightness";
    brightness.type = WlcCustomShaderParameterType::Float;
    brightness.defaultValues[0] = 0.0f;
    brightness.minimumValues[0] = -1.0f;
    brightness.maximumValues[0] = 1.0f;
    brightness.hasMinimum = true;
    brightness.hasMaximum = true;
    descriptor.parameters.push_back(brightness);

    WlcCustomShaderParameter offset;
    offset.name = "offset";
    offset.type = WlcCustomShaderParameterType::Vec2;
    offset.defaultValues[0] = 0.25f;
    offset.defaultValues[1] = -0.25f;
    descriptor.parameters.push_back(offset);

    WlcCustomShaderParameter tint;
    tint.name = "tint";
    tint.type = WlcCustomShaderParameterType::Vec4;
    tint.defaultValues[0] = 1.0f;
    tint.defaultValues[1] = 0.5f;
    tint.defaultValues[2] = 0.25f;
    tint.defaultValues[3] = 1.0f;
    descriptor.parameters.push_back(tint);

    WlcCustomShaderParameter mode;
    mode.name = "mode";
    mode.type = WlcCustomShaderParameterType::Int;
    mode.intDefault = 2;
    mode.intMinimum = 0;
    mode.intMaximum = 4;
    mode.hasIntMinimum = true;
    mode.hasIntMaximum = true;
    descriptor.parameters.push_back(mode);
    return descriptor;
}

}  // namespace

int main() {
    WlcCustomShaderRegistry registry;
    WlcCustomShaderDescriptor descriptor = makeDescriptor();
    WlcCustomShaderId id = 99;
    assert(registry.registerDescriptor(descriptor, &id));
    assert(id != 0 && registry.size() == 1);

    // Registration owns immutable CPU copies, not references into caller memory.
    descriptor.gles2FragmentSource.clear();
    descriptor.parameters[0].defaultValues[0] = 99.0f;
    const WlcCustomShaderDescriptor* stored = registry.find(id);
    assert(stored != nullptr);
    assert(!stored->gles2FragmentSource.empty());
    assert(stored->parameters[0].defaultValues[0] == 0.0f);

    // Re-registering identical ID/revision/content is idempotent.
    WlcCustomShaderDescriptor identical = makeDescriptor();
    WlcCustomShaderId sameId = 0;
    assert(registry.registerDescriptor(identical, &sameId));
    assert(sameId == id && registry.size() == 1);

    // Same ID/revision with different source is a conflict, not replacement.
    WlcCustomShaderDescriptor conflict = identical;
    conflict.gles3FragmentSource += " // changed";
    WlcCustomShaderId rejected = 77;
    assert(!registry.registerDescriptor(conflict, &rejected));
    assert(rejected == 0 && registry.find(id)->gles3FragmentSource
            == identical.gles3FragmentSource);

    // A new revision may coexist without invalidating the old descriptor.
    WlcCustomShaderDescriptor revision = identical;
    revision.revision = 2;
    WlcCustomShaderId revisionId = 0;
    assert(registry.registerDescriptor(revision, &revisionId));
    assert(revisionId != id && registry.size() == 2);
    assert(registry.find(id)->revision == 1);
    assert(registry.find(revisionId)->revision == 2);

    WlcCustomShaderDescriptor invalid = identical;
    invalid.id = "custom..empty";
    assert(!registry.registerDescriptor(invalid, &rejected));
    invalid = identical;
    invalid.id = "Custom.demo.case";
    assert(!registry.registerDescriptor(invalid, &rejected));
    invalid = identical;
    invalid.revision = 0;
    assert(!registry.registerDescriptor(invalid, &rejected));
    invalid = identical;
    invalid.gles2FragmentSource.clear();
    assert(!registry.registerDescriptor(invalid, &rejected));
    invalid = identical;
    invalid.gles2FragmentSource = std::string("abc\0def", 7);
    assert(!registry.registerDescriptor(invalid, &rejected));
    invalid = identical;
    invalid.gles2FragmentSource.assign(
            WlcCustomShaderRegistry::kMaxSourceBytesPerProfile + 1, 'x');
    assert(!registry.registerDescriptor(invalid, &rejected));

    invalid = identical;
    invalid.parameters[0].name = "BadName";
    assert(!registry.registerDescriptor(invalid, &rejected));
    invalid = identical;
    invalid.parameters[1].name = "brightness";
    assert(!registry.registerDescriptor(invalid, &rejected));
    invalid = identical;
    invalid.parameters[0].defaultValues[0] =
            std::numeric_limits<float>::quiet_NaN();
    assert(!registry.registerDescriptor(invalid, &rejected));
    invalid = identical;
    invalid.parameters[0].defaultValues[0] = 1.5f;
    assert(!registry.registerDescriptor(invalid, &rejected));
    invalid = identical;
    invalid.parameters[0].minimumValues[0] = 2.0f;
    invalid.parameters[0].maximumValues[0] = -2.0f;
    assert(!registry.registerDescriptor(invalid, &rejected));
    invalid = identical;
    invalid.parameters[3].intDefault = 5;
    assert(!registry.registerDescriptor(invalid, &rejected));
    invalid = identical;
    invalid.parameters[3].hasMinimum = true;
    assert(!registry.registerDescriptor(invalid, &rejected));

    invalid = identical;
    invalid.parameters.resize(WlcCustomShaderRegistry::kMaxParameterCount + 1);
    assert(!registry.registerDescriptor(invalid, &rejected));

    assert(!registry.unregisterDescriptor(0));
    assert(registry.unregisterDescriptor(id));
    assert(registry.find(id) == nullptr);
    assert(!registry.unregisterDescriptor(id));
    assert(registry.find(revisionId) != nullptr);

    // The registry is CPU-only: a context-loss event does not invalidate descriptors.
    const WlcCustomShaderDescriptor* retained = registry.find(revisionId);
    assert(retained != nullptr && retained->gles2FragmentSource.size() > 0);
    registry.clear();
    assert(registry.size() == 0 && registry.find(revisionId) == nullptr);
    return 0;
}
