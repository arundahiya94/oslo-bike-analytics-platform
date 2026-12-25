import benchmark_dbt


def row(repeat, mode, model, seconds, wall):
    return {
        "repeat": repeat,
        "mode": mode,
        "model": model,
        "execution_seconds": seconds,
        "invocation_wall_seconds": wall,
    }


def test_summary_sums_models_then_takes_the_median():
    rows = []
    for repeat, (incremental, full) in enumerate([(2, 10), (3, 10), (9, 10)], start=1):
        for model in ("a", "b"):
            rows.append(row(repeat, "incremental", model, incremental, incremental + 5))
            rows.append(row(repeat, "full_refresh", model, full, full + 5))

    summary = benchmark_dbt.summarize(rows)

    assert summary["incremental"] == {"repeats": 3, "model_seconds": 6.0, "wall_seconds": 8}
    assert summary["reduction_model_seconds"] == 1 - 6 / 20
    assert summary["reduction_wall_seconds"] == 1 - 8 / 15


def test_slower_incremental_is_reported_as_negative():
    rows = [row(1, "incremental", "a", 12, 12), row(1, "full_refresh", "a", 10, 10)]
    assert benchmark_dbt.summarize(rows)["reduction_model_seconds"] < 0
