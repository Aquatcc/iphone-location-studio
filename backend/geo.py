"""坐标转换与地址搜索。

高德/腾讯等地块使用 GCJ-02，iPhone 的 GPS 使用 WGS-84，两者在中国大陆相差
几百米，直接混用会出现明显偏移，所以这里统一在 WGS-84 上做业务、仅在渲染
高德图层时转换。
"""
from __future__ import annotations

import json
import math
import urllib.parse
import urllib.request
from typing import Any, Optional

_A = 6378245.0
_EE = 0.00669342162296594323


def _t_lat(x: float, y: float) -> float:
    ret = -100.0 + 2.0 * x + 3.0 * y + 0.2 * y * y + 0.1 * x * y + 0.2 * math.sqrt(abs(x))
    ret += (20.0 * math.sin(6.0 * x * math.pi) + 20.0 * math.sin(2.0 * x * math.pi)) * 2.0 / 3.0
    ret += (20.0 * math.sin(y * math.pi) + 40.0 * math.sin(y / 3.0 * math.pi)) * 2.0 / 3.0
    ret += (160.0 * math.sin(y / 12.0 * math.pi) + 320 * math.sin(y * math.pi / 30.0)) * 2.0 / 3.0
    return ret


def _t_lon(x: float, y: float) -> float:
    ret = 300.0 + x + 2.0 * y + 0.1 * x * x + 0.1 * x * y + 0.1 * math.sqrt(abs(x))
    ret += (20.0 * math.sin(6.0 * x * math.pi) + 20.0 * math.sin(2.0 * x * math.pi)) * 2.0 / 3.0
    ret += (20.0 * math.sin(x * math.pi) + 40.0 * math.sin(x / 3.0 * math.pi)) * 2.0 / 3.0
    ret += (150.0 * math.sin(x / 12.0 * math.pi) + 300.0 * math.sin(x / 30.0 * math.pi)) * 2.0 / 3.0
    return ret


def out_of_china(lat: float, lon: float) -> bool:
    return not (73.66 < lon < 135.05 and 3.86 < lat < 53.55)


def wgs84_to_gcj02(lat: float, lon: float) -> tuple[float, float]:
    if out_of_china(lat, lon):
        return lat, lon
    dlat = _t_lat(lon - 105.0, lat - 35.0)
    dlon = _t_lon(lon - 105.0, lat - 35.0)
    radlat = lat / 180.0 * math.pi
    magic = math.sin(radlat)
    magic = 1 - _EE * magic * magic
    sqrtmagic = math.sqrt(magic)
    dlat = (dlat * 180.0) / ((_A * (1 - _EE)) / (magic * sqrtmagic) * math.pi)
    dlon = (dlon * 180.0) / (_A / sqrtmagic * math.cos(radlat) * math.pi)
    return lat + dlat, lon + dlon


def gcj02_to_wgs84(lat: float, lon: float) -> tuple[float, float]:
    """迭代反解，精度优于正解一次取反（误差 < 1cm）。"""
    if out_of_china(lat, lon):
        return lat, lon
    wlat, wlon = lat, lon
    for _ in range(8):
        glat, glon = wgs84_to_gcj02(wlat, wlon)
        wlat += lat - glat
        wlon += lon - glon
        if abs(lat - glat) < 1e-10 and abs(lon - glon) < 1e-10:
            break
    return wlat, wlon


def gcj02_to_bd09(lat: float, lon: float) -> tuple[float, float]:
    z = math.sqrt(lon * lon + lat * lat) + 0.00002 * math.sin(lat * math.pi * 3000.0 / 180.0)
    theta = math.atan2(lat, lon) + 0.000003 * math.cos(lon * math.pi * 3000.0 / 180.0)
    return z * math.sin(theta) + 0.006, z * math.cos(theta) + 0.0065


def bd09_to_gcj02(lat: float, lon: float) -> tuple[float, float]:
    x, y = lon - 0.0065, lat - 0.006
    z = math.sqrt(x * x + y * y) - 0.00002 * math.sin(y * math.pi * 3000.0 / 180.0)
    theta = math.atan2(y, x) - 0.000003 * math.cos(x * math.pi * 3000.0 / 180.0)
    return z * math.sin(theta), z * math.cos(theta)


def to_wgs84(lat: float, lon: float, system: str) -> tuple[float, float]:
    system = (system or "wgs84").lower()
    if system in ("gcj02", "gcj-02", "amap", "gaode", "tencent"):
        return gcj02_to_wgs84(lat, lon)
    if system in ("bd09", "bd-09", "baidu"):
        return gcj02_to_wgs84(*bd09_to_gcj02(lat, lon))
    return lat, lon


_UA = "iPhoneLocationStudio/1.0 (local desktop tool)"


def _http_json(url: str, timeout: float = 8.0) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": _UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", "replace"))


def search_places(query: str, limit: int = 8) -> list[dict[str, Any]]:
    """在线搜索地名。优先 Nominatim（WGS-84），失败再退到高德网页接口（GCJ-02）。"""
    query = (query or "").strip()
    if not query:
        return []

    results: list[dict[str, Any]] = []
    try:
        params = urllib.parse.urlencode(
            {"q": query, "format": "jsonv2", "limit": limit, "accept-language": "zh-CN,zh"}
        )
        data = _http_json(f"https://nominatim.openstreetmap.org/search?{params}")
        for item in data:
            results.append(
                {
                    "name": item.get("display_name", ""),
                    "short": (item.get("display_name") or "").split(",")[0],
                    "lat": float(item["lat"]),
                    "lon": float(item["lon"]),
                    "crs": "wgs84",
                    "source": "OpenStreetMap",
                }
            )
    except Exception:
        results = []

    if not results:
        try:
            params = urllib.parse.urlencode(
                {
                    "query_type": "TQUERY",
                    "pagesize": limit,
                    "pagenum": 1,
                    "qii": "true",
                    "cluster_state": 5,
                    "need_utd": "true",
                    "utd_sceneid": 1000,
                    "div": "PC1000",
                    "addr_poi_merge": "true",
                    "is_classify": "true",
                    "zoom": 12,
                    "keywords": query,
                }
            )
            data = _http_json(f"https://www.amap.com/service/poiInfo?{params}")
            pois = (data.get("data") or {}).get("poi_list") or []
            for poi in pois:
                loc = (poi.get("longitude"), poi.get("latitude"))
                if not loc[0] or not loc[1]:
                    continue
                results.append(
                    {
                        "name": " ".join(filter(None, [poi.get("name"), poi.get("address")])),
                        "short": poi.get("name") or query,
                        "lat": float(loc[1]),
                        "lon": float(loc[0]),
                        "crs": "gcj02",
                        "source": "高德地图",
                    }
                )
        except Exception:
            results = []

    return results[:limit]
