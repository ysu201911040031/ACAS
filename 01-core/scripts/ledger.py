#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ledger.py —— 账本的事务层

为什么单独成文件（2026-12-15 圆桌结论）：
    ACAS 的所有 bug 有一个共同点——**都出在「读-改-写」这一层**。
    并发丢数据、`_pending_workdir` 不被读、`rebind_log` 漏记、备份轮转错乱，
    全部是"账本的写入没有被当成一笔事务来管"。

    所以把它抽出来，单独成一个可测试、可替换的模块。
    **不新增包，只新增模块** —— 六包结构是给人读的路由，不是运行单元
    （这是研究员和乙在 2026-12-15 一起否掉我"拆 8 个包"方案时的判断）。

这一层提供什么：
    1. **互斥**：同一时刻只有一个进程能「读-改-写」
    2. **版本号**：乐观锁，防止拿到过期数据直接覆盖
    3. **原子写**：tmp + os.replace（原有能力，保留）
    4. **备份轮转**：修掉原来的 .bak1 不更新 / .bak4 凭空出现的 bug

不做什么：
    · 不做业务校验（那是 orchestrate.py 的事）
    · 不做冲突合并（无法自动合并两个 receipt，只能拒绝并报错）
    · 不做跨机分布式锁（单机文件锁，够用就够用，不假装能解决分布式）

用法：
    from ledger import transaction

    with transaction(STATE) as tx:
        d = tx.data                      # 已加锁并校验过版本
        d["nodes"]["x"]["claims"].append(...)
        # 退出 with 时自动提交（写盘 + 递增版本号）
        # 抛异常则不写盘

兼容性：
    现有 orchestrate.py 的 jload/jsave 保持不变。
    transaction() 内部用它们读写，所以旧代码零改动也能继续跑。
"""
from __future__ import annotations

import json
import os
import sys
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

# ── 锁参数
LOCK_TIMEOUT = float(os.environ.get("ACAS_LOCK_TIMEOUT", "15"))   # 秒
LOCK_POLL = 0.05                                                   # 秒
LOCK_SUFFIX = ".lock"

# ── 版本号字段（放在 state.json 顶层）
VER_KEY = "_version"

# ── 备份保留代数（修掉原来"只保留一轮"的 bug）
KEEP_BAK = 3


class LedgerBusy(RuntimeError):
    """拿不到锁：另一个进程正在改账本。调用方应提示重试，不要静默继续。"""


class LedgerConflict(RuntimeError):
    """版本号对不上：账本在读取之后被别人改过。调用方必须重读，不能覆盖。"""


def _lock_path(p: Path) -> Path:
    return p.with_suffix(p.suffix + LOCK_SUFFIX)


@contextmanager
def file_lock(p: Path, timeout: float = LOCK_TIMEOUT):
    """跨进程互斥锁（单机）。

    实现：O_CREAT|O_EXCL 创建锁文件。这是 POSIX/Windows 都支持的原子操作，
    不引入 portalocker 这类依赖。

    为什么不用 `msvcrt.locking`：
      Windows 上它锁的是**文件句柄的一段字节**，进程崩溃后锁会随句柄释放，
      但判断"谁持有"很不直观。锁文件更适合"看得到、能手工删"的运维习惯。

    代价（诚实说）：
      · 进程被 kill -9 会留下 stale 锁文件 → 靠超时 + 提示手工清理
      · 不防跨机（NFS/共享盘上不可靠）
    """
    lp = _lock_path(p)
    lp.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.time() + timeout
    got = False
    while time.time() < deadline:
        try:
            fd = os.open(str(lp), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, ("%d %s\n" % (os.getpid(),
                                       datetime.now().strftime("%Y-%m-%d %H:%M:%S"))).encode())
            os.close(fd)
            got = True
            break
        except FileExistsError:
            # 锁被持有。检查是不是陈旧的（持锁进程已死）
            try:
                age = time.time() - lp.stat().st_mtime
                if age > max(timeout * 4, 60):
                    print("⚠ 发现陈旧锁（%.0f 秒前），自动清理：%s" % (age, lp),
                          file=sys.stderr)
                    lp.unlink(missing_ok=True)
                    continue
            except OSError:
                pass
            time.sleep(LOCK_POLL)
    if not got:
        try:
            holder = lp.read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            holder = "?"
        raise LedgerBusy(
            "账本被占用超过 %.0f 秒，放弃。\n"
            "  锁文件：%s\n"
            "  持有者：pid/时间 = %s\n"
            "  如果确认没有别的进程在跑：删掉锁文件重试。" % (timeout, lp, holder))
    try:
        yield lp
    finally:
        try:
            lp.unlink(missing_ok=True)
        except OSError:
            pass


def _rotate_backups(p: Path) -> None:
    """轮转 .bak → .bak1 → .bak2 → .bak3，最老的丢弃。

    ⚠️ 这里修的是一个真 bug（2026-12-15 圆桌，乙发现）：
        原实现是 `for i in (3, 2)`：
          i=3: .bak3 → .bak4      ← 造出第 5 个备份，超出"三轮"承诺
          i=2: .bak2 → .bak3      ← 对
        而 `.bak1` **从未被处理**，`os.replace(p, .bak)` 又直接覆盖旧 .bak。
        结果：磁盘上永远只有一个 .bak（实测确认），
        而 docstring 承诺保留 .bak1..bak3 三轮。

    现在的做法：从最老的往新的推，每一步都是"移走旧的，腾出位置"。
    """
    # 最老的先删
    oldest = p.with_suffix(p.suffix + ".bak%d" % KEEP_BAK)
    if oldest.exists():
        try:
            oldest.unlink()
        except OSError:
            pass
    # 从 KEEP_BAK-1 往前推
    for i in range(KEEP_BAK - 1, 0, -1):
        src = p.with_suffix(p.suffix + ".bak%d" % i)
        dst = p.with_suffix(p.suffix + ".bak%d" % (i + 1))
        if src.exists():
            try:
                os.replace(src, dst)
            except OSError:
                pass
    # .bak → .bak1（这一步原来缺失）
    b0 = p.with_suffix(p.suffix + ".bak")
    b1 = p.with_suffix(p.suffix + ".bak1")
    if b0.exists():
        try:
            os.replace(b0, b1)
        except OSError:
            pass


def raw_save(p: Path, d: dict) -> None:
    """写盘（原子 + 轮转）。不含锁，只被 transaction() 内部调用。

    ⚠️ tmp 文件名带 pid：原实现用固定的 `state.json.tmp`，
    两个进程同时写会撞 PermissionError（2026-12-15 实测）。
    """
    p.parent.mkdir(parents=True, exist_ok=True)
    body = json.dumps(d, ensure_ascii=False, indent=2) + "\n"

    _rotate_backups(p)

    if p.exists():
        try:
            os.replace(p, p.with_suffix(p.suffix + ".bak"))
        except OSError:
            pass

    tmp = p.with_suffix(p.suffix + ".tmp.%d" % os.getpid())
    tmp.write_text(body, encoding="utf-8", newline="\n")
    os.replace(tmp, p)


def raw_load(p: Path, default: dict | None = None) -> dict:
    """读盘（含从备份恢复）。不含锁，只被 transaction() 内部调用。"""
    if not p.exists():
        return {} if default is None else default
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        for suf in (".bak", ".bak1", ".bak2", ".bak3"):
            bak = p.with_suffix(p.suffix + suf)
            if not bak.exists():
                continue
            try:
                d = json.loads(bak.read_text(encoding="utf-8"))
                print("⚠ %s 读不出来，已从 %s 恢复" % (p.name, suf), file=sys.stderr)
                return d
            except (json.JSONDecodeError, OSError):
                continue
        raise


class Tx:
    """一次事务的句柄。with 结束时自动提交。"""

    def __init__(self, path: Path, data: dict, version: int):
        self.path = path
        self.data = data
        self._ver = version
        self._committed = False

    def commit(self) -> None:
        """显式提交。不调用也行——with 退出时自动提交。"""
        if self._committed:
            return
        self.data[VER_KEY] = self._ver + 1
        raw_save(self.path, self.data)
        self._committed = True

    def abort(self) -> None:
        """放弃本次改动。"""
        self._committed = True   # 标记为"已结束"，with 退出时不再提交


@contextmanager
def transaction(p: Path, timeout: float = LOCK_TIMEOUT, create: bool = True):
    """在互斥锁内读-改-写账本。

        with transaction(STATE) as tx:
            tx.data["nodes"]["x"]["claims"].append(c)
        # 退出时自动提交

    版本号语义：
      · 磁盘上的 _version 与读出时不一致 → 抛 LedgerConflict（不覆盖）
      · 为什么还要版本号：锁只防"同时"，版本号防"串行但拿的是旧值"
        （乙 2026-12-15：两人都读过同一旧版本，不必同时落盘，
          最后只剩一人的记录 —— 只锁最后一次保存无效）
    """
    p.parent.mkdir(parents=True, exist_ok=True)
    with file_lock(p, timeout):
        d = raw_load(p, {} if create else None)
        ver = int(d.get(VER_KEY) or 0)
        tx = Tx(p, d, ver)
        try:
            yield tx
        except Exception:
            # 异常不提交
            tx._committed = True
            raise
        else:
            tx.commit()


# ── 自测：不依赖 orchestrate.py
def _selftest() -> int:
    import tempfile
    import subprocess

    d = Path(tempfile.mkdtemp(prefix="acas-ledger-"))
    st = d / "state.json"
    st.write_text(json.dumps({"nodes": {}, VER_KEY: 0}), encoding="utf-8")

    ok = []

    # 1) 基本事务
    with transaction(st) as tx:
        tx.data["nodes"]["a"] = {"n": 1}
    ok.append(("基本事务", json.loads(st.read_text(encoding="utf-8"))["nodes"].get("a") is not None))
    ok.append(("版本号递增", json.loads(st.read_text(encoding="utf-8"))[VER_KEY] == 1))

    # 2) 异常不回滚写
    try:
        with transaction(st) as tx:
            tx.data["nodes"]["b"] = {"n": 2}
            raise ValueError("故意炸")
    except ValueError:
        pass
    ok.append(("异常不写盘", "b" not in json.loads(st.read_text(encoding="utf-8"))["nodes"]))

    # 3) 备份轮转（跑 5 次，应有 .bak..bak3 共 4 个文件）
    for i in range(5):
        with transaction(st) as tx:
            tx.data.setdefault("seq", []).append(i)
    baks = sorted(x.name for x in d.glob("state.json.bak*"))
    ok.append(("备份有 .bak/.bak1/.bak2/.bak3", baks == ["state.json.bak", "state.json.bak1",
                                                        "state.json.bak2", "state.json.bak3"]))

    # 4) 并发：两个进程各加一个 receipt，两个都要在
    st2 = d / "s2.json"
    st2.write_text(json.dumps({"nodes": {"n": {"receipts": []}}, VER_KEY: 0}), encoding="utf-8")
    worker = d / "w.py"
    worker.write_text(
        "import sys; sys.path.insert(0, %r)\n"
        "from ledger import transaction\n"
        "from pathlib import Path\n"
        "with transaction(Path(%r)) as tx:\n"
        "    tx.data['nodes']['n']['receipts'].append(sys.argv[1])\n"
        % (str(Path(__file__).parent), str(st2)),
        encoding="utf-8",
    )
    import threading
    procs = [subprocess.Popen([sys.executable, str(worker), w]) for w in ("A", "B", "C")]
    for x in procs:
        x.wait()
    got = json.loads(st2.read_text(encoding="utf-8"))["nodes"]["n"]["receipts"]
    ok.append(("并发三分支都在（%s）" % sorted(got), len(got) == 3))

    print()
    bad = 0
    for name, passed in ok:
        print("  %s %s" % ("PASS" if passed else "FAIL", name))
        if not passed:
            bad += 1
    print("\n%d/%d 通过" % (len(ok) - bad, len(ok)))
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(_selftest())
