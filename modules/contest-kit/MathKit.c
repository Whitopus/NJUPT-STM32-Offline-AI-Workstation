#include "MathKit.h"

/* 0..90 度 Q14 正弦表 (round(sin(deg) * 16384)) */
static const int16_t mk_sin_q14[91] = {
        0,   286,   572,   857,  1143,  1428,  1713,  1997,  2280,  2563,
     2845,  3126,  3406,  3686,  3964,  4240,  4516,  4790,  5063,  5334,
     5604,  5872,  6138,  6402,  6664,  6924,  7182,  7438,  7692,  7943,
     8192,  8438,  8682,  8923,  9162,  9397,  9630,  9860, 10087, 10311,
    10531, 10749, 10963, 11174, 11381, 11585, 11786, 11982, 12176, 12365,
    12551, 12733, 12911, 13085, 13255, 13421, 13583, 13741, 13894, 14044,
    14189, 14330, 14466, 14598, 14726, 14849, 14968, 15082, 15191, 15296,
    15396, 15491, 15582, 15668, 15749, 15826, 15897, 15964, 16026, 16083,
    16135, 16182, 16225, 16262, 16294, 16322, 16344, 16362, 16374, 16382,
    16384
};

static int32_t mk_div_round_i64(int64_t num, int64_t den)
{
    int64_t abs_n;
    int64_t abs_d;
    int64_t q;
    uint8_t neg;

    if (den == 0) return 0;
    neg = ((num < 0 && den > 0) || (num > 0 && den < 0)) ? 1U : 0U;
    abs_n = (num < 0) ? -num : num;
    abs_d = (den < 0) ? -den : den;
    q = (abs_n + abs_d / 2) / abs_d;
    return neg ? (int32_t)(-q) : (int32_t)q;
}

static void mk_sort_i32(int32_t *arr, uint8_t len)
{
    uint8_t i;
    uint8_t j;
    int32_t key;
    for (i = 1U; i < len; i++)
    {
        key = arr[i];
        j = i;
        while (j > 0U && arr[j - 1U] > key)
        {
            arr[j] = arr[j - 1U];
            j--;
        }
        arr[j] = key;
    }
}

/* ---- 1. 基础定点算术与无浮点显示 ---- */

int32_t MathKit_Clamp(int32_t v, int32_t lo, int32_t hi)
{
    if (lo > hi)
    {
        int32_t t = lo;
        lo = hi;
        hi = t;
    }
    if (v < lo) return lo;
    if (v > hi) return hi;
    return v;
}

uint32_t MathKit_AbsDiff(int32_t a, int32_t b)
{
    int64_t d = (int64_t)a - (int64_t)b;
    return (d < 0) ? (uint32_t)(-d) : (uint32_t)d;
}

int32_t MathKit_RoundDiv(int32_t val, int32_t div)
{
    return mk_div_round_i64((int64_t)val, (int64_t)div);
}

int32_t MathKit_MulDivRound(int32_t val, int32_t num, int32_t den)
{
    return mk_div_round_i64((int64_t)val * (int64_t)num, (int64_t)den);
}

int32_t MathKit_MapLinear(int32_t x, int32_t in_min, int32_t in_max, int32_t out_min, int32_t out_max)
{
    int64_t num;
    int64_t den;
    if (in_min == in_max) return out_min;
    if (in_min < in_max)
    {
        if (x <= in_min) return out_min;
        if (x >= in_max) return out_max;
    }
    else
    {
        if (x >= in_min) return out_min;
        if (x <= in_max) return out_max;
    }
    num = ((int64_t)x - (int64_t)in_min) * ((int64_t)out_max - (int64_t)out_min);
    den = (int64_t)in_max - (int64_t)in_min;
    return (int32_t)((int64_t)out_min + (int64_t)mk_div_round_i64(num, den));
}

void MathKit_SplitFixed(int32_t val_scaled, uint16_t scale, uint8_t *out_neg, uint32_t *out_int, uint32_t *out_frac)
{
    uint32_t abs_v;
    uint8_t neg = 0U;
    if (scale == 0U) scale = 1U;
    if (val_scaled < 0)
    {
        neg = 1U;
        abs_v = (uint32_t)(-(int64_t)val_scaled);
    }
    else
    {
        abs_v = (uint32_t)val_scaled;
    }
    if (out_neg != 0) *out_neg = neg;
    if (out_int != 0) *out_int = abs_v / (uint32_t)scale;
    if (out_frac != 0) *out_frac = abs_v % (uint32_t)scale;
}

uint32_t MathKit_Gcd(uint32_t a, uint32_t b)
{
    uint32_t t;
    while (b != 0U)
    {
        t = a % b;
        a = b;
        b = t;
    }
    return a;
}

uint32_t MathKit_Lcm(uint32_t a, uint32_t b)
{
    uint32_t g;
    uint64_t prod;
    if (a == 0U || b == 0U) return 0U;
    g = MathKit_Gcd(a, b);
    prod = (uint64_t)(a / g) * (uint64_t)b;
    return (prod > 0xFFFFFFFFULL) ? 0xFFFFFFFFU : (uint32_t)prod;
}

/* ---- 2. 数字滤波全家桶 ---- */

void MathKit_EmaInit(MathKitEma *f, uint16_t alpha_permille_1_to_1000)
{
    if (f == 0) return;
    if (alpha_permille_1_to_1000 < 1U) alpha_permille_1_to_1000 = 1U;
    if (alpha_permille_1_to_1000 > 1000U) alpha_permille_1_to_1000 = 1000U;
    f->alpha_pm = alpha_permille_1_to_1000;
    f->state_q10 = 0;
    f->inited = 0U;
}

void MathKit_EmaReset(MathKitEma *f)
{
    if (f == 0) return;
    f->state_q10 = 0;
    f->inited = 0U;
}

int32_t MathKit_EmaUpdate(MathKitEma *f, int32_t sample)
{
    int64_t target_q10;
    int64_t diff_q10;
    if (f == 0) return sample;
    target_q10 = (int64_t)sample * 1024;
    if (!f->inited)
    {
        f->state_q10 = target_q10;
        f->inited = 1U;
        return sample;
    }
    diff_q10 = target_q10 - f->state_q10;
    f->state_q10 += (diff_q10 * (int64_t)f->alpha_pm + ((diff_q10 >= 0) ? 500 : -500)) / 1000;
    return (int32_t)((f->state_q10 + ((f->state_q10 >= 0) ? 512 : -512)) / 1024);
}

void MathKit_KalmanInit(MathKitKalman1D *kf, uint32_t q_milli, uint32_t r_milli)
{
    if (kf == 0) return;
    if (q_milli < 1U) q_milli = 1U;
    if (r_milli < 1U) r_milli = 1U;
    kf->q_q10 = q_milli;
    kf->r_q10 = r_milli;
    kf->x_q10 = 0;
    kf->p_q10 = 1024U;
    kf->inited = 0U;
}

void MathKit_KalmanReset(MathKitKalman1D *kf)
{
    if (kf == 0) return;
    kf->x_q10 = 0;
    kf->p_q10 = 1024U;
    kf->inited = 0U;
}

int32_t MathKit_KalmanUpdate(MathKitKalman1D *kf, int32_t sample)
{
    uint64_t p_pred;
    uint64_t denom;
    uint32_t k_q10;
    int64_t meas_q10;
    int64_t innov;

    if (kf == 0) return sample;
    meas_q10 = (int64_t)sample * 1024;
    if (!kf->inited)
    {
        kf->x_q10 = meas_q10;
        kf->p_q10 = 1024U;
        kf->inited = 1U;
        return sample;
    }

    p_pred = (uint64_t)kf->p_q10 + (uint64_t)kf->q_q10;
    denom = p_pred + (uint64_t)kf->r_q10;
    if (denom == 0ULL) denom = 1ULL;
    k_q10 = (uint32_t)((p_pred * 1024ULL + (denom / 2ULL)) / denom);
    if (k_q10 > 1024U) k_q10 = 1024U;

    innov = meas_q10 - kf->x_q10;
    kf->x_q10 += (innov * (int64_t)k_q10 + ((innov >= 0) ? 512 : -512)) / 1024;
    kf->p_q10 = (uint32_t)(((uint64_t)(1024U - k_q10) * p_pred + 512ULL) / 1024ULL);
    if (kf->p_q10 < 1U) kf->p_q10 = 1U;

    return (int32_t)((kf->x_q10 + ((kf->x_q10 >= 0) ? 512 : -512)) / 1024);
}

int32_t MathKit_Median3(int32_t a, int32_t b, int32_t c)
{
    if (a > b) { int32_t t = a; a = b; b = t; }
    if (b > c) { int32_t t = b; b = c; c = t; }
    if (a > b) { int32_t t = a; a = b; b = t; }
    return b;
}

int32_t MathKit_Median5(const int32_t v[5])
{
    int32_t tmp[5];
    uint8_t i;
    if (v == 0) return 0;
    for (i = 0U; i < 5U; i++) tmp[i] = v[i];
    mk_sort_i32(tmp, 5U);
    return tmp[2];
}

int32_t MathKit_TrimMean(const int32_t *buf, uint8_t len)
{
    int32_t tmp[MATHKIT_WIN_MAX];
    int64_t sum = 0;
    uint8_t i;
    uint8_t n;
    if (buf == 0 || len == 0U) return 0;
    n = (len > MATHKIT_WIN_MAX) ? (uint8_t)MATHKIT_WIN_MAX : len;
    for (i = 0U; i < n; i++) tmp[i] = buf[i];
    if (n < 3U)
    {
        for (i = 0U; i < n; i++) sum += (int64_t)tmp[i];
        return mk_div_round_i64(sum, (int64_t)n);
    }
    mk_sort_i32(tmp, n);
    for (i = 1U; i < (uint8_t)(n - 1U); i++) sum += (int64_t)tmp[i];
    return mk_div_round_i64(sum, (int64_t)(n - 2U));
}

void MathKit_WinInit(MathKitWin *w, uint8_t size_2_to_16)
{
    uint8_t i;
    if (w == 0) return;
    if (size_2_to_16 < 2U) size_2_to_16 = 2U;
    if (size_2_to_16 > MATHKIT_WIN_MAX) size_2_to_16 = (uint8_t)MATHKIT_WIN_MAX;
    w->size = size_2_to_16;
    w->idx = 0U;
    w->count = 0U;
    w->sum = 0;
    for (i = 0U; i < MATHKIT_WIN_MAX; i++) w->buf[i] = 0;
}

void MathKit_WinReset(MathKitWin *w)
{
    uint8_t i;
    if (w == 0) return;
    w->idx = 0U;
    w->count = 0U;
    w->sum = 0;
    for (i = 0U; i < MATHKIT_WIN_MAX; i++) w->buf[i] = 0;
}

static void mk_win_push(MathKitWin *w, int32_t sample)
{
    if (w->size < 2U || w->size > MATHKIT_WIN_MAX) w->size = 4U;
    if (w->count >= w->size)
    {
        w->sum -= (int64_t)w->buf[w->idx];
    }
    else
    {
        w->count++;
    }
    w->buf[w->idx] = sample;
    w->sum += (int64_t)sample;
    w->idx = (uint8_t)((w->idx + 1U) % w->size);
}

int32_t MathKit_WinPushAvg(MathKitWin *w, int32_t sample)
{
    if (w == 0) return sample;
    mk_win_push(w, sample);
    return mk_div_round_i64(w->sum, (int64_t)w->count);
}

int32_t MathKit_WinPushTrimAvg(MathKitWin *w, int32_t sample)
{
    if (w == 0) return sample;
    mk_win_push(w, sample);
    return MathKit_TrimMean(w->buf, w->count);
}

int32_t MathKit_WinPushMedian(MathKitWin *w, int32_t sample)
{
    int32_t tmp[MATHKIT_WIN_MAX];
    uint8_t i;
    if (w == 0) return sample;
    mk_win_push(w, sample);
    for (i = 0U; i < w->count; i++) tmp[i] = w->buf[i];
    mk_sort_i32(tmp, w->count);
    return tmp[w->count / 2U];
}

void MathKit_SpikeInit(MathKitSpikeGuard *g, int32_t max_delta, uint8_t confirm_cnt)
{
    if (g == 0) return;
    g->max_delta = (max_delta < 0) ? -max_delta : max_delta;
    g->confirm_limit = (confirm_cnt == 0U) ? 1U : confirm_cnt;
    g->last_good = 0;
    g->bad_cnt = 0U;
    g->inited = 0U;
}

void MathKit_SpikeReset(MathKitSpikeGuard *g)
{
    if (g == 0) return;
    g->last_good = 0;
    g->bad_cnt = 0U;
    g->inited = 0U;
}

int32_t MathKit_SpikeUpdate(MathKitSpikeGuard *g, int32_t sample)
{
    uint32_t diff;
    if (g == 0) return sample;
    if (!g->inited)
    {
        g->last_good = sample;
        g->bad_cnt = 0U;
        g->inited = 1U;
        return sample;
    }
    diff = MathKit_AbsDiff(sample, g->last_good);
    if (diff <= (uint32_t)g->max_delta)
    {
        g->last_good = sample;
        g->bad_cnt = 0U;
        return sample;
    }
    g->bad_cnt++;
    if (g->bad_cnt >= g->confirm_limit)
    {
        g->last_good = sample;
        g->bad_cnt = 0U;
        return sample;
    }
    return g->last_good;
}

void MathKit_HystInit(MathKitHyst *h, int32_t low_th, int32_t high_th, uint8_t init_state)
{
    if (h == 0) return;
    if (low_th > high_th)
    {
        int32_t t = low_th;
        low_th = high_th;
        high_th = t;
    }
    h->low_th = low_th;
    h->high_th = high_th;
    h->state = init_state ? 1U : 0U;
}

uint8_t MathKit_HystUpdate(MathKitHyst *h, int32_t val)
{
    if (h == 0) return 0U;
    if (h->state != 0U)
    {
        if (val <= h->low_th) h->state = 0U;
    }
    else
    {
        if (val >= h->high_th) h->state = 1U;
    }
    return h->state;
}

int32_t MathKit_RateLimit(int32_t cur, int32_t target, int32_t max_step)
{
    int64_t diff;
    if (max_step <= 0) return cur;
    diff = (int64_t)target - (int64_t)cur;
    if (diff > (int64_t)max_step) return cur + max_step;
    if (diff < -(int64_t)max_step) return cur - max_step;
    return target;
}

/* ---- 3. 整数开方、信号统计、有效值与单频谱分析 ---- */

uint32_t MathKit_Isqrt32(uint32_t x)
{
    uint32_t res = 0U;
    uint32_t bit = (uint32_t)1U << 30;
    while (bit > x) bit >>= 2;
    while (bit != 0U)
    {
        if (x >= res + bit)
        {
            x -= res + bit;
            res = (res >> 1) + bit;
        }
        else
        {
            res >>= 1;
        }
        bit >>= 2;
    }
    return res;
}

uint32_t MathKit_Isqrt64(uint64_t x)
{
    uint64_t res = 0U;
    uint64_t bit = ((uint64_t)1U) << 62;
    while (bit > x) bit >>= 2;
    while (bit != 0U)
    {
        if (x >= res + bit)
        {
            x -= res + bit;
            res = (res >> 1) + bit;
        }
        else
        {
            res >>= 1;
        }
        bit >>= 2;
    }
    return (uint32_t)res;
}

void MathKit_StatsU16(const uint16_t *buf, uint16_t len, uint16_t *out_min, uint16_t *out_max, uint16_t *out_mean)
{
    uint16_t i;
    uint16_t mn;
    uint16_t mx;
    uint64_t sum = 0U;
    if (buf == 0 || len == 0U)
    {
        if (out_min != 0) *out_min = 0U;
        if (out_max != 0) *out_max = 0U;
        if (out_mean != 0) *out_mean = 0U;
        return;
    }
    mn = buf[0];
    mx = buf[0];
    for (i = 0U; i < len; i++)
    {
        uint16_t v = buf[i];
        if (v < mn) mn = v;
        if (v > mx) mx = v;
        sum += (uint64_t)v;
    }
    if (out_min != 0) *out_min = mn;
    if (out_max != 0) *out_max = mx;
    if (out_mean != 0) *out_mean = (uint16_t)((sum + (uint64_t)(len / 2U)) / (uint64_t)len);
}

uint16_t MathKit_FindPeakIdxU16(const uint16_t *buf, uint16_t len, uint16_t *out_peak)
{
    uint16_t i;
    uint16_t best_i = 0U;
    uint16_t best_v;
    if (buf == 0 || len == 0U)
    {
        if (out_peak != 0) *out_peak = 0U;
        return 0U;
    }
    best_v = buf[0];
    for (i = 1U; i < len; i++)
    {
        if (buf[i] > best_v)
        {
            best_v = buf[i];
            best_i = i;
        }
    }
    if (out_peak != 0) *out_peak = best_v;
    return best_i;
}

uint16_t MathKit_CalcRmsU16(const uint16_t *buf, uint16_t len)
{
    uint16_t i;
    uint64_t sum_sq = 0U;
    uint64_t mean_sq;
    if (buf == 0 || len == 0U) return 0U;
    for (i = 0U; i < len; i++)
    {
        uint64_t v = (uint64_t)buf[i];
        sum_sq += v * v;
    }
    mean_sq = (sum_sq + (uint64_t)(len / 2U)) / (uint64_t)len;
    return (uint16_t)MathKit_Isqrt64(mean_sq);
}

uint16_t MathKit_CalcAcRmsU16(const uint16_t *buf, uint16_t len, uint16_t *out_mean)
{
    uint16_t i;
    uint16_t mean_v = 0U;
    uint64_t sum_sq = 0U;
    uint64_t mean_sq;
    if (buf == 0 || len == 0U)
    {
        if (out_mean != 0) *out_mean = 0U;
        return 0U;
    }
    MathKit_StatsU16(buf, len, 0, 0, &mean_v);
    if (out_mean != 0) *out_mean = mean_v;
    for (i = 0U; i < len; i++)
    {
        int64_t d = (int64_t)buf[i] - (int64_t)mean_v;
        sum_sq += (uint64_t)(d * d);
    }
    mean_sq = (sum_sq + (uint64_t)(len / 2U)) / (uint64_t)len;
    return (uint16_t)MathKit_Isqrt64(mean_sq);
}

uint16_t MathKit_DftMagU16(const uint16_t *buf, uint16_t len, uint32_t target_hz, uint32_t sample_hz)
{
    uint16_t i;
    uint16_t mean_v = 0U;
    int64_t acc_re = 0;
    int64_t acc_im = 0;
    uint64_t mag_q14;
    if (buf == 0 || len == 0U || sample_hz == 0U) return 0U;
    MathKit_StatsU16(buf, len, 0, 0, &mean_v);
    for (i = 0U; i < len; i++)
    {
        int32_t x = (int32_t)buf[i] - (int32_t)mean_v;
        uint32_t angle_x10 = (uint32_t)((((uint64_t)i * (uint64_t)target_hz * 3600U) / (uint64_t)sample_hz) % 3600U);
        int32_t c = (int32_t)MathKit_CosDeciDegQ14((int32_t)angle_x10);
        int32_t s = (int32_t)MathKit_SinDeciDegQ14((int32_t)angle_x10);
        acc_re += (int64_t)x * (int64_t)c;
        acc_im -= (int64_t)x * (int64_t)s;
    }
    acc_re = (acc_re * 2) / (int64_t)len;
    acc_im = (acc_im * 2) / (int64_t)len;
    mag_q14 = (uint64_t)MathKit_Isqrt64((uint64_t)(acc_re * acc_re + acc_im * acc_im));
    return (uint16_t)((mag_q14 + 8192U) >> 14);
}

/* ---- 4. 工业级纯定点 PID 闭环控制 ---- */

void MathKit_PidInit(MathKitPid *pid, int32_t kp_milli, int32_t ki_milli, int32_t kd_milli,
                     int32_t out_min, int32_t out_max)
{
    if (pid == 0) return;
    if (out_min > out_max)
    {
        int32_t t = out_min;
        out_min = out_max;
        out_max = t;
    }
    pid->kp_milli = kp_milli;
    pid->ki_milli = ki_milli;
    pid->kd_milli = kd_milli;
    pid->out_min = out_min;
    pid->out_max = out_max;
    pid->integ_min = out_min;
    pid->integ_max = out_max;
    pid->deadband = 0;
    pid->integ_acc = 0;
    pid->prev_meas = 0;
    pid->prev_err = 0;
    pid->prev2_err = 0;
    pid->inited = 0U;
}

void MathKit_PidSetDeadband(MathKitPid *pid, int32_t deadband)
{
    if (pid == 0) return;
    pid->deadband = (deadband < 0) ? -deadband : deadband;
}

void MathKit_PidSetIntegralLimit(MathKitPid *pid, int32_t integ_min, int32_t integ_max)
{
    if (pid == 0) return;
    if (integ_min > integ_max)
    {
        int32_t t = integ_min;
        integ_min = integ_max;
        integ_max = t;
    }
    pid->integ_min = integ_min;
    pid->integ_max = integ_max;
}

void MathKit_PidReset(MathKitPid *pid)
{
    if (pid == 0) return;
    pid->integ_acc = 0;
    pid->prev_meas = 0;
    pid->prev_err = 0;
    pid->prev2_err = 0;
    pid->inited = 0U;
}

int32_t MathKit_PidUpdate(MathKitPid *pid, int32_t setpoint, int32_t measured, uint16_t dt_ms)
{
    int32_t err;
    int64_t p_term;
    int64_t d_term = 0;
    int64_t i_term;
    int64_t i_step;
    int64_t out_raw;
    int32_t out_clamped;
    int64_t acc_min;
    int64_t acc_max;

    if (pid == 0) return 0;
    if (dt_ms == 0U) dt_ms = 1U;

    err = setpoint - measured;
    if (pid->deadband > 0 && MathKit_AbsDiff(setpoint, measured) <= (uint32_t)pid->deadband)
    {
        err = 0;
    }

    p_term = (int64_t)pid->kp_milli * ((int64_t)setpoint - (int64_t)measured);
    if (err == 0) p_term = 0;
    if (pid->inited)
    {
        d_term = ((int64_t)pid->kd_milli * ((int64_t)pid->prev_meas - (int64_t)measured) * 1000) / (int64_t)dt_ms;
    }
    else
    {
        pid->inited = 1U;
    }
    pid->prev_meas = measured;
    pid->prev2_err = pid->prev_err;
    pid->prev_err = err;

    i_term = pid->integ_acc / 1000;
    {
        int64_t sum = p_term + i_term + d_term;
        out_raw = (sum >= 0) ? ((sum + 500) / 1000) : ((sum - 500) / 1000);
    }
    if (out_raw < (int64_t)pid->out_min) out_clamped = pid->out_min;
    else if (out_raw > (int64_t)pid->out_max) out_clamped = pid->out_max;
    else out_clamped = (int32_t)out_raw;

    /* 条件积分抗饱和：输出打满且误差同向时暂停积分累加 */
    if (!((out_raw > (int64_t)pid->out_max && err > 0) || (out_raw < (int64_t)pid->out_min && err < 0)))
    {
        int64_t sum;
        i_step = (int64_t)pid->ki_milli * (int64_t)err * (int64_t)dt_ms;
        pid->integ_acc += i_step;
        acc_min = (int64_t)pid->integ_min * 1000000;
        acc_max = (int64_t)pid->integ_max * 1000000;
        if (pid->integ_acc < acc_min) pid->integ_acc = acc_min;
        if (pid->integ_acc > acc_max) pid->integ_acc = acc_max;
        i_term = pid->integ_acc / 1000;
        sum = p_term + i_term + d_term;
        out_raw = (sum >= 0) ? ((sum + 500) / 1000) : ((sum - 500) / 1000);
        if (out_raw < (int64_t)pid->out_min) out_clamped = pid->out_min;
        else if (out_raw > (int64_t)pid->out_max) out_clamped = pid->out_max;
        else out_clamped = (int32_t)out_raw;
    }

    return out_clamped;
}

int32_t MathKit_PidUpdateDelta(MathKitPid *pid, int32_t setpoint, int32_t measured)
{
    int32_t err;
    int64_t dp;
    int64_t di;
    int64_t dd;
    int32_t du;

    if (pid == 0) return 0;
    err = setpoint - measured;
    if (pid->deadband > 0 && MathKit_AbsDiff(setpoint, measured) <= (uint32_t)pid->deadband)
    {
        err = 0;
    }
    if (!pid->inited)
    {
        pid->prev_err = err;
        pid->prev2_err = err;
        pid->prev_meas = measured;
        pid->inited = 1U;
        du = MathKit_MulDivRound(pid->kp_milli, err, 1000);
        return MathKit_Clamp(du, pid->out_min, pid->out_max);
    }

    dp = (int64_t)pid->kp_milli * (int64_t)(err - pid->prev_err);
    di = (int64_t)pid->ki_milli * (int64_t)err;
    dd = (int64_t)pid->kd_milli * (int64_t)(err - 2 * pid->prev_err + pid->prev2_err);

    pid->prev2_err = pid->prev_err;
    pid->prev_err = err;
    pid->prev_meas = measured;

    du = mk_div_round_i64(dp + di + dd, 1000);
    return MathKit_Clamp(du, pid->out_min, pid->out_max);
}

/* ---- 5. 传感器标定、非线性查表插值与最小二乘拟合 ---- */

int32_t MathKit_LutInterp(int32_t x, const int32_t *xs, const int32_t *ys, uint16_t count)
{
    uint16_t lo;
    uint16_t hi;
    uint16_t mid;
    uint8_t asc;
    int64_t num;
    int64_t den;

    if (xs == 0 || ys == 0 || count == 0U) return 0;
    if (count == 1U) return ys[0];

    asc = (xs[count - 1U] >= xs[0]) ? 1U : 0U;
    if (asc)
    {
        if (x <= xs[0]) return ys[0];
        if (x >= xs[count - 1U]) return ys[count - 1U];
    }
    else
    {
        if (x >= xs[0]) return ys[0];
        if (x <= xs[count - 1U]) return ys[count - 1U];
    }

    lo = 0U;
    hi = (uint16_t)(count - 1U);
    while ((uint16_t)(hi - lo) > 1U)
    {
        mid = (uint16_t)(lo + (hi - lo) / 2U);
        if (asc)
        {
            if (xs[mid] <= x) lo = mid;
            else hi = mid;
        }
        else
        {
            if (xs[mid] >= x) lo = mid;
            else hi = mid;
        }
    }

    den = (int64_t)xs[hi] - (int64_t)xs[lo];
    if (den == 0) return ys[lo];
    num = (int64_t)(x - xs[lo]) * (int64_t)(ys[hi] - ys[lo]);
    return (int32_t)((int64_t)ys[lo] + (int64_t)mk_div_round_i64(num, den));
}

int32_t MathKit_CalibTwoPoint(int32_t raw, int32_t raw1, int32_t real1, int32_t raw2, int32_t real2)
{
    int64_t num;
    int64_t den = (int64_t)raw2 - (int64_t)raw1;
    if (den == 0) return real1;
    num = (int64_t)(raw - raw1) * (int64_t)(real2 - real1);
    return (int32_t)((int64_t)real1 + (int64_t)mk_div_round_i64(num, den));
}

uint8_t MathKit_LinearFit(const int32_t *xs, const int32_t *ys, uint16_t count, int32_t scale,
                          int32_t *out_k_scaled, int32_t *out_b_scaled)
{
    uint16_t i;
    int64_t sx = 0;
    int64_t sy = 0;
    int64_t sxx = 0;
    int64_t sxy = 0;
    int64_t n;
    int64_t denom;
    int64_t k_num;
    int64_t b_num;

    if (xs == 0 || ys == 0 || count < 2U || scale == 0) return 0U;
    n = (int64_t)count;
    for (i = 0U; i < count; i++)
    {
        int64_t x = (int64_t)xs[i];
        int64_t y = (int64_t)ys[i];
        sx += x;
        sy += y;
        sxx += x * x;
        sxy += x * y;
    }
    denom = n * sxx - sx * sx;
    if (denom == 0) return 0U;

    k_num = (n * sxy - sx * sy) * (int64_t)scale;
    b_num = (sy * sxx - sx * sxy) * (int64_t)scale;
    if (out_k_scaled != 0) *out_k_scaled = mk_div_round_i64(k_num, denom);
    if (out_b_scaled != 0) *out_b_scaled = mk_div_round_i64(b_num, denom);
    return 1U;
}

/* ---- 6. 纯整数三角函数与极坐标 ---- */

int16_t MathKit_SinDegQ14(int32_t deg)
{
    int32_t d = deg % 360;
    if (d < 0) d += 360;
    if (d <= 90) return mk_sin_q14[d];
    if (d <= 180) return mk_sin_q14[180 - d];
    if (d <= 270) return (int16_t)(-mk_sin_q14[d - 180]);
    return (int16_t)(-mk_sin_q14[360 - d]);
}

int16_t MathKit_CosDegQ14(int32_t deg)
{
    return MathKit_SinDegQ14(deg + 90);
}

int16_t MathKit_SinDeciDegQ14(int32_t deg_x10)
{
    int32_t d = deg_x10 % 3600;
    int32_t idx;
    int32_t rem;
    int32_t v0;
    int32_t v1;
    if (d < 0) d += 3600;
    idx = d / 10;
    rem = d % 10;
    v0 = (int32_t)MathKit_SinDegQ14(idx);
    if (rem == 0) return (int16_t)v0;
    v1 = (int32_t)MathKit_SinDegQ14(idx + 1);
    return (int16_t)(v0 + mk_div_round_i64((int64_t)(v1 - v0) * (int64_t)rem, 10));
}

int16_t MathKit_CosDeciDegQ14(int32_t deg_x10)
{
    return MathKit_SinDeciDegQ14(deg_x10 + 900);
}

int16_t MathKit_Atan2Deg(int32_t y, int32_t x)
{
    uint64_t ax;
    uint64_t ay;
    uint64_t r_q12;
    int32_t ang;
    int32_t res;
    uint8_t swapped = 0U;

    if (x == 0 && y == 0) return 0;
    ax = (x < 0) ? (uint64_t)(-(int64_t)x) : (uint64_t)x;
    ay = (y < 0) ? (uint64_t)(-(int64_t)y) : (uint64_t)y;

    if (ay > ax)
    {
        uint64_t t = ax;
        ax = ay;
        ay = t;
        swapped = 1U;
    }

    r_q12 = (ay << 12) / ax;
    /* atan(r) ≈ 45*r + 15.65*r*(1-r) 度，误差 < 0.3 度 */
    ang = (int32_t)((45U * r_q12 + ((1565U * r_q12 * (4096U - r_q12)) / 409600U) + 2048U) >> 12);
    if (swapped) ang = 90 - ang;

    if (x >= 0) res = (y >= 0) ? ang : -ang;
    else res = (y >= 0) ? (180 - ang) : (ang - 180);
    return (int16_t)res;
}

uint32_t MathKit_Hypot32(int32_t x, int32_t y)
{
    uint64_t ux = (x < 0) ? (uint64_t)(-(int64_t)x) : (uint64_t)x;
    uint64_t uy = (y < 0) ? (uint64_t)(-(int64_t)y) : (uint64_t)y;
    return MathKit_Isqrt64(ux * ux + uy * uy);
}

/* ---- 7. 通信校验与 BCD 编解码 ---- */

uint16_t MathKit_Crc16Modbus(const uint8_t *data, uint16_t len)
{
    uint16_t crc = 0xFFFFU;
    uint16_t i;
    uint8_t b;
    if (data == 0) return crc;
    for (i = 0U; i < len; i++)
    {
        crc ^= (uint16_t)data[i];
        for (b = 0U; b < 8U; b++)
        {
            if ((crc & 1U) != 0U) crc = (uint16_t)((crc >> 1) ^ 0xA001U);
            else crc >>= 1;
        }
    }
    return crc;
}

uint8_t MathKit_Crc8(const uint8_t *data, uint16_t len)
{
    uint8_t crc = 0x00U;
    uint16_t i;
    uint8_t b;
    if (data == 0) return crc;
    for (i = 0U; i < len; i++)
    {
        crc ^= data[i];
        for (b = 0U; b < 8U; b++)
        {
            if ((crc & 0x80U) != 0U) crc = (uint8_t)((crc << 1) ^ 0x07U);
            else crc <<= 1;
        }
    }
    return crc;
}

uint8_t MathKit_BcdToBin(uint8_t bcd)
{
    return (uint8_t)(((bcd >> 4) * 10U) + (bcd & 0x0FU));
}

uint8_t MathKit_BinToBcd(uint8_t bin)
{
    if (bin > 99U) bin = 99U;
    return (uint8_t)(((bin / 10U) << 4) | (bin % 10U));
}
