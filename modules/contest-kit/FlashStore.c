#include "FlashStore.h"

#define FLASH_STORE_PAGE_ADDR   ((uint32_t)0x0800FC00U)
#define FLASH_STORE_MAX_LEN     ((uint16_t)512U)
#define FLASH_STORE_HDR_WORDS   ((uint32_t)3U)

static uint32_t flash_calc_checksum(uint32_t magic, const uint8_t *buf, uint16_t len)
{
    uint32_t sum = magic ^ ((uint32_t)len << 16);
    uint16_t i;
    for (i = 0U; i < len; i++)
    {
        sum = ((sum << 5) + sum) ^ (uint32_t)buf[i];
    }
    return sum;
}

static uint8_t flash_wait_done(void)
{
    uint32_t timeout = 500000U;
    while (((FLASH->SR & FLASH_SR_BSY) != 0U) && (timeout > 0U))
    {
        timeout--;
    }
    if (timeout == 0U)
    {
        return 0U;
    }
    if ((FLASH->SR & (FLASH_SR_PGERR | FLASH_SR_WRPRTERR)) != 0U)
    {
        return 0U;
    }
    return 1U;
}

static void flash_unlock_regs(void)
{
    if ((FLASH->CR & FLASH_CR_LOCK) != 0U)
    {
        FLASH->KEYR = 0x45670123U;
        FLASH->KEYR = 0xCDEF89ABU;
    }
    FLASH->SR = FLASH_SR_EOP | FLASH_SR_PGERR | FLASH_SR_WRPRTERR;
}

static void flash_lock_regs(void)
{
    FLASH->CR |= FLASH_CR_LOCK;
}

static uint8_t flash_erase_page(uint32_t page_addr)
{
    uint8_t ok;
    if (flash_wait_done() == 0U) return 0U;
    FLASH->CR |= FLASH_CR_PER;
    FLASH->AR = page_addr;
    FLASH->CR |= FLASH_CR_STRT;
    ok = flash_wait_done();
    FLASH->CR &= ~FLASH_CR_PER;
    return ok;
}

static uint8_t flash_prog_halfword(uint32_t addr, uint16_t data)
{
    uint8_t ok;
    if (flash_wait_done() == 0U) return 0U;
    FLASH->CR |= FLASH_CR_PG;
    *(volatile uint16_t *)addr = data;
    ok = flash_wait_done();
    FLASH->CR &= ~FLASH_CR_PG;
    return ok;
}

static uint8_t flash_prog_word(uint32_t addr, uint32_t data)
{
    if (flash_prog_halfword(addr, (uint16_t)(data & 0xFFFFU)) == 0U) return 0U;
    return flash_prog_halfword(addr + 2U, (uint16_t)((data >> 16) & 0xFFFFU));
}

uint8_t FlashStore_Save(uint32_t magic, const void *data, uint16_t len)
{
    const uint8_t *bytes;
    uint32_t checksum;
    uint32_t addr;
    uint16_t i;
    uint16_t half;

    if (data == 0 || len == 0U || len > FLASH_STORE_MAX_LEN)
    {
        return 0U;
    }

    bytes = (const uint8_t *)data;
    checksum = flash_calc_checksum(magic, bytes, len);

    flash_unlock_regs();
    if (flash_erase_page(FLASH_STORE_PAGE_ADDR) == 0U)
    {
        flash_lock_regs();
        return 0U;
    }

    addr = FLASH_STORE_PAGE_ADDR;
    if (flash_prog_word(addr, magic) == 0U) { flash_lock_regs(); return 0U; }
    if (flash_prog_word(addr + 4U, (uint32_t)len) == 0U) { flash_lock_regs(); return 0U; }
    if (flash_prog_word(addr + 8U, checksum) == 0U) { flash_lock_regs(); return 0U; }

    addr = FLASH_STORE_PAGE_ADDR + FLASH_STORE_HDR_WORDS * 4U;
    for (i = 0U; i < len; i += 2U)
    {
        half = (uint16_t)bytes[i];
        if ((uint16_t)(i + 1U) < len)
        {
            half |= (uint16_t)((uint16_t)bytes[i + 1U] << 8);
        }
        else
        {
            half |= 0xFF00U;
        }
        if (flash_prog_halfword(addr + i, half) == 0U)
        {
            flash_lock_regs();
            return 0U;
        }
    }

    flash_lock_regs();
    return 1U;
}

uint8_t FlashStore_Load(uint32_t magic, void *data, uint16_t len)
{
    uint32_t stored_magic;
    uint32_t stored_len;
    uint32_t stored_sum;
    const uint8_t *flash_bytes;
    uint8_t *out;
    uint16_t i;

    if (data == 0 || len == 0U || len > FLASH_STORE_MAX_LEN)
    {
        return 0U;
    }

    stored_magic = *(volatile uint32_t *)(FLASH_STORE_PAGE_ADDR);
    stored_len = *(volatile uint32_t *)(FLASH_STORE_PAGE_ADDR + 4U);
    stored_sum = *(volatile uint32_t *)(FLASH_STORE_PAGE_ADDR + 8U);

    if (stored_magic != magic || stored_len != (uint32_t)len)
    {
        return 0U;
    }

    flash_bytes = (const uint8_t *)(FLASH_STORE_PAGE_ADDR + FLASH_STORE_HDR_WORDS * 4U);
    if (flash_calc_checksum(magic, flash_bytes, len) != stored_sum)
    {
        return 0U;
    }

    out = (uint8_t *)data;
    for (i = 0U; i < len; i++)
    {
        out[i] = flash_bytes[i];
    }
    return 1U;
}
