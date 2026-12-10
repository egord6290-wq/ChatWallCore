#pragma once

#include <cstdint>
#include <string>
#include <vector>

#include <GLES2/gl2.h>

enum class WlcGlesShaderProfile : uint8_t {
    GLES2 = 2,
    GLES3 = 3,
};

enum class WlcGlesUniformType : uint8_t {
    Int,
    Sampler2D,
    Float,
    Vec2,
    Vec4,
    FloatArray,
};

struct WlcGlesShaderAttributeDesc {
    const char* name = nullptr;
    GLint location = -1;
    bool required = true;
};

struct WlcGlesShaderUniformDesc {
    const char* name = nullptr;
    WlcGlesUniformType type = WlcGlesUniformType::Float;
    bool required = true;
    uint32_t arraySize = 1;
};

struct WlcGlesShaderDesc {
    const char* id = nullptr;
    uint32_t revision = 0;
    const char* gles2VertexSource = nullptr;
    const char* gles2FragmentSource = nullptr;
    const char* gles3VertexSource = nullptr;
    const char* gles3FragmentSource = nullptr;
    const WlcGlesShaderAttributeDesc* attributes = nullptr;
    uint32_t attributeCount = 0;
    const WlcGlesShaderUniformDesc* uniforms = nullptr;
    uint32_t uniformCount = 0;
    // When enabled, every linked active uniform must appear in this descriptor.
    bool strictUniformInterface = false;
};

using WlcGlesShaderHandle = uint64_t;

struct WlcGlesShaderManagerContext {
    void* userData = nullptr;
    void (*setError)(void* userData, const char* message) = nullptr;
    bool (*checkError)(void* userData, const char* operation) = nullptr;
    bool (*isContextLost)(void* userData) = nullptr;
};

class WlcGlesShaderManager final {
public:
    static constexpr uint32_t kDefaultCapacity = 8;

    explicit WlcGlesShaderManager(
            const WlcGlesShaderManagerContext& context,
            uint32_t capacity = kDefaultCapacity) noexcept;
    ~WlcGlesShaderManager() = default;

    WlcGlesShaderManager(const WlcGlesShaderManager&) = delete;
    WlcGlesShaderManager& operator=(const WlcGlesShaderManager&) = delete;

    bool initialize(WlcGlesShaderProfile profile, uint64_t contextGeneration) noexcept;
    bool resolve(const WlcGlesShaderDesc& desc, WlcGlesShaderHandle* output) noexcept;
    bool bind(WlcGlesShaderHandle handle) noexcept;
    void unbind() noexcept;
    bool contextIsLost() const noexcept;
    bool getProgramObject(WlcGlesShaderHandle handle, GLuint* output) noexcept;
    bool getAttributeLocation(WlcGlesShaderHandle handle, const char* name,
                              GLint* output) noexcept;
    bool getUniformLocation(WlcGlesShaderHandle handle, const char* name,
                            GLint* output) noexcept;
    bool setInt(WlcGlesShaderHandle handle, const char* name, GLint value) noexcept;
    bool setFloat(WlcGlesShaderHandle handle, const char* name, GLfloat value) noexcept;
    bool setVec2(WlcGlesShaderHandle handle, const char* name,
                 GLfloat x, GLfloat y) noexcept;
    bool setVec4(WlcGlesShaderHandle handle, const char* name,
                 GLfloat x, GLfloat y, GLfloat z, GLfloat w) noexcept;
    bool setFloatArray(WlcGlesShaderHandle handle, const char* name,
                       GLsizei count, const GLfloat* values) noexcept;
    bool release(WlcGlesShaderHandle handle) noexcept;
    // Releases all cached profile programs for one descriptor revision.
    bool releaseDescriptor(const char* descriptorId, uint32_t revision) noexcept;

    // Context loss invalidates all GPU handles without issuing GLES commands.
    void invalidateContext(uint64_t newGeneration) noexcept;
    // Call with true only while the owning EGL context is current and healthy.
    void shutdown(bool contextCurrent) noexcept;

    uint32_t size() const noexcept;
    uint32_t capacity() const noexcept;
    uint64_t contextGeneration() const noexcept;

private:
    struct AttributeRecord {
        std::string name;
        GLint location = -1;
        bool required = true;
    };
    struct UniformRecord {
        std::string name;
        WlcGlesUniformType type = WlcGlesUniformType::Float;
        GLint location = -1;
        bool required = true;
        GLint arraySize = 1;
    };
    struct ProgramRecord {
        WlcGlesShaderHandle handle = 0;
        GLuint program = 0;
        uint64_t generation = 0;
        uint64_t lastUse = 0;
        std::string key;
        std::string descriptorId;
        uint32_t descriptorRevision = 0;
        std::vector<AttributeRecord> attributes;
        std::vector<UniformRecord> uniforms;
    };

    ProgramRecord* find(WlcGlesShaderHandle handle) noexcept;
    const UniformRecord* findUniform(const ProgramRecord& record,
                                     const char* name) const noexcept;
    bool validateHandle(ProgramRecord* record) noexcept;
    void setError(const char* message) const noexcept;
    void destroyRecord(ProgramRecord& record, bool contextCurrent) noexcept;
    std::string makeKey(const WlcGlesShaderDesc& desc) const;

    WlcGlesShaderManagerContext context_{};
    std::vector<ProgramRecord> records_;
    WlcGlesShaderProfile profile_ = WlcGlesShaderProfile::GLES2;
    uint64_t contextGeneration_ = 0;
    uint64_t useCounter_ = 0;
    WlcGlesShaderHandle nextHandle_ = 1;
    WlcGlesShaderHandle boundHandle_ = 0;
    uint32_t capacity_ = kDefaultCapacity;
    bool initialized_ = false;
};
