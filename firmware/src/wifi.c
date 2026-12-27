#include "hardware_internal.h"
#include "wifi.h"

hw_status_t hw_wifi_get_caps(hw_wifi_caps_t *caps)
{
    if (caps == NULL) {
        return HW_ERR_INVAL;
    }
    caps->capabilities = 0u;
    caps->firmware_loaded = 0u;
    caps->calibrated = 0u;
    return HW_OK;
}

hw_status_t hw_wifi_open_ap(const hw_wifi_ap_config_t *config)
{
    if (config == NULL || config->ssid == NULL) {
        return HW_ERR_INVAL;
    }
    return hw_blocked(HW_DRIVER_WIFI,
                      "BCM43362 SDIO, firmware loading, calibration and RF evidence are missing");
}

hw_status_t hw_wifi_open_station(const hw_wifi_station_config_t *config)
{
    if (config == NULL || config->ssid == NULL) {
        return HW_ERR_INVAL;
    }
    return hw_blocked(HW_DRIVER_WIFI,
                      "station security, DHCP and stable control path are not evidenced");
}

hw_status_t hw_wifi_scan(void *buffer, uint32_t capacity, uint32_t *length)
{
    if (buffer == NULL || length == NULL) {
        return HW_ERR_INVAL;
    }
    (void)capacity;
    return hw_blocked(HW_DRIVER_WIFI,
                      "BCM43362 scan requires an initialized and calibrated radio");
}

hw_status_t hw_wifi_disconnect(void)
{
    return hw_blocked(HW_DRIVER_WIFI,
                      "clean radio shutdown and detach are not evidenced");
}
