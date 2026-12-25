"""Unit tests for production runtime/cost estimation."""

from app.estimator import estimate_production


def test_trailer_vs_feature_scaling() -> None:
    trailer = estimate_production("trailer_1m", "animatic", gpu_count=1, execution_mode="simulator")
    feature = estimate_production("feature_90m", "full_video", gpu_count=1, execution_mode="live_gpu")
    feature_multi = estimate_production("feature_90m", "full_video", gpu_count=4, execution_mode="live_gpu")

    assert trailer.chapters == 1
    assert trailer.total_shots == 6
    assert trailer.estimated_cloud_gpu_usd == 0.0

    assert feature.chapters == 9
    assert feature.total_shots == 540
    assert feature.estimated_vram_gb == 24
    assert feature.estimated_render_minutes > trailer.estimated_render_minutes
    assert feature_multi.estimated_render_minutes < feature.estimated_render_minutes


def test_unknown_preset_falls_back_to_trailer() -> None:
    est = estimate_production("nonexistent", "animatic")
    assert est.length_preset == "trailer_1m"
    assert est.total_shots == 6
