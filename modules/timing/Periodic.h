#ifndef PERIODIC_H
#define PERIODIC_H

#include <stdint.h>

typedef struct
{
    uint32_t anchor_ms;
    uint32_t period_ms;
} Periodic;

/* One execution context; period < 2^31 ms; true age since anchor < 2^32 ms. */
uint8_t Periodic_Start(Periodic *task, uint32_t now, uint32_t period_ms);
/* Phase-preserving skip policy: at most one event per call, missed periods are skipped. */
uint8_t Periodic_Poll(Periodic *task, uint32_t now);
/* Changing a period takes effect from now, preventing a burst on reconfiguration. */
uint8_t Periodic_SetPeriod(Periodic *task, uint32_t now, uint32_t period_ms);

#endif
