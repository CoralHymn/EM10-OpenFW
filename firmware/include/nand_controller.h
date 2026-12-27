#ifndef EM10_NAND_CONTROLLER_H
#define EM10_NAND_CONTROLLER_H

#include <stdint.h>

#include "hardware.h"

#define HW_NAND_PAGE_SIZE 2048u
#define HW_NAND_SPARE_SIZE 128u
#define HW_NAND_PAGES_PER_BLOCK 64u
#define HW_NAND_BLOCK_COUNT 2048u
#define HW_NAND_PAGE_STRIDE (HW_NAND_PAGE_SIZE + HW_NAND_SPARE_SIZE)
#define HW_NAND_BLOCK_SIZE (HW_NAND_PAGE_SIZE * HW_NAND_PAGES_PER_BLOCK)

typedef struct {
    uint32_t page_size;
    uint32_t spare_size;
    uint32_t pages_per_block;
    uint32_t block_count;
    uint32_t ecc_supported;
} hw_nand_geometry_t;

hw_status_t hw_nand_get_geometry(hw_nand_geometry_t *geometry);
hw_status_t hw_nand_read_page(uint32_t block, uint32_t page, void *main_data,
                              void *spare_data);
hw_status_t hw_nand_write_page(uint32_t block, uint32_t page,
                               const void *main_data, const void *spare_data);
hw_status_t hw_nand_erase_block(uint32_t block);

#endif
