"""Unit tests for ComfyUI workflow JSON template injection and custom node mappings."""

from app.config import load_default_workflow
from app.providers.comfyui import inject_workflow_template


def test_placeholder_injection_preserves_integer_types() -> None:
    tpl = load_default_workflow("wan_i2v")
    assert tpl, "wan_i2v.json should load"

    out = inject_workflow_template(
        tpl,
        {
            "PROMPT": "rainy neon Seoul alley, slow dolly in",
            "NEGATIVE_PROMPT": "blurry, watermark",
            "SEED": 12345,
            "WIDTH": 1280,
            "HEIGHT": 720,
            "START_FRAME": "shot_01_kf.png",
            "DURATION_FRAMES": 121,
            "FPS": 24,
        },
    )

    assert "_cineforge_meta" not in out
    assert out["1"]["inputs"]["image"] == "shot_01_kf.png"
    assert out["5"]["inputs"]["text"] == "rainy neon Seoul alley, slow dolly in"
    assert out["7"]["inputs"]["width"] == 1280 and isinstance(out["7"]["inputs"]["width"], int)
    assert out["7"]["inputs"]["length"] == 121 and isinstance(out["7"]["inputs"]["length"], int)
    assert out["8"]["inputs"]["seed"] == 12345 and isinstance(out["8"]["inputs"]["seed"], int)
    assert out["10"]["inputs"]["frame_rate"] == 24 and isinstance(out["10"]["inputs"]["frame_rate"], int)


def test_partial_string_interpolation_and_node_mapping() -> None:
    tpl = load_default_workflow("flux_character_sheet")
    out = inject_workflow_template(
        tpl,
        {
            "PROMPT": "35yo Korean detective",
            "NEGATIVE_PROMPT": "cartoon",
            "SEED": 999,
            "WIDTH": 1024,
            "HEIGHT": 576,
        },
        node_mappings={"CUSTOM_STEPS": {"node_id": "7", "input": "steps"}},
    )
    assert "character reference sheet" in out["4"]["inputs"]["text"]
    assert "35yo Korean detective" in out["4"]["inputs"]["text"]
    assert out["7"]["inputs"]["steps"] == 24

    out2 = inject_workflow_template(
        tpl,
        {"CUSTOM_STEPS": 16},
        node_mappings={"CUSTOM_STEPS": {"node_id": "7", "input": "steps"}},
    )
    assert out2["7"]["inputs"]["steps"] == 16
