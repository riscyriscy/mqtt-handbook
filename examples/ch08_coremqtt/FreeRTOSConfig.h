#ifndef FREERTOS_CONFIG_H
#define FREERTOS_CONFIG_H

/* The kernel configuration of the host examples: the POSIX port runs each task as a thread of a
   Linux process, so there is no clock to set and no interrupt priority to choose. */

#include <stdint.h>

#define configUSE_PREEMPTION          1
#define configUSE_TIME_SLICING        1
#define configTICK_RATE_HZ            1000u
#define configCPU_CLOCK_HZ            1000000u
#define configMAX_PRIORITIES          5
#define configMINIMAL_STACK_SIZE      4096
#define configMAX_TASK_NAME_LEN       12
#define configTICK_TYPE_WIDTH_IN_BITS TICK_TYPE_WIDTH_32_BITS
#define configIDLE_SHOULD_YIELD       1

#define configUSE_MUTEXES                     1
#define configUSE_COUNTING_SEMAPHORES         1
#define configUSE_TASK_NOTIFICATIONS          1
#define configTASK_NOTIFICATION_ARRAY_ENTRIES 1
#define configUSE_EVENT_GROUPS                1
#define configUSE_STREAM_BUFFERS              1

#define configSUPPORT_STATIC_ALLOCATION  0
#define configSUPPORT_DYNAMIC_ALLOCATION 1
#define configUSE_MALLOC_FAILED_HOOK     0
#define configCHECK_FOR_STACK_OVERFLOW   0
#define configUSE_IDLE_HOOK              0
#define configUSE_TICK_HOOK              0

#define configUSE_TIMERS             1
#define configTIMER_TASK_PRIORITY    (configMAX_PRIORITIES - 1)
#define configTIMER_QUEUE_LENGTH     8
#define configTIMER_TASK_STACK_DEPTH configMINIMAL_STACK_SIZE

void host_assert_failed(const char *file, int line);
#define configASSERT(x)                                                                            \
    do {                                                                                           \
        if ((x) == 0) {                                                                            \
            host_assert_failed(__FILE__, __LINE__);                                                \
        }                                                                                          \
    } while (0)

#define INCLUDE_vTaskDelete                 1
#define INCLUDE_vTaskSuspend                1
#define INCLUDE_vTaskDelay                  1
#define INCLUDE_xTaskDelayUntil             1
#define INCLUDE_vTaskPrioritySet            1
#define INCLUDE_xTimerPendFunctionCall      1
#define INCLUDE_xTaskGetSchedulerState      1
#define INCLUDE_pcTaskGetName               1
#define INCLUDE_uxTaskGetStackHighWaterMark 1

#endif
