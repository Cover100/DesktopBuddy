// buddy_sr.h - small speech-recognition wrapper for Desktop Buddy (ESP-SR 2.6.x, Arduino-ESP32 core 4.0.0)
// Forked from the core's libraries/ESP_SR/src/esp32-hal-sr.c so we get:
//   - the MultiNet top-1 probability and recognised string with each command,
//   - wake word index / model name / input level with each wake,
//   - our own audio feed callback (INMP441 32-bit -> 16-bit conversion lives in the sketch),
//   - a configurable listening window and thresholds,
//   - automatic WAKE -> COMMAND -> back-to-WAKE switching inside the detect task (thread-safe).
#pragma once
#include <stdint.h>
#include <stddef.h>
#include <stdbool.h>
#include "esp_err.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef enum { BSR_EVT_WAKE, BSR_EVT_COMMAND, BSR_EVT_TIMEOUT } bsr_evt_type_t;

typedef struct {
  bsr_evt_type_t type;
  int command_id;        // COMMAND: your command id
  int phrase_id;         // COMMAND: MultiNet phrase id
  float prob;            // COMMAND: MultiNet top-1 probability (0..1)
  int wake_word_index;   // WAKE: word index inside the model (from 1)
  int wake_model_index;  // WAKE: which wakenet fired (from 1)
  float volume_db;       // AFE input level (dBFS) at the time of the event
  char text[48];         // COMMAND: recognised phrase as MultiNet reports it
} bsr_event_t;

typedef struct {
  int command_id;
  const char *phrase;    // plain English, lower case, e.g. "go to sleep"
} bsr_cmd_t;

// Fill exactly 'samples' mono int16 samples at 16 kHz. Return samples written, <= 0 on error.
typedef int (*bsr_fill_cb_t)(void *arg, int16_t *out, int samples);

typedef struct {
  bsr_fill_cb_t fill;
  void *fill_arg;
  const bsr_cmd_t *cmds;
  size_t n_cmds;
  int listen_ms;         // MultiNet command window after the wake word (ms)
  float wake_threshold;  // 0 = model default, else 0.4 .. 0.9999 (higher = fewer false wakes)
  float cmd_threshold;   // 0 = model default, else 0..1
  int feed_core;         // core for the audio feed task
  int detect_core;       // core for the AFE fetch + WakeNet/MultiNet task
} bsr_config_t;

// Loads models from the "model" partition, builds AFE + MultiNet, adds commands, starts tasks.
// wake_name / wake_words receive the model name ("wn9_hiesp") and its phrase(s) ("Hi,ESP").
esp_err_t bsr_start(const bsr_config_t *cfg, char *wake_name, size_t wake_name_len, char *wake_words, size_t wake_words_len);
bool bsr_get_event(bsr_event_t *e, uint32_t wait_ticks);  // non-blocking with wait_ticks = 0
void bsr_listen_now(void);                                // open a command window without the wake word
float bsr_volume_db(void);                                 // latest AFE input level, dBFS
int bsr_feed_chunk(void);                                  // samples per fill call (valid after start)

#ifdef __cplusplus
}
#endif
