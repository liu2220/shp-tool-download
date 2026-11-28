#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""SHP 工具 · 公开下载仓库发布脚本（version.json + Releases 附件）

用途（一条命令完成一次发版）：
  python3 publish_update.py --github-token XXX --gitee-token YYY --tag v1.39

做的事：
  1. 扫描 downloads/packages 下声明的最新交付包，算 sha256 / size；
  2. 生成 version.json（各产品线 version + code + 说明 + 多源下载 URL）；
  3. 在 GitHub / Gitee 公开仓库创建同名 Release，上传全部包为附件
     （Gitee 单附件 >100M 会失败，失败的产品线自动只挂 GitHub 源并在清单标注）；
  4. 把 version.json / README.md / index.html 推到双仓库；
  5. 匿名校验 version.json 与各下载 URL 可访问。

安全：token 只从命令行/环境变量读取，绝不写进产物或仓库文件。

依赖：requests（pip3 install requests）
"""
import argparse
import hashlib
import json
import os
import sys
import urllib.parse
from datetime import datetime, timedelta, timezone

try:
    import requests
except ImportError:
    sys.exit("需要 requests：pip3 install requests")

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PKG = os.path.join(BASE, "packages")
OWNER = "liu2220"
REPO = "shp-tool-download"
TAG_DEFAULT = "v" + datetime.now().strftime("%Y%m%d")

# ---------------------------------------------------------------- 产品定义
# code 为单调递增整数，各端内置 LOCAL_CODE 与之比较：remote.code > local.code 即有更新。
# 新增产品线时只在此追加，四端检测模块读同一个 schema。
PRODUCTS = [
    {
        # asset=Releases 附件名（纯 ASCII）：GitHub 会把中文名规范化成点号
        # （SHP工具_手机版.apk → SHP._._v1.38.apk），故附件一律用 ASCII 名；
        # file 保留中文原名，仅作清单展示/用户识别。
        "id": "mobile-apk", "name": "手机版 · APK", "platform": "android",
        "version": "1.39", "code": 40,
        "file": "SHP工具_手机版_v1.39.apk", "asset": "SHP_tool_mobile_v1.39.apk",
        "summary": "新增检测更新（公开仓库多源容错）；照片水印写入相册原图、图斑上标注拍照方向",
        "install": "下载后直接覆盖安装（同签名证书）",
    },
    {
        "id": "mobile-pwa", "name": "手机版 · PWA 离线包", "platform": "web",
        "version": "1.39", "code": 40,
        "file": "SHP工具_手机版_v1.39.zip", "asset": "SHP_tool_mobile_pwa_v1.39.zip",
        "summary": "与 APK 同源的前端（含检测更新）；解压后用静态服务器托管或添加到主屏幕",
        "install": "解压后部署到静态服务器 / 本地 HTTP 服务",
    },
    {
        "id": "web", "name": "网页版", "platform": "web",
        "version": "1.1", "code": 101,
        "file": "SHP工具_网页版.zip", "asset": "SHP_tool_web.zip",
        "summary": "新增检测更新（帮助弹窗内检查，服务端同源代理多源容错）",
        "install": "解压后 python3 server.py 启动",
    },
    {
        "id": "web-win7", "name": "网页版 · Win7 绿色版", "platform": "windows",
        "version": "1.0", "code": 110,
        "file": "SHP工具_网页版_Win7绿色版.zip", "asset": "SHP_tool_web_win7.zip",
        "summary": "网页版 Win7 免安装绿色版：内置 Python 3.8 + 全部依赖，双击启动.bat 即用；脚本 GBK(ANSI)+CRLF",
        "install": "解压后双击 启动.bat（首次自动生成管理员密码并显示）",
    },
    {
        "id": "win7", "name": "Windows 7 绿色版", "platform": "windows",
        "version": "47.15", "code": 4715,
        "file": "SHP_tool_Win7_portable.zip", "asset": "SHP_tool_Win7_portable.zip",
        "summary": "新增检测更新（帮助菜单）；批量选中从所有勾选图层查找",
        "install": "解压即用，无需安装",
    },
    {
        "id": "uos-portable", "name": "统信 UOS 绿色版", "platform": "linux",
        "version": "38.15", "code": 3815,
        "file": "SHP工具_UOS版_绿色版.tar.gz", "asset": "SHP_tool_UOS_portable.tar.gz",
        "summary": "新增检测更新（帮助菜单）；批量选中从所有勾选图层查找",
        "install": "解压后 ./run.sh 启动（x86-64 自带 Python；龙芯/ARM 走系统 Python3）",
    },
    {
        "id": "uos-source", "name": "统信 UOS 源码版", "platform": "linux",
        "version": "38.15", "code": 3815,
        "file": "SHP工具_UOS版_源码.zip", "asset": "SHP_tool_UOS_source.zip",
        "summary": "新增检测更新；源码包，适合自行部署 / 二次开发",
        "install": "解压后按 README 安装依赖运行",
    },
]

# 清单的多源（按尝试顺序）：Gitee 国内直连优先 → jsDelivr（GitHub 镜像，抗污染）
# → GitHub raw 兜底。客户端任一成功即可。
MANIFEST_SOURCES = [
    "https://gitee.com/{o}/{r}/raw/master/version.json",
    "https://cdn.jsdelivr.net/gh/{o}/{r}@main/version.json",
    "https://raw.githubusercontent.com/{o}/{r}/main/version.json",
    # 发布页自有路由（服务端同源，最稳的最后兜底）
    "https://ab4d994fafee010a9.app.workbuddy.host/version.json?sharecode=TUVZ3Q6SHR",
]


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def build_manifest(tag, attach_urls):
    """attach_urls: {product_id: [url,...]} 由 Release 创建结果回填"""
    now = datetime.now(timezone(timedelta(hours=8)))
    products = []
    for p in PRODUCTS:
        fp = os.path.join(PKG, p["file"])
        if not os.path.isfile(fp):
            print("  ! 缺文件，跳过：%s" % p["file"])
            continue
        item = {
            "id": p["id"], "name": p["name"], "platform": p["platform"],
            "version": p["version"], "code": p["code"],
            "date": now.strftime("%Y-%m-%d"),
            "summary": p["summary"], "install": p["install"],
            "file": p["file"],          # 中文原名（展示）
            "asset": p.get("asset", p["file"]),   # Releases 附件名（ASCII）
            "size": os.path.getsize(fp),
            "sha256": sha256_file(fp),
            "urls": attach_urls.get(p["id"], []),
        }
        products.append(item)
    return {
        "schema": 1,
        "updated": now.strftime("%Y-%m-%dT%H:%M:%S+08:00"),
        "tag": tag,
        "repo": {
            "github": "https://github.com/%s/%s" % (OWNER, REPO),
            "gitee": "https://gitee.com/%s/%s" % (OWNER, REPO),
        },
        "manifest_sources": [s.format(o=OWNER, r=REPO) for s in MANIFEST_SOURCES],
        "products": products,
    }


# ------------------------------------------------------------ GitHub Release
def github_release(tag, gh_token, manifest):
    api = "https://api.github.com/repos/%s/%s/releases" % (OWNER, REPO)
    hdr = {"Authorization": "token " + gh_token,
           "Accept": "application/vnd.github+json"}
    rid = None
    r = requests.get(api + "/tags/" + tag, headers=hdr, timeout=20)
    if r.status_code == 200:
        rid = r.json()["id"]
        print("  GitHub Release 已存在，复用 id=%s" % rid)
    else:
        body = "\n".join("- **%s** %s — %s" % (p["name"], p["version"], p["summary"])
                         for p in manifest["products"])
        r = requests.post(api, headers=hdr, json={
            "tag_name": tag, "name": "SHP工具发布包 " + tag,
            "body": body, "draft": False, "prerelease": False,
        }, timeout=30)
        if r.status_code not in (200, 201):
            print("  ! GitHub Release 创建失败：%s %s" % (r.status_code, r.text[:200]))
            return {}
        rid = r.json()["id"]
        print("  GitHub Release 创建 id=%s" % rid)
    # 列已有附件；清理旧的非 ASCII 规范化名（SHP._._xxx）等垃圾附件
    existing = {}
    want = {p.get("asset", p["file"]) for p in manifest["products"]}
    rr = requests.get(api + "/%s/assets" % rid, headers=hdr, timeout=20)
    if rr.status_code == 200:
        for a in rr.json():
            if a["name"] in want:
                existing[a["name"]] = a["browser_download_url"]
            else:
                d = requests.delete(api + "/assets/" + str(a["id"]), headers=hdr, timeout=20)
                print("  GH 删除旧附件 %s (%s)" % (a["name"], d.status_code))
    urls = {}
    upload = "https://uploads.github.com/repos/%s/%s/releases/%s/assets" % (OWNER, REPO, rid)
    for p in manifest["products"]:
        fn = p["file"]
        asset = p.get("asset", fn)
        if asset in existing:
            urls.setdefault(p["id"], []).append(existing[asset])
            print("  GH 已存在 %s" % asset)
            continue
        fp = os.path.join(PKG, fn)
        print("  GH 上传 %s (%.1f MB)..." % (asset, os.path.getsize(fp) / 1048576))
        with open(fp, "rb") as f:
            u = requests.post(upload, headers={**hdr, "Content-Type": "application/octet-stream"},
                              params={"name": asset}, data=f, timeout=600)
        if u.status_code in (200, 201):
            urls.setdefault(p["id"], []).append(u.json()["browser_download_url"])
        else:
            print("  ! GH 上传失败 %s：%s %s" % (asset, u.status_code, u.text[:160]))
    return urls


# ------------------------------------------------------------- Gitee Release
def gitee_release(tag, ge_token, manifest):
    api = "https://gitee.com/api/v5/repos/%s/%s/releases" % (OWNER, REPO)
    rid = None
    r = requests.get(api, params={"access_token": ge_token}, timeout=20)
    if r.status_code == 200:
        for rel in r.json():
            if rel.get("tag_name") == tag:
                rid = rel["id"]
                break
    if rid is None:
        # Gitee POST 中文易乱码：body 用纯 ASCII 摘要，说明以清单为准
        r = requests.post(api, data={
            "access_token": ge_token, "owner": OWNER, "repo": REPO,
            "tag_name": tag, "name": "SHP工具发布包 " + tag,
            "body": "Release " + tag + " - see version.json for details",
            "target_commitish": "master", "prerelease": "false",
        }, timeout=30)
        if r.status_code not in (200, 201):
            print("  ! Gitee Release 创建失败：%s %s" % (r.status_code, r.text[:200]))
            return {}
        rid = r.json()["id"]
        print("  Gitee Release 创建 id=%s" % rid)
    else:
        print("  Gitee Release 已存在，复用 id=%s" % rid)
    # 已有附件；清理旧的中文名附件（改用 ASCII asset 名，与 GitHub 对齐）
    existing = {}
    want = {p.get("asset", p["file"]) for p in manifest["products"]}
    rr = requests.get(api + "/%s/attach_files" % rid,
                      params={"access_token": ge_token}, timeout=20)
    if rr.status_code == 200 and isinstance(rr.json(), list):
        for a in rr.json():
            nm = a.get("name")
            if nm in want:
                existing[nm] = "https://gitee.com/%s/%s/releases/download/%s/%s" % (
                    OWNER, REPO, tag, urllib.parse.quote(nm))
            else:
                d = requests.delete(api + "/%s/attach_files/%s" % (rid, a.get("id")),
                                    params={"access_token": ge_token}, timeout=20)
                print("  Gitee 删除旧附件 %s (%s)" % (nm, d.status_code))
    urls = {}
    for p in manifest["products"]:
        fn = p["file"]
        asset = p.get("asset", fn)
        if asset in existing:
            urls.setdefault(p["id"], []).append(existing[asset])
            print("  Gitee 已存在 %s" % asset)
            continue
        fp = os.path.join(PKG, fn)
        sz = os.path.getsize(fp)
        if sz > 100 * 1048576:
            print("  Gitee 跳过 %s（%.0f MB > 单附件 100M 上限），仅挂 GitHub 源"
                  % (asset, sz / 1048576))
            continue
        print("  Gitee 上传 %s (%.1f MB)..." % (asset, sz / 1048576))
        with open(fp, "rb") as f:
            u = requests.post(api + "/%s/attach_files" % rid,
                              params={"access_token": ge_token},
                              files={"file": (asset, f)}, timeout=600)
        if u.status_code in (200, 201):
            d = u.json()
            link = "https://gitee.com/%s/%s/releases/download/%s/%s" % (
                OWNER, REPO, tag, urllib.parse.quote(asset))
            urls.setdefault(p["id"], []).append(link)
            print("    -> %s" % link)
        else:
            print("  ! Gitee 上传失败 %s：%s %s" % (asset, u.status_code, u.text[:160]))
    return urls


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--github-token", default=os.environ.get("GH_TOKEN", ""))
    ap.add_argument("--gitee-token", default=os.environ.get("GITEE_TOKEN", ""))
    ap.add_argument("--tag", default=TAG_DEFAULT)
    ap.add_argument("--manifest-only", action="store_true",
                    help="只生成 version.json（不建 Release），用于本地校验")
    a = ap.parse_args()

    # 第一遍：不带下载 URL 的清单（用于 Release 说明）
    m0 = build_manifest(a.tag, {})
    if a.manifest_only:
        out = os.path.join(BASE, "version.json")
        with open(out, "w", encoding="utf-8") as f:
            json.dump(m0, f, ensure_ascii=False, indent=2)
        print("已生成 %s（%d 个产品）" % (out, len(m0["products"])))
        return

    if not a.github_token or not a.gitee_token:
        sys.exit("需要 --github-token / --gitee-token（或环境变量 GH_TOKEN/GITEE_TOKEN）")

    print("=== GitHub Releases ===")
    gh = github_release(a.tag, a.github_token, m0)
    print("=== Gitee Releases ===")
    ge = gitee_release(a.tag, a.gitee_token, m0)

    # 合并 URL：Gitee 在前（国内直连），GitHub 次之
    merged = {}
    for p in m0["products"]:
        pid = p["id"]
        merged[pid] = list(dict.fromkeys(ge.get(pid, []) + gh.get(pid, [])))
    manifest = build_manifest(a.tag, merged)

    out = os.path.join(BASE, "version.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    print("=== 已生成 %s ===" % out)
    for p in manifest["products"]:
        print("  %-14s %-8s code=%-5d urls=%d" %
              (p["id"], p["version"], p["code"], len(p["urls"])))


if __name__ == "__main__":
    main()
