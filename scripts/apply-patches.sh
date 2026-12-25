#!/usr/bin/env bash
# 按 patches/series 的顺序把补丁应用到一棵 KernelSU 源码树。
#
# 用法：scripts/apply-patches.sh <KernelSU 树> [--3way] [--kernel-only | --manager-only]
#   --3way         用 git apply -3（需要那棵树有 git 对象可对前像）
#   --kernel-only  只打内核侧（01、02）—— 只编内核的流水线用
#   --manager-only 只打管理器侧（03 及以后）—— 只编 APK 的流水线用
#
# 补丁清单只有 patches/series 一份；这里不再维护第二份列表。
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TARGET="${1:?用法: apply-patches.sh <KernelSU 树> [--3way] [--kernel-only|--manager-only]}"
shift || true

THREEWAY=0
SIDE=all
for arg in "$@"; do
  case "$arg" in
    --3way) THREEWAY=1 ;;
    --kernel-only) SIDE=kernel ;;
    --manager-only) SIDE=manager ;;
    *) echo "未知参数：$arg" >&2; exit 2 ;;
  esac
done

SERIES="$ROOT/patches/series"
[ -f "$SERIES" ] || { echo "错误：找不到 $SERIES" >&2; exit 1; }

cd "$TARGET"
applied=0
while read -r name _ || [ -n "${name:-}" ]; do
  case "$name" in ''|\#*) continue ;; esac
  if [ "$SIDE" = kernel ]; then
    case "$name" in 01-*|02-*) : ;; *) continue ;; esac
  elif [ "$SIDE" = manager ]; then
    case "$name" in 01-*|02-*) continue ;; esac
  fi
  patch="$ROOT/patches/$name.patch"
  [ -f "$patch" ] || { echo "错误：series 指向不存在的补丁 patches/$name.patch" >&2; exit 1; }
  echo "apply: $name"
  if [ "$THREEWAY" = 1 ]; then
    git apply -3 --index -p1 --whitespace=nowarn "$patch"
  else
    git apply -p1 --whitespace=nowarn "$patch"
  fi
  applied=$((applied + 1))
done < "$SERIES"
echo "已应用 $applied 个补丁（$SIDE）"