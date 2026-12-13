#include "CmdParser.h"
#include <string.h>

uint8_t HexWindow_Feed(HexWindow *w, uint8_t byte, uint8_t head, uint8_t size, uint8_t check)
{
    uint8_t i, sum = 0U;
    if (!w || size < 3U || size > sizeof(w->data) ||
        (check != HEX_CHECK_SUM8 && check != HEX_CHECK_XOR8)) return 0U;
    if (w->used >= size) w->used = 0U;
    w->data[w->used++] = byte;
    if (w->used < size) return 0U;
    if (w->data[0] == head) {
        for (i = 0U; i < size - 1U; i++) {
            if (check == HEX_CHECK_SUM8) sum = (uint8_t)(sum + w->data[i]);
            else sum ^= w->data[i];
        }
        if (sum == byte) {
            w->used = 0U;
            return 1U;
        }
    }
    w->used--;
    memmove(w->data, w->data + 1, w->used);
    return 0U;
}

void CmdParser_Init(CmdParser *p)
{
    if (p == 0) return;
    p->len = 0U;
    p->discard = 0U;
    p->last_ms = 0U;
    p->buf[0] = '\0';
}

uint8_t CmdParser_FeedByte(CmdParser *p, uint8_t byte, char *out_line, uint8_t max_len)
{
    if (p == 0 || out_line == 0 || max_len < 2U) return CMD_FEED_NONE;

    if (byte == (uint8_t)'\r' || byte == (uint8_t)'\n')
    {
        if (p->discard)
        {
            p->len = 0U;
            p->discard = 0U;
            return CMD_FEED_ERR_FRAME;
        }
        if (p->len > 0U)
        {
            if (p->len >= max_len)
            {
                p->len = 0U;
                return CMD_FEED_ERR_FRAME;
            }
            memcpy(out_line, p->buf, p->len);
            out_line[p->len] = '\0';
            p->len = 0U;
            return CMD_FEED_LINE;
        }
        return CMD_FEED_NONE;
    }

    if (byte < 32U || byte > 126U || p->len >= (uint8_t)(CMD_PARSER_BUF_SIZE - 1U))
    {
        p->discard = 1U;
        return CMD_FEED_NONE;
    }

    if (!p->discard)
    {
        p->buf[p->len++] = (char)byte;
    }
    return CMD_FEED_NONE;
}

uint8_t CmdParser_FeedByteAt(CmdParser *p, uint8_t byte, uint32_t now_ms, char *out_line, uint8_t max_len)
{
    if (p == 0) return CMD_FEED_NONE;
    p->last_ms = now_ms;
    return CmdParser_FeedByte(p, byte, out_line, max_len);
}

uint8_t CmdParser_PollIdle(CmdParser *p, uint32_t now_ms, uint32_t idle_ms, char *out_line, uint8_t max_len)
{
    if (p == 0 || out_line == 0 || max_len < 2U) return CMD_FEED_NONE;
    if (!p->discard && p->len == 0U) return CMD_FEED_NONE;
    if ((uint32_t)(now_ms - p->last_ms) < idle_ms) return CMD_FEED_NONE;

    if (p->discard)
    {
        p->len = 0U;
        p->discard = 0U;
        return CMD_FEED_ERR_FRAME;
    }

    if (p->len > 0U)
    {
        if (p->len >= max_len)
        {
            p->len = 0U;
            return CMD_FEED_ERR_FRAME;
        }
        memcpy(out_line, p->buf, p->len);
        out_line[p->len] = '\0';
        p->len = 0U;
        return CMD_FEED_LINE;
    }
    return CMD_FEED_NONE;
}

uint8_t CmdParser_ParseUInt(const char *str, uint32_t min_v, uint32_t max_v, uint32_t *out_val)
{
    uint32_t val = 0U;
    if (str == 0 || *str == '\0' || out_val == 0) return 0U;

    while (*str != '\0')
    {
        uint32_t digit;
        if (*str < '0' || *str > '9') return 0U;
        digit = (uint32_t)(*str - '0');
        if (val > (0xFFFFFFFFU - digit) / 10U) return 0U;
        val = val * 10U + digit;
        str++;
    }
    if (val < min_v || val > max_v) return 0U;
    *out_val = val;
    return 1U;
}

uint8_t CmdParser_ParseKeyVal(const char *line, const char *prefix,
                              uint32_t min_v, uint32_t max_v, uint32_t *out_val)
{
    size_t plen;
    if (line == 0 || prefix == 0) return 0U;
    plen = strlen(prefix);
    if (strncmp(line, prefix, plen) != 0) return 0U;
    return CmdParser_ParseUInt(line + plen, min_v, max_v, out_val);
}

static char cmd_upper(char c)
{
    if (c >= 'a' && c <= 'z') return (char)(c - ('a' - 'A'));
    return c;
}

static const char *cmd_skip_ws_copy(const char *line, const char *prefix, char *out_val_buf, size_t buf_sz)
{
    size_t plen;
    size_t i;
    size_t len;

    if (line == 0 || prefix == 0 || out_val_buf == 0 || buf_sz < 2U) return 0;
    while (*line == ' ' || *line == '\t') line++;
    plen = strlen(prefix);
    for (i = 0U; i < plen; i++)
    {
        if (line[i] == '\0' || cmd_upper(line[i]) != cmd_upper(prefix[i])) return 0;
    }
    line += plen;
    len = strlen(line);
    if (len >= buf_sz) return 0;
    memcpy(out_val_buf, line, len + 1U);
    CmdParser_Trim(out_val_buf);
    return out_val_buf;
}

uint8_t CmdParser_Trim(char *line)
{
    size_t len;
    size_t start = 0U;

    if (line == 0) return 0U;
    len = strlen(line);
    while (start < len && (line[start] == ' ' || line[start] == '\t')) start++;
    while (len > start && (line[len - 1U] == ' ' || line[len - 1U] == '\t')) len--;
    if (start > 0U && len > start)
    {
        memmove(line, line + start, len - start);
    }
    len -= start;
    line[len] = '\0';
    return (uint8_t)len;
}

uint8_t CmdParser_EqualsNoCase(const char *a, const char *b)
{
    if (a == 0 || b == 0) return 0U;
    while (*a != '\0' && *b != '\0')
    {
        if (cmd_upper(*a) != cmd_upper(*b)) return 0U;
        a++;
        b++;
    }
    return (*a == '\0' && *b == '\0') ? 1U : 0U;
}

uint8_t CmdParser_StartsWithNoCase(const char *line, const char *prefix)
{
    if (line == 0 || prefix == 0) return 0U;
    while (*prefix != '\0')
    {
        if (*line == '\0' || cmd_upper(*line) != cmd_upper(*prefix)) return 0U;
        line++;
        prefix++;
    }
    return 1U;
}

uint8_t CmdParser_ParseInt(const char *str, int32_t min_v, int32_t max_v, int32_t *out_val)
{
    uint8_t neg = 0U;
    uint32_t mag = 0U;
    uint32_t limit;
    int32_t val;

    if (str == 0 || *str == '\0' || out_val == 0) return 0U;
    if (*str == '-')
    {
        neg = 1U;
        str++;
    }
    else if (*str == '+')
    {
        str++;
    }
    if (*str == '\0') return 0U;

    limit = neg ? 0x80000000U : 0x7FFFFFFFU;
    while (*str != '\0')
    {
        uint32_t digit;
        if (*str < '0' || *str > '9') return 0U;
        digit = (uint32_t)(*str - '0');
        if (mag > (limit - digit) / 10U) return 0U;
        mag = mag * 10U + digit;
        str++;
    }

    if (neg)
    {
        val = (mag == 0x80000000U) ? (int32_t)(-2147483647L - 1L) : -(int32_t)mag;
    }
    else
    {
        val = (int32_t)mag;
    }
    if (val < min_v || val > max_v) return 0U;
    *out_val = val;
    return 1U;
}

uint8_t CmdParser_ParseKeyValNoCase(const char *line, const char *prefix,
                                    uint32_t min_v, uint32_t max_v, uint32_t *out_val)
{
    char tmp[CMD_PARSER_BUF_SIZE];
    if (cmd_skip_ws_copy(line, prefix, tmp, sizeof(tmp)) == 0) return 0U;
    return CmdParser_ParseUInt(tmp, min_v, max_v, out_val);
}

uint8_t CmdParser_ParseKeyInt(const char *line, const char *prefix,
                              int32_t min_v, int32_t max_v, int32_t *out_val)
{
    char tmp[CMD_PARSER_BUF_SIZE];
    if (cmd_skip_ws_copy(line, prefix, tmp, sizeof(tmp)) == 0) return 0U;
    return CmdParser_ParseInt(tmp, min_v, max_v, out_val);
}

uint8_t CmdParser_ParseFixed(const char *str, uint8_t frac_digits,
                             int32_t min_scaled, int32_t max_scaled, int32_t *out_scaled)
{
    uint8_t neg = 0U;
    uint8_t in_frac = 0U;
    uint8_t seen_frac = 0U;
    uint8_t has_digit = 0U;
    uint32_t mag = 0U;
    uint32_t limit;
    int32_t val;

    if (str == 0 || out_scaled == 0 || frac_digits > 4U) return 0U;
    if (*str == '-')
    {
        neg = 1U;
        str++;
    }
    else if (*str == '+')
    {
        str++;
    }

    limit = neg ? 0x80000000U : 0x7FFFFFFFU;
    while (*str != '\0')
    {
        if (*str == '.')
        {
            if (in_frac) return 0U;
            in_frac = 1U;
            str++;
            continue;
        }
        if (*str < '0' || *str > '9') return 0U;
        has_digit = 1U;
        if (in_frac)
        {
            if (seen_frac >= frac_digits) return 0U;
            seen_frac++;
        }
        {
            uint32_t digit = (uint32_t)(*str - '0');
            if (mag > (limit - digit) / 10U) return 0U;
            mag = mag * 10U + digit;
        }
        str++;
    }

    if (!has_digit) return 0U;
    while (seen_frac < frac_digits)
    {
        if (mag > limit / 10U) return 0U;
        mag *= 10U;
        seen_frac++;
    }

    if (neg)
    {
        val = (mag == 0x80000000U) ? (int32_t)(-2147483647L - 1L) : -(int32_t)mag;
    }
    else
    {
        val = (int32_t)mag;
    }
    if (val < min_scaled || val > max_scaled) return 0U;
    *out_scaled = val;
    return 1U;
}

uint8_t CmdParser_ParseKeyFixed(const char *line, const char *prefix, uint8_t frac_digits,
                                int32_t min_scaled, int32_t max_scaled, int32_t *out_scaled)
{
    char tmp[CMD_PARSER_BUF_SIZE];
    if (cmd_skip_ws_copy(line, prefix, tmp, sizeof(tmp)) == 0) return 0U;
    return CmdParser_ParseFixed(tmp, frac_digits, min_scaled, max_scaled, out_scaled);
}

uint8_t CmdParser_ParseKeyCsv(const char *line, const char *prefix, char sep,
                              int32_t *out_vals, uint8_t expected_count)
{
    char tmp[CMD_PARSER_BUF_SIZE];
    char *cur;
    uint8_t idx = 0U;

    if (out_vals == 0 || expected_count == 0U || sep == '\0') return 0U;
    if (cmd_skip_ws_copy(line, prefix, tmp, sizeof(tmp)) == 0) return 0U;
    if (tmp[0] == '\0') return 0U;

    cur = tmp;
    while (idx < expected_count)
    {
        char *next = strchr(cur, (int)sep);
        if (next != 0)
        {
            if (idx + 1U >= expected_count) return 0U;
            *next = '\0';
        }
        else
        {
            if (idx + 1U != expected_count) return 0U;
        }
        CmdParser_Trim(cur);
        if (!CmdParser_ParseInt(cur, (int32_t)(-2147483647L - 1L), 2147483647L, &out_vals[idx]))
        {
            return 0U;
        }
        idx++;
        if (next == 0) break;
        cur = next + 1;
    }
    return (idx == expected_count) ? 1U : 0U;
}

enum {
    HEX_ST_WAIT_H0 = 0U,
    HEX_ST_WAIT_H1 = 1U,
    HEX_ST_WAIT_LEN = 2U,
    HEX_ST_WAIT_PAYLOAD = 3U,
    HEX_ST_WAIT_CHECK = 4U,
    HEX_ST_WAIT_TAIL = 5U
};

static uint8_t hex_chk_update(uint8_t mode, uint8_t cur, uint8_t byte)
{
    if (mode == HEX_CHECK_SUM8) return (uint8_t)(cur + byte);
    if (mode == HEX_CHECK_XOR8) return (uint8_t)(cur ^ byte);
    return 0U;
}

static uint8_t hex_finish(HexFrameParser *p, uint8_t *out_payload, uint8_t max_len, uint8_t *out_len)
{
    p->state = HEX_ST_WAIT_H0;
    if (out_payload == 0 || out_len == 0 || p->expected_len > max_len) return 0U;
    memcpy(out_payload, p->payload, p->expected_len);
    *out_len = p->expected_len;
    return 1U;
}

static void hex_reenter_or_reset(HexFrameParser *p, uint8_t byte)
{
    p->state = HEX_ST_WAIT_H0;
    if (byte == p->head0)
    {
        p->calc_chk = 0U;
        p->idx = 0U;
        if (p->head1 != 0U)
        {
            p->state = HEX_ST_WAIT_H1;
        }
        else if (p->fixed_len > 0U)
        {
            p->expected_len = p->fixed_len;
            p->state = HEX_ST_WAIT_PAYLOAD;
        }
        else
        {
            p->state = HEX_ST_WAIT_LEN;
        }
    }
}

void HexFrame_Init(HexFrameParser *p, uint8_t head0, uint8_t head1, uint8_t fixed_len,
                   uint8_t check_mode, uint8_t use_tail, uint8_t tail)
{
    if (p == 0) return;
    p->head0 = head0;
    p->head1 = head1;
    p->fixed_len = (fixed_len > HEX_FRAME_MAX_PAYLOAD) ? HEX_FRAME_MAX_PAYLOAD : fixed_len;
    p->check_mode = check_mode;
    p->use_tail = use_tail ? 1U : 0U;
    p->tail = tail;
    HexFrame_Reset(p);
}

void HexFrame_Reset(HexFrameParser *p)
{
    if (p == 0) return;
    p->state = HEX_ST_WAIT_H0;
    p->expected_len = 0U;
    p->idx = 0U;
    p->calc_chk = 0U;
    p->last_ms = 0U;
}

uint8_t HexFrame_FeedByte(HexFrameParser *p, uint8_t byte, uint32_t now_ms, uint32_t timeout_ms,
                          uint8_t *out_payload, uint8_t max_len, uint8_t *out_len)
{
    if (p == 0) return 0U;
    if (p->state != HEX_ST_WAIT_H0 && timeout_ms > 0U && (uint32_t)(now_ms - p->last_ms) >= timeout_ms)
    {
        p->state = HEX_ST_WAIT_H0;
    }
    p->last_ms = now_ms;

    switch (p->state)
    {
    case HEX_ST_WAIT_H0:
        if (byte == p->head0)
        {
            p->calc_chk = 0U;
            p->idx = 0U;
            if (p->head1 != 0U)
            {
                p->state = HEX_ST_WAIT_H1;
            }
            else if (p->fixed_len > 0U)
            {
                p->expected_len = p->fixed_len;
                p->state = HEX_ST_WAIT_PAYLOAD;
            }
            else
            {
                p->state = HEX_ST_WAIT_LEN;
            }
        }
        break;

    case HEX_ST_WAIT_H1:
        if (byte == p->head1)
        {
            if (p->fixed_len > 0U)
            {
                p->expected_len = p->fixed_len;
                p->state = HEX_ST_WAIT_PAYLOAD;
            }
            else
            {
                p->state = HEX_ST_WAIT_LEN;
            }
        }
        else if (byte != p->head0)
        {
            p->state = HEX_ST_WAIT_H0;
        }
        break;

    case HEX_ST_WAIT_LEN:
        if (byte == 0U || byte > HEX_FRAME_MAX_PAYLOAD)
        {
            p->state = HEX_ST_WAIT_H0;
        }
        else
        {
            p->expected_len = byte;
            p->calc_chk = hex_chk_update(p->check_mode, p->calc_chk, byte);
            p->state = HEX_ST_WAIT_PAYLOAD;
        }
        break;

    case HEX_ST_WAIT_PAYLOAD:
        p->payload[p->idx++] = byte;
        p->calc_chk = hex_chk_update(p->check_mode, p->calc_chk, byte);
        if (p->idx >= p->expected_len)
        {
            if (p->check_mode != HEX_CHECK_NONE)
            {
                p->state = HEX_ST_WAIT_CHECK;
            }
            else if (p->use_tail)
            {
                p->state = HEX_ST_WAIT_TAIL;
            }
            else
            {
                return hex_finish(p, out_payload, max_len, out_len);
            }
        }
        break;

    case HEX_ST_WAIT_CHECK:
        if (byte != p->calc_chk)
        {
            hex_reenter_or_reset(p, byte);
        }
        else if (p->use_tail)
        {
            p->state = HEX_ST_WAIT_TAIL;
        }
        else
        {
            return hex_finish(p, out_payload, max_len, out_len);
        }
        break;

    case HEX_ST_WAIT_TAIL:
        if (byte == p->tail)
        {
            return hex_finish(p, out_payload, max_len, out_len);
        }
        hex_reenter_or_reset(p, byte);
        break;

    default:
        p->state = HEX_ST_WAIT_H0;
        break;
    }
    return 0U;
}

uint8_t HexFrame_Build(const HexFrameParser *cfg, const uint8_t *payload, uint8_t len,
                       uint8_t *out_frame, uint8_t max_frame_len)
{
    uint8_t pos = 0U;
    uint8_t i;
    uint8_t chk = 0U;
    uint16_t need;

    if (cfg == 0 || payload == 0 || out_frame == 0 || len == 0U || len > HEX_FRAME_MAX_PAYLOAD) return 0U;
    if (cfg->fixed_len > 0U && len != cfg->fixed_len) return 0U;

    need = (uint16_t)1U + (cfg->head1 ? 1U : 0U) + (cfg->fixed_len == 0U ? 1U : 0U)
           + len + (cfg->check_mode != HEX_CHECK_NONE ? 1U : 0U) + (cfg->use_tail ? 1U : 0U);
    if (need > max_frame_len) return 0U;

    out_frame[pos++] = cfg->head0;
    if (cfg->head1 != 0U) out_frame[pos++] = cfg->head1;
    if (cfg->fixed_len == 0U)
    {
        out_frame[pos++] = len;
        chk = hex_chk_update(cfg->check_mode, chk, len);
    }
    for (i = 0U; i < len; i++)
    {
        out_frame[pos++] = payload[i];
        chk = hex_chk_update(cfg->check_mode, chk, payload[i]);
    }
    if (cfg->check_mode != HEX_CHECK_NONE) out_frame[pos++] = chk;
    if (cfg->use_tail) out_frame[pos++] = cfg->tail;
    return pos;
}


static uint8_t cmd_parse_space_ints_impl(const char *line, const char *cmd_word, uint8_t nocase,
                                         int32_t *out_vals, uint8_t expected_count)
{
    const char *p;
    const char *cw;
    uint8_t idx = 0U;
    char tok[16];
    uint8_t tlen;

    if (line == 0 || cmd_word == 0 || out_vals == 0 || expected_count == 0U) return 0U;
    p = line;
    while (*p == ' ' || *p == '\t') p++;

    cw = cmd_word;
    while (*cw != '\0')
    {
        char c1 = *p;
        char c2 = *cw;
        if (nocase)
        {
            if (c1 >= 'a' && c1 <= 'z') c1 = (char)(c1 - 'a' + 'A');
            if (c2 >= 'a' && c2 <= 'z') c2 = (char)(c2 - 'a' + 'A');
        }
        if (c1 != c2) return 0U;
        p++;
        cw++;
    }
    if (*p != ' ' && *p != '\t') return 0U;

    while (idx < expected_count)
    {
        while (*p == ' ' || *p == '\t') p++;
        if (*p == '\0') return 0U;
        tlen = 0U;
        while (*p != '\0' && *p != ' ' && *p != '\t')
        {
            if (tlen >= (uint8_t)(sizeof(tok) - 1U)) return 0U;
            tok[tlen++] = *p++;
        }
        tok[tlen] = '\0';
        if (!CmdParser_ParseInt(tok, (int32_t)(-2147483647L - 1L), 2147483647L, &out_vals[idx]))
        {
            return 0U;
        }
        idx++;
    }

    while (*p == ' ' || *p == '\t') p++;
    return (*p == '\0') ? 1U : 0U;
}

uint8_t CmdParser_ParseSpaceInts(const char *line, const char *cmd_word,
                                 int32_t *out_vals, uint8_t expected_count)
{
    return cmd_parse_space_ints_impl(line, cmd_word, 0U, out_vals, expected_count);
}

uint8_t CmdParser_ParseSpaceIntsNoCase(const char *line, const char *cmd_word,
                                       int32_t *out_vals, uint8_t expected_count)
{
    return cmd_parse_space_ints_impl(line, cmd_word, 1U, out_vals, expected_count);
}

uint8_t CmdParser_ExtractAngleBody(const char *line, const char *prefix, char *out_body, uint8_t max_len)
{
    const char *p;
    const char *end;
    size_t plen;
    size_t blen;

    if (line == 0 || prefix == 0 || out_body == 0 || max_len < 2U) return 0U;
    p = line;
    while (*p == ' ' || *p == '\t') p++;
    if (!CmdParser_StartsWithNoCase(p, prefix)) return 0U;
    plen = strlen(prefix);
    p += plen;
    if (*p != '<') return 0U;
    p++;

    end = line + strlen(line);
    while (end > p && (end[-1] == ' ' || end[-1] == '\t' || end[-1] == '\r' || end[-1] == '\n'))
    {
        end--;
    }
    if (end <= p || end[-1] != '>') return 0U;
    end--;

    blen = (size_t)(end - p);
    if (blen >= (size_t)max_len) return 0U;
    memcpy(out_body, p, blen);
    out_body[blen] = '\0';
    return 1U;
}

uint8_t CmdParser_ParseTagInt(const char *body, const char *tag_with_colon,
                              int32_t min_v, int32_t max_v, int32_t *out_val)
{
    const char *p;
    size_t tlen;
    char tok[24];
    uint8_t k;

    if (body == 0 || tag_with_colon == 0 || out_val == 0) return 0U;
    tlen = strlen(tag_with_colon);
    if (tlen == 0U) return 0U;

    p = body;
    while (*p != '\0')
    {
        while (*p == ' ' || *p == '\t' || *p == ',' || *p == '|' || *p == ';') p++;
        if (*p == '\0') break;

        if (CmdParser_StartsWithNoCase(p, tag_with_colon))
        {
            p += tlen;
            k = 0U;
            while (*p != '\0' && *p != ',' && *p != '|' && *p != ';')
            {
                if (k >= (uint8_t)(sizeof(tok) - 1U)) return 0U;
                tok[k++] = *p++;
            }
            tok[k] = '\0';
            CmdParser_Trim(tok);
            return CmdParser_ParseInt(tok, min_v, max_v, out_val);
        }

        while (*p != '\0' && *p != ',' && *p != '|' && *p != ';') p++;
    }
    return 0U;
}

uint8_t CmdParser_ParseVarCsv(const char *str, char sep, int32_t *out_vals,
                              uint8_t min_cnt, uint8_t max_cnt, uint8_t *out_cnt)
{
    const char *p;
    uint8_t cnt = 0U;
    char tok[16];
    uint8_t k;

    if (str == 0 || out_vals == 0 || max_cnt == 0U || min_cnt > max_cnt) return 0U;
    p = str;
    while (*p == ' ' || *p == '\t') p++;
    if (*p == '\0') return 0U;

    for (;;)
    {
        if (cnt >= max_cnt) return 0U;
        k = 0U;
        while (*p != '\0' && *p != sep)
        {
            if (k >= (uint8_t)(sizeof(tok) - 1U)) return 0U;
            tok[k++] = *p++;
        }
        tok[k] = '\0';
        CmdParser_Trim(tok);
        if (tok[0] == '\0') return 0U;
        if (!CmdParser_ParseInt(tok, (int32_t)(-2147483647L - 1L), 2147483647L, &out_vals[cnt]))
        {
            return 0U;
        }
        cnt++;
        if (*p == '\0') break;
        p++;
    }

    if (cnt < min_cnt) return 0U;
    if (out_cnt != 0) *out_cnt = cnt;
    return 1U;
}

uint8_t CmdParser_CalcAsciiSum8(const char *str, uint16_t len)
{
    uint16_t i;
    uint8_t sum = 0U;
    if (str == 0) return 0U;
    for (i = 0U; i < len; i++) sum = (uint8_t)(sum + (uint8_t)str[i]);
    return sum;
}

uint8_t CmdParser_CalcAsciiXor8(const char *str, uint16_t len)
{
    uint16_t i;
    uint8_t x = 0U;
    if (str == 0) return 0U;
    for (i = 0U; i < len; i++) x ^= (uint8_t)str[i];
    return x;
}

static uint8_t cmd_hex_nib(char c, uint8_t *out_v)
{
    if (c >= '0' && c <= '9') { *out_v = (uint8_t)(c - '0'); return 1U; }
    if (c >= 'A' && c <= 'F') { *out_v = (uint8_t)(c - 'A' + 10); return 1U; }
    if (c >= 'a' && c <= 'f') { *out_v = (uint8_t)(c - 'a' + 10); return 1U; }
    return 0U;
}

uint8_t CmdParser_ParseHexByte(const char *str, uint8_t *out_byte)
{
    uint8_t hi = 0U;
    uint8_t lo = 0U;
    if (str == 0 || out_byte == 0) return 0U;
    if (!cmd_hex_nib(str[0], &hi) || !cmd_hex_nib(str[1], &lo) || str[2] != '\0') return 0U;
    *out_byte = (uint8_t)((hi << 4) | lo);
    return 1U;
}
