#!/bin/bash
# ============================================================
#  微信收藏文章 → Markdown 批量导出（Mac / Linux）
# ============================================================
#  用法:
#    chmod +x export.sh
#    ./export.sh
#
#  流程（全部自动）:
#    启动 → 复制链接 → Ctrl+C → 自动下载 → 自动打开文件夹
# ============================================================

DIR="$(cd "$(dirname "$0")" && pwd)"

echo "============================================"
echo "  微信收藏 → Markdown 批量导出"
echo "============================================"
echo ""
echo "请操作微信："
echo "  收藏 → 右键文章 → 复制链接（逐一操作）"
echo "  全部完成后切回这里按 Ctrl+C"
echo "  （Ctrl+C 后自动下载，下载完自动打开文件夹）"
echo ""

# 自动检测 Python 3
PYTHON=""
for cmd in python3 python; do
    if command -v "$cmd" &>/dev/null; then
        ver=$("$cmd" --version 2>&1)
        if [[ "$ver" == *"Python 3"* ]]; then
            PYTHON="$cmd"
            break
        fi
    fi
done

if [ -z "$PYTHON" ]; then
    echo "❌ 未找到 Python 3！请先安装 Python 3"
    echo "   macOS: brew install python3"
    exit 1
fi

echo "[检测到: $PYTHON]"
echo ""

# monitor 内已内置完整流程：收集 → Ctrl+C 收尾 → 自动下载 → 自动打开文件夹
# Ctrl+C 退出码 130，其他错误退出码非零
$PYTHON "$DIR/clipboard_monitor.py"
PHASE1_EXIT=$?

if [ $PHASE1_EXIT -ne 0 ] && [ $PHASE1_EXIT -ne 130 ]; then
    echo ""
    echo "❌ 异常退出（错误码: $PHASE1_EXIT）"
    exit $PHASE1_EXIT
fi
