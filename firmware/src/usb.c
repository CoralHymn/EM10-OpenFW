#include "hardware_internal.h"
#include "usb.h"

hw_status_t hw_usb_device_init(const hw_usb_config_t *config)
{
    if (config == NULL) {
        return HW_ERR_INVAL;
    }
    return hw_blocked(HW_DRIVER_USB,
                      "USB controller registers, descriptors, PHY and timing are missing");
}

hw_status_t hw_usb_ep_queue(const hw_usb_transfer_t *transfer,
                            hw_usb_complete_fn complete, void *ctx)
{
    if (transfer == NULL || complete == NULL) {
        return HW_ERR_INVAL;
    }
    (void)ctx;
    return hw_blocked(HW_DRIVER_USB,
                      "USB endpoint behavior is blocked by missing controller evidence");
}

hw_status_t hw_usb_cancel_endpoint(uint32_t endpoint)
{
    (void)endpoint;
    return hw_blocked(HW_DRIVER_USB,
                      "USB reset and cancellation timing are not evidenced");
}

hw_status_t hw_usb_poll(void)
{
    return hw_blocked(HW_DRIVER_USB,
                      "USB interrupt and completion timing are not evidenced");
}
