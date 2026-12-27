"""Summarize RT-6C workload result files for the report."""

import json
import statistics
from pathlib import Path

RESULTS = Path(__file__).resolve().parent / "results"

LABELS = [
    "steady_s1_1fps",
    "steady_s2_1fps",
    "steady_s4_1fps",
    "steady_s1_2_5fps",
    "steady_s2_2_5fps",
    "steady_s4_2_5fps",
]


def load(label):
    path = RESULTS / f"rt6c_{label}.json"
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def rss_trend(samples):
    """Return the steady-state RSS slope in MB per minute."""
    points = [
        (s["t"], s["rss_mb"])
        for s in samples
        if s.get("rss_mb") is not None and s.get("t") is not None
    ]
    if len(points) < 10:
        return None
    n = len(points)
    mean_x = statistics.fmean(p[0] for p in points)
    mean_y = statistics.fmean(p[1] for p in points)
    covariance = sum((x - mean_x) * (y - mean_y) for x, y in points)
    variance = sum((x - mean_x) ** 2 for x, _ in points)
    if variance == 0:
        return None
    return round(covariance / variance * 60.0, 3)


def main():
    for label in LABELS:
        result = load(label)
        if result is None:
            print(f"{label}: missing")
            continue
        run = result["run"]
        steady = result["resources"]["steady_state"]
        warm = result["resources"]["warmup"]
        persistence = result["persistence"]
        reconciliation = persistence["reconciliation"]
        metrics = persistence["metrics"]
        cleanup = result["cleanup"]

        generated = sum(r["generated_total"] for r in reconciliation.values())
        persisted = sum(r["persisted_total"] for r in reconciliation.values())
        matched = all(r["counts_match"] for r in reconciliation.values())

        print(f"\n=== {label} ===")
        print(
            f"sessions={result['configuration']['sessions']} "
            f"fps={result['configuration']['frames_per_second']} "
            f"elapsed={run['elapsed_seconds']}s "
            f"frames={run['frames_submitted']} "
            f"throughput={run['throughput_frames_per_second']}/s"
        )
        print(f"statuses={run['http_statuses']}")
        print(f"latency={run['latency']}")
        print(
            f"events generated={generated} persisted={persisted} "
            f"match={matched}"
        )
        print(
            "retries="
            f"{metrics.get('persistence_retries')} "
            f"failures={metrics.get('persistence_failures')} "
            f"frame_failures={metrics.get('frame_failures')}"
        )
        durations = metrics.get("durations", {})
        for key in (
            "jpeg_decode_seconds",
            "process_frame_seconds",
            "persistence_seconds",
            "endpoint_seconds",
        ):
            block = durations.get(key)
            if block:
                print(
                    f"  {key}: n={block['count']} "
                    f"mean={round(block['mean_seconds'] * 1000, 2)}ms "
                    f"max={round(block['max_seconds'] * 1000, 2)}ms"
                )
        batch = durations.get("batch_size")
        if batch:
            print(
                f"  batch_size: batches={batch['count']} "
                f"mean={round(batch['mean_seconds'], 2)}"
            )
        print(f"warmup={warm}")
        print(f"steady={steady}")
        print(f"rss_slope_mb_per_min_steady={rss_trend(result['resources']['samples'])}")
        print(
            f"cleanup: workers_left={cleanup.get('leftover_worker_count')} "
            f"db_conns_after={cleanup.get('db_connections_after')} "
            f"threads_after={cleanup.get('os_threads_after')} "
            f"delivery_threads={cleanup.get('delivery_threads_alive')}"
        )
        stops = {
            v["body"].get("result")
            for v in cleanup["stop_results"].values()
        }
        print(f"stop_results={stops}")


if __name__ == "__main__":
    main()
