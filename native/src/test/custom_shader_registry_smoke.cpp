#include "wlc_custom_shader_registry.h"

#ifdef NDEBUG
#undef NDEBUG
#endif
#include <cassert>
#include <algorithm>
#include <cmath>
#include <limits>
#include <string>
#include <vector>

namespace {

WlcCustomShaderDescriptor makeDescriptor() {
    WlcCustomShaderDescriptor descriptor;
    descriptor.id = "custom.demo.invert";
    descriptor.revision = 1;
    descriptor.gles2FragmentSource =
            "precision mediump float; varying vec2 vTexCoord; uniform sampler2D uTexture;"
            "uniform float uParam_brightness; uniform vec2 uParam_offset;"
            "uniform vec4 uParam_tint; uniform int uParam_mode;"
            "void main(){ gl_FragColor=vec4(1.0)-texture2D(uTexture,vTexCoord)"
            "+vec4(uParam_brightness+uParam_offset.x+uParam_tint.x+float(uParam_mode)*0.0); }";
    descriptor.gles3FragmentSource =
            "#version 300 es\nprecision mediump float; in vec2 vTexCoord;"
            "uniform sampler2D uTexture; uniform float uParam_brightness;"
            "uniform vec2 uParam_offset; uniform vec4 uParam_tint; uniform int uParam_mode;"
            "out vec4 color;"
            "void main(){ color=vec4(1.0)-texture(uTexture,vTexCoord)"
            "+vec4(uParam_brightness+uParam_offset.x+uParam_tint.x+float(uParam_mode)*0.0); }";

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
    const auto* registeredBindings = registry.findUniformBindings(id);
    assert(registeredBindings != nullptr && registeredBindings->size() == 5);
    assert((*registeredBindings)[1].uniformName == "uParam_brightness");

    std::vector<WlcCustomShaderUniformBinding> bindings;
    assert(WlcCustomShaderRegistry::buildUniformBindings(makeDescriptor(), &bindings));
    assert(bindings.size() == 5);
    assert(bindings[0].uniformName == "uTexture");
    assert(bindings[0].kind == WlcCustomShaderUniformKind::TextureSampler2D);
    assert(bindings[1].uniformName == "uParam_brightness");
    assert(bindings[1].kind == WlcCustomShaderUniformKind::ParameterFloat
            && bindings[1].parameterIndex == 0);
    assert(bindings[2].uniformName == "uParam_offset");
    assert(bindings[2].kind == WlcCustomShaderUniformKind::ParameterVec2
            && bindings[2].parameterIndex == 1);
    assert(bindings[3].uniformName == "uParam_tint");
    assert(bindings[3].kind == WlcCustomShaderUniformKind::ParameterVec4
            && bindings[3].parameterIndex == 2);
    assert(bindings[4].uniformName == "uParam_mode");
    assert(bindings[4].kind == WlcCustomShaderUniformKind::ParameterInt
            && bindings[4].parameterIndex == 3);

    WlcCustomShaderParameterValue values[4]{};
    values[0].type = WlcCustomShaderParameterType::Float;
    values[0].values[0] = 0.5f;
    values[1].type = WlcCustomShaderParameterType::Vec2;
    values[1].values[0] = 0.25f;
    values[1].values[1] = -0.25f;
    values[2].type = WlcCustomShaderParameterType::Vec4;
    values[2].values[0] = 1.0f;
    values[2].values[1] = 0.5f;
    values[2].values[2] = 0.25f;
    values[2].values[3] = 1.0f;
    values[3].type = WlcCustomShaderParameterType::Int;
    values[3].intValue = 3;
    assert(WlcCustomShaderRegistry::validateParameterValues(
            makeDescriptor(), values, 4));
    assert(!WlcCustomShaderRegistry::validateParameterValues(
            makeDescriptor(), values, 3));
    WlcCustomShaderParameterValue invalidValues[4];
    std::copy(values, values + 4, invalidValues);
    invalidValues[0].values[0] = 1.5f;
    assert(!WlcCustomShaderRegistry::validateParameterValues(
            makeDescriptor(), invalidValues, 4));
    std::copy(values, values + 4, invalidValues);
    invalidValues[1].type = WlcCustomShaderParameterType::Float;
    assert(!WlcCustomShaderRegistry::validateParameterValues(
            makeDescriptor(), invalidValues, 4));
    std::copy(values, values + 4, invalidValues);
    invalidValues[2].values[3] = std::numeric_limits<float>::infinity();
    assert(!WlcCustomShaderRegistry::validateParameterValues(
            makeDescriptor(), invalidValues, 4));
    std::copy(values, values + 4, invalidValues);
    invalidValues[3].intValue = 9;
    assert(!WlcCustomShaderRegistry::validateParameterValues(
            makeDescriptor(), invalidValues, 4));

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
    invalid.gles2FragmentSource += " uniform sampler2D uExtra;";
    assert(!registry.registerDescriptor(invalid, &rejected));
    invalid = identical;
    const std::string wrongParameterType = "uniform float uParam_brightness;";
    const size_t wrongTypeAt = invalid.gles2FragmentSource.find(wrongParameterType);
    assert(wrongTypeAt != std::string::npos);
    invalid.gles2FragmentSource.replace(wrongTypeAt, wrongParameterType.size(),
            "uniform vec2 uParam_brightness;");
    assert(!registry.registerDescriptor(invalid, &rejected));
    invalid = identical;
    invalid.gles3FragmentSource += " uniform float vTexCoord;";
    assert(!registry.registerDescriptor(invalid, &rejected));
    invalid = identical;
    const size_t arrayAt = invalid.gles2FragmentSource.find(wrongParameterType);
    assert(arrayAt != std::string::npos);
    invalid.gles2FragmentSource.replace(arrayAt, wrongParameterType.size(),
            "uniform float uParam_brightness[2];");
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
