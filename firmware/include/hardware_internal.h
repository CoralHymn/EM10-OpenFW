#ifndef EM10_HARDWARE_INTERNAL_H
#define EM10_HARDWARE_INTERNAL_H

#include "hardware.h"

hw_status_t hw_blocked(hw_driver_id_t driver, const char *detail);
hw_status_t hw_invalid(const char *detail);

#endif
