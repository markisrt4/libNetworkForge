# Experimental MPP safety

The revised module does not register drivers by default. After a successful baseline boot and with serial logging available, explicitly load with `sudo modprobe rk_vcodec enable=1`. Do not use the old kernel module blacklist for this test. This gate does not disable device-tree IOMMU probing. The encoder is not yet certified; runtime PM and reset handling remain under review.
