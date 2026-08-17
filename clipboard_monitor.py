#!/usr/bin/env python3
"""
微信收藏链接收集 — 实时抓取标题版（Mac / Windows / Linux 通用）
用法: python3 clipboard_monitor.py
- 自动检测系统，使用对应剪贴板命令
- 每复制一篇链接立刻从网页抓取标题
- 去重：按文章 /s/ 后的 ID 去重
- 结果保存为「### 标题\n链接」格式
兼容: macOS, Windows, Linux / 纯 Python 3 标准库，零依赖
"""
import subprocess, time, re, os, ssl, sys, platform
import urllib.request, urllib.error
import html as html_mod
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError

OS = platform.system()  # 'Darwin' (macOS) / 'Windows' / 'Linux'

# 跨平台桌面路径（Linux 中文 locale 可能是 ~/桌面）
OUTPUT = os.path.expanduser("~/Desktop/wechat_urls.txt")
if OS == 'Windows':
    OUTPUT = os.path.join(os.environ.get('USERPROFILE', os.path.expanduser('~')), 'Desktop', 'wechat_urls.txt')
elif OS == 'Linux':
    for d in ('~/Desktop', '~/桌面'):
        candidate = os.path.expanduser(d)
        if os.path.isdir(candidate):
            OUTPUT = os.path.join(candidate, 'wechat_urls.txt')
            break
    else:
        OUTPUT = os.path.expanduser('~/wechat_urls.txt')

URL_RE = re.compile(r'https?://[^\s"\u4e00-\u9fff\uff00-\uffef]+')


# ========== 剪贴板（跨平台） ==========

def read_clipboard():
    """读取系统剪贴板，Mac/Windows/Linux 自动适配"""
    try:
        if OS == 'Darwin':
            r = subprocess.run(['pbpaste'], capture_output=True, text=True, timeout=2)
        elif OS == 'Windows':
            r = subprocess.run(
                ['powershell', '-command', 'Get-Clipboard'],
                capture_output=True, text=True, timeout=3,
                creationflags=subprocess.CREATE_NO_WINDOW if hasattr(subprocess, 'CREATE_NO_WINDOW') else 0,
            )
        else:
            # Linux (wl-paste / xclip)
            for cmd in (['wl-paste'], ['xclip', '-selection', 'clipboard', '-o']):
                try:
                    r = subprocess.run(cmd, capture_output=True, text=True, timeout=2)
                    if r.returncode == 0:
                        break
                except FileNotFoundError:
                    continue
            else:
                return ""
        return r.stdout.strip() if r.returncode == 0 else ""
    except Exception:
        return ""


# ========== 标题抓取 ==========

def fetch_title(url, timeout=8):
    """
    从微信文章页面抓取标题。
    多重策略：og:title → msg_title → <title> → activity-name → JSON data
    """
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE

    try:
        req = urllib.request.Request(url, headers={
            'User-Agent': ('Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) '
                          'AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'),
            'Accept': 'text/html,application/xhtml+xml',
        })
        resp = urllib.request.urlopen(req, timeout=timeout, context=ctx)
        raw = resp.read().decode('utf-8', errors='replace')
    except Exception:
        return None

    patterns = [
        (r'<meta[^>]*property="og:title"[^>]*content="([^"]+)"', False),
        (r"var\s+msg_title\s*=\s*'([^']+)'", False),
        (r'var\s+msg_title\s*=\s*"([^"]+)"', False),
        (r'<title>([^<]+)</title>', False),
        (r'id="activity-name"[^>]*>\s*([^<]+)', True),
        (r'class="rich_media_title[^"]*"[^>]*>\s*([^<]+)', True),
        (r'"title"\s*:\s*"([^"]+)"', False),
    ]

    for pat, is_dotall in patterns:
        flags = re.DOTALL if is_dotall else 0
        m = re.search(pat, raw, flags)
        if m:
            title = html_mod.unescape(m.group(1).strip())
            title = re.sub(r'<[^>]+>', '', title).strip()
            title = re.sub(r'\s+', ' ', title)
            if len(title) >= 2:
                return title
    return None


# ========== 去重 ==========

def url_key(url):
    m = re.search(r'/s/([A-Za-z0-9_-]+)', url)
    if m:
        return m.group(1)
    m = re.search(r'[?&]sn=([A-Za-z0-9]+)', url)
    if m:
        return m.group(1)
    clean = re.sub(r'[?&](mpshare|scene|srcid|sharer_shareinfo|sharer_shareinfo_first)=[^&#]+', '', url)
    return clean.rstrip('#rd')


# ========== 主流程 ==========

def finish(entries):
    """Ctrl+C 收尾：重试标题 → 写文件 → 自动启动下载 → 自动打开文件夹"""
    print()
    print(f"  📄 共收集 {len(entries)} 篇")
    print()

    # 重试失败的标题
    retry_count = 0
    for i, (t, url) in enumerate(entries):
        if t is None:
            print(f"  [{i+1}] 重试标题...", end=' ', flush=True)
            try:
                with ThreadPoolExecutor(max_workers=1) as ex:
                    future = ex.submit(fetch_title, url, 12)
                    t = future.result(timeout=15)
            except Exception:
                pass
            if t:
                entries[i] = (t, url)
                print(f"✅ {t}")
                retry_count += 1
            else:
                print(f"❌ 仍然失败")
            time.sleep(0.3)

    if retry_count:
        print(f"  🔄 重试成功 {retry_count} 篇")
    print()

    # 写入文件
    missing = 0
    with open(OUTPUT, 'w') as f:
        for title, url in entries:
            if title:
                f.write(f"### {title}\n{url}\n\n")
            else:
                f.write(f"{url}\n\n")
                missing += 1

    print("=" * 55)
    print(f"  ✅ {len(entries)} 篇文章已保存")
    if missing:
        print(f"  ⚠️  {missing} 篇未能获取标题（链接已保存）")
    print(f"  📄 {OUTPUT}")
    print("=" * 55)

    # 自动启动下载（下载完自动打开文件夹）
    if not entries:
        print("\n  ⚠️  未收集到任何链接，跳过下载。")
        return
    print("\n  🚀 自动开始下载（已导出的自动跳过）...")
    print()
    try:
        from download_markdown import run_download, default_out_dir
        run_download(OUTPUT, default_out_dir())
    except KeyboardInterrupt:
        print("\n  ⏹️  下载已中断（链接已保存，已下载的不会重复下载）")
        print("     再次敲 wxc 可继续，或按 Enter 进入下一批。")
        raise
    except Exception as e:
        print(f"  ❌ 自动下载失败: {e}")
        print("  可手动执行: python3 download_markdown.py <urls文件> [输出目录]")

def collect_once():
    """收集一批链接：监听剪贴板 → Ctrl+C 收尾（自动下载）"""
    with open(OUTPUT, 'w') as f:
        f.write('')

    last = read_clipboard()
    seen = set()
    entries = []

    print("=" * 55)
    print(f"  微信收藏链接收集器（{OS} 版 · 实时标题）")
    print("=" * 55)
    print()
    print("  操作：微信收藏 → 右键文章 → 复制链接")
    print("  效果：每篇自动显示标题 + 链接")
    print("  结束：全部完成后按 Ctrl+C（自动开始下载）")
    print()

    try:
        while True:
            time.sleep(0.5)
            cur = read_clipboard()
            if cur == last or not cur:
                continue
            last = cur

            m = URL_RE.search(cur)
            if not m:
                preview = cur[:80].replace('\n', ' ')
                print(f"  ⚠️  非链接: {preview}")
                continue

            url = m.group(0).rstrip('"\'。，,;；')
            key = url_key(url)

            if key in seen:
                print(f"  ⏭️  已跳过（重复）")
                continue

            seen.add(key)
            idx = len(entries) + 1

            print(f"  [{idx}] 获取标题...", end=' ', flush=True)
            title = None
            try:
                with ThreadPoolExecutor(max_workers=1) as ex:
                    future = ex.submit(fetch_title, url, 8)
                    title = future.result(timeout=10)
            except (FuturesTimeoutError, Exception):
                pass

            if title:
                print(f"✅ {title}")
            else:
                print(f"⚠️  未能获取标题（Ctrl+C 后重试）")

            entries.append((title, url))

    except KeyboardInterrupt:
        finish(entries)


def main():
    """循环收集：每批 Ctrl+C 自动下载后，按 Enter 继续下一批，q 退出"""
    while True:
        try:
            collect_once()
        except KeyboardInterrupt:
            # 下载中途按 Ctrl+C：finish 已打印提示，这里干净退出
            break
        # 询问是否继续（下载已在 finish 内完成）
        try:
            again = input("\n👉 按 Enter 继续收集下一批（或输入 q 退出）: ")
        except (KeyboardInterrupt, EOFError):
            print("\n👋 已退出。下次随时敲 wxc 重新开始。")
            break
        if again.strip().lower() in ('q', 'quit', 'exit'):
            print("👋 已退出。下次随时敲 wxc 重新开始。")
            break
        print()


if __name__ == '__main__':
    main()
