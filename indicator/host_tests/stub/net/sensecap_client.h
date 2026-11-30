#pragma once
#include <time.h>
// Host stand-in for main/net/sensecap_client.h: only the history-point
// type the format/ modules use, without ESP-IDF's headers.
typedef struct {
    // Unix seconds (UTC) the point was recorded at.
    time_t time;
    // The value, in SenseCAP's native unit.
    double value;
} sensecap_history_point_t;
