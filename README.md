# SHP 工具 · 官方下载与更新源

本仓库是 **SHP 工具**（手机版 / 网页版 / Win7 绿色版 / 统信 UOS 版）的**公开下载与自动更新源**，
所有端「检查更新」都读取本仓库的 [`version.json`](version.json)。

## 下载

- **Release 附件（推荐）**：[GitHub Releases](https://github.com/liu2220/shp-tool-download/releases) ·
  [Gitee 发行版](https://gitee.com/liu2220/shp-tool-download/releases)
- 国内用户优先 Gitee（直连快）；GitHub 为完整镜像（含 193 MB 的 UOS 绿色版）。
- 也可打开 [`index.html`](index.html) 查看各端最新版本与直链。

| 产品 | 当前版本 | 说明 |
| --- | --- | --- |
| 手机版 APK | 1.39 | 照片水印写入相册原图；拍照后在图斑上标出方向与位置 |
| 手机版 PWA 离线包 | 1.39 | 与 APK 同源前端，静态服务器托管 |
| 网页版 | 1.1 | FastAPI + Leaflet，功能与桌面版一致 |
| 网页版 · Win7 绿色版 | 1.0 | 内置 Python 3.8，双击启动.bat 即用；脚本 GBK(ANSI)+CRLF |
| Windows 7 绿色版 | 47.15 | 批量选中改为从所有勾选图层查找 |
| 统信 UOS 绿色版 | 38.15 | 同上；含自带 Python，体积较大 |
| 统信 UOS 源码版 | 38.15 | 源码包，可自行部署 |

## version.json 格式

```jsonc
{
  "schema": 1,                       // 清单格式版本
  "updated": "2026-11-27T...+08:00",
  "tag": "v1.38",
  "products": [
    {
      "id": "mobile-apk",           // 产品线标识，各端据此取自己的条目
      "name": "手机版 · APK",
      "platform": "android",
      "version": "1.39",           // 展示用版本字符串
      "code": 40,                  // 单调递增整数；remote.code > local.code 即有更新
      "date": "2026-11-27",
      "summary": "本次更新说明",
      "install": "安装提示",
      "file": "SHP工具_手机版_v1.39.apk",   // 中文原名（展示）
      "asset": "SHP_tool_mobile_v1.39.apk", // Releases 附件名（ASCII）
      "size": 3069706,
      "sha256": "...",             // 下载后可校验完整性
      "urls": ["https://gitee...", "https://github..."]  // 多源，按序尝试
    }
  ]
}
```

### 清单访问源（多源容错，任一可用即可）

1. `https://gitee.com/liu2220/shp-tool-download/raw/master/version.json` （国内直连优先）
2. `https://cdn.jsdelivr.net/gh/liu2220/shp-tool-download@main/version.json` （GitHub 镜像，抗 DNS 污染）
3. `https://raw.githubusercontent.com/liu2220/shp-tool-download/main/version.json`
4. 发布页同源兜底路由

> 注意：GitHub Releases 会把中文附件名规范化成点号，因此附件一律用 ASCII 名，
> 中文原名保留在清单 `file` 字段。Gitee 单附件上限 100 MB，UOS 绿色版（193 MB）
> 只在 GitHub 提供，清单里该产品线只有 1 个 URL。

## 发版流程

维护者用 `tools/publish_update.py`（位于发布页工程）一键完成：
生成清单 → 创建/复用双平台 Release → 上传全部附件 → 回填下载 URL → 推送本仓库。

```bash
GH_TOKEN=xxx GITEE_TOKEN=yyy python3 tools/publish_update.py --tag v1.39
```
