#ifndef FREERTOS_CONFIG_M4_H
#define FREERTOS_CONFIG_M4_H

/* A kernel configuration for a Cortex-M4F, used only to compile the example task and measure its size. */

#include <stdint.h>

#define configUSE_PREEMPTION                     1
#define configTICK_TYPE_WIDTH_IN_BITS            TICK_TYPE_WIDTH_32_BITS
#define configUSE_IDLE_HOOK                      0
#define configUSE_TICK_HOOK                      0
#define configCPU_CLOCK_HZ                       (80000000UL)
#define configTICK_RATE_HZ                       1000
#define configMAX_PRIORITIES                     5
#define configMINIMAL_STACK_SIZE                 128
#define configTOTAL_HEAP_SIZE                    ((size_t)(32 * 1024))
#define configMAX_TASK_NAME_LEN                  12
#define configUSE_MUTEXES                        1
#define configUSE_TIMERS                         1
#define configTIMER_TASK_PRIORITY                (configMAX_PRIORITIES - 1)
#define configTIMER_QUEUE_LENGTH                 8
#define configTIMER_TASK_STACK_DEPTH             configMINIMAL_STACK_SIZE
#define configKERNEL_INTERRUPT_PRIORITY          (15 << 4)
#define configMAX_SYSCALL_INTERRUPT_PRIORITY     (5 << 4)
#define configPRIO_BITS                          4
#define configASSERT(x)                          do { if ((x) == 0) { for (;;) { } } } while (0)
#define INCLUDE_vTaskDelay                       1
#define INCLUDE_xTaskGetSchedulerState           1
#define xPortPendSVHandler                       PendSV_Handler
#define vPortSVCHandler                          SVC_Handler
#define xPortSysTickHandler                      SysTick_Handler

#endif
