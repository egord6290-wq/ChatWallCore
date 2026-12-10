#include "wlc_gles_shader_manager.h"

#include "wlc_gles_program.h"
#include "wlc_gles_shader.h"

#include <algorithm>
#include <cstdio>
#include <cstring>
#include <limits>
#include <new>
#include <utility>

namespace {

struct ActiveUniformRecord {
    std::string name;
    GLenum type = 0;
    GLint arraySize = 0;
};

std::string normalizedUniformName(const GLchar* name) {
    std::string result = name == nullptr ? std::string() : std::string(name);
    if (result.size() >= 3 && result.compare(result.size() - 3, 3, "[0]") == 0) {
        result.resize(result.size() - 3);
    }
    return result;
}

bool readActiveUniforms(GLuint program,
                        std::vector<ActiveUniformRecord>* output) {
    if (output == nullptr) return false;
    output->clear();
    GLint count = 0;
    GLint maximumNameLength = 0;
    glGetProgramiv(program, GL_ACTIVE_UNIFORMS, &count);
    glGetProgramiv(program, GL_ACTIVE_UNIFORM_MAX_LENGTH, &maximumNameLength);
    if (count < 0 || count > 256
            || (count > 0 && (maximumNameLength <= 0 || maximumNameLength > 1024))) {
        return false;
    }
    if (count == 0) return true;

    std::vector<GLchar> name;
    try {
        name.resize(static_cast<size_t>(maximumNameLength) + 1, '\0');
        output->reserve(static_cast<size_t>(count));
        for (GLint index = 0; index < count; ++index) {
            GLsizei length = 0;
            GLint arraySize = 0;
            GLenum type = 0;
            std::fill(name.begin(), name.end(), '\0');
            glGetActiveUniform(program, static_cast<GLuint>(index),
                    maximumNameLength, &length, &arraySize, &type, name.data());
            if (length <= 0 || length >= maximumNameLength || arraySize <= 0) {
                return false;
            }
            ActiveUniformRecord record;
            record.name = normalizedUniformName(name.data());
            record.type = type;
            record.arraySize = arraySize;
            if (record.name.empty() || type == 0) return false;
            for (const ActiveUniformRecord& previous : *output) {
                if (previous.name == record.name) return false;
            }
            output->push_back(std::move(record));
        }
    } catch (...) {
        return false;
    }
    return true;
}

bool reflectedTypeMatches(WlcGlesUniformType expected, GLenum actual) noexcept {
    switch (expected) {
        case WlcGlesUniformType::Int:
            return actual == GL_INT;
        case WlcGlesUniformType::Sampler2D:
            return actual == GL_SAMPLER_2D;
        case WlcGlesUniformType::Float:
        case WlcGlesUniformType::FloatArray:
            return actual == GL_FLOAT;
        case WlcGlesUniformType::Vec2:
            return actual == GL_FLOAT_VEC2;
        case WlcGlesUniformType::Vec4:
            return actual == GL_FLOAT_VEC4;
    }
    return false;
}

const ActiveUniformRecord* findActiveUniform(
        const std::vector<ActiveUniformRecord>& uniforms,
        const char* expectedName) noexcept {
    if (expectedName == nullptr) return nullptr;
    for (const ActiveUniformRecord& uniform : uniforms) {
        if (uniform.name == expectedName) return &uniform;
    }
    return nullptr;
}

}  // namespace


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
    key += desc.strictUniformInterface ? "strict|" : "permissive|";
    for (uint32_t i = 0; i < desc.uniformCount; ++i) {
        append(desc.uniforms[i].name);
        key += std::to_string(static_cast<unsigned int>(desc.uniforms[i].type));
        key += ':' + std::to_string(desc.uniforms[i].arraySize);
        key += desc.uniforms[i].required ? "r|" : "o|";
    }
    return key;
}

bool WlcGlesShaderManager::resolve(
        const WlcGlesShaderDesc& desc, WlcGlesShaderHandle* output) noexcept {
    if (output != nullptr) *output = 0;
    if (!initialized_ || contextIsLost() || output == nullptr || desc.id == nullptr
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
        if (desc.uniforms[i].name == nullptr || desc.uniforms[i].name[0] == '\0'
                || desc.uniforms[i].arraySize == 0
                || (desc.uniforms[i].type != WlcGlesUniformType::FloatArray
                    && desc.uniforms[i].arraySize != 1)) {
            setError("Shader descriptor contains an invalid uniform declaration");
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
    if (!context_.checkError(context_.userData,
            "Shader Manager program compile/link failed")) {
        const bool contextCurrent = !contextIsLost();
        if (contextCurrent) wlc_gles_program_delete(bindingsProgram);
        return false;
    }

    std::vector<ActiveUniformRecord> activeUniforms;
    const bool reflectionSucceeded = readActiveUniforms(bindingsProgram, &activeUniforms);
    const bool reflectionHealthy = context_.checkError(context_.userData,
            "Shader Manager linked-uniform reflection failed");
    if (!reflectionHealthy) {
        const bool contextCurrent = !contextIsLost();
        if (contextCurrent) wlc_gles_program_delete(bindingsProgram);
        return false;
    }
    if (!reflectionSucceeded) {
        setError("Unable to reflect linked shader uniforms");
        wlc_gles_program_delete(bindingsProgram);
        return false;
    }
    if (desc.strictUniformInterface) {
        for (const ActiveUniformRecord& active : activeUniforms) {
            bool declared = false;
            for (uint32_t i = 0; i < desc.uniformCount; ++i) {
                if (desc.uniforms[i].name != nullptr
                        && active.name == desc.uniforms[i].name) {
                    declared = true;
                    break;
                }
            }
            if (!declared) {
                setError("Linked shader contains an undeclared active uniform");
                wlc_gles_program_delete(bindingsProgram);
                return false;
            }
        }
    }

    ProgramRecord record;
    record.program = bindingsProgram;
    record.generation = contextGeneration_;
    record.lastUse = ++useCounter_;
    record.key = std::move(key);
    try {
        record.descriptorId = desc.id;
        record.descriptorRevision = desc.revision;
    } catch (...) {
        setError("Unable to allocate shader descriptor ownership metadata");
        destroyRecord(record, true);
        return false;
    }
    const char* interfaceError = nullptr;
    bool allocationFailed = false;
    try {
        record.attributes.reserve(desc.attributeCount);
        record.uniforms.reserve(desc.uniformCount);
        for (uint32_t i = 0; i < desc.attributeCount; ++i) {
            const GLint location = wlc_gles_program_attribute_location(
                    bindingsProgram, desc.attributes[i].name);
            if (desc.attributes[i].required && location < 0) {
                interfaceError = "Required shader attribute is unavailable after link";
                break;
            }
            record.attributes.push_back({desc.attributes[i].name, location,
                                          desc.attributes[i].required});
        }
        if (interfaceError == nullptr) {
            for (uint32_t i = 0; i < desc.uniformCount; ++i) {
                const GLint location = wlc_gles_program_uniform_location(
                        bindingsProgram, desc.uniforms[i].name);
                if (desc.uniforms[i].required && location < 0) {
                    interfaceError = "Required shader uniform is unavailable after link";
                    break;
                }
                const ActiveUniformRecord* reflected = location < 0 ? nullptr
                        : findActiveUniform(activeUniforms, desc.uniforms[i].name);
                if (location >= 0 && (reflected == nullptr
                        || !reflectedTypeMatches(desc.uniforms[i].type, reflected->type)
                        || reflected->arraySize
                                != static_cast<GLint>(desc.uniforms[i].arraySize))) {
                    interfaceError = "Linked shader uniform type or array size does not match its descriptor";
                    break;
                }
                record.uniforms.push_back({desc.uniforms[i].name, desc.uniforms[i].type,
                                           location, desc.uniforms[i].required,
                                           static_cast<GLint>(desc.uniforms[i].arraySize)});
            }
        }
    } catch (...) {
        allocationFailed = true;
    }

    if (!context_.checkError(context_.userData,
            "Shader Manager program interface validation failed")) {
        const bool contextCurrent = !contextIsLost();
        destroyRecord(record, contextCurrent);
        return false;
    }
    if (allocationFailed || interfaceError != nullptr) {
        setError(allocationFailed ? "Unable to allocate shader interface metadata"
                                   : interfaceError);
        destroyRecord(record, true);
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
    if (!initialized_ || contextIsLost() || record == nullptr
            || record->program == 0 || record->generation != contextGeneration_) {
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
    if (uniform == nullptr
            || (uniform->type != WlcGlesUniformType::Int
                && uniform->type != WlcGlesUniformType::Sampler2D)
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
            || uniform->location < 0 || count <= 0
            || count > uniform->arraySize || values == nullptr) {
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

bool WlcGlesShaderManager::releaseDescriptor(
        const char* descriptorId, uint32_t revision) noexcept {
    if (descriptorId == nullptr || descriptorId[0] == '\0' || revision == 0) return false;
    const bool contextCurrent = initialized_ && !contextIsLost();
    for (auto record = records_.begin(); record != records_.end();) {
        if (record->descriptorRevision == revision
                && record->descriptorId == descriptorId) {
            destroyRecord(*record, contextCurrent);
            record = records_.erase(record);
        } else {
            ++record;
        }
    }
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
