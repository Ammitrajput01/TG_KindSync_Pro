import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from devi.operator.native_accel import fast_fnv1a_64, fast_icontains_ascii
from devi.operator.polyglot_accelerator import get_hardware_profile


def test_native_accel_fnv1a_and_icontains():
    h1 = fast_fnv1a_64(b"KindDoctor-Chunk-01")
    h2 = fast_fnv1a_64(b"KindDoctor-Chunk-01")
    h3 = fast_fnv1a_64(b"KindDoctor-Chunk-02")
    assert h1 == h2
    assert h1 != h3
    assert fast_icontains_ascii(b"Hello KindDoctor Channel", b"kinddoctor") is True
    assert fast_icontains_ascii(b"Hello World", b"missing") is False


def test_hardware_auto_profiler_returns_sane_bounds():
    prof = get_hardware_profile()
    assert prof["cpu_cores"] >= 1
    assert 2 <= prof["recommended_workers"] <= 16
    assert prof["sqlite_mmap_mb"] >= 16
    assert prof["platform_class"] in ("arm64_vps", "termux_android", "x86_64_desktop", "generic")

