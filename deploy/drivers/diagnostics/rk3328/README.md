# RK3328 VEPU2 diagnostic module

Experimental external module for the pinned Linux 6.12 foundation.
No explicit clock, reset, register or DMA operations. Driver-core binding
can still invoke hardware operations and can freeze the board.

Build with `make` against running-kernel headers or set KDIR to a prepared
matching kernel build directory. Use the same source on R1 and R2.
Do not install or autoload this module.

Stages (read-only module parameter):

| stage | operation |
| --- | --- |
| 0 | A: platform binding |
| 1 | B1: runtime PM without autosuspend |
| 2 | B2: runtime PM with autosuspend |
| 3 | C: explicit runtime resume and suspend |

Compile first; active tests require a separate hardware safety review.
Use a fresh boot, verified serial capture and physical recovery access for
each stage. Ensure the encoder is unbound and MPP is unloaded. Never
automatically advance stages or unload on failure. Registration success
alone does not prove probe success; inspect binding and serial logs.
Stop on any unexpected error or lockup. Stage 2 reproduces a known freeze.
Stage 3 is gated on successful earlier stages. R2 deployment remains blocked.
No DMA testing is implemented.
