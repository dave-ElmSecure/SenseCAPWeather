#pragma once

#include "esp_err.h"
#include "format/i18n.h"

// Persists the UI language in the "nvs" flash partition (see
// ../../partitions.csv). The Indicator has no language setting of its
// own: the language is the paired iPhone's, which the iOS app sends with
// the SenseCAP credentials during BLE pairing (net/provisioning.c). It's
// stored as its tag ("fr", "pt-BR", …; see i18n_lang_tag()) rather than as
// the i18n_lang_t number, so a reordered enum can't change a saved
// device's language. Pure persistence layer: format/i18n.h's
// i18n_set_language() is what applies it.

// Loads the saved language, falling back to I18N_EN (English, the
// language every device used before translations existed) when nothing
// has been saved yet or the saved tag isn't recognized.
// out: pointer to a caller-owned i18n_lang_t to fill in; must not be NULL.
// Returns: ESP_OK always (a read failure is treated as "not saved yet").
esp_err_t language_store_load(i18n_lang_t *out);

// Persists the given language, overwriting anything previously saved.
// lang: any i18n_lang_t below I18N_LANG_COUNT.
// Returns: ESP_OK on success, or an esp_err_t (e.g. ESP_ERR_NVS_* on an
// NVS open/write/commit failure) on failure.
esp_err_t language_store_save(i18n_lang_t lang);
