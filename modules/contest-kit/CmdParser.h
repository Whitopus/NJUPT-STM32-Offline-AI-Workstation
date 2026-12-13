#ifndef __CMDPARSER_H
#define __CMDPARSER_H

#ifdef HOST_TEST
#include <stdint.h>
#else
#include "stm32f10x.h"
#endif

#define CMD_PARSER_BUF_SIZE 48U

#define CMD_FEED_NONE      0U
#define CMD_FEED_LINE      1U
#define CMD_FEED_ERR_FRAME 2U

typedef struct {
    char buf[CMD_PARSER_BUF_SIZE];
    uint8_t len;
    uint8_t discard;
    uint32_t last_ms;
} CmdParser;

/**
  * 函    数：初始化串口命令拆帧器
  */
void CmdParser_Init(CmdParser *p);

/**
  * 函    数：喂入一个接收字节，自动处理 \r/\n/\r\n 拆包及超长/非法控制字符丢帧恢复
  * 返 回 值：CMD_FEED_NONE / CMD_FEED_LINE / CMD_FEED_ERR_FRAME
  */
uint8_t CmdParser_FeedByte(CmdParser *p, uint8_t byte, char *out_line, uint8_t max_len);

/**
  * 函    数：带时间戳喂入接收字节，记录 last_ms 供 CmdParser_PollIdle 空闲断帧使用
  */
/* @usage 返回 CMD_FEED_* 状态；只有 CMD_FEED_LINE 才分派，时钟 ms。 */
uint8_t CmdParser_FeedByteAt(CmdParser *p, uint8_t byte, uint32_t now_ms, char *out_line, uint8_t max_len);

/**
  * 函    数：轮询空闲超时断帧（不依赖 \r\n，如串口助手未勾选发送新行，建议 idle_ms=20）
  * 返 回 值：CMD_FEED_NONE / CMD_FEED_LINE / CMD_FEED_ERR_FRAME
  */
/* @usage 只在协议允许空闲断帧时启用；CR/LF 专用帧勿启用空闲提交。 */
uint8_t CmdParser_PollIdle(CmdParser *p, uint32_t now_ms, uint32_t idle_ms, char *out_line, uint8_t max_len);

/**
  * 函    数：严格解析无符号十进制整数并检查范围 [min_v, max_v]（拒绝负号/字母/溢出）
  */
uint8_t CmdParser_ParseUInt(const char *str, uint32_t min_v, uint32_t max_v, uint32_t *out_val);

/**
  * 函    数：解析带前缀的键值对命令（如 prefix="SET=", "DIST="）并检查范围
  */
uint8_t CmdParser_ParseKeyVal(const char *line, const char *prefix,
                              uint32_t min_v, uint32_t max_v, uint32_t *out_val);

/**
  * 函    数：原地去除字符串首尾空格和制表符，返回新长度
  */
uint8_t CmdParser_Trim(char *line);

/**
  * 函    数：忽略大小写比较两个字符串是否相等（1=相等，0=不等）
  */
/* @usage 整条匹配但忽略 ASCII 大小写；题面区分大小写时改用 strcmp。 */
uint8_t CmdParser_EqualsNoCase(const char *a, const char *b);

/**
  * 函    数：忽略大小写判断 line 是否以 prefix 开头（1=是，0=否）
  */
uint8_t CmdParser_StartsWithNoCase(const char *line, const char *prefix);

/**
  * 函    数：解析有符号十进制整数（支持 +/- 号）并检查范围 [min_v, max_v]（返回 1=成功，0=失败）
  */
uint8_t CmdParser_ParseInt(const char *str, int32_t min_v, int32_t max_v, int32_t *out_val);

/**
  * 函    数：忽略大小写与首尾空白，解析无符号键值对（返回 1=成功，0=失败；prefix 须含 '=' 或 ':' 分隔符，如 "TH="）
  */
uint8_t CmdParser_ParseKeyValNoCase(const char *line, const char *prefix,
                                    uint32_t min_v, uint32_t max_v, uint32_t *out_val);

/**
  * 函    数：忽略大小写与首尾空白，解析有符号整数键值对（返回 1=成功，0=失败；prefix 须含 '=' 或 ':' 分隔符，如 "SPEED="）
  */
uint8_t CmdParser_ParseKeyInt(const char *line, const char *prefix,
                              int32_t min_v, int32_t max_v, int32_t *out_val);

/**
  * 函    数：解析定点小数字符串（零浮点库开销，如 "25.5" 按 frac_digits=1 -> 255；返回 1=成功，0=失败）
  */
uint8_t CmdParser_ParseFixed(const char *str, uint8_t frac_digits,
                             int32_t min_scaled, int32_t max_scaled, int32_t *out_scaled);

/**
  * 函    数：忽略大小写与首尾空白，解析定点小数键值对（返回 1=成功，0=失败；prefix 须含 '=' 或 ':' 分隔符，如 "TH="）
  */
uint8_t CmdParser_ParseKeyFixed(const char *line, const char *prefix, uint8_t frac_digits,
                                int32_t min_scaled, int32_t max_scaled, int32_t *out_scaled);

/**
  * 函    数：解析多参数键值对（返回 1=成功，0=失败；prefix 须含 '=' 或 ':' 分隔符，如 "SET_PWM=" 或 "TIME:"）
  */
/* @usage 前缀包含题定分隔符；先写临时数组，整帧校验完再提交业务变量。 */
uint8_t CmdParser_ParseKeyCsv(const char *line, const char *prefix, char sep,
                              int32_t *out_vals, uint8_t expected_count);

/**
  * 函    数：解析空格分隔的多整数命令（如 "LIMIT 900 1200 1300"，大小写敏感，返回 1=成功）
  */
uint8_t CmdParser_ParseSpaceInts(const char *line, const char *cmd_word,
                                 int32_t *out_vals, uint8_t expected_count);

/**
  * 函    数：忽略大小写解析空格分隔的多整数命令（返回 1=成功）
  */
uint8_t CmdParser_ParseSpaceIntsNoCase(const char *line, const char *cmd_word,
                                       int32_t *out_vals, uint8_t expected_count);

/**
  * 函    数：抽取尖括号帧体（如 "SET=<FREQ:1500,DUTY:40>" 配 prefix="SET=" -> out_body="FREQ:1500,DUTY:40"）
  */
uint8_t CmdParser_ExtractAngleBody(const char *line, const char *prefix, char *out_body, uint8_t max_len);

/**
  * 函    数：在逗号/竖线/分号分隔的帧体内按 tag_with_colon（如 "FREQ:"）查找并解析整数范围
  */
uint8_t CmdParser_ParseTagInt(const char *body, const char *tag_with_colon,
                              int32_t min_v, int32_t max_v, int32_t *out_val);

/**
  * 函    数：解析变长分隔整数序列（如 "01,02,03,04"，返回 1=成功并写入 *out_cnt）
  */
uint8_t CmdParser_ParseVarCsv(const char *str, char sep, int32_t *out_vals,
                              uint8_t min_cnt, uint8_t max_cnt, uint8_t *out_cnt);

/**
  * 函    数：计算 ASCII 字符串前 len 字节累加和低 8 位
  */
uint8_t CmdParser_CalcAsciiSum8(const char *str, uint16_t len);

/**
  * 函    数：计算 ASCII 字符串前 len 字节异或校验
  */
uint8_t CmdParser_CalcAsciiXor8(const char *str, uint16_t len);

/**
  * 函    数：解析精确 2 位十六进制字节（如 "3A" / "ff" -> 0x3A / 0xFF，返回 1=成功）
  */
uint8_t CmdParser_ParseHexByte(const char *str, uint8_t *out_byte);

#define HEX_FRAME_MAX_PAYLOAD 32U
typedef struct {
    uint8_t data[HEX_FRAME_MAX_PAYLOAD + 2U];
    uint8_t used;
} HexWindow;

/* @usage Start with {0}. Fixed total size 3..34, SUM8/XOR8 includes single header.
   Returns 1 only on valid frame in data[0..size-1]. Reset used=0 on idle timeout. */
uint8_t HexWindow_Feed(HexWindow *w, uint8_t byte, uint8_t head, uint8_t size, uint8_t check);
#define HEX_CHECK_NONE        0U
#define HEX_CHECK_SUM8        1U
#define HEX_CHECK_XOR8        2U

typedef struct {
    uint8_t head0;
    uint8_t head1;
    uint8_t fixed_len;
    uint8_t check_mode;
    uint8_t use_tail;
    uint8_t tail;
    uint8_t state;
    uint8_t expected_len;
    uint8_t idx;
    uint8_t calc_chk;
    uint8_t payload[HEX_FRAME_MAX_PAYLOAD];
    uint32_t last_ms;
} HexFrameParser;

/**
  * 函    数：初始化 HEX 二进制帧拆包器（head1=0 表示单字节帧头；fixed_len=0 表示变长，帧头后跟 1 字节长度）
  */
void HexFrame_Init(HexFrameParser *p, uint8_t head0, uint8_t head1, uint8_t fixed_len,
                   uint8_t check_mode, uint8_t use_tail, uint8_t tail);

/**
  * 函    数：复位 HEX 拆包器状态机
  */
void HexFrame_Reset(HexFrameParser *p);

/**
  * 函    数：逐字节喂入 HEX 帧，自动处理假帧头回溯、半包超时复位与校验；收齐一帧返回 1
  */
uint8_t HexFrame_FeedByte(HexFrameParser *p, uint8_t byte, uint32_t now_ms, uint32_t timeout_ms,
                          uint8_t *out_payload, uint8_t max_len, uint8_t *out_len);

/**
  * 函    数：按 HexFrameParser 配置打包一帧 HEX 二进制数据，返回总字节数（失败返回 0）
  */
/* @usage 返回字节数，0 失败；不按布尔比较 ==1。按长度发送，不能用 SendString。 */
uint8_t HexFrame_Build(const HexFrameParser *cfg, const uint8_t *payload, uint8_t len,
                       uint8_t *out_frame, uint8_t max_frame_len);

#endif

