"""iPhone 位置工作室 —— 启动入口。

用法：
    python app.py              # 自动选择：有 pywebview 就开原生窗口，否则开浏览器
    python app.py --browser    # 强制用默认浏览器打开
    python app.py --port 8899  # 指定端口
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import threading
import time
import webbrowser

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
WEB_ROOT = os.path.join(BASE_DIR, "web")
sys.path.insert(0, BASE_DIR)

# pythonnet 默认用 .NET Framework 4.8 加载，部分机器上会失败
# （Failed to resolve Python.Runtime.Loader.Initialize），强制走 .NET 8 的 coreclr。
os.environ.setdefault("PYTHONNET_RUNTIME", "coreclr")

try:
    from backend.device import DeviceManager
    from backend.server import create_server, start_in_thread
except ImportError as exc:  # pragma: no cover
    print("启动失败：", exc)
    print("请在项目目录下运行 python app.py")
    raise SystemExit(1)


def _configure_console() -> None:
    """pythonw.exe 下 sys.stdout/stderr 为 None，这里重定向到日志文件，避免 print 崩溃。"""
    if sys.stdout is None or sys.stderr is None:
        try:
            data_dir = os.path.join(BASE_DIR, ".data")
            os.makedirs(data_dir, exist_ok=True)
            log_path = os.path.join(data_dir, "app.log")
            if os.path.exists(log_path) and os.path.getsize(log_path) > 2 * 1024 * 1024:
                os.replace(log_path, log_path + ".1")
            handle = open(log_path, "a", encoding="utf-8", buffering=1)
            if sys.stdout is None:
                sys.stdout = handle  # type: ignore[assignment]
            if sys.stderr is None:
                sys.stderr = handle  # type: ignore[assignment]
        except Exception:
            pass
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except Exception:
            pass


def _check_dependency() -> None:
    try:
        import pymobiledevice3  # noqa: F401
    except ImportError:
        print("缺少依赖 pymobiledevice3。")
        print("请先运行：  pip install pymobiledevice3")
        raise SystemExit(1)


WINDOW_TITLE = "iPhone 位置工作室"


def _find_running_instance(start_port: int, count: int = 12):
    """如果本机已经有实例在跑，返回它真正在用的端口。"""
    import urllib.request

    for port in range(start_port, start_port + count):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=0.5) as resp:
                if resp.status == 200:
                    return port
        except Exception:
            continue
    return None


def _wait_hits(server, baseline: int, timeout: float = 10.0) -> bool:
    """等待本地服务收到新的请求——页面真加载了才会有请求，比查窗口标题可靠。"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if getattr(server, "hits", 0) > baseline:
            return True
        time.sleep(0.2)
    return False


def _has_window(title: str, timeout: float = 6.0) -> bool:
    """轮询是否已经出现指定标题的可见窗口（用来确认 Edge app 窗口真的打开了）。"""
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    found = []

    def _callback(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length:
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            if buf.value == title:
                found.append(hwnd)
                return False
        return True

    proc = callback_type(_callback)
    deadline = time.time() + timeout
    while time.time() < deadline:
        found.clear()
        user32.EnumWindows(proc, 0)
        if found:
            return True
        time.sleep(0.25)
    return False


def _find_browser():
    """找一个可用的 Chromium 系浏览器（Edge 优先，其次 Chrome）。"""
    env = os.environ
    candidates = [
        os.path.join(env.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"), r"Microsoft\Edge\Application\msedge.exe"),
        os.path.join(env.get("PROGRAMFILES", r"C:\Program Files"), r"Microsoft\Edge\Application\msedge.exe"),
        os.path.join(env.get("PROGRAMFILES", r"C:\Program Files"), r"Google\Chrome\Application\chrome.exe"),
        os.path.join(env.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"), r"Google\Chrome\Application\chrome.exe"),
        os.path.join(env.get("LOCALAPPDATA", ""), r"Google\Chrome\Application\chrome.exe"),
    ]
    for exe in candidates:
        if exe and os.path.isfile(exe):
            return exe
    return None


def _open_browser_window(url: str) -> bool:
    """用浏览器开一个普通窗口（不依赖系统默认浏览器关联）。"""
    exe = _find_browser()
    if not exe:
        return False
    try:
        subprocess.Popen(
            [exe, "--new-window", url, "--proxy-bypass-list=127.0.0.1;localhost;::1"],
            close_fds=True,
        )
        return True
    except Exception:
        return False


def _show_url_box(url: str) -> None:
    """所有窗口都失败时，弹个消息框把地址告诉用户。"""
    import ctypes

    text = (
        "程序已经在后台运行，但没能自动打开界面。\n\n"
        f"请手动在浏览器里访问：\n{url}\n\n"
        "（这个提示关掉后程序会继续运行）"
    )
    try:
        ctypes.windll.user32.MessageBoxW(0, text, WINDOW_TITLE, 0x40)
    except Exception:
        pass


def _wait_ready(port: int, timeout: float = 10.0) -> bool:
    """等本地 HTTP 服务真正能接受连接，再打开窗口（否则浏览器会停在错误页）。"""
    import socket

    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                return True
        except OSError:
            time.sleep(0.05)
    return False


def _open_edge_app(url: str) -> bool:
    """没有 pywebview 时，用 Edge 的 --app 模式开一个独立窗口（不需要 .NET）。"""
    candidates = [
        os.path.join(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"),
                     r"Microsoft\Edge\Application\msedge.exe"),
        os.path.join(os.environ.get("PROGRAMFILES", r"C:\Program Files"),
                     r"Microsoft\Edge\Application\msedge.exe"),
    ]
    for exe in candidates:
        if not os.path.isfile(exe):
            continue
        try:
            profile = os.path.join(BASE_DIR, ".data", "edge-app")
            os.makedirs(profile, exist_ok=True)
            subprocess.Popen(
                [
                    exe,
                    f"--app={url}",
                    f"--user-data-dir={profile}",
                    "--no-first-run",
                    "--no-default-browser-check",
                    "--proxy-bypass-list=127.0.0.1;localhost;::1",
                ],
                close_fds=True,
            )
            return True
        except Exception:
            continue
    return False


def _pick_port(preferred: int) -> int:
    from socket import AF_INET, SOCK_STREAM, socket

    for port in range(preferred, preferred + 30):
        with socket(AF_INET, SOCK_STREAM) as probe:
            try:
                probe.bind(("127.0.0.1", port))
            except OSError:
                continue
            return port
    with socket(AF_INET, SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def main() -> int:
    parser = argparse.ArgumentParser(description="iPhone 位置工作室")
    parser.add_argument("--port", type=int, default=int(os.environ.get("LOCATION_STUDIO_PORT", "8720")))
    parser.add_argument("--browser", action="store_true", help="强制使用默认浏览器")
    parser.add_argument("--no-open", action="store_true", help="只启动服务，不自动打开界面")
    parser.add_argument("--tk", action="store_true", help="强制使用原生 tkinter 窗口（不依赖浏览器）")
    args = parser.parse_args()

    _configure_console()
    _check_dependency()

    # 单实例：如果已经有实例在跑，直接给它开窗口，不再起新服务
    if not args.no_open:
        running = _find_running_instance(args.port)
        if running is not None:
            existing_url = f"http://127.0.0.1:{running}/"
            print("检测到程序已在运行：", existing_url)
            print("正在打开界面…")
            if args.tk:
                import tkui

                tkui.run(existing_url)
                return 0
            if not _open_edge_app(existing_url):
                _open_browser_window(existing_url)
            print("已交给已有实例，本进程退出。")
            time.sleep(1.5)
            return 0

    if not os.path.isdir(WEB_ROOT):
        print("找不到 web 目录：", WEB_ROOT)
        return 1

    manager = DeviceManager()
    manager.start()

    port = _pick_port(args.port)
    server = create_server(WEB_ROOT, manager, port)
    start_in_thread(server)
    _wait_ready(port)
    url = f"http://127.0.0.1:{port}/"
    print("=" * 56)
    print("  iPhone 位置工作室已启动")
    print("  地址：", url)
    print("  关闭本窗口即可退出（模拟定位会随之停止）")
    print("=" * 56)

    if args.tk:
        import tkui

        tkui.run(url)
        manager.shutdown()
        server.shutdown()
        return 0

    if args.no_open:
        try:
            while True:
                time.sleep(0.5)
        except KeyboardInterrupt:
            pass
        finally:
            manager.shutdown()
            server.shutdown()
        return 0

    opened = False
    used_webview = False
    if not args.browser:
        print("正在打开应用窗口…")
        try:
            import webview  # type: ignore

            webview.create_window(
                WINDOW_TITLE,
                url,
                width=1360,
                height=860,
                min_size=(1000, 660),
                background_color="#0b0f16",
            )
            storage = os.path.join(BASE_DIR, ".data")
            os.makedirs(storage, exist_ok=True)
            webview.start(private_mode=False, storage_path=storage)
            opened = True
            used_webview = True
        except Exception as exc:  # noqa: BLE001
            print(f"（原生窗口不可用：{exc}）")

        if not opened:
            print("改用 Edge 独立窗口…")
            before = getattr(server, "hits", 0)
            if _open_edge_app(url) and _wait_hits(server, before, 6.0):
                opened = True
                # 注意：Edge 窗口是独立进程，本进程必须继续活着提供服务，
                # 所以这里不设置 used_webview，后面会进入常驻循环。
                print("已在独立窗口中打开。")
            else:
                print("（Edge 独立窗口没有就绪）")

        if not opened:
            print("改用浏览器窗口…")
            before = getattr(server, "hits", 0)
            if _open_browser_window(url) and _wait_hits(server, before, 6.0):
                opened = True
                print("已在浏览器中打开。")
            else:
                print("（浏览器窗口也没有就绪）")

    if not opened:
        # 默认浏览器关联可能坏掉（例如残留的 SLBrowser），这里兜底
        before = getattr(server, "hits", 0)
        try:
            webbrowser.open(url)
        except Exception:
            pass
        if _wait_hits(server, before, 4.0):
            opened = True
            print("已在浏览器中打开。")

    if not opened:
        print("浏览器打不开，改用原生窗口…")
        try:
            import tkui

            tkui.run(url)
            opened = True
            used_webview = True
        except Exception as exc:  # noqa: BLE001
            print("（原生窗口也失败：", exc, "）")
            print("请在浏览器打开：", url)
            _show_url_box(url)

    if not used_webview:
        print("关闭窗口后按 Ctrl+C 或直接关掉本窗口即可退出。")
        try:
            while True:
                time.sleep(0.5)
        except KeyboardInterrupt:
            pass

    manager.shutdown()
    server.shutdown()
    print("已退出。")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        raise SystemExit(0)

