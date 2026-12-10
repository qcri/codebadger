"""Worker tiers are chosen by the compressed size of cpg.bin on disk."""

import pytest

from src.utils.recommend import tier_for_cpg_size_gb


@pytest.mark.parametrize(
    ("size_gb", "tier"),
    [(0.005, "S"), (0.03, "M"), (0.07, "M"), (0.1, "L"), (0.185, "L"), (1.0, "XL")],
)
def test_tier_for_cpg_size_gb_scales_with_compressed_size(size_gb, tier):
    assert tier_for_cpg_size_gb(size_gb).name == tier
