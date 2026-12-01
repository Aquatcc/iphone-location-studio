"""iPhone 位置工作室 —— 启动入口。

用法：
    python app.py              # 自动选择：有 pywebview 就开原生窗口，否则开浏览器
    python app.py --browser    # 强制用默认浏览器打开
    python app.py --port 8899  # 指定端口
"""
from __future__ import annotations

import argparse
import os
import sys
import threading
import time
import webbrowser

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
WEB_ROOT = os.path.join(BASE_DIR, "web")
sys.path.insert(0, BASE_DIR)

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
    args = parser.parse_args()

    _configure_console()
    _check_dependency()

    if not os.path.isdir(WEB_ROOT):
        print("找不到 web 目录：", WEB_ROOT)
        return 1

    manager = DeviceManager()
    manager.start()

    port = _pick_port(args.port)
    server = create_server(WEB_ROOT, manager, port)
    start_in_thread(server)
    url = f"http://127.0.0.1:{port}/"
    print("=" * 56)
    print("  iPhone 位置工作室已启动")
    print("  地址：", url)
    print("  关闭本窗口即可退出（模拟定位会随之停止）")
    print("=" * 56)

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
    if not args.browser:
        try:
            import webview  # type: ignore

            print("正在打开应用窗口…")
            webview.create_window(
                "iPhone 位置工作室",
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
        except Exception as exc:  # noqa: BLE001
            print(f"（原生窗口不可用，改用浏览器：{exc}）")

    if not opened:
        webbrowser.open(url)
        print("已在浏览器中打开。按 Ctrl+C 退出。")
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

