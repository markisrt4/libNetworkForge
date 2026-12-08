# Experimental Renegade kernel

Pinned Libre Computer Linux 6.12.73 source:
`6b2d05eda9163695b46215049050e745090ef1c9` from
https://github.com/libre-computer-project/libretech-linux.

The experimental VEPU2 port is captured from the development board using
`capture.sh SOURCE BUILD NEW_BUNDLE_DIRECTORY`. Review the captured patch
and configuration for completeness, licensing and private information.
The source index is not modified. The bundle is checked in under `bundle/` but is not hardware-certified.

On an amd64 build host, obtain a clean checkout of the pinned source and
the certified Forge CI kernel image. Run
`build.sh IMAGE SOURCE BUNDLE NEW_OUTPUT_DIRECTORY` using an immutable
registry digest or local image ID. Docker is the default; set
CONTAINER_RUNTIME=podman for rootless Podman. JOBS controls parallelism.
The script stages the pinned source and patch in a temporary directory,
runs offline as the invoking user and records checksums for principal
build artifacts. The output directory must not already exist.

Raw artifacts and the complete staged module tree are checksummed before
optional Debian packaging (`BUILD_DEB=1`). Run `python3 validate-artifacts.py OUTPUT`
to revalidate raw artifacts, or append `--require-debs` to check packages.
Bootloader integration, rollback and hardware acceptance remain separate work. Do not install this experimental kernel on a
production router.
