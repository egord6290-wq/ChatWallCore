#include "wlc_custom_shader_registry.h"

#include <algorithm>
#include <cmath>
#include <cstring>
#include <limits>
#include <new>
#include <utility>

namespace {

bool validIdentifierSegment(const std::string& value,
                             size_t start, size_t length) noexcept {
    if (length == 0) return false;
    for (size_t i = start; i < start + length; ++i) {
        const unsigned char c = static_cast<unsigned char>(value[i]);
        if (!((c >= 'a' && c <= 'z') || (c >= '0' && c <= '9')
                || c == '_' || c == '-')) return false;
    }
    return true;
}

bool validDescriptorId(const std::string& id) noexcept {
    if (id.size() < 3 || id.size() > 96 || id.compare(0, 7, "custom.") != 0) {
        return false;
    }
    size_t segmentStart = 0;
    unsigned int segmentCount = 0;
    while (segmentStart <= id.size()) {
        const size_t separator = id.find('.', segmentStart);
        const size_t segmentEnd = separator == std::string::npos ? id.size() : separator;
        if (!validIdentifierSegment(id, segmentStart, segmentEnd - segmentStart)) {
            return false;
        }
        ++segmentCount;
        if (separator == std::string::npos) break;
        segmentStart = separator + 1;
    }
    return segmentCount >= 3;
}

bool validParameterName(const std::string& name) noexcept {
    if (name.empty() || name.size() > 32) return false;
    for (unsigned char c : name) {
        if (!((c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '_')) {
            return false;
        }
    }
    return true;
}

uint32_t componentCount(WlcCustomShaderParameterType type) noexcept {
    switch (type) {
        case WlcCustomShaderParameterType::Float: return 1;
        case WlcCustomShaderParameterType::Vec2: return 2;
        case WlcCustomShaderParameterType::Vec4: return 4;
        case WlcCustomShaderParameterType::Int: return 0;
    }
    return UINT32_MAX;
}

bool equalParameter(const WlcCustomShaderParameter& a,
                    const WlcCustomShaderParameter& b) noexcept {
    if (a.name != b.name || a.type != b.type
            || a.hasMinimum != b.hasMinimum || a.hasMaximum != b.hasMaximum
            || a.intDefault != b.intDefault
            || a.intMinimum != b.intMinimum || a.intMaximum != b.intMaximum
            || a.hasIntMinimum != b.hasIntMinimum
            || a.hasIntMaximum != b.hasIntMaximum) return false;
    for (uint32_t i = 0; i < 4; ++i) {
        if (a.defaultValues[i] != b.defaultValues[i]
                || a.minimumValues[i] != b.minimumValues[i]
                || a.maximumValues[i] != b.maximumValues[i]) return false;
    }
    return true;
}

bool isIdentifierStart(unsigned char c) noexcept {
    return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || c == '_';
}

bool isIdentifierPart(unsigned char c) noexcept {
    return isIdentifierStart(c) || (c >= '0' && c <= '9');
}

bool tokenizeShader(const std::string& source,
                    std::vector<std::string>* tokens) noexcept {
    if (tokens == nullptr) return false;
    tokens->clear();
    try {
        size_t i = 0;
        bool lineHasToken = false;
        while (i < source.size()) {
            const unsigned char c = static_cast<unsigned char>(source[i]);
            if (c == '\n' || c == '\r') {
                lineHasToken = false;
                ++i;
                continue;
            }
            if (c == ' ' || c == '\t' || c == '\f' || c == '\v') {
                ++i;
                continue;
            }
            if (!lineHasToken && c == '#') {
                while (i < source.size() && source[i] != '\n' && source[i] != '\r') ++i;
                continue;
            }
            if (c == '/' && i + 1 < source.size() && source[i + 1] == '/') {
                while (i < source.size() && source[i] != '\n' && source[i] != '\r') ++i;
                continue;
            }
            if (c == '/' && i + 1 < source.size() && source[i + 1] == '*') {
                i += 2;
                bool closed = false;
                while (i + 1 < source.size()) {
                    if (source[i] == '*' && source[i + 1] == '/') {
                        i += 2;
                        closed = true;
                        break;
                    }
                    if (source[i] == '\n' || source[i] == '\r') lineHasToken = false;
                    ++i;
                }
                if (!closed) return false;
                continue;
            }
            lineHasToken = true;
            if (isIdentifierStart(c)) {
                const size_t start = i++;
                while (i < source.size()
                        && isIdentifierPart(static_cast<unsigned char>(source[i]))) ++i;
                tokens->emplace_back(source.substr(start, i - start));
            } else {
                tokens->emplace_back(1, static_cast<char>(c));
                ++i;
            }
        }
    } catch (...) {
        return false;
    }
    return true;
}

bool parameterTypeMatches(const std::string& glslType,
                          WlcCustomShaderParameterType type) noexcept {
    switch (type) {
        case WlcCustomShaderParameterType::Float: return glslType == "float";
        case WlcCustomShaderParameterType::Int: return glslType == "int";
        case WlcCustomShaderParameterType::Vec2: return glslType == "vec2";
        case WlcCustomShaderParameterType::Vec4: return glslType == "vec4";
    }
    return false;
}

bool validateShaderUniformInterface(
        const std::string& source,
        const std::vector<WlcCustomShaderParameter>& parameters) noexcept {
    std::vector<std::string> tokens;
    if (!tokenizeShader(source, &tokens)) return false;
    try {
        std::vector<bool> parameterSeen(parameters.size(), false);
        bool textureSeen = false;
        for (size_t i = 0; i < tokens.size(); ++i) {
            if (tokens[i] != "uniform") continue;
            size_t cursor = i + 1;
            if (cursor < tokens.size()
                    && (tokens[cursor] == "lowp" || tokens[cursor] == "mediump"
                        || tokens[cursor] == "highp")) ++cursor;
            if (cursor + 2 >= tokens.size()) return false;
            const std::string& type = tokens[cursor++];
            const std::string& name = tokens[cursor++];
            if (tokens[cursor] != ";") return false; // no arrays, blocks or comma lists
            if (name == "uTexture") {
                if (textureSeen || type != "sampler2D") return false;
                textureSeen = true;
            } else {
                static const std::string prefix = "uParam_";
                if (name.compare(0, prefix.size(), prefix) != 0
                        || name.size() == prefix.size()) return false;
                const std::string parameterName = name.substr(prefix.size());
                size_t parameterIndex = parameters.size();
                for (size_t p = 0; p < parameters.size(); ++p) {
                    if (parameters[p].name == parameterName) {
                        parameterIndex = p;
                        break;
                    }
                }
                if (parameterIndex == parameters.size() || parameterSeen[parameterIndex]
                        || !parameterTypeMatches(type, parameters[parameterIndex].type)) {
                    return false;
                }
                parameterSeen[parameterIndex] = true;
            }
            i = cursor;
        }
        if (!textureSeen) return false;
        for (bool seen : parameterSeen) if (!seen) return false;
    } catch (...) {
        return false;
    }
    return true;
}

}  // namespace

bool WlcCustomShaderRegistry::validate(
        const WlcCustomShaderDescriptor& descriptor) noexcept {
    if (!validDescriptorId(descriptor.id) || descriptor.revision == 0
            || descriptor.gles2FragmentSource.empty()
            || descriptor.gles3FragmentSource.empty()
            || descriptor.gles2FragmentSource.find('\0') != std::string::npos
            || descriptor.gles3FragmentSource.find('\0') != std::string::npos
            || descriptor.gles2FragmentSource.size() > kMaxSourceBytesPerProfile
            || descriptor.gles3FragmentSource.size() > kMaxSourceBytesPerProfile
            || descriptor.gles2FragmentSource.size()
                    > kMaxCombinedSourceBytes - descriptor.gles3FragmentSource.size()
            || descriptor.parameters.size() > kMaxParameterCount) return false;

    for (size_t i = 0; i < descriptor.parameters.size(); ++i) {
        const WlcCustomShaderParameter& parameter = descriptor.parameters[i];
        if (!validParameterName(parameter.name)) return false;
        for (size_t j = 0; j < i; ++j) {
            if (parameter.name == descriptor.parameters[j].name) return false;
        }

        if (parameter.type == WlcCustomShaderParameterType::Int) {
            if (parameter.hasMinimum || parameter.hasMaximum
                    || (parameter.hasIntMinimum && parameter.hasIntMaximum
                        && parameter.intMinimum > parameter.intMaximum)
                    || (parameter.hasIntMinimum
                        && parameter.intDefault < parameter.intMinimum)
                    || (parameter.hasIntMaximum
                        && parameter.intDefault > parameter.intMaximum)) return false;
            continue;
        }

        const uint32_t count = componentCount(parameter.type);
        if (count == UINT32_MAX || parameter.hasIntMinimum || parameter.hasIntMaximum) {
            return false;
        }
        for (uint32_t component = 0; component < count; ++component) {
            const float value = parameter.defaultValues[component];
            const float minimum = parameter.minimumValues[component];
            const float maximum = parameter.maximumValues[component];
            if (!std::isfinite(value)) return false;
            if (parameter.hasMinimum && !std::isfinite(minimum)) return false;
            if (parameter.hasMaximum && !std::isfinite(maximum)) return false;
            if (parameter.hasMinimum && parameter.hasMaximum && minimum > maximum) {
                return false;
            }
            if (parameter.hasMinimum && value < minimum) return false;
            if (parameter.hasMaximum && value > maximum) return false;
        }
    }
    if (!validateShaderUniformInterface(descriptor.gles2FragmentSource, descriptor.parameters)
            || !validateShaderUniformInterface(descriptor.gles3FragmentSource, descriptor.parameters)) {
        return false;
    }
    return true;
}

bool WlcCustomShaderRegistry::buildUniformBindings(
        const WlcCustomShaderDescriptor& descriptor,
        std::vector<WlcCustomShaderUniformBinding>* output) noexcept {
    if (output == nullptr) return false;
    output->clear();
    if (!validate(descriptor)) return false;
    try {
        output->reserve(descriptor.parameters.size() + 1);
        output->push_back({"uTexture", WlcCustomShaderUniformKind::TextureSampler2D, 0});
        for (uint32_t i = 0; i < descriptor.parameters.size(); ++i) {
            const WlcCustomShaderParameter& parameter = descriptor.parameters[i];
            WlcCustomShaderUniformKind kind = WlcCustomShaderUniformKind::ParameterFloat;
            switch (parameter.type) {
                case WlcCustomShaderParameterType::Float:
                    kind = WlcCustomShaderUniformKind::ParameterFloat;
                    break;
                case WlcCustomShaderParameterType::Int:
                    kind = WlcCustomShaderUniformKind::ParameterInt;
                    break;
                case WlcCustomShaderParameterType::Vec2:
                    kind = WlcCustomShaderUniformKind::ParameterVec2;
                    break;
                case WlcCustomShaderParameterType::Vec4:
                    kind = WlcCustomShaderUniformKind::ParameterVec4;
                    break;
            }
            output->push_back({"uParam_" + parameter.name, kind, i});
        }
    } catch (...) {
        output->clear();
        return false;
    }
    return true;
}

bool WlcCustomShaderRegistry::validateParameterValues(
        const WlcCustomShaderDescriptor& descriptor,
        const WlcCustomShaderParameterValue* values,
        uint32_t valueCount) noexcept {
    // Descriptors reaching this path are immutable registry-owned copies that
    // were fully validated at registration. Do not tokenize GLSL on each draw.
    if (descriptor.parameters.size() > kMaxParameterCount) return false;
    // An empty snapshot means "use every declared default".
    if (valueCount == 0 && values == nullptr) return true;
    if (valueCount != descriptor.parameters.size() || values == nullptr) return false;
    for (uint32_t i = 0; i < valueCount; ++i) {
        const WlcCustomShaderParameter& parameter = descriptor.parameters[i];
        const WlcCustomShaderParameterValue& value = values[i];
        if (value.type != parameter.type) return false;
        if (parameter.type == WlcCustomShaderParameterType::Int) {
            if ((parameter.hasIntMinimum && value.intValue < parameter.intMinimum)
                    || (parameter.hasIntMaximum && value.intValue > parameter.intMaximum)) {
                return false;
            }
            continue;
        }
        const uint32_t count = componentCount(parameter.type);
        if (count == UINT32_MAX) return false;
        for (uint32_t component = 0; component < count; ++component) {
            const float componentValue = value.values[component];
            if (!std::isfinite(componentValue)
                    || (parameter.hasMinimum
                        && componentValue < parameter.minimumValues[component])
                    || (parameter.hasMaximum
                        && componentValue > parameter.maximumValues[component])) {
                return false;
            }
        }
    }
    return true;
}

bool WlcCustomShaderRegistry::equal(
        const WlcCustomShaderDescriptor& left,
        const WlcCustomShaderDescriptor& right) noexcept {
    if (left.id != right.id || left.revision != right.revision
            || left.gles2FragmentSource != right.gles2FragmentSource
            || left.gles3FragmentSource != right.gles3FragmentSource
            || left.parameters.size() != right.parameters.size()) return false;
    for (size_t i = 0; i < left.parameters.size(); ++i) {
        if (!equalParameter(left.parameters[i], right.parameters[i])) return false;
    }
    return true;
}

bool WlcCustomShaderRegistry::registerDescriptor(
        const WlcCustomShaderDescriptor& descriptor,
        WlcCustomShaderId* output) noexcept {
    if (output != nullptr) *output = 0;
    if (output == nullptr || !validate(descriptor)) return false;

    for (const Record& record : records_) {
        if (record.descriptor.id == descriptor.id
                && record.descriptor.revision == descriptor.revision) {
            if (!equal(record.descriptor, descriptor)) return false;
            *output = record.id;
            return true;
        }
    }
    if (records_.size() >= kMaxDescriptorCount
            || nextId_ == 0
            || nextId_ == std::numeric_limits<WlcCustomShaderId>::max()) return false;

    std::vector<WlcCustomShaderUniformBinding> uniformBindings;
    if (!buildUniformBindings(descriptor, &uniformBindings)) return false;
    try {
        Record record;
        record.id = nextId_;
        record.descriptor = descriptor;
        record.uniformBindings = std::move(uniformBindings);
        records_.push_back(std::move(record));
    } catch (...) {
        return false;
    }
    *output = nextId_++;
    return true;
}

const WlcCustomShaderDescriptor* WlcCustomShaderRegistry::find(
        WlcCustomShaderId id) const noexcept {
    if (id == 0) return nullptr;
    for (const Record& record : records_) {
        if (record.id == id) return &record.descriptor;
    }
    return nullptr;
}

const std::vector<WlcCustomShaderUniformBinding>*
WlcCustomShaderRegistry::findUniformBindings(WlcCustomShaderId id) const noexcept {
    if (id == 0) return nullptr;
    for (const Record& record : records_) {
        if (record.id == id) return &record.uniformBindings;
    }
    return nullptr;
}

bool WlcCustomShaderRegistry::unregisterDescriptor(WlcCustomShaderId id) noexcept {
    if (id == 0) return false;
    const auto found = std::find_if(records_.begin(), records_.end(),
            [id](const Record& record) { return record.id == id; });
    if (found == records_.end()) return false;
    records_.erase(found);
    return true;
}

void WlcCustomShaderRegistry::clear() noexcept {
    records_.clear();
}

size_t WlcCustomShaderRegistry::size() const noexcept {
    return records_.size();
}
