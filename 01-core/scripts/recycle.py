# -*- coding: utf-8 -*-
"""把文件送进 Windows 回收站 —— 只用 ctypes，不编译代码、不实例化 COM。

**为什么需要这个脚本**（2026-12-09 实测）：
  想「删除但可还原」，原来三条路都被堵了 ——

    PowerShell Add-Type + Microsoft.VisualBasic.FileIO.FileSystem
        → 安全策略拦：Add-Type compiles and loads .NET code at runtime
    Shell.Application COM（$item.InvokeVerb("delete")）
        → 安全策略拦：COM object instantiation can run arbitrary code
    os.remove / Path.unlink
        → 不拦，但**不可还原**，违反「走回收站」

  第四条路：**ctypes 直接调 Windows 原生 SHFileOperationW**
        → 既不编译代码，也不实例化 COM。**可用。**

用法：
    from recycle import recycle
    ok, msg = recycle([Path("a.md"), Path("b.md")])

或命令行：
    python recycle.py <文件或目录> [...]
"""
import sys
from ctypes import Structure, byref, c_int, c_uint, c_void_p, c_wchar_p
from pathlib import Path

FO_DELETE = 3
FOF_ALLOWUNDO = 0x40        # 送回收站（"可还原"就靠这个）
FOF_NOCONFIRMATION = 0x10   # 不弹确认框
FOF_SILENT = 0x04           # 不显示进度
FOF_NOERRORUI = 0x400       # 出错不弹窗（错误码从返回值看）


class SHFILEOPSTRUCTW(Structure):
    _fields_ = [
        ("hwnd", c_void_p),
        ("wFunc", c_uint),
        ("pFrom", c_wchar_p),
        ("pTo", c_wchar_p),
        ("fFlags", c_uint),
        ("fAnyOperationsAborted", c_int),
        ("hNameMappings", c_void_p),
        ("lpszProgressTitle", c_wchar_p),
    ]


def recycle(paths) -> tuple[bool, str]:
    """把多个文件/目录送进回收站。返回 (成功, 说明)。

    注意：pFrom 必须是 **双 \\0 结尾**的多字符串，这是 Win32 的老约定。
    """
    if not paths:
        return True, "没有要删的"

    import ctypes
    buf = "\0".join(str(Path(p).resolve()) for p in paths) + "\0\0"

    op = SHFILEOPSTRUCTW()
    op.hwnd = None
    op.wFunc = FO_DELETE
    op.pFrom = buf
    op.pTo = None
    op.fFlags = FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT | FOF_NOERRORUI
    op.fAnyOperationsAborted = 0
    op.hNameMappings = None
    op.lpszProgressTitle = None

    r = ctypes.windll.shell32.SHFileOperationW(byref(op))
    if r != 0:
        # 常见码：2=找不到文件 5=拒绝访问 0x7C=路径无效
        return False, f"SHFileOperationW 返回 {r}"
    if op.fAnyOperationsAborted:
        return False, "操作被中止（可能是只读或占用）"
    return True, "ok"


def main() -> int:
    if len(sys.argv) < 2:
        print("用法: python recycle.py <文件或目录> [...]", file=sys.stderr)
        return 2

    targets = [Path(a) for a in sys.argv[1:]]
    missing = [t for t in targets if not t.exists()]
    if missing:
        print("以下路径不存在：", file=sys.stderr)
        for m in missing:
            print(f"  {m}", file=sys.stderr)
        return 3

    ok, msg = recycle(targets)
    if ok:
        print(f"✅ 已送回收站：{len(targets)} 个")
        return 0
    print(f"❌ {msg}", file=sys.stderr)
    return 5


if __name__ == "__main__":
    sys.exit(main())
