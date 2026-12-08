"""Regression tests for standalone RK3328 kernel artifact validation."""

import hashlib
import importlib.util
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).with_name("validate-artifacts.py")
spec = importlib.util.spec_from_file_location("kernel_artifact_validator", SCRIPT)
assert spec is not None and spec.loader is not None
validator = importlib.util.module_from_spec(spec)
spec.loader.exec_module(validator)


class KernelArtifactValidationTests(unittest.TestCase):
    """Exercise checksum and path safety without kernel hardware."""

    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.paths = [
            "kernel.release",
            "arch/arm64/boot/Image",
            "arch/arm64/boot/dts/rockchip/rk3328-roc-cc.dtb",
            "drivers/video/rockchip/mpp/rk_vcodec.ko",
            "Module.symvers",
            "System.map",
        ]
        for name in self.paths:
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"6.12.73-vepu2-r2" if name == "kernel.release" else b"artifact")
        self.module = self.root / "module-stage/lib/modules/6.12.73-vepu2-r2/test.ko"
        self.module.parent.mkdir(parents=True)
        self.module.write_bytes(b"module")
        checksum = hashlib.sha256(self.module.read_bytes()).hexdigest()
        name = self.module.relative_to(self.root).as_posix()
        (self.root / "modules.SHA256SUMS").write_text(f"{checksum}  {name}\n")
        self.paths.append("modules.SHA256SUMS")
        self.write_manifest()

    def write_manifest(self) -> None:
        lines = [
            f"{hashlib.sha256((self.root / name).read_bytes()).hexdigest()}  {name}"
            for name in self.paths
        ]
        (self.root / "SHA256SUMS").write_text("\n".join(lines) + "\n")

    def test_valid_raw_artifacts(self) -> None:
        validator.validate(self.root, False)

    def test_corrupt_image_rejected(self) -> None:
        (self.root / "arch/arm64/boot/Image").write_bytes(b"corrupt")
        with self.assertRaisesRegex(ValueError, "corrupt artifact"):
            validator.validate(self.root, False)

    def test_missing_dtb_rejected(self) -> None:
        (self.root / self.paths[2]).unlink()
        with self.assertRaisesRegex(ValueError, "corrupt artifact"):
            validator.validate(self.root, False)

    def test_manifest_traversal_rejected(self) -> None:
        digest = "0" * 64
        (self.root / "SHA256SUMS").write_text(f"{digest}  ../escape\n")
        with self.assertRaisesRegex(ValueError, "Unsafe"):
            validator.validate(self.root, False)

    def test_duplicate_manifest_entry_rejected(self) -> None:
        manifest = self.root / "SHA256SUMS"
        manifest.write_text(manifest.read_text() * 2)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            validator.validate(self.root, False)

    def test_unlisted_image_rejected(self) -> None:
        self.paths.remove("arch/arm64/boot/Image")
        self.write_manifest()
        with self.assertRaisesRegex(ValueError, "Missing raw kernel artifact"):
            validator.validate(self.root, False)

    def test_corrupt_module_rejected(self) -> None:
        self.module.write_bytes(b"corrupt")
        with self.assertRaisesRegex(ValueError, "corrupt artifact"):
            validator.validate(self.root, False)

    def test_unlisted_module_rejected(self) -> None:
        self.module.with_name("extra.ko").write_bytes(b"extra")
        with self.assertRaisesRegex(ValueError, "inventory mismatch"):
            validator.validate(self.root, False)

    def test_debs_required(self) -> None:
        with self.assertRaisesRegex(ValueError, "Missing manifest"):
            validator.validate(self.root, True)


if __name__ == "__main__":
    unittest.main()
