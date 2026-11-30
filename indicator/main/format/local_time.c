#include "local_time.h"

// The currently-cached UTC offset, in seconds east of UTC (negative for
// west) — see local_time_set_utc_offset_seconds()'s doc comment. 0 (UTC)
// until that function is ever called.
static long s_utc_offset_seconds = 0;

// See local_time.h for this function's full argument/return-value
// contract.
void local_time_set_utc_offset_seconds(long offset_seconds)
{
    s_utc_offset_seconds = offset_seconds;
}

// See local_time.h for this function's full argument/return-value
// contract.
time_t local_time_now(void)
{
    return time(NULL) + (time_t)s_utc_offset_seconds;
}

// See local_time.h for this function's full contract.
long local_time_utc_offset_seconds(void)
{
    return s_utc_offset_seconds;
}
