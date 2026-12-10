#pragma once

#include <cstddef>
#include <cstdint>
#include <string>
#include <vector>

enum class WlcCustomShaderParameterType : uint8_t {
    Float,
    Int,
    Vec2,
    Vec4,
};

struct WlcCustomShaderParameter {
    std::string name;
    WlcCustomShaderParameterType type = WlcCustomShaderParameterType::Float;

    // Float/vec defaults and optional component-wise bounds.
    float defaultValues[4]{};
    float minimumValues[4]{};
    float maximumValues[4]{};
    bool hasMinimum = false;
    bool hasMaximum = false;

    // Integer defaults and optional inclusive bounds.
    int32_t intDefault = 0;
    int32_t intMinimum = 0;
    int32_t intMaximum = 0;
    bool hasIntMinimum = false;
    bool hasIntMaximum = false;
};

struct WlcCustomShaderDescriptor {
    std::string id;
    uint32_t revision = 0;
    std::string gles2FragmentSource;
    std::string gles3FragmentSource;
    std::vector<WlcCustomShaderParameter> parameters;
};

enum class WlcCustomShaderUniformKind : uint8_t {
    TextureSampler2D,
    ParameterFloat,
    ParameterInt,
    ParameterVec2,
    ParameterVec4,
};

struct WlcCustomShaderUniformBinding {
    std::string uniformName;
    WlcCustomShaderUniformKind kind = WlcCustomShaderUniformKind::TextureSampler2D;
    uint32_t parameterIndex = 0;
};

struct WlcCustomShaderParameterValue {
    WlcCustomShaderParameterType type = WlcCustomShaderParameterType::Float;
    float values[4]{};
    int32_t intValue = 0;
};

using WlcCustomShaderId = uint64_t;

// CPU-only descriptor storage owned by one GLES renderer session. It deliberately
// contains no GLES types or context-local handles, so descriptors survive context loss.
class WlcCustomShaderRegistry final {
public:
    static constexpr size_t kMaxDescriptorCount = 32;
    static constexpr size_t kMaxSourceBytesPerProfile = 32 * 1024;
    static constexpr size_t kMaxCombinedSourceBytes = 64 * 1024;
    static constexpr size_t kMaxParameterCount = 16;

    bool registerDescriptor(const WlcCustomShaderDescriptor& descriptor,
                            WlcCustomShaderId* output) noexcept;
    // Produces the fixed Engine sampler plus typed uParam_<name> bindings.
    // Registration guarantees that both GLSL profiles declare this exact interface.
    static bool buildUniformBindings(
            const WlcCustomShaderDescriptor& descriptor,
            std::vector<WlcCustomShaderUniformBinding>* output) noexcept;
    static bool validateParameterValues(
            const WlcCustomShaderDescriptor& descriptor,
            const WlcCustomShaderParameterValue* values,
            uint32_t valueCount) noexcept;
    const WlcCustomShaderDescriptor* find(WlcCustomShaderId id) const noexcept;
    const std::vector<WlcCustomShaderUniformBinding>* findUniformBindings(
            WlcCustomShaderId id) const noexcept;
    bool unregisterDescriptor(WlcCustomShaderId id) noexcept;
    void clear() noexcept;
    size_t size() const noexcept;

private:
    struct Record {
        WlcCustomShaderId id = 0;
        WlcCustomShaderDescriptor descriptor;
        std::vector<WlcCustomShaderUniformBinding> uniformBindings;
    };

    static bool validate(const WlcCustomShaderDescriptor& descriptor) noexcept;
    static bool equal(const WlcCustomShaderDescriptor& left,
                      const WlcCustomShaderDescriptor& right) noexcept;

    std::vector<Record> records_;
    WlcCustomShaderId nextId_ = 1;
};
