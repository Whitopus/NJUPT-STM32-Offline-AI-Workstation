import argparse
import json
import os
from pathlib import Path, PureWindowsPath
import re
import shutil
import stat
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from xml.etree import ElementTree as ET

from file_io import decode_text, write_text_atomic

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "work"
RUNS = ROOT / "runs"


def resolve_uv4() -> Path:
    """按环境变量、常见安装目录与 PATH 自动探测 Keil UV4.exe。"""
    env_val = os.environ.get("KEIL_UV4", "").strip()
    if env_val:
        p = Path(env_val)
        if p.is_file():
            return p
    for candidate in (
        Path(r"C:\Keil_v5\UV4\UV4.exe"),
        Path(r"D:\Keil_v5\UV4\UV4.exe"),
        Path(r"E:\Keil_v5\UV4\UV4.exe"),
        Path(r"C:\Program Files (x86)\Keil_v5\UV4\UV4.exe"),
        Path(r"C:\Keil\UV4\UV4.exe"),
    ):
        if candidate.is_file():
            return candidate
    which_uv4 = shutil.which("UV4.exe")
    if which_uv4:
        return Path(which_uv4)
    return Path(env_val or r"C:\Keil_v5\UV4\UV4.exe")


UV4 = resolve_uv4()
SIZES = re.compile(r"Program Size:\s*Code=(\d+)\s+RO-data=(\d+)\s+RW-data=(\d+)\s+ZI-data=(\d+)")
COUNTS = re.compile(r"(\d+)\s+Error\(s\),\s+(\d+)\s+Warning\(s\)\.")


def beneath(path, parent):
    resolved, boundary = path.resolve(), parent.resolve()
    if resolved == boundary or not resolved.is_relative_to(boundary):
        raise ValueError(f"Path must be inside {boundary}: {path}")
    return resolved


GENERATED_KEIL_DIRS = ("Objects", "Listings", "DebugConfig", "RTE")
_WINDOWS_DEVICE = re.compile(r"(?:CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])(?:\..*)?$", re.I)


def stage_path(parent: Path, value: str, role: str) -> Path:
    """Check the lexical relative path without opening possibly locked build output."""
    path = PureWindowsPath(value)
    if (path.anchor or any(char in value for char in '$%:*?"<>|\r\n')
            or any(part != ".." and (part.endswith((" ", ".")) or _WINDOWS_DEVICE.fullmatch(part))
                   for part in path.parts)):
        raise ValueError(f"{role} 必须为工程内相对路径: {value}")
    resolved = Path(os.path.abspath(parent.joinpath(*path.parts)))
    if not resolved.is_relative_to(parent):
        raise ValueError(f"{role} 越过工程边界: {value}")
    return resolved


def snapshot_project(source: Path, target: Path, ignored: set[Path]) -> None:
    root_names = {name.casefold() for name in GENERATED_KEIL_DIRS}

    def ignore(directory, names):
        parent = Path(directory)
        skipped = []
        for name in names:
            file = parent / name
            if (file in ignored or (parent == source and name.casefold() in root_names)
                    or name.casefold() == "nul" or ".uvguix." in name.casefold()
                    or file.suffix.lower() in {".axf", ".hex", ".elf", ".uvguix", ".uvoptx", ".lock"}):
                skipped.append(name)
                continue
            mode = file.lstat()
            if stat.S_ISLNK(mode.st_mode) or getattr(mode, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                raise ValueError(f"Build workspace must not contain source links: {file}")
        return skipped

    shutil.copytree(source, target, ignore=ignore)


def project_options(project, name):
    xml = ET.parse(project)
    targets = xml.findall("./Targets/Target")
    selected = [t for t in targets if t.findtext("TargetName") == name] if name else targets
    if len(selected) != 1:
        names = ", ".join(t.findtext("TargetName", "") for t in targets)
        raise ValueError(f"Specify one valid target: {names}")
    target = selected[0]
    common = target.find("TargetOption/TargetCommonOption")
    if common is None:
        raise ValueError("Missing Keil TargetCommonOption")
    name = target.findtext("TargetName", "")
    if not name or any(char in name for char in '"\r\n'):
        raise ValueError("Invalid target name")
    output = stage_path(project.parent, common.findtext("OutputDirectory") or "Objects", "OutputDirectory")
    listing = stage_path(project.parent, common.findtext("ListingPath") or "Listings", "ListingPath")
    if project.parent in {output, listing} or project.is_relative_to(output) or project.is_relative_to(listing):
        raise ValueError("Keil 生成目录必须与项目文件分开")
    for item in target.iter():
        if re.fullmatch(r"RunUserProg[12]", item.tag) and (item.text or "").strip() != "0":
            raise ValueError("Disable Keil pre/post-build commands before using this builder")
        if item.tag in {"FilePath", "ScatterFile", "IncludePath", "LibPath", "LibraryPath", "LinkerInputFile"} and item.text:
            for value in filter(None, (v.strip() for v in item.text.split(";"))):
                candidate = stage_path(project.parent, value, item.tag)
                parts = candidate.relative_to(project.parent).parts
                if (candidate.is_relative_to(output) or candidate.is_relative_to(listing)
                        or (parts and parts[0].casefold() in {name.casefold() for name in GENERATED_KEIL_DIRS})):
                    raise ValueError(f"{item.tag} 引用了隔离构建会跳过的生成目录: {value}")
    filename = common.findtext("OutputName", "")
    if (not filename or PureWindowsPath(filename).name != filename or filename in {".", ".."}
            or _WINDOWS_DEVICE.fullmatch(filename) or filename.endswith((" ", "."))
            or any(c in filename for c in ':*"<>|?%$\\/\r\n')):
        raise ValueError("Expected OutputName to be a simple basename")
    if common.findtext("CreateLib", "0") == "1" or common.findtext("CreateExecutable", "1") != "1":
        raise ValueError("Expected a Keil application target")
    return target, common, output, listing, filename


def parse_summary(log):
    counts = COUNTS.findall(log)
    sizes = SIZES.findall(log)
    errors, warnings = map(int, counts[-1]) if counts else (None, None)
    memory = None
    if sizes:
        code, ro, rw, zi = map(int, sizes[-1])
        memory = {"code_bytes": code, "ro_bytes": ro, "rw_bytes": rw, "zi_bytes": zi,
                  "flash_image_bytes": code + ro + rw, "static_ram_bytes": rw + zi}
    return errors, warnings, memory


def validate_hex(path):
    records = path.read_text(encoding="ascii").splitlines()
    if not records or records[-1].upper() != ":00000001FF":
        raise ValueError("Missing Intel HEX EOF record")
    has_data = False
    for line in records:
        if not line.startswith(":") or not re.fullmatch(r"[0-9a-fA-F]+", line[1:]):
            raise ValueError("Malformed Intel HEX record")
        record = bytes.fromhex(line[1:])
        if len(record) < 5 or record[0] + 5 != len(record) or sum(record) % 256:
            raise ValueError("Invalid Intel HEX length or checksum")
        has_data |= record[3] == 0 and record[0] > 0
    if not has_data:
        raise ValueError("Intel HEX has no data records")


def build(project, target_name=None, timeout=90):
    project = beneath(project, WORK)
    if project.suffix.lower() != ".uvprojx" or not project.is_file():
        raise ValueError("Expected an existing .uvprojx under work/")
    if not 1 <= timeout <= 600:
        raise ValueError("超时时间必须在 1–600 s 之间")
    uv4 = UV4 if UV4.is_file() else resolve_uv4()
    if not uv4.is_file():
        raise ValueError("未找到 Keil UV4.exe，请安装 Keil MDK 5 或设置环境变量 KEIL_UV4 指向 UV4.exe 完整路径")
    target, common, output, listing, filename = project_options(project, target_name)
    name = target.findtext("TargetName")
    device = common.findtext("Device")
    folder = RUNS / (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8])
    stage = folder / "project"
    folder.mkdir(parents=True)
    snapshot_project(project.parent, stage, {output, listing})
    for generated_dir in GENERATED_KEIL_DIRS:
        (stage / generated_dir).mkdir(exist_ok=True)
    staged_out = stage / output.relative_to(project.parent)
    staged_out.mkdir(parents=True, exist_ok=True)
    (stage / listing.relative_to(project.parent)).mkdir(parents=True, exist_ok=True)
    log = folder / "keil.log"
    result = {"ok": False, "project": str(project), "target": name, "device": device,
              "compiler_selected": target.findtext("pCCUsed"), "log": None, "run": str(folder),
              "exit_code": None, "errors": None, "warnings": None, "memory": None, "artifacts": {}}

    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    environment = os.environ.copy()
    # Request the current token only, without changing system compatibility settings.
    environment['__COMPAT_LAYER'] = 'RunAsInvoker'
    process = subprocess.Popen([str(uv4), "-r", str(stage / project.name), f"-t{name}", f"-o{log}"],
                               cwd=stage, creationflags=flags, env=environment)
    try:
        result["exit_code"] = process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        subprocess.run(["taskkill.exe", "/T", "/F", "/PID", str(process.pid)], capture_output=True,
                       creationflags=flags, timeout=10, check=False)
        if process.poll() is None:
            process.kill()
        process.wait(timeout=5)
        result["failure"] = "Keil rebuild timed out"
    if log.is_file():
        raw_log = log.read_bytes()
        try:
            content = decode_text(raw_log)
        except UnicodeError:
            content = raw_log.decode("utf-8", errors="replace")
        write_text_atomic(folder / "keil.utf8.log", content)
        result["log"] = str(folder / "keil.utf8.log")
        errors, warnings, memory = parse_summary(content)
        result.update(errors=errors, warnings=warnings, memory=memory)
        compiler = re.search(r"Using Compiler '([^']+)'", content)
        result["compiler_observed"] = compiler[1] if compiler else None
        if "failure" not in result:
            if errors is None or not compiler:
                result["failure"] = "Keil log missing compiler, summary, or size evidence"
            elif errors != 0 or result["exit_code"] != (1 if warnings else 0):
                result["failure"] = "Keil diagnostics or exit code indicate failure"
            elif memory is None:
                result["failure"] = "Successful link did not report program size"
            elif device == "STM32F103C8" and (memory["flash_image_bytes"] > 65536 or memory["static_ram_bytes"] > 20480):
                result["failure"] = "Keil size summary exceeds device capacity"
            else:
                try:
                    axf = staged_out / (filename + ".axf")
                    with axf.open("rb") as stream:
                        if stream.read(4) != b"\x7fELF":
                            raise ValueError("AXF is not an ELF file")
                    artifacts = {"axf": {"path": str(axf), "bytes": axf.stat().st_size, "mtime_ns": axf.stat().st_mtime_ns}}
                    if common.findtext("CreateHexFile", "0") == "1":
                        hex_file = staged_out / (filename + ".hex")
                        validate_hex(hex_file)
                        artifacts["hex"] = {"path": str(hex_file), "bytes": hex_file.stat().st_size,
                                            "mtime_ns": hex_file.stat().st_mtime_ns}
                    result.update(ok=True, artifacts=artifacts)
                except (OSError, ValueError) as exc:
                    result["failure"] = str(exc)
    else:
        result.setdefault("failure", f"Keil 未生成构建日志（进程退出 {result['exit_code']}，目标 {name}）")
    write_text_atomic(folder / "result.json", json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    return result


def main():
    parser = argparse.ArgumentParser(description="Isolate and rebuild an MDK application. No hardware actions.")
    parser.add_argument("project", type=Path)
    parser.add_argument("--target")
    parser.add_argument("--timeout", type=int, default=90)
    args = parser.parse_args()
    try:
        result = build(args.project, args.target, args.timeout)
    except (ValueError, OSError, ET.ParseError, subprocess.SubprocessError) as exc:
        message = str(exc)
        if getattr(exc, "winerror", None) == 740:
            message += "。Keil 要求管理员启动；请检查该程序的兼容性设置或使用可在当前权限运行的安装。"
        elif isinstance(exc, PermissionError):
            message += "。请确认项目源码和 runs 目录对当前 Windows 用户可访问。"
        result = {"ok": False, "failure": message}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
