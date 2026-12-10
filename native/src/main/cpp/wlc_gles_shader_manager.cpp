#include "wlc_gles_shader_manager.h"

#include "wlc_gles_program.h"
#include "wlc_gles_shader.h"

#include <algorithm>
#include <cstdio>
#include <cstring>
#include <limits>
#include <new>
#include <utility>

WlcGlesShaderManager::WlcGlesShaderManager(
        const WlcGlesShaderManagerContext& context, uint32_t capacity) noexcept
    : context_(context), capacity_(capacity == 0 ? 1 : capacity) {
    try {
        records_.reserve(capacity_);
    } catch (...) {
        capacity_ = 0;
    }
}

void WlcGlesShaderManager::setError(const char* message) const noexcept {
    if (context_.setError != nullptr) context_.setError(context_.userData, message);
}

bool WlcGlesShaderManager::initialize(
        WlcGlesShaderProfile profile, uint64_t contextGeneration) noexcept {
    if (capacity_ == 0 || context_.checkError == nullptr
            || context_.isContextLost == nullptr || contextGeneration == 0
            || (profile != WlcGlesShaderProfile::GLES2
                && profile != WlcGlesShaderProfile::GLES3)) {
        setError("Invalid GLES Shader Manager initialization contract");
        return false;
    }
    if (!records_.empty()) {
        setError("Shader Manager must be empty before initialization");
        return false;
    }
    profile_ = profile;
    contextGeneration_ = contextGeneration;
    initialized_ = true;
    return true;
}

std::string WlcGlesShaderManager::makeKey(const WlcGlesShaderDesc& desc) const {
    const char* vertex = profile_ == WlcGlesShaderProfile::GLES3
            ? desc.gles3VertexSource : desc.gles2VertexSource;
    const char* fragment = profile_ == WlcGlesShaderProfile::GLES3
            ? desc.gles3FragmentSource : desc.gles2FragmentSource;
    std::string key;
    auto append = [&key](const char* value) {
        const std::string part = value == nullptr ? std::string() : std::string(value);
        key += std::to_string(part.size());
        key += ':';
        key += part;
        key += '|';
    };
    key += std::to_string(static_cast<unsigned int>(profile_));
    key += '|';
    key += std::to_string(desc.revision);
    key += '|';
    append(desc.id);
    append(vertex);
    append(fragment);
    key += std::to_string(desc.attributeCount);
    key += '|';
    for (uint32_t i = 0; i < desc.attributeCount; ++i) {
        append(desc.attributes[i].name);
        key += std::to_string(desc.attributes[i].location);
        key += desc.attributes[i].required ? "r|" : "o|";
    }
    key += std::to_string(desc.uniformCount);
    key += '|';
    for (uint32_t i = 0; i < desc.uniformCount; ++i) {
        append(desc.uniforms[i].name);
        key += std::to_string(static_cast<unsigned int>(desc.uniforms[i].type));
        key += desc.uniforms[i].required ? "r|" : "o|";
    }
    return key;
}

bool WlcGlesShaderManager::resolve(
        const WlcGlesShaderDesc& desc, WlcGlesShaderHandle* output) noexcept {
    if (output != nullptr) *output = 0;
    if (!initialized_ || output == nullptr || desc.id == nullptr
            || desc.id[0] == '\0' || desc.revision == 0
            || desc.attributeCount > 32 || desc.uniformCount > 128
            || (desc.attributeCount > 0 && desc.attributes == nullptr)
            || (desc.uniformCount > 0 && desc.uniforms == nullptr)) {
        setError("Invalid shader descriptor or inactive Shader Manager");
        return false;
    }
    const char* vertex = profile_ == WlcGlesShaderProfile::GLES3
            ? desc.gles3VertexSource : desc.gles2VertexSource;
    const char* fragment = profile_ == WlcGlesShaderProfile::GLES3
            ? desc.gles3FragmentSource : desc.gles2FragmentSource;
    if (vertex == nullptr || fragment == nullptr) {
        setError("Shader descriptor has no source for the active GLES profile");
        return false;
    }
    for (uint32_t i = 0; i < desc.attributeCount; ++i) {
        if (desc.attributes[i].name == nullptr || desc.attributes[i].name[0] == '\0'
                || desc.attributes[i].location < 0) {
            setError("Shader descriptor contains an invalid attribute binding");
            return false;
        }
        for (uint32_t j = 0; j < i; ++j) {
            if (desc.attributes[i].location == desc.attributes[j].location
                    || std::strcmp(desc.attributes[i].name, desc.attributes[j].name) == 0) {
                setError("Shader descriptor contains duplicate attribute bindings");
                return false;
            }
        }
    }
    for (uint32_t i = 0; i < desc.uniformCount; ++i) {
        if (desc.uniforms[i].name == nullptr || desc.uniforms[i].name[0] == '\0') {
            setError("Shader descriptor contains an invalid uniform name");
            return false;
        }
        for (uint32_t j = 0; j < i; ++j) {
            if (std::strcmp(desc.uniforms[i].name, desc.uniforms[j].name) == 0) {
                setError("Shader descriptor contains duplicate uniform names");
                return false;
            }
        }
    }

    std::string key;
    try {
        key = makeKey(desc);
    } catch (...) {
        setError("Unable to allocate shader descriptor identity");
        return false;
    }
    for (ProgramRecord& record : records_) {
        if (record.key == key && record.generation == contextGeneration_) {
            record.lastUse = ++useCounter_;
            *output = record.handle;
            return true;
        }
    }

    if (records_.size() >= capacity_) {
        auto oldest = std::min_element(records_.begin(), records_.end(),
                [](const ProgramRecord& a, const ProgramRecord& b) {
                    return a.lastUse < b.lastUse;
                });
        if (oldest == records_.end()) return false;
        destroyRecord(*oldest, true);
        records_.erase(oldest);
    }

    GLuint bindingsProgram = 0;
    char diagnostic[512] = {};
    bindingsProgram = wlc_gles_build_program_with_attributes(
            vertex, fragment, desc.attributes, desc.attributeCount,
            diagnostic, sizeof(diagnostic));
    if (bindingsProgram == 0) {
        setError(diagnostic[0] == '\0' ? "Shader compile/link failed" : diagnostic);
        return false;
    }

    ProgramRecord record;
    record.program = bindingsProgram;
    record.generation = contextGeneration_;
    record.lastUse = ++useCounter_;
    record.key = std::move(key);
    try {
        record.attributes.reserve(desc.attributeCount);
        record.uniforms.reserve(desc.uniformCount);
        for (uint32_t i = 0; i < desc.attributeCount; ++i) {
            const GLint location = wlc_gles_program_attribute_location(
                    bindingsProgram, desc.attributes[i].name);
            if (desc.attributes[i].required && location < 0) {
                setError("Required shader attribute is unavailable after link");
                destroyRecord(record, true);
                return false;
            }
            record.attributes.push_back({desc.attributes[i].name, location,
                                          desc.attributes[i].required});
        }
        for (uint32_t i = 0; i < desc.uniformCount; ++i) {
            const GLint location = wlc_gles_program_uniform_location(
                    bindingsProgram, desc.uniforms[i].name);
            if (desc.uniforms[i].required && location < 0) {
                setError("Required shader uniform is unavailable after link");
                destroyRecord(record, true);
                return false;
            }
            record.uniforms.push_back({desc.uniforms[i].name, desc.uniforms[i].type,
                                       location, desc.uniforms[i].required});
        }
    } catch (...) {
        setError("Unable to allocate shader interface metadata");
        destroyRecord(record, true);
        return false;
    }

    if (!context_.checkError(context_.userData, "Shader Manager program resolution failed")) {
        const bool contextCurrent = context_.isContextLost == nullptr
                || !context_.isContextLost(context_.userData);
        destroyRecord(record, contextCurrent);
        return false;
    }
    record.handle = nextHandle_++;
    if (record.handle == 0) record.handle = nextHandle_++;
    *output = record.handle;
    try {
        records_.push_back(std::move(record));
    } catch (...) {
        *output = 0;
        destroyRecord(record, true);
        setError("Unable to publish shader program into the session cache");
        return false;
    }
    return true;
}

WlcGlesShaderManager::ProgramRecord* WlcGlesShaderManager::find(
        WlcGlesShaderHandle handle) noexcept {
    if (handle == 0) return nullptr;
    for (ProgramRecord& record : records_) {
        if (record.handle == handle) return &record;
    }
    return nullptr;
}

const WlcGlesShaderManager::UniformRecord* WlcGlesShaderManager::findUniform(
        const ProgramRecord& record, const char* name) const noexcept {
    if (name == nullptr) return nullptr;
    for (const UniformRecord& uniform : record.uniforms) {
        if (uniform.name == name) return &uniform;
    }
    return nullptr;
}

bool WlcGlesShaderManager::validateHandle(ProgramRecord* record) noexcept {
    if (!initialized_ || record == nullptr || record->program == 0
            || record->generation != contextGeneration_) {
        setError("Invalid or stale shader program handle");
        return false;
    }
    return true;
}

bool WlcGlesShaderManager::bind(WlcGlesShaderHandle handle) noexcept {
    ProgramRecord* record = find(handle);
    if (!validateHandle(record)) return false;
    wlc_gles_program_use(record->program);
    boundHandle_ = handle;
    record->lastUse = ++useCounter_;
    return true;
}

void WlcGlesShaderManager::unbind() noexcept {
    if (contextIsLost()) {
        boundHandle_ = 0;
        return;
    }
    wlc_gles_program_use(0);
    boundHandle_ = 0;
}

bool WlcGlesShaderManager::contextIsLost() const noexcept {
    return context_.isContextLost != nullptr
            && context_.isContextLost(context_.userData);
}

bool WlcGlesShaderManager::getProgramObject(
        WlcGlesShaderHandle handle, GLuint* output) noexcept {
    if (output != nullptr) *output = 0;
    ProgramRecord* record = find(handle);
    if (output == nullptr || !validateHandle(record)) return false;
    *output = record->program;
    return true;
}

bool WlcGlesShaderManager::getAttributeLocation(
        WlcGlesShaderHandle handle, const char* name, GLint* output) noexcept {
    if (output != nullptr) *output = -1;
    ProgramRecord* record = find(handle);
    if (output == nullptr || name == nullptr || !validateHandle(record)) return false;
    for (const AttributeRecord& attribute : record->attributes) {
        if (attribute.name == name) {
            *output = attribute.location;
            return true;
        }
    }
    setError("Shader attribute is not declared by the resolved descriptor");
    return false;
}

bool WlcGlesShaderManager::getUniformLocation(
        WlcGlesShaderHandle handle, const char* name, GLint* output) noexcept {
    if (output != nullptr) *output = -1;
    ProgramRecord* record = find(handle);
    if (output == nullptr || name == nullptr || !validateHandle(record)) return false;
    const UniformRecord* uniform = findUniform(*record, name);
    if (uniform == nullptr) {
        setError("Shader uniform is not declared by the resolved descriptor");
        return false;
    }
    *output = uniform->location;
    return true;
}

bool WlcGlesShaderManager::setInt(
        WlcGlesShaderHandle handle, const char* name, GLint value) noexcept {
    ProgramRecord* record = find(handle);
    if (!validateHandle(record) || boundHandle_ != handle) return false;
    const UniformRecord* uniform = findUniform(*record, name);
    if (uniform == nullptr || uniform->type != WlcGlesUniformType::Int
            || uniform->location < 0) {
        setError("Shader integer uniform is missing or has a type mismatch");
        return false;
    }
    wlc_gles_uniform_1i(uniform->location, value);
    return true;
}

bool WlcGlesShaderManager::setFloat(
        WlcGlesShaderHandle handle, const char* name, GLfloat value) noexcept {
    ProgramRecord* record = find(handle);
    if (!validateHandle(record) || boundHandle_ != handle) return false;
    const UniformRecord* uniform = findUniform(*record, name);
    if (uniform == nullptr || uniform->type != WlcGlesUniformType::Float
            || uniform->location < 0) {
        setError("Shader float uniform is missing or has a type mismatch");
        return false;
    }
    wlc_gles_uniform_1f(uniform->location, value);
    return true;
}

bool WlcGlesShaderManager::setVec2(
        WlcGlesShaderHandle handle, const char* name,
        GLfloat x, GLfloat y) noexcept {
    ProgramRecord* record = find(handle);
    if (!validateHandle(record) || boundHandle_ != handle) return false;
    const UniformRecord* uniform = findUniform(*record, name);
    if (uniform == nullptr || uniform->type != WlcGlesUniformType::Vec2
            || uniform->location < 0) {
        setError("Shader vec2 uniform is missing or has a type mismatch");
        return false;
    }
    wlc_gles_uniform_2f(uniform->location, x, y);
    return true;
}

bool WlcGlesShaderManager::setVec4(
        WlcGlesShaderHandle handle, const char* name,
        GLfloat x, GLfloat y, GLfloat z, GLfloat w) noexcept {
    ProgramRecord* record = find(handle);
    if (!validateHandle(record) || boundHandle_ != handle) return false;
    const UniformRecord* uniform = findUniform(*record, name);
    if (uniform == nullptr || uniform->type != WlcGlesUniformType::Vec4
            || uniform->location < 0) {
        setError("Shader vec4 uniform is missing or has a type mismatch");
        return false;
    }
    wlc_gles_uniform_4f(uniform->location, x, y, z, w);
    return true;
}

bool WlcGlesShaderManager::setFloatArray(
        WlcGlesShaderHandle handle, const char* name,
        GLsizei count, const GLfloat* values) noexcept {
    ProgramRecord* record = find(handle);
    if (!validateHandle(record) || boundHandle_ != handle) return false;
    const UniformRecord* uniform = findUniform(*record, name);
    if (uniform == nullptr || uniform->type != WlcGlesUniformType::FloatArray
            || uniform->location < 0 || count <= 0 || values == nullptr) {
        setError("Shader float-array uniform is invalid or has a type mismatch");
        return false;
    }
    wlc_gles_uniform_1fv(uniform->location, count, values);
    return true;
}

void WlcGlesShaderManager::destroyRecord(
        ProgramRecord& record, bool contextCurrent) noexcept {
    if (record.program != 0 && contextCurrent) wlc_gles_program_delete(record.program);
    if (contextCurrent && record.handle != 0 && boundHandle_ == record.handle) {
        wlc_gles_program_use(0);
        boundHandle_ = 0;
    }
    record.program = 0;
    record.handle = 0;
}

bool WlcGlesShaderManager::release(WlcGlesShaderHandle handle) noexcept {
    auto record = std::find_if(records_.begin(), records_.end(),
            [handle](const ProgramRecord& item) { return item.handle == handle; });
    if (record == records_.end() || !validateHandle(&*record)) return false;
    destroyRecord(*record, true);
    records_.erase(record);
    return true;
}

void WlcGlesShaderManager::invalidateContext(uint64_t newGeneration) noexcept {
    records_.clear();
    boundHandle_ = 0;
    contextGeneration_ = newGeneration;
    initialized_ = false;
}

void WlcGlesShaderManager::shutdown(bool contextCurrent) noexcept {
    for (ProgramRecord& record : records_) destroyRecord(record, contextCurrent);
    records_.clear();
    boundHandle_ = 0;
    contextGeneration_ = 0;
    initialized_ = false;
}

uint32_t WlcGlesShaderManager::size() const noexcept {
    return static_cast<uint32_t>(records_.size());
}
uint32_t WlcGlesShaderManager::capacity() const noexcept { return capacity_; }
uint64_t WlcGlesShaderManager::contextGeneration() const noexcept {
    return contextGeneration_;
}
