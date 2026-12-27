#include "hardware_internal.h"
#include "nand_controller.h"

hw_status_t hw_nand_get_geometry(hw_nand_geometry_t *geometry)
{
    if (geometry == NULL) {
        return HW_ERR_INVAL;
    }
    geometry->page_size = HW_NAND_PAGE_SIZE;
    geometry->spare_size = HW_NAND_SPARE_SIZE;
    geometry->pages_per_block = HW_NAND_PAGES_PER_BLOCK;
    geometry->block_count = HW_NAND_BLOCK_COUNT;
    geometry->ecc_supported = 0u;
    return HW_OK;
}

hw_status_t hw_nand_read_page(uint32_t block, uint32_t page, void *main_data,
                              void *spare_data)
{
    if (block >= HW_NAND_BLOCK_COUNT || page >= HW_NAND_PAGES_PER_BLOCK ||
        main_data == NULL || spare_data == NULL) {
        return HW_ERR_INVAL;
    }
    return hw_blocked(HW_DRIVER_NAND,
                      "NAND model, Denali semantics, ECC and BBM evidence are missing");
}

hw_status_t hw_nand_write_page(uint32_t block, uint32_t page,
                               const void *main_data, const void *spare_data)
{
    if (block >= HW_NAND_BLOCK_COUNT || page >= HW_NAND_PAGES_PER_BLOCK ||
        main_data == NULL || spare_data == NULL) {
        return HW_ERR_INVAL;
    }
    return hw_blocked(HW_DRIVER_NAND,
                      "NAND programming is disabled until ECC and recovery are evidenced");
}

hw_status_t hw_nand_erase_block(uint32_t block)
{
    if (block >= HW_NAND_BLOCK_COUNT) {
        return HW_ERR_INVAL;
    }
    return hw_blocked(HW_DRIVER_NAND,
                      "NAND erase is disabled until recovery and power-loss behavior are evidenced");
}
