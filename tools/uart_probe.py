import argparse
import ctypes
from ctypes import wintypes
import json
import re
import subprocess
import sys
import time
import winreg

GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
OPEN_EXISTING = 3
INVALID_HANDLE_VALUE = wintypes.HANDLE(-1).value
PURGE_TXABORT = 0x0001
PURGE_RXABORT = 0x0002
PURGE_TXCLEAR = 0x0004
PURGE_RXCLEAR = 0x0008

ERROR_FILE_NOT_FOUND = 2
ERROR_ACCESS_DENIED = 5
ERROR_SHARING_VIOLATION = 32


class DCB(ctypes.Structure):
    _fields_ = [
        ("DCBlength", wintypes.DWORD),
        ("BaudRate", wintypes.DWORD),
        ("fBitFields", wintypes.DWORD),
        ("wReserved", wintypes.WORD),
        ("XonLim", wintypes.WORD),
        ("XoffLim", wintypes.WORD),
        ("ByteSize", wintypes.BYTE),
        ("Parity", wintypes.BYTE),
        ("StopBits", wintypes.BYTE),
        ("XonChar", ctypes.c_char),
        ("XoffChar", ctypes.c_char),
        ("ErrorChar", ctypes.c_char),
        ("EofChar", ctypes.c_char),
        ("EvtChar", ctypes.c_char),
        ("wReserved1", wintypes.WORD),
    ]


class COMMTIMEOUTS(ctypes.Structure):
    _fields_ = [
        ("ReadIntervalTimeout", wintypes.DWORD),
        ("ReadTotalTimeoutMultiplier", wintypes.DWORD),
        ("ReadTotalTimeoutConstant", wintypes.DWORD),
        ("WriteTotalTimeoutMultiplier", wintypes.DWORD),
        ("WriteTotalTimeoutConstant", wintypes.DWORD),
    ]


def clamp_wait_ms(ms: int) -> int:
    """将单次等待时间安全钳位在 50..5000ms，防止挂死。"""
    return max(50, min(5000, int(ms)))


def encode_payload(text: str, eol: str = "crlf") -> bytes:
    """按指定行尾编码文本指令。"""
    raw = text.encode("utf-8")
    if eol == "crlf":
        return raw + b"\r\n"
    if eol == "lf":
        return raw + b"\n"
    if eol == "none":
        return raw
    raise ValueError(f"不支持的 eol: {eol}")


def parse_hex_bytes(hex_str: str) -> bytes:
    """将 'AA 55 01' 或 'AA5501' 解析为 bytes。"""
    cleaned = re.sub(r"[\s,:-]+", "", hex_str.strip())
    if not cleaned:
        raise ValueError("HEX 字符串不能为空")
    return bytes.fromhex(cleaned)


def classify_open_error(err_code: int, port: str) -> tuple[int, str]:
    """根据 Win32 错误码给出明确占用或缺失提示。"""
    if err_code in (ERROR_ACCESS_DENIED, ERROR_SHARING_VIOLATION):
        return (
            2,
            f"[BUSY] {port} 正被其他程序占用，请先在 SerialWeb串口调试.html 或其他串口助手中点击「断开/关闭串口」后重试！",
        )
    if err_code == ERROR_FILE_NOT_FOUND:
        return (3, f"[MISS] 未找到串口 {port}，请检查 CH340 USB-TTL 是否插稳。")
    return (4, f"[ERR] 打开 {port} 失败 (Win32 err={err_code})。")


def _query_pnp_names() -> dict[str, str]:
    """通过注册表枚举 USB/蓝牙串口 FriendlyName（<20ms，替代慢速 WMI）。"""
    names: dict[str, str] = {}
    roots = (r"SYSTEM\CurrentControlSet\Enum\USB", r"SYSTEM\CurrentControlSet\Enum\BTHENUM")
    for root_path in roots:
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, root_path) as root_key:
                i = 0
                while True:
                    try:
                        dev_name = winreg.EnumKey(root_key, i)
                        i += 1
                    except OSError:
                        break
                    with winreg.OpenKey(root_key, dev_name) as dev_key:
                        j = 0
                        while True:
                            try:
                                inst_name = winreg.EnumKey(dev_key, j)
                                j += 1
                            except OSError:
                                break
                            try:
                                with winreg.OpenKey(dev_key, inst_name) as inst_key:
                                    friendly, _ = winreg.QueryValueEx(inst_key, "FriendlyName")
                                    m = re.search(r"\((COM\d+)\)", str(friendly), re.I)
                                    if m:
                                        names[m.group(1).upper()] = str(friendly).strip()
                            except OSError:
                                pass
        except OSError:
            pass
    return names


def list_ports() -> list[dict]:
    """枚举当前系统可用串口，标注是否疑似 CH340/USB-TTL。"""
    reg_ports: list[str] = []
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DEVICEMAP\SERIALCOMM") as key:
            idx = 0
            while True:
                try:
                    _, val, _ = winreg.EnumValue(key, idx)
                    com = str(val).strip().upper()
                    if com and com not in reg_ports:
                        reg_ports.append(com)
                    idx += 1
                except OSError:
                    break
    except OSError:
        pass

    pnp_names = _query_pnp_names()
    for com in pnp_names:
        if com not in reg_ports:
            reg_ports.append(com)

    def _port_sort_key(c: str) -> int:
        m = re.search(r"(\d+)", c)
        return int(m.group(1)) if m else 9999

    results: list[dict] = []
    for com in sorted(reg_ports, key=_port_sort_key):
        desc = pnp_names.get(com, "")
        low = desc.lower()
        is_bt = "蓝牙" in desc or "bluetooth" in low
        is_usb = (not is_bt) and any(k in low for k in ("ch340", "usb-serial", "usb serial", "cp210", "ftdi", "pl2303"))
        results.append({"port": com, "name": desc, "is_usb_ttl": is_usb, "is_bluetooth": is_bt})
    return results


def pick_ch340_port(ports: list[dict]) -> str:
    """仅当唯一识别到 USB-TTL/CH340 时自动返回；否则报错要求显式指定。"""
    usb_ports = [p["port"] for p in ports if p.get("is_usb_ttl")]
    if len(usb_ports) == 1:
        return usb_ports[0]
    if len(usb_ports) > 1:
        raise RuntimeError(f"检测到多个 USB-TTL 串口 {usb_ports}，请显式传入 --port COMx")
    avail = [p["port"] for p in ports]
    raise RuntimeError(f"未唯一识别到 CH340/USB-TTL（当前列表: {avail}），请先插好 CH340 或显式传入 --port COMx")


def _open_win32(port: str, baud: int):
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateFileW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
        wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
    ]
    k32.CreateFileW.restype = wintypes.HANDLE
    k32.GetCommState.argtypes = [wintypes.HANDLE, ctypes.POINTER(DCB)]
    k32.GetCommState.restype = wintypes.BOOL
    k32.SetCommState.argtypes = [wintypes.HANDLE, ctypes.POINTER(DCB)]
    k32.SetCommState.restype = wintypes.BOOL
    k32.SetCommTimeouts.argtypes = [wintypes.HANDLE, ctypes.POINTER(COMMTIMEOUTS)]
    k32.SetCommTimeouts.restype = wintypes.BOOL
    k32.PurgeComm.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    k32.PurgeComm.restype = wintypes.BOOL
    k32.ReadFile.argtypes = [
        wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID,
    ]
    k32.ReadFile.restype = wintypes.BOOL
    k32.WriteFile.argtypes = [
        wintypes.HANDLE, wintypes.LPCVOID, wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID,
    ]
    k32.WriteFile.restype = wintypes.BOOL
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    k32.CloseHandle.restype = wintypes.BOOL

    dev_path = f"\\\\.\\{port}"
    handle = k32.CreateFileW(dev_path, GENERIC_READ | GENERIC_WRITE, 0, None, OPEN_EXISTING, 0, None)
    if handle == INVALID_HANDLE_VALUE or handle is None:
        err = ctypes.get_last_error()
        code, msg = classify_open_error(err, port)
        raise OSError(code, msg)

    try:
        dcb = DCB()
        dcb.DCBlength = ctypes.sizeof(DCB)
        if not k32.GetCommState(handle, ctypes.byref(dcb)):
            raise OSError(4, f"GetCommState 失败 (err={ctypes.get_last_error()})")
        dcb.BaudRate = int(baud)
        dcb.ByteSize = 8
        dcb.Parity = 0
        dcb.StopBits = 0
        dcb.fBitFields = 0x00000001  # fBinary=1，禁用硬件流控
        if not k32.SetCommState(handle, ctypes.byref(dcb)):
            raise OSError(4, f"SetCommState 失败 (err={ctypes.get_last_error()})")

        timeouts = COMMTIMEOUTS(20, 0, 50, 0, 500)
        if not k32.SetCommTimeouts(handle, ctypes.byref(timeouts)):
            raise OSError(4, f"SetCommTimeouts 失败 (err={ctypes.get_last_error()})")

        k32.PurgeComm(handle, PURGE_TXABORT | PURGE_RXABORT | PURGE_TXCLEAR | PURGE_RXCLEAR)
        return k32, handle
    except Exception:
        k32.CloseHandle(handle)
        raise


def _read_window(k32, handle, wait_ms: int) -> bytes:
    """在硬超时窗口内读取串口回包，收到数据且静默 >80ms 提前结束。"""
    deadline = time.monotonic() + clamp_wait_ms(wait_ms) / 1000.0
    last_rx = None
    chunks: list[bytes] = []
    buf = ctypes.create_string_buffer(512)
    nread = wintypes.DWORD(0)

    while time.monotonic() < deadline:
        ok = k32.ReadFile(handle, buf, 512, ctypes.byref(nread), None)
        if not ok:
            err = ctypes.get_last_error()
            if err not in (0, 997):
                raise OSError(5, f"ReadFile 失败 (err={err})")
        if ok and nread.value > 0:
            chunks.append(buf.raw[: nread.value])
            last_rx = time.monotonic()
        else:
            if last_rx is not None and (time.monotonic() - last_rx) >= 0.08:
                break
            time.sleep(0.01)
    return b"".join(chunks)


def probe_serial(
    port: str,
    baud: int,
    steps: list[tuple[str, bytes]],
    wait_ms: int,
    listen_ms: int,
) -> dict:
    """打开串口、按步骤收发并在 finally 中确保关闭句柄。"""
    k32, handle = _open_win32(port, baud)
    records: list[dict] = []
    try:
        if listen_ms > 0:
            rx = _read_window(k32, handle, listen_ms)
            records.append(
                {
                    "tx": "(listen)",
                    "rx_text": rx.decode("utf-8", errors="replace"),
                    "rx_hex": rx.hex(" ").upper(),
                    "rx_len": len(rx),
                }
            )
        written = wintypes.DWORD(0)
        for label, payload in steps:
            t0 = time.monotonic()
            k32.PurgeComm(handle, PURGE_RXCLEAR)
            if not k32.WriteFile(handle, payload, len(payload), ctypes.byref(written), None):
                raise OSError(4, f"WriteFile 失败 (err={ctypes.get_last_error()})")
            if written.value != len(payload):
                raise OSError(4, f"WriteFile 短写: {written.value}/{len(payload)} 字节")
            rx = _read_window(k32, handle, wait_ms)
            records.append(
                {
                    "tx": label,
                    "rx_text": rx.decode("utf-8", errors="replace"),
                    "rx_hex": rx.hex(" ").upper(),
                    "rx_len": len(rx),
                    "elapsed_ms": int((time.monotonic() - t0) * 1000),
                }
            )
    finally:
        k32.CloseHandle(handle)
    return {"port": port, "baud": baud, "records": records}


def main() -> int:
    parser = argparse.ArgumentParser(description="零依赖 Windows 离线串口探针（支持 CH340 与硬超时）")
    parser.add_argument("--list", action="store_true", help="列出当前系统串口")
    parser.add_argument("--port", default="auto", help="串口号如 COM5，或 auto 自动识别唯一 CH340")
    parser.add_argument("--baud", type=int, default=115200, help="波特率，默认 115200")
    parser.add_argument("--eol", choices=("crlf", "lf", "none"), default="crlf", help="文本发送行尾")
    parser.add_argument("--send", action="append", default=[], help="发送文本指令（可多次传入）")
    parser.add_argument("--hex", action="append", default=[], help="发送 HEX 字节（可多次传入）")
    parser.add_argument("--wait-ms", type=int, default=400, help="每条指令最大等待毫秒 (50..5000)")
    parser.add_argument("--listen-ms", type=int, default=0, help="先静默监听毫秒 (0..5000)")
    parser.add_argument("--json", action="store_true", help="输出 JSON 格式")
    args = parser.parse_args()

    ports = list_ports()
    if args.list:
        if args.json:
            print(json.dumps(ports, ensure_ascii=False, indent=2))
        else:
            if not ports:
                print("(未检测到任何串口)")
            for p in ports:
                tag = "[CH340/USB-TTL]" if p["is_usb_ttl"] else ("[蓝牙串口]" if p["is_bluetooth"] else "")
                print(f"{p['port']:6s} {tag} {p['name']}".strip())
        return 0

    if not args.send and not args.hex and args.listen_ms <= 0:
        parser.error("请至少指定 --list、--listen-ms、--send 或 --hex 之一")

    try:
        port = pick_ch340_port(ports) if args.port.lower() == "auto" else args.port.upper()
    except RuntimeError as e:
        print(f"[ERR] {e}", file=sys.stderr)
        return 1

    steps: list[tuple[str, bytes]] = []
    for s in args.send:
        steps.append((s, encode_payload(s, args.eol)))
    for h in args.hex:
        steps.append((f"HEX:{h}", parse_hex_bytes(h)))

    try:
        res = probe_serial(port, args.baud, steps, args.wait_ms, args.listen_ms)
    except OSError as e:
        code = e.errno if isinstance(e.errno, int) and e.errno > 0 else 4
        print(e.strerror or str(e), file=sys.stderr)
        return code

    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print(f"=== {res['port']} @ {res['baud']} ===")
        for rec in res["records"]:
            rx_disp = repr(rec["rx_text"]) if rec["rx_len"] else "(无回包)"
            print(f"TX: {rec['tx']} -> RX({rec['rx_len']}B): {rx_disp}")
            if rec["rx_len"]:
                print(f"    HEX: {rec['rx_hex']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
