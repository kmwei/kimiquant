"""Native UI and isolated named-pipe smoke checks; never loads or trades in QMT."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import threading


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe")
    args = parser.parse_args()
    output = Path(__file__).resolve().parent / "qa"
    output.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="kimiquant-extreme-qa-") as temp:
        os.environ["KIMIQUANT_DESKTOP_DATA_DIR"] = temp
        from kimiquant.pipe_client import PipeRpcClient
        from desktop.kimiquant_desktop.extreme import PIPE_NAME, ExtremeBridge
        launcher = [str(Path(args.exe).resolve())] if args.exe else [sys.executable, "-m", "desktop.kimiquant_desktop"]
        bridge = ExtremeBridge(temp, launcher=launcher)
        bridge.start()
        process = bridge.process
        try:
            deadline = time.monotonic() + 20
            while not (Path(temp) / "status.json").is_file():
                if process.poll() is not None:
                    raise RuntimeError("QA hub exited before status")
                if time.monotonic() > deadline:
                    raise RuntimeError("QA hub startup timed out")
                time.sleep(.1)
            # Handshake only: no QMT connection, order, cancellation or external network.
            client = PipeRpcClient(pipe_name=PIPE_NAME, timeout=1)
            client.start()
            assert bridge.snapshot()["running"] and not bridge.snapshot()["ready"]
            from kimiquant.pipe_transport import connect_pipe, dumps_pipe_message, loads_pipe_message
            from kimiquant.protocol import loads_message, pack_response
            peers = []
            try:
                for role in ("qmt_rx", "qmt_tx"):
                    peer = connect_pipe(PIPE_NAME)
                    peers.append(peer)
                    peer.write_frame(dumps_pipe_message({"type": "hello", "role": role,
                        "request_channel": "kimiquant.normal.request", "instance_id": "qa-only", "process_id": os.getpid()}))
                deadline = time.monotonic() + 5
                while not bridge.snapshot()["ready"] and time.monotonic() < deadline:
                    time.sleep(.1)
                assert bridge.snapshot()["ready"], "paired mock QMT must be online"
                def reply():
                    envelope = loads_pipe_message(peers[0].read_frame())
                    request = loads_message(envelope["payload"])
                    assert request["action"] == "qa.ping"
                    peers[1].write_frame(dumps_pipe_message({"type": "publish", "payload": pack_response(request["id"], result={"pong": True})}))
                worker = threading.Thread(target=reply, daemon=True)
                worker.start()
                assert client.request("qa.ping", timeout=3) == {"pong": True}
                worker.join(timeout=3)
                print("RELAY_OK mock QMT handshake and ping round-trip; no QMT process or trade", flush=True)
            finally:
                for peer in peers:
                    peer.close()
            client.close()
            print("PIPE_OK", "EXE" if args.exe else "SOURCE", flush=True)
        finally:
            bridge.stop()
            assert not bridge.snapshot()["running"]
        if args.exe:
            from PIL import ImageGrab
            import win32gui
            process = subprocess.Popen([str(Path(args.exe).resolve()), "--preview"], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            window = 0
            try:
                deadline = time.monotonic() + 25
                while not window and time.monotonic() < deadline:
                    window = win32gui.FindWindow(None, "KimiQuant miniQMT 桥接 · 穿透模式")
                    if process.poll() is not None:
                        raise RuntimeError("Frozen preview exited")
                    time.sleep(.2)
                assert window
                deadline = time.monotonic() + 8
                while True:
                    image = ImageGrab.grab(window=window)
                    if len(image.getcolors(image.width*image.height)) > 100 or time.monotonic() > deadline:
                        break
                    time.sleep(.2)
                time.sleep(1)
                image = ImageGrab.grab(window=window)
                image.save(output / "exe-preview.png")
                assert image.width >= 900 and image.height >= 720
                assert len(image.getcolors(image.width*image.height)) > 100
                print("EXE_UI_OK native single window; no WebView2 or browser required", flush=True)
            finally:
                if window:
                    win32gui.PostMessage(window, 0x10, 0, 0)
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=10)
                    process.wait(timeout=10)
        if not args.exe:
            import tkinter as tk
            from PIL import ImageGrab
            from desktop.kimiquant_desktop.app import KimiQuantApp
            root = tk.Tk()
            app = KimiQuantApp(root, preview=True)
            try:
                for width, height in ((1160, 900), (900, 820)):
                    root.geometry("%dx%d+30+30" % (width, height))
                    root.update()
                    app.mode.set("password"); app.switch_mode(); root.update()
                    assert app.credential.cget("show") == "*"
                    assert not app.sms.winfo_manager()
                    app.mode.set("sms"); app.switch_mode(); root.update()
                    assert app.sms.winfo_manager()
                    assert app.editor.get("1.0", "1.end") == "# -*- coding: gbk -*-"
                    assert app.editor.winfo_width() > 350
                    assert app.python_choice.winfo_width() > 180
                    root.update(); time.sleep(.2)
                    ImageGrab.grab(window=root.winfo_id()).save(output / ("preview-%d.png" % width))
                print("UI_OK single page; manual GBK entry; password/SMS switch; no deployment or trading", flush=True)
            finally:
                app.closed = True
                root.destroy()


if __name__ == "__main__":
    main()
