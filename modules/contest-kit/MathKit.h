#ifndef __MATH_KIT_H
#define __MATH_KIT_H

#include <stdint.h>

#define MATHKIT_WIN_MAX 16U

typedef struct {
    int64_t state_q10;
    uint16_t alpha_pm;
    uint8_t inited;
} MathKitEma;

typedef struct {
    int64_t x_q10;
    uint32_t p_q10;
    uint32_t q_q10;
    uint32_t r_q10;
    uint8_t inited;
} MathKitKalman1D;

typedef struct {
    int32_t buf[MATHKIT_WIN_MAX];
    int64_t sum;
    uint8_t size;
    uint8_t idx;
    uint8_t count;
} MathKitWin;

typedef struct {
    int32_t last_good;
    int32_t max_delta;
    uint8_t confirm_limit;
    uint8_t bad_cnt;
    uint8_t inited;
} MathKitSpikeGuard;

typedef struct {
    int32_t low_th;
    int32_t high_th;
    uint8_t state;
} MathKitHyst;

typedef struct {
    int32_t kp_milli;
    int32_t ki_milli;
    int32_t kd_milli;
    int32_t out_min;
    int32_t out_max;
    int32_t integ_min;
    int32_t integ_max;
    int32_t deadband;
    int64_t integ_acc;
    int32_t prev_meas;
    int32_t prev_err;
    int32_t prev2_err;
    uint8_t inited;
} MathKitPid;

/* ---- 1. 基础定点算术与无浮点显示 ---- */

/**
  * 函    数：将数值钳位在 [lo, hi] 区间内（若 lo > hi 自动交换）
  */
int32_t MathKit_Clamp(int32_t v, int32_t lo, int32_t hi);

/**
  * 函    数：计算两有符号整数的绝对差值（64 位防 INT32_MIN 溢出）
  */
uint32_t MathKit_AbsDiff(int32_t a, int32_t b);

/**
  * 函    数：整数四舍五入除法（对称远离零，除零返回 0）
  */
int32_t MathKit_RoundDiv(int32_t val, int32_t div);

/**
  * 函    数：64 位防溢出比例乘除四舍五入 (val * num / den)，除零返回 0
  */
int32_t MathKit_MulDivRound(int32_t val, int32_t num, int32_t den);

/**
  * 函    数：带端点钳位的整数线性映射（支持正斜率与反斜率，64 位防溢出）
  */
int32_t MathKit_MapLinear(int32_t x, int32_t in_min, int32_t in_max, int32_t out_min, int32_t out_max);

/**
  * 函    数：将放大 scale 倍的定点整数拆分为符号、整数与小数部分（防 -0.5 丢负号）
  */
/* @usage 整数工况传 10/100/1000 等与小数位一致的 scale；负号单独输出。 */
void MathKit_SplitFixed(int32_t val_scaled, uint16_t scale, uint8_t *out_neg, uint32_t *out_int, uint32_t *out_frac);

/**
  * 函    数：求最大公约数
  */
uint32_t MathKit_Gcd(uint32_t a, uint32_t b);

/**
  * 函    数：求最小公倍数（先除后乘防溢出）
  */
uint32_t MathKit_Lcm(uint32_t a, uint32_t b);

/* ---- 2. 数字滤波全家桶 ---- */

/**
  * 函    数：初始化一阶低通 EMA 滤波器（alpha_permille 范围 1..1000，越大响应越快）
  */
void MathKit_EmaInit(MathKitEma *f, uint16_t alpha_permille_1_to_1000);

/**
  * 函    数：复位 EMA 滤波器（下次输入首帧秒锁）
  */
void MathKit_EmaReset(MathKitEma *f);

/**
  * 函    数：输入样本并更新 EMA 滤波输出（内部 Q10 精度防小信号截断死区）
  */
int32_t MathKit_EmaUpdate(MathKitEma *f, int32_t sample);

/**
  * 函    数：初始化一维整数卡尔曼滤波器（q_milli 过程噪声，r_milli 测量噪声）
  */
void MathKit_KalmanInit(MathKitKalman1D *kf, uint32_t q_milli, uint32_t r_milli);

/**
  * 函    数：复位卡尔曼滤波器
  */
void MathKit_KalmanReset(MathKitKalman1D *kf);

/**
  * 函    数：输入样本并更新卡尔曼最优估计输出
  */
int32_t MathKit_KalmanUpdate(MathKitKalman1D *kf, int32_t sample);

/**
  * 函    数：3 点中值滤波
  */
int32_t MathKit_Median3(int32_t a, int32_t b, int32_t c);

/**
  * 函    数：5 点中值滤波
  */
int32_t MathKit_Median5(const int32_t v[5]);

/**
  * 函    数：去极值均值滤波（最多 16 点，剔除 1 个最大和 1 个最小值后四舍五入求均值）
  */
int32_t MathKit_TrimMean(const int32_t *buf, uint8_t len);

/**
  * 函    数：初始化通用滑动窗口滤波器（窗口大小 2..16）
  */
void MathKit_WinInit(MathKitWin *w, uint8_t size_2_to_16);

/**
  * 函    数：清空滑动窗口
  */
void MathKit_WinReset(MathKitWin *w);

/**
  * 函    数：推入样本并返回滑动平均输出
  */
int32_t MathKit_WinPushAvg(MathKitWin *w, int32_t sample);

/**
  * 函    数：推入样本并返回滑动去极值平均输出
  */
int32_t MathKit_WinPushTrimAvg(MathKitWin *w, int32_t sample);

/**
  * 函    数：推入样本并返回滑动中值输出
  */
int32_t MathKit_WinPushMedian(MathKitWin *w, int32_t sample);

/**
  * 函    数：初始化限幅抗脉冲尖峰保护器（连续超限 confirm_cnt 次后接受真实阶跃）
  */
void MathKit_SpikeInit(MathKitSpikeGuard *g, int32_t max_delta, uint8_t confirm_cnt);

/**
  * 函    数：复位尖峰保护器
  */
void MathKit_SpikeReset(MathKitSpikeGuard *g);

/**
  * 函    数：输入样本并滤除单次/偶发脉冲尖峰
  */
int32_t MathKit_SpikeUpdate(MathKitSpikeGuard *g, int32_t sample);

/**
  * 函    数：初始化滞回比较器（自动纠正 low_th > high_th）
  */
void MathKit_HystInit(MathKitHyst *h, int32_t low_th, int32_t high_th, uint8_t init_state);

/**
  * 函    数：更新滞回比较器输出状态（>=high_th 置 1，<=low_th 置 0）
  */
uint8_t MathKit_HystUpdate(MathKitHyst *h, int32_t val);

/**
  * 函    数：斜率限幅（单步最大变化量限制为 max_step，用于舵机/PWM 缓启动）
  */
int32_t MathKit_RateLimit(int32_t cur, int32_t target, int32_t max_step);

/* ---- 3. 整数开方、信号统计、有效值与单频谱分析 ---- */

/**
  * 函    数：32 位无符号整数开方（向下取整）
  */
uint32_t MathKit_Isqrt32(uint32_t x);

/**
  * 函    数：64 位无符号整数开方（向下取整）
  */
uint32_t MathKit_Isqrt64(uint64_t x);

/**
  * 函    数：统计 uint16_t 数组的最小值、最大值与均值
  */
void MathKit_StatsU16(const uint16_t *buf, uint16_t len, uint16_t *out_min, uint16_t *out_max, uint16_t *out_mean);

/**
  * 函    数：查找 uint16_t 数组最大值索引（峰值值写入 *out_peak）
  */
uint16_t MathKit_FindPeakIdxU16(const uint16_t *buf, uint16_t len, uint16_t *out_peak);

/**
  * 函    数：计算 uint16_t 数组总均方根 RMS（64 位平方和防溢出）
  */
uint16_t MathKit_CalcRmsU16(const uint16_t *buf, uint16_t len);

/**
  * 函    数：去直流均值后计算交流真有效值 AC-RMS（均值可选输出至 *out_mean）
  */
uint16_t MathKit_CalcAcRmsU16(const uint16_t *buf, uint16_t len, uint16_t *out_mean);

/**
  * 函    数：单频正交 DFT（去直流后计算 target_hz 频率分量的峰值幅度）
  */
uint16_t MathKit_DftMagU16(const uint16_t *buf, uint16_t len, uint32_t target_hz, uint32_t sample_hz);

/* ---- 4. 工业级纯定点 PID 闭环控制 ---- */

/**
  * 函    数：初始化定点 PID 控制器（增益单位为千分之一，如 kp=1.5 传 1500）
  */
void MathKit_PidInit(MathKitPid *pid, int32_t kp_milli, int32_t ki_milli, int32_t kd_milli,
                     int32_t out_min, int32_t out_max);

/**
  * 函    数：设置 PID 误差死区（误差绝对值 <= deadband 时忽略误差）
  */
void MathKit_PidSetDeadband(MathKitPid *pid, int32_t deadband);

/**
  * 函    数：设置 PID 积分输出限幅（默认跟随 out_min..out_max）
  */
void MathKit_PidSetIntegralLimit(MathKitPid *pid, int32_t integ_min, int32_t integ_max);

/**
  * 函    数：复位 PID 内部积分与历史状态
  */
void MathKit_PidReset(MathKitPid *pid);

/**
  * 函    数：位置式 PID 计算（微分先行 + 条件积分抗饱和）
  */
/* @usage 核对 dt 的毫秒单位、输出量程与执行器饱和；首次先初始化状态。 */
int32_t MathKit_PidUpdate(MathKitPid *pid, int32_t setpoint, int32_t measured, uint16_t dt_ms);

/**
  * 函    数：增量式 PID 计算（返回本次控制增量 du，限幅在 out_min..out_max）
  */
int32_t MathKit_PidUpdateDelta(MathKitPid *pid, int32_t setpoint, int32_t measured);

/* ---- 5. 传感器标定、非线性查表插值与最小二乘拟合 ---- */

/**
  * 函    数：有序表分段线性插值（自动支持单调递增或递减 xs，端点自动钳位）
  */
int32_t MathKit_LutInterp(int32_t x, const int32_t *xs, const int32_t *ys, uint16_t count);

/**
  * 函    数：两点线性标定（支持外推）
  */
int32_t MathKit_CalibTwoPoint(int32_t raw, int32_t raw1, int32_t real1, int32_t raw2, int32_t real2);

/**
  * 函    数：64 位整数最小二乘直线拟合 y ≈ (k*x + b) / scale（返回 1=成功, 0=失败）
  */
uint8_t MathKit_LinearFit(const int32_t *xs, const int32_t *ys, uint16_t count, int32_t scale,
                          int32_t *out_k_scaled, int32_t *out_b_scaled);

/* ---- 6. 纯整数三角函数与极坐标 ---- */

/**
  * 函    数：整数角度正弦值（Q14 定点：16384 = 1.0）
  */
int16_t MathKit_SinDegQ14(int32_t deg);

/**
  * 函    数：整数角度余弦值（Q14 定点：16384 = 1.0）
  */
int16_t MathKit_CosDegQ14(int32_t deg);

/**
  * 函    数：0.1 度分辨率正弦值（deg_x10 如 450=45.0°，Q14 定点：16384 = 1.0）
  */
int16_t MathKit_SinDeciDegQ14(int32_t deg_x10);

/**
  * 函    数：0.1 度分辨率余弦值（Q14 定点：16384 = 1.0）
  */
int16_t MathKit_CosDeciDegQ14(int32_t deg_x10);

/**
  * 函    数：纯整数反正切 atan2(y, x)，返回 -180..+180 度（误差 < 1°）
  */
int16_t MathKit_Atan2Deg(int32_t y, int32_t x);

/**
  * 函    数：二维整数直角边求斜边 sqrt(x^2 + y^2)
  */
uint32_t MathKit_Hypot32(int32_t x, int32_t y);

/* ---- 7. 通信校验与 BCD 编解码 ---- */

/**
  * 函    数：计算标准 Modbus CRC16（初始 0xFFFF，多项式 0xA001）
  */
uint16_t MathKit_Crc16Modbus(const uint8_t *data, uint16_t len);

/**
  * 函    数：计算 CRC8（初始 0x00，多项式 0x07）
  */
uint8_t MathKit_Crc8(const uint8_t *data, uint16_t len);

/**
  * 函    数：8 位 BCD 码转二进制（0x00..0x99 -> 0..99）
  */
uint8_t MathKit_BcdToBin(uint8_t bcd);

/**
  * 函    数：二进制转 8 位 BCD 码（0..99 -> 0x00..0x99）
  */
uint8_t MathKit_BinToBcd(uint8_t bin);

#endif
