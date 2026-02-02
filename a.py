"""
抖音无水印视频下载器
支持多线程并发下载，适合批量下载几千个视频
"""

import requests
import re
import json
import argparse
import sys
import time
import threading
from pathlib import Path
from urllib.parse import unquote
from typing import Optional, List
from dataclasses import dataclass
from concurrent.futures import ThreadPoolExecutor, as_completed


@dataclass
class VideoInfo:
    """视频信息"""
    video_id: str
    title: str
    author: str
    video_url: str
    original_url: str = ""


class DownloadStats:
    """线程安全的下载统计"""
    def __init__(self, total: int):
        self.total = total
        self.success = 0
        self.failed = 0
        self.skipped = 0
        self.current = 0
        self.lock = threading.Lock()
        self.start_time = time.time()

    def add_success(self):
        with self.lock:
            self.success += 1
            self.current += 1

    def add_failed(self, url: str, error: str):
        with self.lock:
            self.failed += 1
            self.current += 1

    def add_skipped(self):
        with self.lock:
            self.skipped += 1
            self.current += 1

    def get_progress(self) -> str:
        with self.lock:
            elapsed = time.time() - self.start_time
            speed = self.current / elapsed if elapsed > 0 else 0
            eta = (self.total - self.current) / speed if speed > 0 else 0
            return (f"[{self.current}/{self.total}] "
                    f"成功:{self.success} 失败:{self.failed} 跳过:{self.skipped} "
                    f"速度:{speed:.1f}个/分钟 预计剩余:{eta/60:.0f}分钟")


class DouyinDownloader:
    """抖音视频下载器"""

    HEADERS = {
        "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 16_0 like Mac OS X) "
                      "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.0 "
                      "Mobile/15E148 Safari/604.1",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9",
    }

    URL_PATTERNS = [
        r'douyin\.com/video/(\d+)',
        r'iesdouyin\.com/share/video/(\d+)',
        r'v\.douyin\.com/(\w+)',
    ]

    def __init__(self, output_dir: str = ".", timeout: int = 30, retries: int = 3):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.timeout = timeout
        self.retries = retries
        self.failed_file = self.output_dir / "failed.txt"

    def _get_session(self) -> requests.Session:
        """每个线程使用独立的session"""
        session = requests.Session()
        session.headers.update(self.HEADERS)
        return session

    def extract_video_id(self, url: str, session: requests.Session) -> Optional[str]:
        """从URL中提取视频ID"""
        if "v.douyin.com" in url:
            try:
                resp = session.get(url, allow_redirects=True, timeout=self.timeout)
                url = resp.url
            except requests.RequestException:
                return None

        for pattern in self.URL_PATTERNS:
            match = re.search(pattern, url)
            if match:
                return match.group(1)
        return None

    def _find_in_dict(self, obj, key: str, depth: int = 0) -> Optional[str]:
        if depth > 15:
            return None
        if isinstance(obj, dict):
            if key in obj and obj[key]:
                return obj[key]
            for v in obj.values():
                result = self._find_in_dict(v, key, depth + 1)
                if result:
                    return result
        elif isinstance(obj, list):
            for item in obj:
                result = self._find_in_dict(item, key, depth + 1)
                if result:
                    return result
        return None

    def _find_video_url(self, obj, depth: int = 0) -> Optional[str]:
        if depth > 15:
            return None
        if isinstance(obj, dict):
            if "playApi" in obj and obj["playApi"]:
                url = obj["playApi"]
                return "https:" + url if url.startswith("//") else url
            if "play_addr" in obj and isinstance(obj["play_addr"], dict):
                urls = obj["play_addr"].get("url_list", [])
                if urls:
                    return urls[0]
            for v in obj.values():
                result = self._find_video_url(v, depth + 1)
                if result:
                    return result
        elif isinstance(obj, list):
            for item in obj:
                result = self._find_video_url(item, depth + 1)
                if result:
                    return result
        return None

    def get_video_info(self, url: str, session: requests.Session) -> Optional[VideoInfo]:
        """获取视频信息"""
        video_id = self.extract_video_id(url, session)
        if not video_id:
            return None

        share_url = f"https://www.iesdouyin.com/share/video/{video_id}/"

        for attempt in range(self.retries):
            try:
                resp = session.get(share_url, timeout=self.timeout)
                resp.raise_for_status()
                break
            except requests.RequestException:
                if attempt == self.retries - 1:
                    return None
                time.sleep(1)

        html = resp.text
        video_url = None
        title = "抖音视频"
        author = "未知作者"

        render_match = re.search(
            r'<script id="RENDER_DATA" type="application/json">([^<]+)</script>',
            html
        )
        if render_match:
            try:
                data = json.loads(unquote(render_match.group(1)))
                video_url = self._find_video_url(data)
                title = self._find_in_dict(data, "desc") or title
                author = self._find_in_dict(data, "nickname") or author
            except json.JSONDecodeError:
                pass

        if not video_url:
            play_match = re.search(r'"playApi"\s*:\s*"([^"]+)"', html)
            if play_match:
                video_url = play_match.group(1).replace("\\u002F", "/")
                if video_url.startswith("//"):
                    video_url = "https:" + video_url

        if not video_url:
            vid_match = re.search(r'video_id=([a-zA-Z0-9_]+)', html)
            if vid_match:
                vid = vid_match.group(1)
                video_url = f"https://aweme.snssdk.com/aweme/v1/play/?video_id={vid}&ratio=1080p&line=0"

        if not video_url:
            return None

        video_url = video_url.replace("playwm", "play")

        return VideoInfo(
            video_id=video_id,
            title=title,
            author=author,
            video_url=video_url,
            original_url=url
        )

    def download_single(self, url: str, stats: DownloadStats = None, skip_existing: bool = True) -> bool:
        """下载单个视频（线程安全）"""
        session = self._get_session()

        try:
            info = self.get_video_info(url, session)
            if not info:
                if stats:
                    stats.add_failed(url, "获取信息失败")
                self._log_failed(url, "获取信息失败")
                return False

            # 生成文件名
            safe_title = re.sub(r'[\\/:*?"<>|\n\r]', '_', info.title)[:80]
            filename = f"{safe_title}_{info.video_id}.mp4"
            filepath = self.output_dir / filename

            # 跳过已存在的文件
            if skip_existing and filepath.exists() and filepath.stat().st_size > 10000:
                if stats:
                    stats.add_skipped()
                return True

            # 下载视频
            for attempt in range(self.retries):
                try:
                    resp = session.get(info.video_url, stream=True, timeout=self.timeout)
                    resp.raise_for_status()

                    with open(filepath, 'wb') as f:
                        for chunk in resp.iter_content(chunk_size=65536):
                            if chunk:
                                f.write(chunk)

                    if stats:
                        stats.add_success()
                    return True

                except requests.RequestException:
                    if attempt == self.retries - 1:
                        if stats:
                            stats.add_failed(url, "下载失败")
                        self._log_failed(url, "下载失败")
                        return False
                    time.sleep(1)

        except Exception as e:
            if stats:
                stats.add_failed(url, str(e))
            self._log_failed(url, str(e))
            return False

        return False

    def _log_failed(self, url: str, error: str):
        """记录失败的URL"""
        with threading.Lock():
            with open(self.failed_file, 'a', encoding='utf-8') as f:
                f.write(f"{url}\t{error}\n")

    def download_batch(self, urls: List[str], workers: int = 5, skip_existing: bool = True):
        """批量并发下载"""
        print(f"[信息] 共 {len(urls)} 个视频，使用 {workers} 个线程并发下载")
        print(f"[信息] 输出目录: {self.output_dir.absolute()}")
        if skip_existing:
            print("[信息] 已开启断点续传，跳过已下载的文件")
        print()

        # 清空失败记录
        if self.failed_file.exists():
            self.failed_file.unlink()

        stats = DownloadStats(len(urls))

        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = {
                executor.submit(self.download_single, url, stats, skip_existing): url
                for url in urls
            }

            for future in as_completed(futures):
                # 每完成一个任务打印进度
                progress = stats.get_progress()
                sys.stdout.write(f'\r{progress}')
                sys.stdout.flush()

        print()
        print()
        print("=" * 60)
        print(f"[完成] 成功: {stats.success}, 失败: {stats.failed}, 跳过: {stats.skipped}")
        elapsed = time.time() - stats.start_time
        print(f"[完成] 总耗时: {elapsed/60:.1f} 分钟")

        if stats.failed > 0:
            print(f"[提示] 失败的链接已保存到: {self.failed_file}")
            print(f"[提示] 可以使用 -f {self.failed_file} 重试失败的下载")

    def download(self, url: str, filename: str = None) -> Optional[Path]:
        """下载单个视频（带进度显示，用于单个下载）"""
        session = self._get_session()
        info = self.get_video_info(url, session)
        if not info:
            print("[错误] 无法获取视频信息")
            return None

        print(f"[信息] 视频ID: {info.video_id}")
        print(f"[信息] 标题: {info.title}")
        print(f"[信息] 作者: {info.author}")

        if not filename:
            safe_title = re.sub(r'[\\/:*?"<>|\n\r]', '_', info.title)[:80]
            filename = f"{safe_title}_{info.video_id}.mp4"

        filepath = self.output_dir / filename
        print(f"[下载] 开始下载...")

        for attempt in range(self.retries):
            try:
                resp = session.get(info.video_url, stream=True, timeout=self.timeout)
                resp.raise_for_status()

                total_size = int(resp.headers.get('content-length', 0))
                downloaded = 0

                with open(filepath, 'wb') as f:
                    for chunk in resp.iter_content(chunk_size=8192):
                        if chunk:
                            f.write(chunk)
                            downloaded += len(chunk)
                            if total_size:
                                self._print_progress(downloaded, total_size)

                print()
                file_size = filepath.stat().st_size / 1024 / 1024
                print(f"[完成] 已保存: {filepath}")
                print(f"[完成] 文件大小: {file_size:.2f} MB")
                return filepath

            except requests.RequestException as e:
                if attempt < self.retries - 1:
                    print(f"\n[警告] 下载失败，正在重试 ({attempt + 1}/{self.retries})")
                else:
                    print(f"\n[错误] 下载失败: {e}")
                    return None

    def _print_progress(self, downloaded: int, total: int):
        percent = downloaded / total * 100
        bar_len = 40
        filled = int(bar_len * downloaded / total)
        bar = '#' * filled + '-' * (bar_len - filled)
        size_mb = downloaded / 1024 / 1024
        total_mb = total / 1024 / 1024
        sys.stdout.write(f'\r[下载] [{bar}] {percent:.1f}% ({size_mb:.1f}/{total_mb:.1f} MB)')
        sys.stdout.flush()


def main():
    parser = argparse.ArgumentParser(
        description='抖音无水印视频下载器 - 支持多线程批量下载',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog='''
示例:
  # 下载单个视频
  python a.py https://www.douyin.com/video/7598960955598359814

  # 批量下载（10线程）
  python a.py -f urls.txt -w 10 -o ./videos

  # 重试失败的下载
  python a.py -f failed.txt -w 5

  # 不跳过已存在的文件（重新下载）
  python a.py -f urls.txt --no-skip
        '''
    )
    parser.add_argument('url', nargs='?', help='视频链接')
    parser.add_argument('-f', '--file', help='包含多个链接的文件（每行一个）')
    parser.add_argument('-o', '--output', default='.', help='输出目录 (默认: 当前目录)')
    parser.add_argument('-w', '--workers', type=int, default=5, help='并发线程数 (默认: 5，建议不超过20)')
    parser.add_argument('-t', '--timeout', type=int, default=30, help='超时时间(秒)')
    parser.add_argument('-r', '--retries', type=int, default=3, help='重试次数')
    parser.add_argument('--no-skip', action='store_true', help='不跳过已存在的文件')

    args = parser.parse_args()

    if not args.url and not args.file:
        parser.print_help()
        return

    downloader = DouyinDownloader(
        output_dir=args.output,
        timeout=args.timeout,
        retries=args.retries
    )

    # 批量下载模式
    if args.file:
        try:
            with open(args.file, 'r', encoding='utf-8') as f:
                urls = [line.strip().split('\t')[0] for line in f if line.strip()]
        except FileNotFoundError:
            print(f"[错误] 文件不存在: {args.file}")
            return

        if not urls:
            print("[错误] 文件中没有有效的链接")
            return

        downloader.download_batch(
            urls,
            workers=args.workers,
            skip_existing=not args.no_skip
        )

    # 单个下载模式
    elif args.url:
        downloader.download(args.url)


if __name__ == '__main__':
    main()
