# Foundation R2

R2 is an experimental opt-in foundation build for the pinned RK3328 source.
R1 remains the default and the vendor bundle is unchanged.

## Current corrections

- Stop native IOMMU disable MMIO when clock enablement fails.
- Report stall cleanup failure during IOMMU enablement.
- Propagate NIU idle-request register write failures.
- Abort power-down after failed idle acknowledgment, attempt idle recovery,
  release clock references and return the original error.

## Outstanding work

Native IOMMU disable still has a void return type. Its callers, domain
attachment lifetime, paging failure recovery and DMA quiescence need review.
Power-on, power-state polling, QoS and clock-gating error propagation remain
incomplete. A failed recovery does not establish a safe hardware state.
Polling timeouts cannot guarantee recovery from a blocked MMIO transaction.

## Acceptance gates

Do not deploy R2 until the transformations have been applied to the pinned
source, compiled and validated by the hosted kernel workflow. Preserve the
stock kernel and R1 boot entries and verify serial output before active tests.
Repeat minimal binding and removal, then runtime PM binding and removal,
then explicit resume/suspend, clocks, register access and IOMMU lifecycle.
Stop on any lockup or unexpected error. MPP encoding remains disabled until
the independent foundation lifecycle is accepted.

The root cause of the observed pre-remove lockup is not yet confirmed.
