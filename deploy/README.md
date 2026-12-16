# Hardware deployment

Hardware recipes are separate from router profile provisioning. The Renegade
Realtek recipe is experimental and restricted to the observed ARM64 kernel
6.12.73-g6b2d05eda916. No kernel upgrade, reboot or live driver unload is
performed by the recipe itself. Use a wired connection and local recovery
console; vendor package scripts can have their own side effects.

See [Renegade deployment](renegade/README.md) for router provisioning and
[Realtek driver procedure](drivers/realtek/rtl8852cu/README.md) for the
hardware-specific installation.
