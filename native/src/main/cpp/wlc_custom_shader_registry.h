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
    const WlcCustomShaderDescriptor* find(WlcCustomShaderId id) const noexcept;
    bool unregisterDescriptor(WlcCustomShaderId id) noexcept;
    void clear() noexcept;
    size_t size() const noexcept;

private:
    struct Record {
        WlcCustomShaderId id = 0;
        WlcCustomShaderDescriptor descriptor;
    };

    static bool validate(const WlcCustomShaderDescriptor& descriptor) noexcept;
    static bool equal(const WlcCustomShaderDescriptor& left,
                      const WlcCustomShaderDescriptor& right) noexcept;

    std::vector<Record> records_;
    WlcCustomShaderId nextId_ = 1;
};
