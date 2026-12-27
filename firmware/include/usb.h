#ifndef EM10_USB_H
#define EM10_USB_H

#include <stdint.h>

#include "hardware.h"

#define HW_USB_VENDOR_ID 0x07B4u
#define HW_USB_MTP_PRODUCT_ID 0x012Fu
#define HW_USB_UMS_PRODUCT_ID 0x012Eu
#define HW_USB_MTP_BULK_OUT 0x01u
#define HW_USB_MTP_BULK_IN 0x82u

typedef enum {
    HW_USB_CONTROL = 0,
    HW_USB_BULK,
    HW_USB_INTERRUPT
} hw_usb_transfer_kind_t;

typedef struct {
    uint32_t endpoint;
    hw_usb_transfer_kind_t kind;
    const void *data;
    uint32_t length;
    uint32_t timeout_ms;
} hw_usb_transfer_t;

typedef void (*hw_usb_complete_fn)(void *ctx, uint32_t endpoint,
                                   hw_status_t status, uint32_t actual);

typedef struct {
    uint16_t vendor_id;
    uint16_t product_id;
    uint8_t interface_class;
    uint8_t interface_protocol;
} hw_usb_config_t;

hw_status_t hw_usb_device_init(const hw_usb_config_t *config);
hw_status_t hw_usb_ep_queue(const hw_usb_transfer_t *transfer,
                            hw_usb_complete_fn complete, void *ctx);
hw_status_t hw_usb_cancel_endpoint(uint32_t endpoint);
hw_status_t hw_usb_poll(void);

#endif
