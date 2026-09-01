#!/usr/bin/env python3
"""
微信文章批量下载为 Markdown
用法: python3 download_markdown.py <urls文件> <输出目录>

支持的输入格式：
  - 纯链接（一行一个）
  - 标题+链接（### 标题\n链接）
"""

import sys, os, re, ssl, time, platform, subprocess, hashlib, base64
import urllib.request
import urllib.error
import html as html_mod

OS = platform.system()  # 'Darwin' / 'Windows' / 'Linux'

def fetch_page(url, timeout=15):
    """抓取微信文章页面 HTML"""
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE

    headers = {
        'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) '
                      'AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
        'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
    }
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
        return resp.read().decode('utf-8', errors='replace')

def extract_title(html_text):
    """多策略提取文章标题（与 clipboard_monitor 对齐）"""
    patterns = [
        # 1. og:title — 最可靠
        (r'<meta[^>]*property="og:title"[^>]*content="([^"]+)"', False),
        # 2. JS 变量 msg_title
        (r"var\s+msg_title\s*=\s*'([^']+)'", False),
        (r'var\s+msg_title\s*=\s*"([^"]+)"', False),
        # 3. 网页 <title>
        (r'<title>([^<]+)</title>', False),
        # 4. rich_media_title / activity-name
        (r'id="activity-name"[^>]*>\s*([^<]+)', True),
        (r'class="rich_media_title[^"]*"[^>]*>\s*([^<]+)', True),
        # 5. JSON 内嵌 data
        (r'"title"\s*:\s*"([^"]+)"', False),
    ]

    for pat, is_dotall in patterns:
        flags = re.DOTALL if is_dotall else 0
        m = re.search(pat, html_text, flags)
        if m:
            title = html_mod.unescape(m.group(1).strip())
            title = re.sub(r'<[^>]+>', '', title).strip()
            title = re.sub(r'\s+', ' ', title)
            if len(title) > 2 and title != '微信公众平台':
                return title

    return None

def extract_author(html_text):
    """提取公众号名称"""
    patterns = [
        r'<meta[^>]*property="og:article:author"[^>]*content="([^"]+)"',
        r'var\s+nickname\s*=\s*[\'"]([^\'"]+)[\'"]',
        r'id="js_name"[^>]*>(.*?)<',
        r'class="rich_media_meta_nickname"[^>]*>(.*?)<',
    ]
    for pat in patterns:
        m = re.search(pat, html_text, re.DOTALL)
        if m:
            author = html_mod.unescape(m.group(1).strip())
            author = re.sub(r'<[^>]+>', '', author)
            if author:
                return author
    return None

def extract_cover(html_text):
    """提取文章封面图 URL（og:image / msg_cdn_url）"""
    patterns = [
        r'<meta[^>]*property="og:image"[^>]*content="([^"]+)"',
        r'<meta[^>]*content="([^"]+)"[^>]*property="og:image"',
        r'var\s+msg_cdn_url\s*=\s*[\'"]([^\'"]+)[\'"]',
    ]
    for pat in patterns:
        m = re.search(pat, html_text)
        if m:
            return html_mod.unescape(m.group(1).strip())
    return None

def extract_body(html_text):
    """提取正文并转为 Markdown"""
    # 先试 js_content
    m = re.search(r'<div[^>]+id="js_content"[^>]*>(.*?)</div>\s*(?:<script|<div\s+id="js_pc_qr_code")', html_text, re.DOTALL)
    if not m:
        # 再试 rich_media_content
        m = re.search(r'<div[^>]+class="rich_media_content[^"]*"[^>]*>(.*?)</div>', html_text, re.DOTALL)
    if not m:
        return None

    body = m.group(1)
    return html_to_markdown(body)

def html_to_markdown(text):
    """HTML → Markdown"""
    # 去 script/style
    text = re.sub(r'<script[^>]*>.*?</script>', '', text, flags=re.DOTALL)
    text = re.sub(r'<style[^>]*>.*?</style>', '', text, flags=re.DOTALL)

    # 段落
    text = re.sub(r'<p[^>]*>', '\n\n', text)
    text = re.sub(r'</p>', '', text)
    text = re.sub(r'<br\s*/?>', '\n', text)

    # 图片
    text = re.sub(r'<img[^>]+data-src="([^"]+)"[^>]*>', r'\n\n![](\1)\n\n', text)
    text = re.sub(r'<img[^>]+src="([^"]+)"[^>]*>', r'\n\n![](\1)\n\n', text)
    text = re.sub(r'<img[^>]+>', '', text)

    # 加粗
    text = re.sub(r'<(?:strong|b)[^>]*>(.*?)</(?:strong|b)>', r'**\1**', text, flags=re.DOTALL)

    # 斜体
    text = re.sub(r'<(?:em|i)[^>]*>(.*?)</(?:em|i)>', r'*\1*', text, flags=re.DOTALL)

    # 标题
    text = re.sub(r'<h1[^>]*>(.*?)</h1>', r'\n# \1\n', text, flags=re.DOTALL)
    text = re.sub(r'<h2[^>]*>(.*?)</h2>', r'\n## \1\n', text, flags=re.DOTALL)
    text = re.sub(r'<h3[^>]*>(.*?)</h3>', r'\n### \1\n', text, flags=re.DOTALL)

    # 链接
    text = re.sub(r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', r'[\2](\1)', text, flags=re.DOTALL)

    # 列表
    text = re.sub(r'<li[^>]*>', '\n- ', text)
    text = re.sub(r'</li>', '', text)

    # 引用
    text = re.sub(r'<blockquote[^>]*>', '\n> ', text)
    text = re.sub(r'</blockquote>', '\n', text)

    # 代码
    text = re.sub(r'<code[^>]*>(.*?)</code>', r'`\1`', text, flags=re.DOTALL)
    text = re.sub(r'<pre[^>]*>(.*?)</pre>', r'\n```\n\1\n```\n', text, flags=re.DOTALL)

    # 去掉 span/div 保留内容
    text = re.sub(r'<(?:span|div|section|header|footer|nav)[^>]*>', '', text)
    text = re.sub(r'</(?:span|div|section|header|footer|nav)>', '', text)

    # 去掉剩余标签
    text = re.sub(r'<[^>]+>', '', text)

    # HTML 实体
    text = html_mod.unescape(text)

    # 清理空行和空白
    text = re.sub(r'\n{3,}', '\n\n', text)
    text = re.sub(r'^[ \t]+', '', text, flags=re.MULTILINE)
    text = text.strip()

    return text

def sanitize_filename(name):
    """清理文件名"""
    name = re.sub(r'[\\/:*?"<>|]', '_', name)
    return name[:100].strip()

def url_key(url):
    """按文章 ID 归一化链接，用于去重"""
    m = re.search(r'/s/([A-Za-z0-9_\-=]+)', url)
    if m:
        return 's:' + m.group(1)
    m = re.search(r'sn=([A-Za-z0-9_\-=]+)', url)
    if m:
        return 'sn:' + m.group(1)
    return url

def collect_existing_links(out_dir):
    """扫描输出目录已导出的 md，返回原文链接 key 集合（增量去重）"""
    seen = set()
    if not os.path.isdir(out_dir):
        return seen
    for fn in os.listdir(out_dir):
        if not fn.endswith('.md'):
            continue
        try:
            with open(os.path.join(out_dir, fn), encoding='utf-8', errors='replace') as f:
                head = f.read(3000)
        except OSError:
            continue
        for m in re.finditer(r'>\s*原文链接：\s*(\S+)', head):
            seen.add(url_key(m.group(1)))
    return seen

def guess_image_ext(img_url):
    """从 URL 推断图片扩展名：优先 wx_fmt 参数，其次路径后缀"""
    m = re.search(r'wx_fmt=(\w+)', img_url)
    if m:
        ext = m.group(1).lower().replace('jpeg', 'jpg')
        if ext in ('png', 'jpg', 'gif', 'webp', 'bmp'):
            return '.' + ext
    m = re.search(r'\.(png|jpe?g|gif|webp|bmp)(?:[?&#]|$)', img_url, re.IGNORECASE)
    if m:
        return '.' + m.group(1).lower().replace('jpeg', 'jpg')
    return '.png'

def download_image(img_url, images_dir):
    """下载单张图片到 images_dir，返回文件名；失败返回 None"""
    ext = guess_image_ext(img_url)
    fname = hashlib.md5(img_url.encode('utf-8')).hexdigest()[:16] + ext
    fpath = os.path.join(images_dir, fname)
    if os.path.exists(fpath) and os.path.getsize(fpath) > 0:
        return fname  # 已下载过，直接复用

    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    headers = {
        'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) '
                      'AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
        'Referer': 'https://mp.weixin.qq.com/',
    }
    req = urllib.request.Request(img_url, headers=headers)
    with urllib.request.urlopen(req, timeout=15, context=ctx) as resp:
        data = resp.read()
    if not data:
        return None
    os.makedirs(images_dir, exist_ok=True)
    with open(fpath, 'wb') as f:
        f.write(data)
    return fname

def localize_images(body, images_dir):
    """
    把正文中 ![](url) 的远程图片下载到 images/，替换为相对路径。
    失败或非 http 链接保留原样。返回 (新正文, 下载成功数)。
    """
    img_re = re.compile(r'!\[\]\(([^)]+)\)')
    success_count = 0

    def repl(m):
        nonlocal success_count
        url = m.group(1).strip()
        # 内联 base64 图片：解码落盘
        if url.startswith('data:image/'):
            dm = re.match(r'data:image/(\w+);base64,([A-Za-z0-9+/=\s]+)', url)
            if dm:
                ext = dm.group(1).lower().replace('jpeg', 'jpg')
                try:
                    data = base64.b64decode(dm.group(2))
                    fname = hashlib.md5(url.encode('utf-8')).hexdigest()[:16] + '.' + ext
                    os.makedirs(images_dir, exist_ok=True)
                    fpath = os.path.join(images_dir, fname)
                    if not (os.path.exists(fpath) and os.path.getsize(fpath) > 0):
                        with open(fpath, 'wb') as f:
                            f.write(data)
                    success_count += 1
                    return f'![](images/{fname})'
                except Exception:
                    return m.group(0)
            return m.group(0)
        if not url.startswith('http'):
            return m.group(0)  # 已本地化或非网络图
        fname = download_image(url, images_dir)
        if fname:
            success_count += 1
            return f'![](images/{fname})'
        return m.group(0)  # 下载失败，保留远程链接

    new_body = img_re.sub(repl, body)
    return new_body, success_count

def read_urls(filepath):
    """
    读取 URL 列表，支持混合格式（逐行解析，标题标记下一行的 URL）:
    ### 标题
    https://...
    https://...  (无标题则用 None)
    ### 另一个标题
    https://...
    返回 [(title_or_None, url), ...]
    """
    entries = []
    with open(filepath) as f:
        content = f.read()

    current_title = None
    for line in content.split('\n'):
        line = line.strip()
        if not line:
            continue
        if line.startswith('###'):
            # 标题行：标记下一行 URL 的标题
            current_title = line.lstrip('#').strip()
            continue
        if line.startswith('http'):
            entries.append((current_title, line))
            current_title = None  # 一个标题只绑定一条 URL
            continue

    return entries

def open_folder(path):
    """跨平台打开文件夹"""
    try:
        if OS == 'Darwin':
            subprocess.run(['open', path])
        elif OS == 'Windows':
            os.startfile(path)
        else:
            subprocess.run(['xdg-open', path])
    except Exception:
        pass

def default_out_dir():
    """跨平台默认输出目录"""
    if OS == 'Windows':
        return os.path.join(os.environ.get('USERPROFILE', os.path.expanduser('~')), 'Desktop', 'wechat_md')
    elif OS == 'Linux':
        for d in ('~/Desktop', '~/桌面'):
            candidate = os.path.expanduser(d)
            if os.path.isdir(candidate):
                return os.path.join(candidate, 'wechat_md')
        return os.path.expanduser('~/wechat_md')
    else:
        return os.path.expanduser("~/Desktop/wechat_md")


def run_download(urls_file, out_dir=None, force=False, open_when_done=True):
    """
    核心下载流程（可被 clipboard_monitor 直接调用）：
    读链接 → 增量去重 → 下载 → 图片本地化 → 写 md → 自动打开文件夹
    返回成功篇数。
    """
    if out_dir is None:
        out_dir = default_out_dir()

    if not os.path.exists(urls_file):
        print(f"❌ 文件不存在: {urls_file}")
        return 0

    os.makedirs(out_dir, exist_ok=True)

    entries = read_urls(urls_file)
    total = len(entries)

    # 增量去重：跳过已导出的链接
    if not force:
        seen = collect_existing_links(out_dir)
        if seen:
            new_entries = [e for e in entries if url_key(e[1]) not in seen]
            skipped = total - len(new_entries)
            if skipped:
                print(f"⏭️  跳过 {skipped}/{total} 篇（已导出过）。如需重下加 --force")
            entries = new_entries
        if not entries:
            print("✅ 全部文章都已导出，无需下载。")
            return 0
    total = len(entries)

    print(f"共 {total} 篇文章，开始下载...")
    print()

    success = 0
    for i, (known_title, url) in enumerate(entries, 1):
        short_url = url[:70]
        print(f"[{i}/{total}] {short_url}...")

        try:
            raw = fetch_page(url)

            # 从网页 HTML 提取标题
            page_title = extract_title(raw)
            author = extract_author(raw)

            # 标题优先级：已知标题 > 网页标题 > URL 做标识
            if known_title and len(known_title) > 2:
                title = known_title
            elif page_title:
                title = page_title
            else:
                # 用 URL 路径做标题
                title = url.split('/')[-1][:50] or url.split('/')[-2]

            # 提取正文
            body = extract_body(raw)
            if body is None:
                # 正文提取失败，可能被隐藏了
                print(f"  ⚠️  正文提取失败，保存链接信息")
                body = f"（正文提取失败，请手动访问原文）\n\n原文链接：{url}"
            else:
                # 图片本地化：下载到 out_dir/images/，替换为相对路径
                images_dir = os.path.join(out_dir, 'images')
                body, img_count = localize_images(body, images_dir)
                if img_count:
                    print(f"  🖼️  图片本地化 {img_count} 张")

            # 封面图：下载到 封面图/ 目录，按标题命名（失败不影响正文导出）
            try:
                cover_url = extract_cover(raw)
                if cover_url:
                    covers_dir = os.path.join(out_dir, '封面图')
                    ext = guess_image_ext(cover_url)
                    base = sanitize_filename(title) or 'cover'
                    cpath = os.path.join(covers_dir, base + ext)
                    c = 1
                    while os.path.exists(cpath):
                        cpath = os.path.join(covers_dir, f'{base}_{c}{ext}')
                        c += 1
                    data = download_image(cover_url, covers_dir)
                    if data:
                        os.replace(os.path.join(covers_dir, data), cpath)
                        print(f"  🎨 封面已保存")
            except Exception:
                pass

            # 生成文件名和路径
            fname = sanitize_filename(title) + '.md'
            fpath = os.path.join(out_dir, fname)

            # 处理重名
            counter = 1
            while os.path.exists(fpath):
                fname = sanitize_filename(title) + f'_{counter}.md'
                fpath = os.path.join(out_dir, fname)
                counter += 1

            # 写入 Markdown
            author_line = f"\n> 来源：{author}\n" if author else ""
            with open(fpath, 'w', encoding='utf-8') as f:
                f.write(f"# {title}\n")
                if author_line:
                    f.write(author_line)
                f.write(f"\n> 原文链接：{url}\n")
                f.write(f"> 下载时间：{time.strftime('%Y-%m-%d %H:%M:%S')}\n\n")
                f.write(body)

            print(f"  ✅ {title[:60]}")
            success += 1
            time.sleep(0.5)

        except urllib.error.HTTPError as e:
            print(f"  ❌ HTTP {e.code}")
        except urllib.error.URLError as e:
            print(f"  ❌ 网络错误: {e.reason}")
        except Exception as e:
            print(f"  ❌ {e}")

    print()
    print(f"✅ 完成！成功 {success}/{total} 篇")
    print(f"📂 保存至: {os.path.abspath(out_dir)}")
    print()
    open_cmd = {'Darwin': 'open', 'Windows': 'start', 'Linux': 'xdg-open'}.get(OS, 'open')
    print(f"💡 终端执行以下命令打开文件夹:")
    if OS == 'Windows':
        print(f"   start \"\" \"{os.path.abspath(out_dir)}\"")
    else:
        print(f"   {open_cmd} \"{os.path.abspath(out_dir)}\"")
    print()
    if open_when_done:
        open_folder(os.path.abspath(out_dir))
    return success


def main():
    if len(sys.argv) < 2:
        print("用法: python3 download_markdown.py <urls文件> [输出目录] [--force]")
        print()
        if OS == 'Windows':
            print("示例:")
            print("  python download_markdown.py wechat_urls.txt")
            print("  python download_markdown.py wechat_urls.txt .\\wechat_md")
            print("  python download_markdown.py wechat_urls.txt .\\wechat_md --force   # 忽略去重，强制重下")
        else:
            print("示例:")
            print("  python3 download_markdown.py ~/Desktop/wechat_urls.txt ./wechat_md")
            print("  python3 download_markdown.py ~/Desktop/wechat_urls.txt ./wechat_md --force   # 忽略去重，强制重下")
        sys.exit(1)

    urls_file = sys.argv[1]
    args = sys.argv[2:]
    force = '--force' in args
    args = [a for a in args if a != '--force']
    out_dir = args[0] if args else None
    run_download(urls_file, out_dir, force=force)

if __name__ == '__main__':
    main()
