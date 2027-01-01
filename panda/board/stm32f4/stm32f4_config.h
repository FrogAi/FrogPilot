#include "stm32f4xx.h"
#include "stm32f4xx_hal_gpio_ex.h"
#define MCU_IDCODE 0x463U

#define CORE_FREQ 96U // in MHz
#define APB1_FREQ (CORE_FREQ/2U)
#define APB1_TIMER_FREQ (APB1_FREQ*2U)  // APB1 is multiplied by 2 for the timer peripherals
#define APB2_FREQ (CORE_FREQ/2U)
#define APB2_TIMER_FREQ (APB2_FREQ*2U)  // APB2 is multiplied by 2 for the timer peripherals

#define BOOTLOADER_ADDRESS 0x1FFF0004U

// Around (1Mbps / 8 bits/byte / 12 bytes per message)
#define CAN_INTERRUPT_RATE 12000U

#define MAX_LED_FADE 8192U

#define NUM_INTERRUPTS 102U                // There are 102 external interrupt sources (see stm32f413.h)

#define TICK_TIMER_IRQ TIM1_BRK_TIM9_IRQn
#define TICK_TIMER TIM9

#define MICROSECOND_TIMER TIM2

#define INTERRUPT_TIMER_IRQ TIM6_DAC_IRQn
#define INTERRUPT_TIMER TIM6

#define PROVISION_CHUNK_ADDRESS 0x1FFF79E0U
#define DEVICE_SERIAL_NUMBER_ADDRESS 0x1FFF79C0U

#include "board/can.h"
#include "board/comms_definitions.h"

#ifndef BOOTSTUB
  #include "board/main_definitions.h"
#else
  #include "board/bootstub_declarations.h"
#endif

#include "board/libc.h"
#include "board/sys/critical.h"
#include "board/sys/faults.h"
#include "board/utils.h"

#include "board/drivers/registers.h"
#include "board/drivers/interrupts.h"
#include "board/drivers/gpio.h"
#include "board/stm32f4/peripherals.h"
#include "board/stm32f4/interrupt_handlers.h"
#include "board/drivers/timers.h"
#include "board/stm32f4/board.h"
#include "board/stm32f4/clock.h"

#if !defined(BOOTSTUB)
  #include "board/drivers/debug.h"
#endif

#ifdef BOOTSTUB
  #include "board/stm32f4/llflash.h"
#else
  #include "board/stm32f4/llbxcan.h"
#endif

#include "board/stm32f4/llusb.h"

// unused
uint16_t sound_output_level = 0U;
uint16_t spi_error_count = 0U;
void adc_check(uint32_t expected_avdd_mV) { UNUSED(expected_avdd_mV); }
void can_tx_comms_resume_spi(void) {}
void check_option_bytes(void) {}
void clock_check(void) {}
void clock_check_init(void) {}
float dts_get_temperature(void) { return 0.0f; }
void dts_init(void) {}
void enter_stop_mode(void) {}
void mpu_check(void) {}
void mpu_init(void) {}
void self_test_init(void) {}
void self_test_tick(void) {}
void sound_tick(void) {}
void spi_init(void) {}

// the F4 has no MPU regions set up, interrupts still stay off while the safety state is written
void mpu_safety_open(void) { ENTER_CRITICAL(); }
void mpu_safety_close(void) { EXIT_CRITICAL(); }

void early_gpio_float(void) {
  RCC->AHB1ENR = RCC_AHB1ENR_GPIOAEN | RCC_AHB1ENR_GPIOBEN | RCC_AHB1ENR_GPIOCEN;

  GPIOB->MODER = 0; GPIOC->MODER = 0;
  GPIOA->ODR = 0; GPIOB->ODR = 0; GPIOC->ODR = 0;
  GPIOA->PUPDR = 0; GPIOB->PUPDR = 0; GPIOC->PUPDR = 0;
}
