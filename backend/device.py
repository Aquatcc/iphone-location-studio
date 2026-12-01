"""设备会话管理：在后台线程里跑一个 asyncio 事件循环，独占与 iPhone 的连接。

GUI 线程只负责把命令丢进队列、读取状态快照，绝不直接碰 DTX 连接。
"""
from __future__ import annotations

import asyncio
import copy
import threading
import time
import traceback
from collections import deque
from contextlib import AsyncExitStack
from typing import Any, Optional

try:
    from . import geo
except ImportError:  # 直接以脚本方式运行
    import geo  # type: ignore


class DeviceError(Exception):
    """可以直接展示给用户的错误。"""


def _major(version: str) -> int:
    try:
        return int(str(version).split(".")[0])
    except (ValueError, AttributeError):
        return 0


def _friendly(exc: BaseException) -> str:
    text = str(exc) or exc.__class__.__name__
    low = text.lower()
    if "usbmux" in low and ("connect" in low or "socket" in low):
        return (
            "连不上 Apple 移动设备服务 (usbmuxd)。请安装桌面版 iTunes 或「Apple 设备」，"
            "并确认服务 Apple Mobile Device Service 正在运行，然后重新插拔数据线。"
        )
    if "pair" in low:
        return "设备未配对：请在 iPhone 上点「信任」并输入锁屏密码后重试。"
    if "password" in low or "passcode" in low:
        return "设备处于锁屏或需要密码状态，请解锁 iPhone 后重试。"
    if "developer mode" in low or "developermode" in low:
        return "需要在 iPhone 上开启「开发者模式」后才能继续。"
    if "no device" in low or "not found" in low:
        return "没有找到已连接的 iPhone，请检查数据线并用「信任」授权。"
    return text


class DeviceManager:
    def __init__(self) -> None:
        self._thread: Optional[threading.Thread] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._queue: Optional[asyncio.Queue] = None
        self._ready = threading.Event()
        self._lock = threading.Lock()

        self._stack: Optional[AsyncExitStack] = None
        self._ls = None
        self._sp = None
        self._udid: Optional[str] = None

        self._state: dict[str, Any] = {
            "phase": "starting",
            "usbmux_ok": None,
            "usbmux_error": None,
            "devices": [],
            "device": None,
            "session": {"active": False, "transport": None},
            "location": None,
            "op": {"id": 0, "kind": None, "status": "idle", "message": None, "ts": 0.0},
            "dev_mode_hint": False,
            "version": None,
        }
        self._logs: deque[dict[str, Any]] = deque(maxlen=800)
        self._next_log = 1
        self._next_op = 1

    # ------------------------------------------------------------------ 对外
    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._run, name="device-loop", daemon=True)
        self._thread.start()
        self._ready.wait(timeout=5)

    def shutdown(self) -> None:
        if not self._loop:
            return
        try:
            self._loop.call_soon_threadsafe(lambda: self._queue.put_nowait({"kind": "shutdown"}))
        except Exception:
            pass

    def submit(self, kind: str, **payload: Any) -> int:
        if not self._loop or not self._queue:
            raise DeviceError("后台服务尚未就绪")
        op_id = self._next_op
        self._next_op += 1
        item = {"kind": kind, "op": op_id, **payload}
        self._loop.call_soon_threadsafe(self._queue.put_nowait, item)
        return op_id

    def snapshot(self, since_log: int = 0) -> dict[str, Any]:
        with self._lock:
            state = copy.deepcopy(self._state)
            logs = [dict(x) for x in self._logs if x["id"] > since_log]
            next_log = self._logs[-1]["id"] if self._logs else 0
        return {"state": state, "logs": logs, "log_cursor": max(next_log, since_log)}

    # ------------------------------------------------------------------ 线程
    def _run(self) -> None:
        if hasattr(asyncio, "WindowsSelectorEventLoopPolicy"):
            try:
                asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
            except Exception:
                pass
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        try:
            self._loop.run_until_complete(self._main())
        except Exception:
            self._log("error", "后台事件循环异常退出：" + traceback.format_exc(limit=3))
        finally:
            try:
                pending = asyncio.all_tasks(self._loop)
                for task in pending:
                    task.cancel()
                if pending:
                    self._loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
            except Exception:
                pass
            self._loop.close()

    async def _main(self) -> None:
        self._queue = asyncio.Queue()
        self._ready.set()
        try:
            from importlib.metadata import version as pkg_version

            self._update(version=pkg_version("pymobiledevice3"))
        except Exception:
            pass
        self._log("info", "位置服务已启动。")
        await self._refresh_devices(announce=True)
        self._update(phase="idle")

        while True:
            item = await self._queue.get()
            kind = item.get("kind")
            if kind == "shutdown":
                await self._close_session(silent=True)
                return
            try:
                await self._dispatch(item)
            except DeviceError as exc:
                self._finish_op(item.get("op"), "error", str(exc))
                self._log("error", str(exc))
                self._update(busy=False, phase="idle")
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001
                message = _friendly(exc)
                self._finish_op(item.get("op"), "error", message)
                self._log("error", message)
                self._update(busy=False, phase="idle", error=message)
                if item.get("kind") != "refresh":
                    self._log("debug", traceback.format_exc(limit=3).replace("\n", " | ")[:500])

    async def _dispatch(self, item: dict[str, Any]) -> None:
        kind = item.get("kind")
        if kind == "refresh":
            await self._refresh_devices(announce=True)
            self._finish_op(item.get("op"), "ok", None)
        elif kind == "connect":
            await self._connect(item.get("udid"))
            self._finish_op(item.get("op"), "ok", "已连接")
        elif kind == "disconnect":
            await self._close_session()
            self._finish_op(item.get("op"), "ok", "已断开")
        elif kind == "set":
            await self._set_location(float(item["lat"]), float(item["lon"]))
            self._finish_op(item.get("op"), "ok", "已应用到设备")
        elif kind == "clear":
            await self._clear_location()
            self._finish_op(item.get("op"), "ok", "已还原真实位置")
        elif kind == "reveal-dev-mode":
            self._update(busy=True)
            try:
                await self._reveal_developer_mode()
            finally:
                self._update(busy=False)
            self._finish_op(item.get("op"), "ok", "已请求显示开发者模式开关")
        elif kind == "dev-mode-status":
            self._update(busy=True)
            try:
                await self._refresh_developer_mode()
            finally:
                self._update(busy=False)
            self._finish_op(item.get("op"), "ok", None)

    # ------------------------------------------------------------------ 设备
    async def _refresh_devices(self, announce: bool = False) -> None:
        try:
            from pymobiledevice3.usbmux import list_devices

            devices = await list_devices()
        except Exception as exc:  # noqa: BLE001
            hint = _friendly(exc)
            self._update(devices=[], usbmux_ok=False, usbmux_error=hint)
            if announce:
                self._log("warn", hint)
            return

        listing = []
        for dev in devices:
            listing.append({"udid": dev.serial, "transport": dev.connection_type})
        self._update(devices=listing, usbmux_ok=True, usbmux_error=None)
        if announce:
            if listing:
                self._log("info", f"发现 {len(listing)} 台设备。")
            else:
                self._log("warn", "未发现设备：请用数据线连接 iPhone，并在手机上点「信任」。")

    async def _connect(self, udid: Optional[str]) -> None:
        from pymobiledevice3.lockdown import create_using_usbmux

        await self._close_session(silent=True)
        self._update(phase="connecting", busy=True, error=None, dev_mode_hint=False)
        self._log("info", "正在与设备握手，如手机弹出「信任此电脑」请点信任并输入密码…")

        lockdown = None
        stack = AsyncExitStack()
        await stack.__aenter__()
        try:
            lockdown = await create_using_usbmux(serial=udid, autopair=True)
            stack.push_async_callback(lockdown.close)

            info = {
                "udid": lockdown.udid or udid,
                "name": lockdown.all_values.get("DeviceName") or "iPhone",
                "product": lockdown.all_values.get("ProductType") or "",
                "version": lockdown.product_version,
                "serial": lockdown.all_values.get("SerialNumber") or "",
                "developer_mode": None,
                "transport": None,
            }
            self._update(device=info)

            try:
                info["developer_mode"] = await lockdown.get_developer_mode_status()
            except Exception:  # noqa: BLE001
                info["developer_mode"] = None
            self._update(device=info)
            self._log("info", f"已连接 {info['name']}（{info['product']} / iOS {info['version']}）。")

            if _major(info["version"]) >= 17:
                self._update(phase="tunnel")
                self._log("info", "iOS 17+：正在建立用户态隧道，首次约需 5~15 秒…")
                from pymobiledevice3.remote.userspace_tunnel import UserspaceRsdTunnel

                tunnel = UserspaceRsdTunnel(serial=info["udid"])
                sp = await stack.enter_async_context(tunnel)
                info["transport"] = "rsd"
            else:
                sp = lockdown
                info["transport"] = "lockdown"
            self._update(device=info)

            self._update(phase="ddi")
            self._log("info", "正在检查开发者镜像 (DDI)，首次使用会联网下载，请耐心等待…")
            from pymobiledevice3.exceptions import AlreadyMountedError
            from pymobiledevice3.services.mobile_image_mounter import auto_mount

            try:
                await auto_mount(sp)
                self._log("info", "开发者镜像就绪。")
            except AlreadyMountedError:
                self._log("info", "开发者镜像已挂载。")

            self._update(phase="session")
            from pymobiledevice3.services.dvt.instruments.dvt_provider import DvtProvider
            from pymobiledevice3.services.dvt.instruments.location_simulation import LocationSimulation

            dvt = await stack.enter_async_context(DvtProvider(sp))
            ls = await stack.enter_async_context(LocationSimulation(dvt))

            self._stack = stack
            self._ls = ls
            self._sp = sp
            self._udid = info["udid"]
            self._update(
                session={"active": True, "transport": info["transport"]},
                phase="ready",
                busy=False,
                error=None,
            )
            self._log("ok", "定位通道已就绪，可以在地图上选点了。")
        except Exception as exc:  # noqa: BLE001
            try:
                await stack.aclose()
            except Exception:
                pass
            message = _friendly(exc)
            hint = "developer mode" in message.lower() or "开发者模式" in message
            self._update(device=None, session={"active": False, "transport": None}, dev_mode_hint=hint)
            raise DeviceError(message) from exc

    async def _close_session(self, silent: bool = False) -> None:
        self._ls = None
        self._sp = None
        self._udid = None
        stack, self._stack = self._stack, None
        if stack is not None:
            try:
                await stack.aclose()
            except Exception:
                pass
        self._update(session={"active": False, "transport": None}, phase="idle", busy=False)
        if not silent:
            self._log("info", "已断开设备。")

    async def _set_location(self, lat: float, lon: float) -> None:
        if self._ls is None:
            raise DeviceError("尚未连接设备，请先点「连接」。")
        self._update(busy=True, phase="setting")
        self._log("info", f"发送坐标 WGS-84 {lat:.6f}, {lon:.6f}")
        try:
            await asyncio.wait_for(self._ls.set(lat, lon), timeout=25)
        except Exception:  # noqa: BLE001
            self._log("warn", "定位会话可能已失效，正在自动重连…")
            udid = self._udid
            await self._connect(udid)
            if self._ls is None:
                raise
            await asyncio.wait_for(self._ls.set(lat, lon), timeout=25)
        self._update(location={"lat": lat, "lon": lon, "ts": time.time()}, busy=False, phase="ready")
        self._log("ok", "设备位置已更新。")

    async def _clear_location(self) -> None:
        if self._ls is None:
            raise DeviceError("尚未连接设备，请先点「连接」。")
        self._update(busy=True, phase="setting")
        try:
            await asyncio.wait_for(self._ls.clear(), timeout=25)
        finally:
            self._update(busy=False, phase="ready")
        self._update(location=None)
        self._log("ok", "已停止模拟，设备回到真实定位。")

    async def _reveal_developer_mode(self) -> None:
        from pymobiledevice3.services.amfi import AmfiService

        errors: list[str] = []
        if self._sp is not None:
            try:
                await AmfiService(self._sp).reveal_developer_mode_option_in_ui()
                self._log(
                    "info",
                    "\u5df2\u8bf7\u6c42\u663e\u793a\u5f00\u5173\uff1a\u8bf7\u5230 iPhone \u7684 \u8bbe\u7f6e \u2192 \u9690\u79c1\u4e0e\u5b89\u5168\u6027 \u62c9\u5230\u6700\u5e95\u90e8\u67e5\u770b\u300c\u5f00\u53d1\u8005\u6a21\u5f0f\u300d\uff0c\u53ef\u80fd\u9700\u8981\u91cd\u542f\u4e00\u6b21\u3002",
                )
                await self._refresh_developer_mode()
                return
            except Exception as exc:  # noqa: BLE001
                errors.append(str(exc))

        from pymobiledevice3.lockdown import create_using_usbmux

        try:
            lockdown = await create_using_usbmux(serial=self._udid, autopair=False)
            try:
                await AmfiService(lockdown).reveal_developer_mode_option_in_ui()
            finally:
                await lockdown.close()
            self._log(
                "info",
                "\u5df2\u8bf7\u6c42\u663e\u793a\u5f00\u5173\uff1a\u8bf7\u5230 iPhone \u7684 \u8bbe\u7f6e \u2192 \u9690\u79c1\u4e0e\u5b89\u5168\u6027 \u62c9\u5230\u6700\u5e95\u90e8\u67e5\u770b\u300c\u5f00\u53d1\u8005\u6a21\u5f0f\u300d\uff0c\u53ef\u80fd\u9700\u8981\u91cd\u542f\u4e00\u6b21\u3002",
            )
        except Exception as exc:  # noqa: BLE001
            errors.append(str(exc))
            raise DeviceError("\u65e0\u6cd5\u6253\u5f00\u5f00\u53d1\u8005\u6a21\u5f0f\u5f00\u5173\uff1a" + _friendly(exc)) from exc

    async def _refresh_developer_mode(self) -> None:
        from pymobiledevice3.lockdown import create_using_usbmux

        value = None
        if self._sp is not None:
            try:
                value = await self._sp.get_developer_mode_status()
            except Exception:  # noqa: BLE001
                value = None
        if value is None:
            lockdown = await create_using_usbmux(serial=self._udid, autopair=False)
            try:
                value = await lockdown.get_developer_mode_status()
            finally:
                await lockdown.close()
        device = dict(self._state.get("device") or {})
        device["developer_mode"] = value
        self._update(device=device)

    # ------------------------------------------------------------------ 状态
    def _update(self, **kwargs: Any) -> None:
        with self._lock:
            for key, value in kwargs.items():
                if key == "device" and value is not None:
                    merged = dict(self._state.get("device") or {})
                    merged.update(value)
                    self._state["device"] = merged
                else:
                    self._state[key] = value

    def _log(self, level: str, message: str) -> None:
        with self._lock:
            entry = {"id": self._next_log, "t": time.time(), "level": level, "msg": message}
            self._next_log += 1
            self._logs.append(entry)

    def _finish_op(self, op_id: Optional[int], status: str, message: Optional[str]) -> None:
        if op_id is None:
            return
        with self._lock:
            self._state["op"] = {
                "id": op_id,
                "status": status,
                "message": message,
                "ts": time.time(),
            }
