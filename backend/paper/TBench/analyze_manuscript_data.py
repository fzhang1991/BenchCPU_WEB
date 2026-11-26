from __future__ import annotations

import csv
import math
import statistics
import sys
import zipfile
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy import stats


HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[2]
CPU_ROOT = REPO_ROOT / "backend" / "leaderboard_data" / "data" / "cpu_groups"
TEMPLATE_DIR = HERE / "TBench_template_6.24"
OUTPUT_DIR = HERE / "manuscript_analysis"
FIGURE_DIR = TEMPLATE_DIR / "figures"
GRID_JSON = HERE / "grid_configurations_924.json"

WORKLOAD_NAME_MAP = {
    "numpy_benchmark.matmul": "numpy/matmul",
    "numpy_benchmark.svd": "numpy/svd",
    "numpy_benchmark.fft": "numpy/fft",
    "tuf_benchmark.tuf-metadata": "tuf/metadata",
    "requests_benchmark.requests-json": "requests/json",
    "raytrace.raytrace": "raytrace",
    "chaos_fractal.chaos-fractal": "chaos_fractal",
    "deltablue.deltablue": "deltablue",
    "pyflate.pyflate": "pyflate",
    "go_board_game.go-board-game": "go_board_game",
    "resnet50_cpu.resnet50_inference": "resnet50/inference",
    "resnet50_cpu.resnet50_training": "resnet50/training",
    "bert_cpu.bert_eval": "bert/eval",
    "transformer_inference.transformer_inference": "transformer_inference",
    "transformer_train.transformer_train": "transformer_train",
    "ffmpeg_benchmark.ffmpeg": "ffmpeg",
    "redis_benchmark.redis-benchmark": "redis",
    "openssl_benchmark.openssl": "openssl",
    "zstd_benchmark.zstd": "zstd",
    "c_compiler_benchmark.gcc_compile": "gcc_compile",
    "c_compiler_benchmark.clang_compile": "clang_compile",
    "lapack_benchmark.lapack_solve": "lapack/solve",
    "lapack_benchmark.lapack_eigen": "lapack/eigen",
    "lapack_benchmark.lapack_svd": "lapack/svd",
    "rocksdb_benchmark.rocksdb_cpu": "rocksdb",
    "opencv_benchmark.fft_batch": "opencv/fft_batch",
    "opencv_benchmark.conv_heavy": "opencv/conv_heavy",
    "opencv_benchmark.mandelbrot": "opencv/mandelbrot",
    "opencv_benchmark.jacobi": "opencv/jacobi",
    "opencv_benchmark.canny": "opencv/canny",
    "opencv_benchmark.optical_flow": "opencv/optical_flow",
    "opencv_benchmark.motion_blur": "opencv/motion_blur",
    "opencv_benchmark.background_sub": "opencv/background_sub",
    "opencv_benchmark.color_tracking": "opencv/color_tracking",
    "opencv_benchmark.feature_match": "opencv/feature_match",
    "guava_benchmark.guava_event": "guava/event",
    "guava_benchmark.guava_cache": "guava/cache",
    "guava_benchmark.guava_graph": "guava/graph",
    "guava_benchmark.guava_bloom": "guava/bloom",
    "guava_benchmark.guava_immutable": "guava/immutable",
    "cassandra_benchmark.cassandra_stress_read": "cassandra",
    "kafka_benchmark.kafka_producer_perf": "kafka",
    "biogo-benchmark.biogo-igor": "biogo/igor",
    "bleve_benchmark.bleve-index": "bleve/index",
    "cockroachdb_benchmark.kv": "cockroachdb/kv",
    "cockroachdb_benchmark.tpcc": "cockroachdb/tpcc",
    "esbuild_benchmark.ThreeJS": "esbuild/ThreeJS",
    "esbuild_benchmark.RomeTS": "esbuild/RomeTS",
    "gc_garbage.gc_garbage": "gc_garbage",
    "go_compiler.go_compiler": "go_compiler",
    "gopher_lua.gopher_lua": "gopher_lua",
    "go_json.json": "go_json",
    "go_markdown.markdown_render": "go_markdown",
    "tile38_sim.kdtree": "tile38/kdtree",
}

sys.path.insert(0, str(HERE))
from analyze_ratio_effects import build_pairs, load_grid, parameter_pairs


def read_wide(path: Path) -> dict[str, dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    result = {
        f"{row['benchmark_name']}.{row['workload_name']}": row
        for row in rows
    }
    if len(result) != 54:
        raise ValueError(f"{path}: expected 54 workloads, found {len(result)}")
    return result


def read_random_sets() -> dict[str, dict[str, dict[str, str]]]:
    sets = {
        "seed42_64": read_wide(CPU_ROOT / "zf_64" / "zf_64.csv"),
        "seed42_65": read_wide(CPU_ROOT / "zf_65" / "zf_65.csv"),
        "seed42_amd": read_wide(CPU_ROOT / "zf_amd" / "zf_amd.csv"),
        "seed2_64": read_wide(
            HERE / "data" / "64" / "results_rounds_1_16_summary_wide_seed2.csv"
        ),
        "seed2_65": read_wide(HERE / "data" / "65" / "seed2.csv"),
    }
    keys = set(sets["seed42_64"])
    if any(set(data) != keys for data in sets.values()):
        raise ValueError("Random-sample datasets do not share the same 54 workloads")
    return sets


def paired_workload_effects(
    left: dict[str, dict[str, str]],
    right: dict[str, dict[str, str]],
    left_name: str,
    right_name: str,
) -> list[dict[str, float | int | str]]:
    rows = []
    for workload in sorted(left):
        log_ratios = np.array(
            [
                math.log(
                    float(left[workload][f"round_{round_index}_time"])
                    / float(right[workload][f"round_{round_index}_time"])
                )
                for round_index in range(1, 17)
            ],
            dtype=float,
        )
        mean = float(np.mean(log_ratios))
        standard_error = float(stats.sem(log_ratios))
        statistic = mean / standard_error if standard_error else 0.0
        p_value = float(2 * stats.t.sf(abs(statistic), df=len(log_ratios) - 1))
        margin = float(
            stats.t.ppf(0.975, df=len(log_ratios) - 1) * standard_error
        )
        rows.append(
            {
                "pair": f"{left_name}/{right_name}",
                "workload": workload,
                "n_rounds": len(log_ratios),
                "mean_log_ratio": mean,
                "geomean_time_ratio": math.exp(mean),
                "ci95_low": math.exp(mean - margin),
                "ci95_high": math.exp(mean + margin),
                "t_statistic": statistic,
                "p_raw": p_value,
            }
        )
    return rows


def holm_adjust(p_values: list[float]) -> list[float]:
    order = sorted(range(len(p_values)), key=p_values.__getitem__)
    adjusted = [1.0] * len(p_values)
    running_max = 0.0
    count = len(p_values)
    for rank, index in enumerate(order):
        candidate = min(1.0, (count - rank) * p_values[index])
        running_max = max(running_max, candidate)
        adjusted[index] = running_max
    return adjusted


def equal_workload_aggregate(
    left: dict[str, dict[str, str]],
    right: dict[str, dict[str, str]],
) -> tuple[float, float, float]:
    round_means = []
    for round_index in range(1, 17):
        round_means.append(
            statistics.mean(
                math.log(
                    float(left[workload][f"round_{round_index}_time"])
                    / float(right[workload][f"round_{round_index}_time"])
                )
                for workload in left
            )
        )
    mean = statistics.mean(round_means)
    standard_error = stats.tstd(round_means) / math.sqrt(len(round_means))
    margin = stats.t.ppf(0.975, df=len(round_means) - 1) * standard_error
    return math.exp(mean), math.exp(mean - margin), math.exp(mean + margin)


def grid_summaries() -> tuple[list[dict], list[dict], list[dict]]:
    grid = load_grid()
    pairs = build_pairs(grid)
    if len(pairs) != 924:
        raise ValueError(f"Expected 924 paired grid configurations, found {len(pairs)}")

    by_workload: dict[str, list[dict]] = {}
    for row in pairs:
        by_workload.setdefault(row["workload"], []).append(row)

    workload_rows = []
    for workload, rows in sorted(by_workload.items()):
        ratios = [float(row["ratio"]) for row in rows]
        workload_rows.append(
            {
                "workload": workload,
                "n_configs": len(ratios),
                "min_ratio_64_over_65": min(ratios),
                "median_ratio_64_over_65": statistics.median(ratios),
                "max_ratio_64_over_65": max(ratios),
                "crosses_ratio_one": min(ratios) < 1 < max(ratios),
            }
        )

    contrast_rows = []
    for item in parameter_pairs(pairs):
        dimension, workload, low, high, log_shift, fold_shift, *_ = item
        contrast_rows.append(
            {
                "dimension": dimension,
                "workload": workload,
                "baseline_level": low,
                "comparison_level": high,
                "relative_ratio_shift": fold_shift,
                "log2_relative_ratio_shift": log_shift,
            }
        )

    return pairs, workload_rows, contrast_rows


def write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        raise ValueError(f"Refusing to write an empty result: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def sign(value: float) -> int:
    return 1 if value > 0 else -1 if value < 0 else 0


def make_consistency_figure(
    seed42: dict[str, float],
    seed2: dict[str, float],
    grid: dict[str, float],
) -> dict[str, tuple[int, float]]:
    summary = {}
    comparisons = [
        ("Random seed 42", seed42, "Random seed 2", seed2),
        ("Random seed 42", seed42, "Grid median", grid),
    ]
    for x_label, x_values, y_label, y_values in comparisons:
        x = np.array([x_values[key] / math.log(2) for key in sorted(x_values)])
        y = np.array([y_values[key] / math.log(2) for key in sorted(x_values)])
        agreement = sum(sign(a) == sign(b) for a, b in zip(x, y))
        rho = float(stats.spearmanr(x, y).statistic)
        summary[f"{x_label} vs {y_label}"] = (agreement, rho)

    ordered_workloads = sorted(seed42, key=seed42.get)
    seed42_values = np.array([seed42[key] / math.log(2) for key in ordered_workloads])
    seed2_values = np.array([seed2[key] / math.log(2) for key in ordered_workloads])
    grid_values = np.array([grid[key] / math.log(2) for key in ordered_workloads])
    direction_agreement = sum(
        sign(first) == sign(second) == sign(grid_value)
        for first, second, grid_value in zip(seed42_values, seed2_values, grid_values)
    )
    positions = np.arange(len(ordered_workloads))
    fig, axis = plt.subplots(figsize=(7.2, 5.2))
    axis.scatter(
        positions - 0.2,
        seed42_values,
        s=12,
        color="#356f9f",
        label="Random seed 42",
        zorder=3,
    )
    axis.scatter(
        positions,
        seed2_values,
        s=12,
        marker="s",
        color="#dd8452",
        label="Random seed 2",
        zorder=3,
    )
    axis.scatter(
        positions + 0.2,
        grid_values,
        s=14,
        marker="^",
        color="#4c956c",
        label="Grid median",
        zorder=3,
    )
    axis.axhline(0, color="#222222", linestyle="--", linewidth=0.8)
    axis.set_xlim(-0.7, len(ordered_workloads) - 0.3)
    axis.set_xticks(positions)
    display_workloads = [WORKLOAD_NAME_MAP[workload] for workload in ordered_workloads]
    axis.set_xticklabels(display_workloads, rotation=90, ha="center", fontsize=5)
    for first, second, grid_value, label in zip(
        seed42_values, seed2_values, grid_values, axis.get_xticklabels()
    ):
        if not (sign(first) == sign(second) == sign(grid_value)):
            label.set_color("#c44e52")
    axis.set_xlabel("Workload (ordered by seed-42 effect)", fontsize=7)
    axis.set_ylabel("log$_2$(T64/T65)", fontsize=7)
    axis.set_title(f"All three agree in direction: {direction_agreement}/54", fontsize=8)
    axis.legend(frameon=False, ncol=1, loc="upper left", fontsize=6)
    axis.grid(axis="y", alpha=0.2)
    axis.tick_params(axis="y", labelsize=6)
    fig.tight_layout()
    fig.savefig(FIGURE_DIR / "seed_grid_consistency.png", dpi=220)
    fig.savefig(FIGURE_DIR / "seed_grid_consistency.pdf")
    plt.close(fig)
    return summary


def make_grid_range_figure(workload_rows: list[dict]) -> None:
    ordered = sorted(workload_rows, key=lambda row: row["median_ratio_64_over_65"])
    y = np.arange(len(ordered))
    medians = np.array([row["median_ratio_64_over_65"] for row in ordered])
    minima = np.array([row["min_ratio_64_over_65"] for row in ordered])
    maxima = np.array([row["max_ratio_64_over_65"] for row in ordered])
    colors = ["#2f6690" if value < 1 else "#b54a43" for value in medians]

    fig, axis = plt.subplots(figsize=(8, 12))
    for index, row in enumerate(ordered):
        axis.plot(
            [math.log2(minima[index]), math.log2(maxima[index])],
            [index, index],
            color="#a6a6a6",
            linewidth=1.0,
            zorder=1,
        )
        axis.scatter(
            math.log2(medians[index]),
            index,
            color=colors[index],
            marker="o",
            s=20,
            zorder=2,
        )
        if row["crosses_ratio_one"]:
            axis.scatter(
                math.log2(medians[index]),
                index,
                facecolors="none",
                edgecolors="#d17a00",
                linewidths=0.9,
                s=48,
                zorder=3,
            )

    axis.axvline(0, color="#222222", linestyle="--", linewidth=0.8)
    axis.set_yticks(y)
    axis.set_yticklabels([row["workload"] for row in ordered], fontsize=6.5)
    ticks = [-6, -4, -2, 0, 2, 4, 6]
    axis.set_xticks(ticks)
    axis.set_xticklabels(["1/64", "1/16", "1/4", "1", "4", "16", "64"])
    axis.set_xlabel("Runtime ratio T64/T65 (log$_2$ scale)")
    axis.set_title("Grid-sampled per-workload effects", fontsize=12, pad=10)
    fig.text(
        0.5,
        0.965,
        "Line: configuration range; marker: median; ring: configurations cross ratio 1",
        ha="center",
        fontsize=9,
    )
    axis.grid(axis="x", alpha=0.2)
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    fig.savefig(FIGURE_DIR / "grid_workload_ranges.png", dpi=220)
    plt.close(fig)


def make_parameter_figure(contrast_rows: list[dict]) -> None:
    dimensions = ("data_size", "threads", "compiler", "optimization")
    labels = ("Input size", "Threads", "Compiler", "Optimization")
    values = [
        [
            row["relative_ratio_shift"]
            for row in contrast_rows
            if row["dimension"] == dimension
        ]
        for dimension in dimensions
    ]
    fig, axis = plt.subplots(figsize=(7.5, 3.8))
    axis.boxplot(
        values,
        vert=False,
        tick_labels=labels,
        showfliers=False,
        whis=(5, 95),
        patch_artist=True,
        boxprops={"facecolor": "#bad4e7", "alpha": 0.9},
        medianprops={"color": "#bd4b36", "linewidth": 1.3},
    )
    axis.axvline(1, color="#222222", linestyle="--", linewidth=0.8)
    axis.set_xscale("log", base=2)
    axis.set_xticks([0.25, 0.5, 1, 2, 4])
    axis.set_xticklabels(["0.25", "0.5", "1", "2", "4"])
    axis.set_xlabel(
        "Change in T64/T65 ratio between matched configuration levels "
        "(1 = no relative change)"
    )
    axis.set_title("Matched grid contrasts by configuration dimension")
    axis.grid(axis="x", alpha=0.2)
    fig.tight_layout()
    fig.savefig(FIGURE_DIR / "grid_parameter_effects.png", dpi=220)
    plt.close(fig)


def extract_microarchitecture_figure() -> None:
    pptx_path = next(TEMPLATE_DIR.glob("*.pptx"))
    target = FIGURE_DIR / "microarchitecture_pca_spec_benchcpu.png"
    with zipfile.ZipFile(pptx_path) as archive:
        # image5 is the 16-round PCA figure on slide 11 of the supplied deck.
        target.write_bytes(archive.read("ppt/media/image5.png"))


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    FIGURE_DIR.mkdir(parents=True, exist_ok=True)
    datasets = read_random_sets()

    seed42_pairs = [
        ("Intel-Xeon-5120T", "Kunpeng-920", "seed42_64", "seed42_65"),
        ("Intel-Xeon-5120T", "EPYC-7543", "seed42_64", "seed42_amd"),
        ("Kunpeng-920", "EPYC-7543", "seed42_65", "seed42_amd"),
    ]
    pair_rows = []
    for left_name, right_name, left_key, right_key in seed42_pairs:
        pair_rows.extend(
            paired_workload_effects(
                datasets[left_key],
                datasets[right_key],
                left_name,
                right_name,
            )
        )
    global_adjusted = holm_adjust([float(row["p_raw"]) for row in pair_rows])
    for row, adjusted in zip(pair_rows, global_adjusted):
        row["p_holm_global_162"] = adjusted
        row["significant_holm_0_05"] = adjusted < 0.05
    write_csv(OUTPUT_DIR / "seed42_pairwise_tests.csv", pair_rows)

    seed2_rows = paired_workload_effects(
        datasets["seed2_64"],
        datasets["seed2_65"],
        "Intel-Xeon-5120T",
        "Kunpeng-920",
    )
    seed2_adjusted = holm_adjust([float(row["p_raw"]) for row in seed2_rows])
    for row, adjusted in zip(seed2_rows, seed2_adjusted):
        row["p_holm_54"] = adjusted
        row["significant_holm_0_05"] = adjusted < 0.05
    write_csv(OUTPUT_DIR / "seed2_pairwise_tests.csv", seed2_rows)

    _, grid_workloads, grid_contrasts = grid_summaries()
    write_csv(OUTPUT_DIR / "grid_workload_effects.csv", grid_workloads)
    write_csv(OUTPUT_DIR / "grid_parameter_contrasts.csv", grid_contrasts)

    seed42_effects = {
        row["workload"]: math.log(float(row["geomean_time_ratio"]))
        for row in pair_rows
        if row["pair"] == "Intel-Xeon-5120T/Kunpeng-920"
    }
    seed2_effects = {
        row["workload"]: math.log(float(row["geomean_time_ratio"]))
        for row in seed2_rows
    }
    grid_effects = {
        row["workload"]: math.log(float(row["median_ratio_64_over_65"]))
        for row in grid_workloads
    }
    consistency_rows = []
    for workload in sorted(seed42_effects):
        consistency_rows.append(
            {
                "workload": workload,
                "seed42_ratio_64_over_65": math.exp(seed42_effects[workload]),
                "seed2_ratio_64_over_65": math.exp(seed2_effects[workload]),
                "grid_median_ratio_64_over_65": math.exp(grid_effects[workload]),
                "seed42_seed2_same_direction": sign(seed42_effects[workload])
                == sign(seed2_effects[workload]),
                "seed42_grid_same_direction": sign(seed42_effects[workload])
                == sign(grid_effects[workload]),
                "seed2_grid_same_direction": sign(seed2_effects[workload])
                == sign(grid_effects[workload]),
            }
        )
    write_csv(OUTPUT_DIR / "seed_grid_consistency.csv", consistency_rows)

    make_consistency_figure(seed42_effects, seed2_effects, grid_effects)
    make_grid_range_figure(grid_workloads)
    make_parameter_figure(grid_contrasts)
    extract_microarchitecture_figure()

    summary_lines = []
    for pair_name, left_key, right_key in [
        ("Intel/Kunpeng", "seed42_64", "seed42_65"),
        ("Intel/EPYC", "seed42_64", "seed42_amd"),
        ("Kunpeng/EPYC", "seed42_65", "seed42_amd"),
        ("Seed2 Intel/Kunpeng", "seed2_64", "seed2_65"),
    ]:
        ratio, low, high = equal_workload_aggregate(
            datasets[left_key], datasets[right_key]
        )
        summary_lines.append(
            f"{pair_name}: equal-workload GM Tleft/Tright={ratio:.4f}, "
            f"95% CI [{low:.4f}, {high:.4f}]"
        )

    for pair_name, left_name, right_name in [
        ("Intel/Kunpeng", "Intel-Xeon-5120T", "Kunpeng-920"),
        ("Intel/EPYC", "Intel-Xeon-5120T", "EPYC-7543"),
        ("Kunpeng/EPYC", "Kunpeng-920", "EPYC-7543"),
    ]:
        selected = [
            row
            for row in pair_rows
            if row["pair"] == f"{left_name}/{right_name}"
        ]
        significant = [
            row for row in selected if row["significant_holm_0_05"]
        ]
        left_faster = sum(float(row["geomean_time_ratio"]) < 1 for row in significant)
        right_faster = sum(float(row["geomean_time_ratio"]) > 1 for row in significant)
        summary_lines.append(
            f"{pair_name}: Holm (global 162): left faster={left_faster}, "
            f"right faster={right_faster}, not significant={54-len(significant)}"
        )

    seed42_vs_seed2 = sum(
        sign(seed42_effects[key]) == sign(seed2_effects[key])
        for key in seed42_effects
    )
    seed42_vs_grid = sum(
        sign(seed42_effects[key]) == sign(grid_effects[key])
        for key in seed42_effects
    )
    seed2_vs_grid = sum(
        sign(seed2_effects[key]) == sign(grid_effects[key])
        for key in seed42_effects
    )
    summary_lines.extend(
        [
            f"Seed42/seed2 direction agreement: {seed42_vs_seed2}/54",
            f"Seed42/grid direction agreement: {seed42_vs_grid}/54",
            f"Seed2/grid direction agreement: {seed2_vs_grid}/54",
            "Grid configurations: 924 paired points; "
            f"{sum(row['crosses_ratio_one'] for row in grid_workloads)}/54 workloads cross ratio 1",
        ]
    )
    (OUTPUT_DIR / "summary.txt").write_text(
        "\n".join(summary_lines) + "\n", encoding="utf-8"
    )
    print("\n".join(summary_lines))
    print(f"Results: {OUTPUT_DIR}")
    print(f"Figures: {FIGURE_DIR}")


if __name__ == "__main__":
    main()
