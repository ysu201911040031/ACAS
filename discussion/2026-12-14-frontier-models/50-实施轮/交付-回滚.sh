#!/bin/sh
# ACAS 改进回滚脚本
#
# 用法：
#   sh 交付-回滚.sh            只回滚，不备份
#   sh 交付-回滚.sh --backup   先备份当前改动再回滚
#
# 回滚后应验证：
#   git status --porcelain    → 只剩 ?? discussion/
#   md5sum 01-core/scripts/orchestrate.py
#     → d61c169ab063d2f1ae70ac2c232509ed（HEAD 版本）

set -e
cd "$(dirname "$0")/../../../../../.."
ROOT=$(pwd)
echo "仓库：$ROOT"

if [ "$1" = "--backup" ]; then
  TS=$(date +%Y%m%d-%H%M%S)
  D="discussion/2026-12-14-frontier-models/50-实施轮/30-补丁/rollback-$TS"
  mkdir -p "$D"
  for f in 01-core/scripts/orchestrate.py \
           01-core/features/ref-commands/FEATURE.md \
           02-proof/features/proof-three-checks/FEATURE.md \
           QUICKSTART.md; do
    cp "$f" "$D/$(echo "$f" | tr '/' '_')"
  done
  echo "已备份到：$D"
fi

# 只回滚这四个文件，不动 discussion/
git checkout -- \
  01-core/scripts/orchestrate.py \
  01-core/features/ref-commands/FEATURE.md \
  02-proof/features/proof-three-checks/FEATURE.md \
  QUICKSTART.md

echo
echo "回滚完成。校验："
git status --porcelain
echo -n "orchestrate.py md5: "
md5sum 01-core/scripts/orchestrate.py | cut -d' ' -f1
echo "（HEAD 版本应为 d61c169ab063d2f1ae70ac2c232509ed）"
