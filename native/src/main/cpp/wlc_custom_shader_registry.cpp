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

    try {
        Record record;
        record.id = nextId_;
        record.descriptor = descriptor;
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
