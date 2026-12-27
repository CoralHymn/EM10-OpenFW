#ifndef EM10_WIFI_H
#define EM10_WIFI_H

#include <stdint.h>

#include "hardware.h"

#define HW_WIFI_CAP_AP 0x0001u
#define HW_WIFI_CAP_STATION 0x0002u
#define HW_WIFI_CAP_SCAN 0x0004u
#define HW_WIFI_CAP_WPA2 0x0008u
#define HW_WIFI_CAP_WPS 0x0010u

typedef struct {
    uint32_t capabilities;
    uint8_t firmware_loaded;
    uint8_t calibrated;
} hw_wifi_caps_t;

typedef struct {
    const char *ssid;
    const char *passphrase;
    uint8_t channel;
} hw_wifi_ap_config_t;

typedef struct {
    const char *ssid;
    const char *passphrase;
} hw_wifi_station_config_t;

hw_status_t hw_wifi_get_caps(hw_wifi_caps_t *caps);
hw_status_t hw_wifi_open_ap(const hw_wifi_ap_config_t *config);
hw_status_t hw_wifi_open_station(const hw_wifi_station_config_t *config);
hw_status_t hw_wifi_scan(void *buffer, uint32_t capacity, uint32_t *length);
hw_status_t hw_wifi_disconnect(void);

#endif
