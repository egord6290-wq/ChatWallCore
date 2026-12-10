#!/usr/bin/env python3
"""Pixel-equivalence tests for the standalone StressTest CPU blur oracle."""
import argparse
import ast
import math
import random
import time
from pathlib import Path


def _reference_sample_linear(image, x, y):
    height = len(image)
    width = len(image[0])
    x = max(0.0, min(float(width - 1), float(x)))
    y = max(0.0, min(float(height - 1), float(y)))
    x0 = int(math.floor(x))
    y0 = int(math.floor(y))
    x1 = min(width - 1, x0 + 1)
    y1 = min(height - 1, y0 + 1)
    tx = x - float(x0)
    ty = y - float(y0)
    p00 = image[y0][x0]
    p10 = image[y0][x1]
    p01 = image[y1][x0]
    p11 = image[y1][x1]
    result = []
    for channel in range(4):
        top = float(p00[channel]) * (1.0 - tx) + float(p10[channel]) * tx
        bottom = float(p01[channel]) * (1.0 - tx) + float(p11[channel]) * tx
        result.append(top * (1.0 - ty) + bottom * ty)
    return result


def _dense_reference_blur(source, radius):
    width = len(source[0])
    height = len(source)
    iterations = 2 if int(radius) > 8 else 1
    iteration_scale = math.sqrt(float(iterations))
    sigma = max(0.65, float(radius) / (3.0 * iteration_scale))
    sample_step = max(0.75, float(radius) / (6.0 * iteration_scale))
    weights = []
    weight_sum = 0.0
    for tap in range(7):
        distance = float(tap) * sample_step
        weight = math.exp(-(distance * distance) / (2.0 * sigma * sigma))
        weights.append(weight)
        weight_sum += (1.0 if tap == 0 else 2.0) * weight
    weights = [weight / weight_sum for weight in weights]

    def quantize(value):
        return max(0, min(255, int(float(value) + 0.5)))

    def convolve(image, horizontal):
        output = []
        for y in range(height):
            row = []
            for x in range(width):
                red = green = blue = alpha = 0.0
                for tap in range(-6, 7):
                    offset = float(tap) * sample_step
                    sample = _reference_sample_linear(
                        image,
                        float(x) + offset if horizontal else float(x),
                        float(y) if horizontal else float(y) + offset,
                    )
                    weight = weights[abs(tap)]
                    sample_alpha = sample[3]
                    red += sample[0] * sample_alpha * weight
                    green += sample[1] * sample_alpha * weight
                    blue += sample[2] * sample_alpha * weight
                    alpha += sample_alpha * weight
                if alpha > 0.0001:
                    pixel = (
                        quantize(red / alpha),
                        quantize(green / alpha),
                        quantize(blue / alpha),
                        quantize(alpha),
                    )
                else:
                    pixel = (0, 0, 0, 0)
                row.append(pixel)
            output.append(row)
        return output

    result = source
    for _ in range(iterations):
        result = convolve(result, True)
        result = convolve(result, False)
    return result


def _load_optimized_blur(source_path):
    module = ast.parse(Path(source_path).read_text(encoding="utf-8"))
    owner = next(
        node for node in module.body
        if isinstance(node, ast.ClassDef) and node.name == "StressTestSession"
    )
    methods = [
        node for node in owner.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name in ("_reference_quantize", "_reference_blur")
    ]
    names = {node.name for node in methods}
    if names != {"_reference_quantize", "_reference_blur"}:
        raise AssertionError("Could not extract both CPU reference methods.")
    test_class = ast.ClassDef(
        name="ReferenceUnderTest",
        bases=[],
        keywords=[],
        body=methods,
        decorator_list=[],
    )
    extracted = ast.Module(body=[test_class], type_ignores=[])
    ast.fix_missing_locations(extracted)
    namespace = {"math": math, "time": time}
    exec(compile(extracted, str(source_path), "exec"), namespace)
    return namespace["ReferenceUnderTest"]()


def _assert_lazy_reference_preparation(source_path):
    module = ast.parse(Path(source_path).read_text(encoding="utf-8"))
    owner = next(
        node for node in module.body
        if isinstance(node, ast.ClassDef) and node.name == "StressTestSession"
    )
    method = next(
        node for node in owner.body
        if isinstance(node, ast.FunctionDef) and node.name == "_run_effects_stress"
    )
    reference_calls = [
        node for node in ast.walk(method)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "_effects_reference_grid"
    ]
    if len(reference_calls) != 1:
        raise AssertionError("Expected exactly one CPU oracle call in Effects Stress.")

    profile_loop = next(
        (
            node for node in ast.walk(method)
            if isinstance(node, ast.For)
            and isinstance(node.target, ast.Tuple)
            and {"profile_name", "pass_types", "parameters"}.issubset(
                {child.id for child in ast.walk(node.target) if isinstance(child, ast.Name)}
            )
        ),
        None,
    )
    if profile_loop is None:
        raise AssertionError("Could not locate the Effects profile loop.")
    reference_call = reference_calls[0]
    if not any(node is reference_call for node in ast.walk(profile_loop)):
        raise AssertionError("CPU oracle must be generated inside the profile loop, not eagerly.")

    guarded = False
    for node in ast.walk(profile_loop):
        if not isinstance(node, ast.If):
            continue
        test = node.test
        is_cache_miss = (
            isinstance(test, ast.Compare)
            and isinstance(test.left, ast.Name)
            and test.left.id == "expected_grid"
            and len(test.ops) == 1
            and isinstance(test.ops[0], ast.Is)
            and len(test.comparators) == 1
            and isinstance(test.comparators[0], ast.Constant)
            and test.comparators[0].value is None
        )
        if is_cache_miss and any(child is reference_call for child in ast.walk(node)):
            guarded = True
            break
    if not guarded:
        raise AssertionError("CPU oracle generation must be guarded by the per-profile cache miss.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", required=True, type=Path)
    args = parser.parse_args()
    _assert_lazy_reference_preparation(args.source)
    optimized = _load_optimized_blur(args.source)

    cases = ((32, 24, 19), (48, 40, 73))
    radii = (1, 8, 9, 12, 20, 24)
    checks = 0
    for width, height, seed in cases:
        rng = random.Random(seed)
        source = [
            [
                (rng.randrange(256), rng.randrange(256), rng.randrange(256), rng.randrange(256))
                for _ in range(width)
            ]
            for _ in range(height)
        ]
        original = [[tuple(pixel) for pixel in row] for row in source]
        for radius in radii:
            expected = _dense_reference_blur(source, radius)
            actual = optimized._reference_blur(source, radius)
            if actual != expected:
                mismatch = sum(
                    actual[y][x] != expected[y][x]
                    for y in range(height) for x in range(width)
                )
                raise AssertionError(
                    "radius=%d size=%dx%d differs at %d pixels"
                    % (radius, width, height, mismatch)
                )
            if source != original:
                raise AssertionError("Blur mutated its caller-owned source image.")
            checks += 1

    print(
        "CPU Gaussian equivalence and lazy profile preparation PASS: %d cases, radii=%s, "
        "including alpha and two-iteration blur; source immutability PASS."
        % (checks, ",".join(str(radius) for radius in radii))
    )


if __name__ == "__main__":
    main()
