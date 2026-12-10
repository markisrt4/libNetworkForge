"""Validate the independently staged RK3328 kernel artifacts and Debian packages."""

import argparse
import hashlib
import subprocess
import sys
from pathlib import Path


def digest(path: Path) -> str:
    """Return the SHA-256 of a file without loading it into memory."""
    checksum = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            checksum.update(chunk)
    return checksum.hexdigest()


def verify_manifest(directory: Path, manifest: Path) -> set[str]:
    """Reject missing, modified, duplicated or escaping manifest entries."""
    if not manifest.is_file():
        raise ValueError(f"Missing manifest: {manifest}")
    seen: set[str] = set()
    for line in manifest.read_text().splitlines():
        if not line:
            continue
        if len(line) < 67 or line[64:66] not in ("  ", " *"):
            raise ValueError(f"Malformed checksum line: {line!r}")
        expected, name = line[:64], line[66:]
        if len(expected) != 64 or any(c not in "0123456789abcdef" for c in expected):
            raise ValueError(f"Invalid SHA-256: {name}")
        relative = Path(name)
        if (
            relative.is_absolute()
            or ".." in relative.parts
            or relative.as_posix() != name
            or name in seen
        ):
            raise ValueError(f"Unsafe or duplicate manifest entry: {name}")
        seen.add(name)
        path = directory / relative
        if (
            not path.is_file()
            or path.resolve() != directory.resolve() / relative
            or digest(path) != expected
        ):
            raise ValueError(f"Missing or corrupt artifact: {name}")
    if not seen:
        raise ValueError(f"Empty manifest: {manifest}")
    return seen


def verify_r2_isolation(dtb: Path) -> None:
    """Require explicit disabled status for all experimental encoder nodes."""
    for node in ("/mpp-srv", "/vepu@ff340000", "/iommu@ff340800"):
        result = subprocess.run(
            ["fdtget", str(dtb), node, "status"],
            capture_output=True,
            text=True,
            check=True,
        )
        if result.stdout.strip() != "disabled":
            raise ValueError(f"R2 encoder node is not disabled: {node}")


def validate(output: Path, require_debs: bool) -> None:
    """Verify raw boot artifacts and optionally Bookworm arm64 Debian packages."""
    release_file = output / "kernel.release"
    if not release_file.is_file():
        raise ValueError("Missing kernel.release")
    release = release_file.read_text().strip()
    if not release or "/" in release or release in (".", ".."):
        raise ValueError("Invalid kernel release")
    verified = verify_manifest(output, output / "SHA256SUMS")
    mode = "combined"
    if "kernel.mode" in verified:
        mode = (output / "kernel.mode").read_text().strip()
    if mode not in ("combined", "foundation"):
        raise ValueError("Invalid kernel mode")
    required = (
        "arch/arm64/boot/Image",
        "arch/arm64/boot/dts/rockchip/rk3328-roc-cc.dtb",
        "Module.symvers",
        "System.map",
    )
    if mode == "combined":
        required += ("drivers/video/rockchip/mpp/rk_vcodec.ko",)
    elif (output / "drivers/video/rockchip/mpp/rk_vcodec.ko").exists():
        raise ValueError("Foundation contains experimental MPP module")
    for name in required:
        if name not in verified:
            raise ValueError(f"Missing raw kernel artifact: {name}")
    if "modules.SHA256SUMS" not in verified:
        raise ValueError("Missing module-tree manifest")
    modules = verify_manifest(output, output / "modules.SHA256SUMS")
    stage = output / "module-stage"
    actual = {
        path.relative_to(output).as_posix()
        for path in stage.rglob("*")
        if path.is_file() or path.is_symlink()
    }
    if modules != actual or not modules:
        raise ValueError("Module-tree inventory mismatch")
    prefix = f"module-stage/lib/modules/{release}/"
    if any(not name.startswith(prefix) for name in modules):
        raise ValueError("Unexpected module release")
    if not any(name.endswith((".ko", ".ko.xz", ".ko.zst", ".ko.gz")) for name in modules):
        raise ValueError("No staged kernel modules")
    if mode == "foundation" and any(
        Path(name).name.startswith("rk_vcodec.ko") for name in modules
    ):
        raise ValueError("Foundation module inventory contains MPP")
    if release.endswith("-forge-foundation-r2"):
        if mode != "foundation":
            raise ValueError("R2 must use foundation mode")
        verify_r2_isolation(output / required[1])
    if not require_debs:
        return
    packages = output / "packages"
    verified_packages = verify_manifest(packages, packages / "SHA256SUMS")
    for kind in ("image", "headers"):
        matches = list(packages.glob(f"linux-{kind}-{release}_*.deb"))
        if len(matches) != 1:
            raise ValueError(f"Expected exactly one {kind} package for {release}")
        package = matches[0]
        if package.name not in verified_packages:
            raise ValueError(f"Unverified package: {package.name}")
        result = subprocess.run(
            ["dpkg-deb", "-f", str(package), "Architecture", "Package", "Version"],
            capture_output=True,
            text=True,
            check=True,
        )
        fields = result.stdout.splitlines()
        if (
            len(fields) != 3
            or fields[0] != "Architecture: arm64"
            or fields[1] != f"Package: linux-{kind}-{release}"
            or not fields[2].removeprefix("Version: ").strip()
            or not fields[2].startswith("Version: ")
        ):
            raise ValueError(f"Invalid Debian package metadata: {package.name}")
        subprocess.run(
            ["dpkg-deb", "--contents", str(package)],
            check=True,
            stdout=subprocess.DEVNULL,
        )


def main() -> int:
    """Run artifact checks without installing or altering the host kernel."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--require-debs", action="store_true")
    args = parser.parse_args()
    try:
        validate(args.output, args.require_debs)
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        print(f"Kernel artifact validation failed: {exc}", file=sys.stderr)
        return 1
    print("Kernel artifact validation passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
