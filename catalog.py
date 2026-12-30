"""Clash node imports and per-source reconciliation. No proxy configuration is executed."""

import base64
import hashlib
import json
import re
import urllib.parse as url
import urllib.request as http
from pathlib import Path

import yaml

MAX_BYTES = 12 * 1024 * 1024
PROTOCOLS = set(
    "ss ssr vmess vless trojan hysteria hysteria2 tuic wireguard http socks5 anytls ssh snell mieru sudoku".split()
)
COUNTRIES = {
    "JP": ("日本", "东京", "東京", "大阪", "埼玉", "Japan", "Tokyo", "Osaka"),
    "US": (
        "美国",
        "美國",
        "洛杉矶",
        "圣何塞",
        "硅谷",
        "西雅图",
        "纽约",
        "芝加哥",
        "达拉斯",
        "United States",
        "Los Angeles",
        "San Jose",
        "Silicon Valley",
        "Seattle",
        "New York",
    ),
    "HK": ("香港", "Hong Kong"),
    "TW": ("台湾", "台灣", "台北", "臺北", "Taiwan", "Taipei"),
    "SG": ("新加坡", "狮城", "獅城", "Singapore"),
    "KR": ("韩国", "韓國", "首尔", "首爾", "Korea", "Seoul"),
    "DE": ("德国", "德國", "法兰克福", "Germany", "Frankfurt"),
    "GB": ("英国", "英國", "伦敦", "United Kingdom", "London"),
    "FR": ("法国", "法國", "巴黎", "France", "Paris"),
    "CA": ("加拿大", "多伦多", "温哥华", "Canada", "Toronto", "Vancouver"),
    "AU": ("澳大利亚", "澳洲", "悉尼", "Australia", "Sydney"),
    "NL": ("荷兰", "荷蘭", "阿姆斯特丹", "Netherlands", "Amsterdam"),
    "IN": ("印度", "孟买", "India", "Mumbai"),
    "TR": ("土耳其", "Turkey", "Istanbul"),
}


def guess_country(name):
    flag = re.search(r"[\U0001f1e6-\U0001f1ff]{2}", name)
    if flag:
        return "".join(chr(ord(c) - 0x1F1E6 + 65) for c in flag[0])
    for code, labels in COUNTRIES.items():
        if any(label.casefold() in name.casefold() for label in labels) or re.search(
            rf"(?<![A-Za-z]){code}(?![A-Za-z])", name, re.I
        ):
            return code
    return ""


def unbase(value):
    value = re.sub(r"\s", "", value)
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4)).decode("utf-8")


def link_node(link):
    u = url.urlsplit(link)
    kind = {"hy2": "hysteria2", "socks": "socks5"}.get(u.scheme, u.scheme)
    q = dict(url.parse_qsl(u.query))
    if kind == "vmess":
        v = json.loads(unbase(link.split("://", 1)[1]))
        n = dict(
            type=kind,
            name=v.get("ps") or v["add"],
            server=v["add"],
            port=int(v["port"]),
            uuid=v["id"],
            alterId=int(v.get("aid") or 0),
            cipher=v.get("scy") or "auto",
        )
        q = {
            **q,
            "type": v.get("net", "tcp"),
            "security": v.get("tls", ""),
            "sni": v.get("sni") or v.get("host") or "",
            "path": v.get("path", ""),
            "host": v.get("host", ""),
        }
    elif kind == "ss":
        body = link.partition("://")[2].split("#")[0].split("?")[0].rstrip("/")
        if "@" not in body:
            body = unbase(body)
        creds, address = body.rsplit("@", 1)
        creds = url.unquote(creds)
        if ":" not in creds:
            creds = unbase(creds)
        cipher, password = creds.split(":", 1)
        address = url.urlsplit("//" + address)
        n = dict(
            type="ss",
            server=address.hostname,
            port=address.port,
            cipher=cipher,
            password=password,
        )
        if q.get("plugin"):
            parts = q["plugin"].split(";")
            n["plugin"] = {"obfs-local": "obfs"}.get(parts[0], parts[0])
            opts = dict(
                x.split("=", 1) if "=" in x else (x, True) for x in parts[1:] if x
            )
            n["plugin-opts"] = {
                {"obfs": "mode", "obfs-host": "host"}.get(k, k): v
                for k, v in opts.items()
            }
    else:
        if kind not in (
            "vless",
            "trojan",
            "hysteria2",
            "anytls",
            "http",
            "https",
            "socks5",
        ):
            raise ValueError("此分享链接协议暂不支持")
        n = dict(
            type="http" if kind == "https" else kind,
            server=u.hostname,
            port=u.port or (443 if kind != "http" else 80),
        )
        credential = url.unquote(u.username or "")
        if kind in ("http", "https", "socks5"):
            if u.username:
                n.update(username=credential, password=url.unquote(u.password or ""))
            if kind == "https":
                n["tls"] = True
        else:
            n["uuid" if kind == "vless" else "password"] = credential
    n["name"] = url.unquote(u.fragment) or n.get("name") or n["server"]
    if q.get("security") in ("tls", "reality") or q.get("security") is True:
        n["tls"] = True
    if q.get("sni"):
        n["servername" if kind in ("vmess", "vless") else "sni"] = q["sni"]
    if q.get("fp"):
        n["client-fingerprint"] = q["fp"]
    if q.get("flow"):
        n["flow"] = q["flow"]
    if q.get("alpn"):
        n["alpn"] = q["alpn"].split(",")
    if q.get("pbk"):
        n["reality-opts"] = {"public-key": q["pbk"], "short-id": q.get("sid", "")}
    if q.get("obfs") and kind == "hysteria2":
        n.update(obfs=q["obfs"], **{"obfs-password": q.get("obfs-password", "")})
    transport = q.get("type", "tcp")
    if transport not in ("", "tcp"):
        if transport not in ("ws", "grpc", "http", "h2"):
            raise ValueError("传输类型暂不支持")
        n["network"] = transport
        if transport == "ws":
            n["ws-opts"] = {
                "path": q.get("path") or "/",
                "headers": {"Host": q["host"]} if q.get("host") else {},
            }
        elif transport == "grpc":
            n["grpc-opts"] = {
                "grpc-service-name": q.get("serviceName") or q.get("path", "")
            }
        else:
            n[transport + "-opts"] = (
                {
                    "path": [q.get("path") or "/"]
                    if transport == "http"
                    else q.get("path") or "/",
                    "host": [q["host"]],
                }
                if q.get("host")
                else {}
            )
    return n


def normalize(n):
    if (
        not isinstance(n, dict)
        or n.get("type") not in PROTOCOLS
        or not isinstance(n.get("server"), str)
    ):
        raise ValueError("节点协议或服务器缺失")
    n = dict(n)
    n["port"] = int(n["port"])
    if not 0 < n["port"] < 65536 or not n["server"].strip():
        raise ValueError("节点地址无效")
    # An import is node data only. External dependencies require explicit support.
    if any(
        k in n
        for k in (
            "dialer-proxy",
            "private-key-path",
            "certificate",
            "private-key-file",
            "interface-name",
            "routing-mark",
        )
    ):
        raise ValueError("节点包含外部依赖")
    n["name"] = str(n.get("name") or n["server"])[:180]
    json.dumps(n, allow_nan=False)
    return n


def node_id(n):
    data = {k: v for k, v in n.items() if k != "name"}
    return hashlib.sha256(
        json.dumps(data, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()[:32]


def fetch(address):
    u = url.urlsplit(address)
    if u.scheme not in ("https", "http") or not u.hostname:
        raise ValueError("请输入 HTTP(S) 订阅地址")
    with http.urlopen(
        http.Request(address, headers={"User-Agent": "clash.meta/AppRoute"}), timeout=12
    ) as response:
        raw = response.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("订阅超过 12 MB")
    return raw.decode("utf-8-sig")


def read_file(path):
    with Path(path).open("rb") as f:
        raw = f.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("文件超过 12 MB")
    return raw.decode("utf-8-sig")


def parse(text, origin="", resolve=False):
    if len(text.encode()) > MAX_BYTES:
        raise ValueError("导入内容过大")
    text = text.strip()
    if not text:
        raise ValueError("没有可导入的内容")
    if re.fullmatch(r"[A-Za-z0-9+/=_\s-]+", text):
        try:
            text = unbase(text)
        except (ValueError, UnicodeError):
            pass
    refs = []
    errors = 0
    nodes = {}
    duplicates = 0
    if re.match(r"^[a-z0-9]+://", text, re.I):
        items = text.splitlines()
    else:
        data = yaml.safe_load(text)
        if isinstance(data, list):
            items = list(data)
        elif isinstance(data, dict):
            items = list(data.get("proxies") or [])
            if data.get("type") in PROTOCOLS:
                items.append(data)
            for key, provider in (data.get("proxy-providers") or {}).items():
                if not isinstance(provider, dict):
                    continue
                if provider.get("type") == "inline":
                    items.extend(provider.get("payload") or [])
                else:
                    raw = (
                        provider.get("url")
                        if provider.get("type") == "http"
                        else provider.get("path")
                    )
                    if not raw:
                        continue
                    remote = str(origin).startswith(("http://", "https://"))
                    if remote or str(raw).startswith(("http://", "https://")):
                        ref = url.urljoin(origin, str(raw))
                        if (
                            url.urlsplit(ref).scheme not in ("http", "https")
                            or not url.urlsplit(ref).hostname
                        ):
                            raise ValueError("远程配置只能引用 HTTP(S) 来源")
                    elif origin:
                        ref = str((Path(origin).parent / str(raw)).resolve())
                    else:
                        raise ValueError("相对文件引用需要从本地 YAML 导入")
                    refs.append(ref)
        else:
            raise ValueError("未识别节点列表或 Clash YAML")

    def add(n):
        nonlocal duplicates
        i = node_id(n)
        if i in nodes:
            duplicates += 1
        nodes[i] = n

    for item in items:
        if isinstance(item, str) and not item.strip():
            continue
        try:
            add(normalize(link_node(item.strip()) if isinstance(item, str) else item))
        except (ValueError, KeyError, TypeError, AttributeError, OverflowError):
            errors += 1
    if len(refs) > 40:
        raise ValueError("引用来源过多")
    if resolve:
        for ref in refs:
            sub = parse(
                fetch(ref)
                if ref.startswith(("http://", "https://"))
                else read_file(ref),
                ref,
            )
            if sub["refs"]:
                raise ValueError("嵌套引用需单独导入")
            for n in sub["nodes"].values():
                add(n)
            errors += sub["errors"]
            duplicates += sub["duplicates"]
    return dict(nodes=nodes, refs=refs, errors=errors, duplicates=duplicates)


def safe_source_label(address):
    return (
        url.urlsplit(address).hostname
        if address.startswith(("https://", "http://"))
        else Path(address).name
    )
