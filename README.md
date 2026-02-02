# Douyin Video Downloader

[![Python](https://img.shields.io/badge/Python-3.7+-blue.svg)](https://www.python.org/)
[![License](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

一个支持多线程并发下载的抖音无水印视频下载工具。

## Features

- 下载无水印高清视频（1080p）
- 多线程并发下载，支持批量下载
- 断点续传，自动跳过已下载文件
- 失败自动重试，失败链接记录便于后续处理
- 支持多种链接格式（PC链接、分享链接、短链接）
- 实时显示下载进度和预估剩余时间

## Requirements

- Python 3.7+
- requests

## Installation

```bash
# 克隆仓库
git clone https://github.com/yanghongm/douyin-downloader.git
cd douyin-downloader

# 安装依赖
pip install -r requirements.txt
```

或直接安装依赖：

```bash
pip install requests
```

## Usage

### 下载单个视频

```bash
python a.py https://www.douyin.com/video/7598960955598359814
```

### 批量下载

1. 创建 `urls.txt` 文件，每行一个视频链接：

```text
https://www.douyin.com/video/7598960955598359814
https://www.douyin.com/video/7598960955598359815
https://v.douyin.com/xxxxx
```

2. 执行批量下载：

```bash
python a.py -f urls.txt -w 10 -o ./videos
```

### 重试失败的下载

```bash
python a.py -f failed.txt -w 5
```

## Options

| 参数 | 说明 | 默认值 |
|------|------|--------|
| `url` | 单个视频链接 | - |
| `-f, --file` | 包含多个链接的文件 | - |
| `-o, --output` | 输出目录 | `.` |
| `-w, --workers` | 并发线程数 | `5` |
| `-t, --timeout` | 超时时间(秒) | `30` |
| `-r, --retries` | 重试次数 | `3` |
| `--no-skip` | 不跳过已存在的文件 | `False` |

## Project Structure

```
douyin-downloader/
├── a.py                # 主程序
├── README.md           # 说明文档
├── requirements.txt    # 依赖列表
├── LICENSE             # 许可证
└── .gitignore          # Git忽略文件
```

### 核心类

- `VideoInfo` - 视频信息数据类
- `DownloadStats` - 线程安全的下载统计
- `DouyinDownloader` - 下载器核心类

## How It Works

### 1. 解析视频链接

支持三种链接格式：

- PC端链接：`https://www.douyin.com/video/{video_id}`
- 分享链接：`https://www.iesdouyin.com/share/video/{video_id}/`
- 短链接：`https://v.douyin.com/xxxxx`

### 2. 获取视频信息

访问移动端分享页面，从HTML中提取视频信息。

### 3. 获取无水印地址

将URL中的 `playwm` 替换为 `play` 即可获取无水印视频。

### 4. 多线程下载

使用 `ThreadPoolExecutor` 实现并发下载，每个线程使用独立的 Session。

## Performance

| 场景 | 建议配置 |
|------|----------|
| 少量下载（<100） | `-w 5` |
| 中等批量（100-1000） | `-w 10` |
| 大批量（>1000） | `-w 15 -t 60` |

> **Note:** 线程数不建议超过20，可能触发反爬限制。

## FAQ

**Q: 下载失败怎么办？**

A: 失败的链接会保存到 `failed.txt`，可以使用 `-f failed.txt` 重试。

**Q: 如何继续中断的下载？**

A: 直接重新运行命令，程序会自动跳过已下载的文件。

**Q: 下载速度慢？**

A: 尝试增加线程数 `-w 15`，但不要超过20。

## Contributing

欢迎提交 Issue 和 Pull Request。

1. Fork 本仓库
2. 创建特性分支 (`git checkout -b feature/AmazingFeature`)
3. 提交更改 (`git commit -m 'Add some AmazingFeature'`)
4. 推送到分支 (`git push origin feature/AmazingFeature`)
5. 提交 Pull Request

## License

本项目采用 MIT 许可证 - 详见 [LICENSE](LICENSE) 文件。

## Disclaimer

本工具仅供学习交流使用，请勿用于商业用途。下载的视频版权归原作者所有。
