// buddy_sr.c - see buddy_sr.h. Derived from Arduino-ESP32 libraries/ESP_SR/src/esp32-hal-sr.c
// (SPDX: Unlicense OR CC0-1.0, Espressif Systems).
#include "sdkconfig.h"
#if CONFIG_IDF_TARGET_ESP32S3 && (CONFIG_MODEL_IN_FLASH || CONFIG_MODEL_IN_SDCARD)

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "freertos/task.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_mn_speech_commands.h"
#include "esp_process_sdkconfig.h"
#include "esp_afe_sr_models.h"
#include "esp_mn_models.h"
#include "esp_wn_iface.h"
#include "esp_wn_models.h"
#include "esp_afe_sr_iface.h"
#include "esp_mn_iface.h"
#include "model_path.h"
#include "flite_g2p.h"
#include "esp32-hal-log.h"
#include "buddy_sr.h"

#ifdef CONFIG_SR_MN_EN_NONE
#error "This core's ESP-SR build has no English MultiNet"
#endif

typedef enum { M_WAKE, M_COMMAND } bsr_mode_t;

static srmodel_list_t *s_models;
static const esp_afe_sr_iface_t *s_afe;
static esp_afe_sr_data_t *s_afe_data;
static const esp_mn_iface_t *s_mn;
static model_iface_data_t *s_mn_data;
static QueueHandle_t s_evq;
static bsr_config_t s_cfg;
static volatile bsr_mode_t s_mode = M_WAKE;
static volatile bool s_listen_req = false;
static volatile float s_vol_db = -100.0f;
static int s_feed_chunk = 0;

static void post(const bsr_event_t *e) {
  if (xQueueSend(s_evq, e, 0) != pdTRUE) log_w("bsr: event queue full");
}

static void enter_command(void) {
  s_afe->disable_wakenet(s_afe_data);
  s_mn->clean(s_mn_data);                   // fresh MultiNet state + window timer
  s_mode = M_COMMAND;
}

static void enter_wake(void) {
  s_afe->enable_wakenet(s_afe_data);
  s_mode = M_WAKE;
}

static void feed_task(void *arg) {
  int ch = s_afe->get_feed_channel_num(s_afe_data);
  int16_t *buf = heap_caps_malloc(s_feed_chunk * ch * sizeof(int16_t), MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
  if (!buf) esp_system_abort("bsr: no mem for feed buffer");
  for (;;) {
    int got = s_cfg.fill(s_cfg.fill_arg, buf, s_feed_chunk);
    if (got != s_feed_chunk) { vTaskDelay(10); continue; }
    if (ch > 1) {                             // spread mono into extra channels (zeros)
      for (int i = s_feed_chunk - 1; i >= 0; i--) {
        int16_t v = buf[i];
        for (int f = ch - 1; f > 0; f--) buf[i * ch + f] = 0;
        buf[i * ch] = v;
      }
    }
    s_afe->feed(s_afe_data, buf);
    vTaskDelay(1);                            // let the idle task run (task watchdog)
  }
}

static void detect_task(void *arg) {
  int afe_chunk = s_afe->get_fetch_chunksize(s_afe_data);
  int mn_chunk = s_mn->get_samp_chunksize(s_mn_data);
  if (afe_chunk != mn_chunk) log_e("bsr: chunk mismatch afe=%d mn=%d", afe_chunk, mn_chunk);
  for (;;) {
    afe_fetch_result_t *res = s_afe->fetch(s_afe_data);
    if (!res || res->ret_value == ESP_FAIL) { vTaskDelay(10); continue; }
    s_vol_db = res->data_volume;

    if (s_listen_req) { s_listen_req = false; if (s_mode == M_WAKE) enter_command(); }

    if (s_mode == M_WAKE) {
      if (res->wakeup_state == WAKENET_DETECTED || res->wakeup_state == WAKENET_CHANNEL_VERIFIED) {
        bsr_event_t e = {0};
        e.type = BSR_EVT_WAKE;
        e.wake_word_index = res->wake_word_index;
        e.wake_model_index = res->wakenet_model_index;
        e.volume_db = res->data_volume;
        enter_command();
        post(&e);
      }
      continue;
    }

    esp_mn_state_t st = s_mn->detect(s_mn_data, res->data);
    if (st == ESP_MN_STATE_DETECTING) continue;
    if (st == ESP_MN_STATE_TIMEOUT) {
      bsr_event_t e = {0};
      e.type = BSR_EVT_TIMEOUT;
      e.volume_db = res->data_volume;
      enter_wake();
      post(&e);
      continue;
    }
    if (st == ESP_MN_STATE_DETECTED) {
      esp_mn_results_t *r = s_mn->get_results(s_mn_data);
      for (int i = 0; i < r->num; i++)
        log_d("bsr: top%d cmd %d phrase %d prob %.3f", i + 1, r->command_id[i], r->phrase_id[i], r->prob[i]);
      bsr_event_t e = {0};
      e.type = BSR_EVT_COMMAND;
      e.command_id = r->num > 0 ? r->command_id[0] : -1;
      e.phrase_id = r->num > 0 ? r->phrase_id[0] : -1;
      e.prob = r->num > 0 ? r->prob[0] : 0.0f;
      e.volume_db = res->data_volume;
      strncpy(e.text, r->string, sizeof(e.text) - 1);
      enter_wake();
      post(&e);
    }
  }
}

esp_err_t bsr_start(const bsr_config_t *cfg, char *wake_name, size_t wake_name_len, char *wake_words, size_t wake_words_len) {
  if (s_afe_data) return ESP_ERR_INVALID_STATE;
  s_cfg = *cfg;
  if (s_cfg.listen_ms <= 0) s_cfg.listen_ms = 5000;

  s_models = esp_srmodel_init("model");
  if (!s_models || s_models->num == 0) {
    log_e("bsr: no speech models found in the 'model' partition. Did srmodels.bin get flashed at 0xC10000?");
    return ESP_ERR_NOT_FOUND;
  }

  afe_config_t *ac = afe_config_init("M", s_models, AFE_TYPE_SR, AFE_MODE_LOW_COST);
  if (!ac || !ac->wakenet_model_name) { log_e("bsr: no WakeNet model in srmodels.bin"); return ESP_ERR_NOT_FOUND; }
  ac->memory_alloc_mode = AFE_MEMORY_ALLOC_MORE_PSRAM;   // keep internal RAM for the frame buffer
  if (wake_name && wake_name_len) { strncpy(wake_name, ac->wakenet_model_name, wake_name_len - 1); wake_name[wake_name_len - 1] = 0; }
  if (wake_words && wake_words_len) {
    char *w = esp_srmodel_get_wake_words(s_models, ac->wakenet_model_name);
    strncpy(wake_words, w ? w : "?", wake_words_len - 1); wake_words[wake_words_len - 1] = 0;
  }
  s_afe = esp_afe_handle_from_config(ac);
  s_afe_data = s_afe->create_from_config(ac);
  afe_config_free(ac);
  if (!s_afe_data) { log_e("bsr: AFE create failed (out of memory? PSRAM enabled?)"); return ESP_ERR_NO_MEM; }
  if (s_cfg.wake_threshold > 0) s_afe->set_wakenet_threshold(s_afe_data, 1, s_cfg.wake_threshold);

  char *mn_name = esp_srmodel_filter(s_models, ESP_MN_PREFIX, ESP_MN_ENGLISH);
  if (!mn_name) { log_e("bsr: no English MultiNet model in srmodels.bin"); return ESP_ERR_NOT_FOUND; }
  s_mn = esp_mn_handle_from_name(mn_name);
  s_mn_data = s_mn->create(mn_name, s_cfg.listen_ms);
  if (!s_mn_data) { log_e("bsr: MultiNet create failed"); return ESP_ERR_NO_MEM; }
  if (s_cfg.cmd_threshold > 0) s_mn->set_det_threshold(s_mn_data, s_cfg.cmd_threshold);

  esp_mn_commands_alloc(s_mn, s_mn_data);
  for (size_t i = 0; i < s_cfg.n_cmds; i++) {
    char *ph = flite_g2p(s_cfg.cmds[i].phrase, 1);
    if (!ph) { log_e("bsr: no phonemes for '%s'", s_cfg.cmds[i].phrase); continue; }
    esp_mn_commands_phoneme_add(s_cfg.cmds[i].command_id, s_cfg.cmds[i].phrase, ph);
    free(ph);
  }
  esp_mn_error_t *err = esp_mn_commands_update();
  if (err) for (int i = 0; i < err->num; i++) log_e("bsr: rejected command '%s' (id %d)", err->phrases[i]->string, err->phrases[i]->command_id);

  s_feed_chunk = s_afe->get_feed_chunksize(s_afe_data);
  s_evq = xQueueCreate(8, sizeof(bsr_event_t));
  if (!s_evq) return ESP_ERR_NO_MEM;
  s_mode = M_WAKE;
  if (xTaskCreatePinnedToCore(feed_task, "bsr_feed", 4096, NULL, 6, NULL, s_cfg.feed_core) != pdPASS) return ESP_FAIL;
  if (xTaskCreatePinnedToCore(detect_task, "bsr_detect", 8192, NULL, 5, NULL, s_cfg.detect_core) != pdPASS) return ESP_FAIL;
  return ESP_OK;
}

bool bsr_get_event(bsr_event_t *e, uint32_t wait_ticks) { return s_evq && xQueueReceive(s_evq, e, wait_ticks) == pdTRUE; }
void bsr_listen_now(void) { s_listen_req = true; }
float bsr_volume_db(void) { return s_vol_db; }
int bsr_feed_chunk(void) { return s_feed_chunk; }

#endif
