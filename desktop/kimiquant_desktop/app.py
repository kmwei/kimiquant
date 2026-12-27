from __future__ import annotations

import json
import os
from pathlib import Path
import queue
import re
import sys
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from tkinter.scrolledtext import ScrolledText
import webbrowser

from . import DESKTOP_VERSION
from .auth import AuthClient, LicenseStatus
from .environment import detect_python_environments, inspect_python
from .extreme import ExtremeBridge, qmt_entry, run_hub
from .package_installer import install_wheel
from .paths import settings_path, resource_root
from .xtquant_manager import XtquantManager, probe_xtquant


class KimiQuantApp:
    def __init__(self, root, preview=False):
        self.root, self.preview = root, preview
        self.events = queue.Queue()
        self.busy = False
        self.closed = False
        self.authority = LicenseStatus(False, False)
        self.auth = AuthClient("https://www.kimiquant.cn/_sig")
        self.bridge = ExtremeBridge()
        self.python = tk.StringVar()
        self.status = tk.StringVar(value="桥接未启动 · 等待 QMT")
        self.account = tk.StringVar(value="未登录")
        self.message = tk.StringVar(value="")
        self.mode = tk.StringVar(value="sms")
        try:
            self.settings = json.loads(settings_path().read_text(encoding="utf-8"))
            self.python.set(self.settings.get("python_executable", ""))
        except (OSError, ValueError):
            self.settings = {}
        root.title("KimiQuant miniQMT 桥接 · 穿透模式")
        root.geometry("1160x860")
        root.minsize(900, 720)
        root.configure(bg="#ffffff")
        try:
            root.iconbitmap(str(resource_root() / "assets/kimiquant.ico"))
        except tk.TclError:
            pass
        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure(".", font=("Microsoft YaHei UI", 10), background="#ffffff", foreground="#243a43")
        style.configure("TButton", padding=(12, 7))
        style.configure("TEntry", padding=7, fieldbackground="#ffffff")
        style.configure("TCombobox", padding=7, fieldbackground="#ffffff")
        style.configure("Title.TLabel", font=("Microsoft YaHei UI", 17, "bold"))
        style.configure("Section.TLabel", font=("Microsoft YaHei UI", 12, "bold"))
        self.build()
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.after(100, self.pump)
        root.after(1000, self.refresh_status)
        if preview:
            self.message.set("预览：未登录、未安装、未连接 QMT")
        else:
            self.task(self.detect, quiet=True)

    def build(self):
        header = ttk.Frame(self.root, padding=(24, 18))
        header.pack(fill="x")
        logo = resource_root() / "assets/logo.png"
        if logo.is_file():
            self.logo = tk.PhotoImage(file=str(logo))
            self.logo = self.logo.subsample(max(1, self.logo.width() // 32))
            ttk.Label(header, image=self.logo).pack(side="left", padx=(0, 10))
        ttk.Label(header, text="KimiQuant miniQMT 桥接", style="Title.TLabel").pack(side="left")
        ttk.Label(header, text="  v" + DESKTOP_VERSION + " · 穿透模式").pack(side="left")
        ttk.Label(header, textvariable=self.account).pack(side="right")
        ttk.Separator(self.root).pack(fill="x")
        self.body = ttk.Frame(self.root, padding=24)
        self.body.pack(fill="both", expand=True)
        self.body.columnconfigure(0, weight=4, minsize=330)
        self.body.columnconfigure(1, weight=6, minsize=420)
        self.body.rowconfigure(0, weight=1)
        left = ttk.Frame(self.body, padding=(0, 0, 24, 0))
        left.grid(row=0, column=0, sticky="nsew")
        right = ttk.Frame(self.body, padding=(24, 0, 0, 0))
        right.grid(row=0, column=1, sticky="nsew")
        ttk.Separator(self.body, orient="vertical").grid(row=0, column=0, sticky="nse", padx=(0, 1))
        ttk.Label(left, text="软件登录", style="Section.TLabel").pack(anchor="w")
        self.login = ttk.Frame(left)
        self.login.pack(fill="x", pady=(10, 12))
        modes = ttk.Frame(self.login)
        modes.pack(fill="x")
        for text, mode in (("短信登录 / 注册", "sms"), ("密码登录", "password")):
            ttk.Radiobutton(modes, text=text, value=mode, variable=self.mode, command=self.switch_mode).pack(side="left", padx=(0, 12))
        ttk.Label(self.login, text="手机号").pack(anchor="w", pady=(10, 3))
        self.phone = ttk.Entry(self.login)
        self.phone.pack(fill="x")
        self.credential_label = ttk.Label(self.login, text="验证码")
        self.credential_label.pack(anchor="w", pady=(8, 3))
        credentials = ttk.Frame(self.login)
        credentials.pack(fill="x")
        self.credential = ttk.Entry(credentials)
        self.credential.pack(side="left", fill="x", expand=True)
        self.sms = ttk.Button(credentials, text="获取验证码", command=lambda: self.task(self.send_sms))
        self.sms.pack(side="left", padx=(6, 0))
        ttk.Button(self.login, text="登录", command=lambda: self.task(self.sign_in)).pack(fill="x", pady=(10, 0))
        links = ttk.Frame(left)
        links.pack(fill="x")
        ttk.Button(links, text="设置 / 忘记密码", command=lambda: webbrowser.open("https://www.kimiquant.cn/tools/signal")).pack(side="left")
        ttk.Button(links, text="退出登录", command=lambda: self.task(self.sign_out)).pack(side="right")
        ttk.Separator(left).pack(fill="x", pady=18)
        ttk.Label(left, text="策略 Python", style="Section.TLabel").pack(anchor="w")
        row = ttk.Frame(left)
        row.pack(fill="x", pady=(10, 8))
        self.python_choice = ttk.Combobox(row, textvariable=self.python)
        self.python_choice.pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="选择…", command=self.choose_python).pack(side="right", padx=(6, 0))
        row = ttk.Frame(left)
        row.pack(fill="x")
        ttk.Button(row, text="安装兼容包", command=self.prepare).pack(side="left")
        ttk.Button(row, text="检测环境", command=lambda: self.task(self.inspect)).pack(side="left", padx=6)
        ttk.Button(row, text="恢复原版", command=self.restore).pack(side="left")
        ttk.Separator(left).pack(fill="x", pady=18)
        ttk.Label(left, text="本机连接", style="Section.TLabel").pack(anchor="w")
        ttk.Label(left, textvariable=self.status, wraplength=340).pack(anchor="w", pady=10)
        row = ttk.Frame(left)
        row.pack(fill="x")
        ttk.Button(row, text="启动桥接", command=lambda: self.task(self.start)).pack(side="left")
        ttk.Button(row, text="停止桥接", command=self.stop).pack(side="left", padx=6)
        ttk.Label(left, text="运行记录", style="Section.TLabel").pack(anchor="w", pady=(22, 8))
        self.logs = ScrolledText(left, height=7, wrap="word", font=("Microsoft YaHei UI", 9), relief="solid", borderwidth=1)
        self.logs.pack(fill="both", expand=True)
        self.logs.configure(state="disabled")
        toolbar = ttk.Frame(right)
        toolbar.pack(fill="x")
        ttk.Label(toolbar, text="QMT 通用入口", style="Section.TLabel").pack(side="left")
        ttk.Button(toolbar, text="下载代码", command=self.download).pack(side="right")
        ttk.Button(toolbar, text="复制代码", command=self.copy).pack(side="right", padx=6)
        self.code = qmt_entry()
        self.editor = ScrolledText(right, height=16, wrap="none", font=("Consolas", 10), relief="solid", borderwidth=1)
        self.editor.pack(fill="both", expand=True, pady=(12, 18))
        self.editor.insert("1.0", self.code)
        self.editor.configure(state="disabled")
        ttk.Label(right, text="三步开始", style="Section.TLabel").pack(anchor="w")
        steps = (
            "1. 选择运行原策略的 Python，点击“安装兼容包”。原 xtquant 会自动备份。",
            "2. 点击“启动桥接”。复制上方全部代码，在 QMT 新建 Python 策略，按 GBK 编码保存，选择对应资金账号并运行。",
            "3. 显示“QMT 已连接”后，用所选 Python 启动原 miniQMT 策略。",
            "资金账号沿用原策略，不用重复填写。策略目录有旧 xtquant 文件夹时，先改名备份；软件、QMT 和策略使用同一 Windows 用户。",
            "切换前先停止旧入口和外部策略，并用模拟账号验证。穿透模式仍需券商交易权限与本机管道权限，不保证所有终端和接口兼容。",
        )
        for step in steps:
            label = ttk.Label(right, text=step, wraplength=520, justify="left")
            label.pack(anchor="w", fill="x", pady=(8, 0))
            right.bind("<Configure>", lambda event, item=label: item.configure(wraplength=max(280, event.width-28)), add="+")
        ttk.Label(self.root, textvariable=self.message, wraplength=1050, padding=(24, 10)).pack(fill="x")

    def switch_mode(self):
        password = self.mode.get() == "password"
        self.credential.delete(0, "end")
        self.credential.configure(show="*" if password else "")
        self.credential_label.configure(text="密码" if password else "验证码")
        if password:
            self.sms.pack_forget()
        else:
            self.sms.pack(side="left", padx=(6, 0))

    def log(self, text):
        self.events.put(("log", str(text)))

    def task(self, callback, quiet=False):
        if self.preview:
            self.message.set("预览模式：不会发送短信、安装兼容包或连接 QMT")
            return
        if self.busy:
            self.message.set("正在处理上一项操作，请稍候")
            return
        self.busy = True
        self.message.set("正在处理，请稍候…")
        def work():
            try:
                callback()
            except Exception as exc:
                self.log("操作未完成：" + str(exc))
            finally:
                self.events.put(("done", None))
        threading.Thread(target=work, daemon=True).start()

    def pump(self):
        while not self.events.empty():
            kind, value = self.events.get_nowait()
            if kind == "log":
                self.logs.configure(state="normal")
                self.logs.insert("end", value + "\n")
                self.logs.see("end")
                self.logs.configure(state="disabled")
                self.message.set(value)
            elif kind == "done":
                self.busy = False
            elif kind == "auth":
                self.authority = value
                self.account.set((value.phone + (" · 已授权" if value.authorized else " · 未开通会员")) if value.authenticated else "未登录")
                if value.authenticated:
                    self.login.pack_forget()
                elif not self.login.winfo_manager():
                    self.login.pack(fill="x", before=self.login.master.winfo_children()[2], pady=(10, 12))
            elif kind == "pythons":
                self.python_choice["values"] = value
                if not self.python.get() and value:
                    self.python.set(value[0])
        if not self.closed:
            self.root.after(100, self.pump)

    def detect(self):
        self.events.put(("pythons", [x.executable for x in detect_python_environments()]))
        if self.auth.cache.get("session"):
            self.events.put(("auth", self.auth.refresh()))
        self.log("请选择原策略使用的 Python；不需要填写 QMT 安装目录")

    def send_sms(self):
        phone = self.phone.get().strip()
        if not re.fullmatch(r"1[3-9]\d{9}", phone):
            raise ValueError("请输入正确的11位手机号")
        self.auth.send_code(phone)
        self.log("验证码已发送，请查看手机短信")

    def sign_in(self):
        phone, credential = self.phone.get().strip(), self.credential.get()
        try:
            status = self.auth.login_password(phone, credential) if self.mode.get() == "password" else self.auth.verify_code(phone, credential.strip())
            self.events.put(("auth", status))
            self.log("登录成功" if status.authorized else "登录成功，启动桥接需要有效会员；会员与官网共用")
        finally:
            self.root.after(0, lambda: self.credential.delete(0, "end"))

    def sign_out(self):
        self.auth.logout()
        self.events.put(("auth", LicenseStatus(False, False)))
        self.log("已退出登录；正在运行的桥接不因授权界面退出而中断")

    def require_license(self):
        status = self.auth.refresh()
        self.events.put(("auth", status))
        if not status.authorized:
            raise ValueError("请先登录并开通有效会员；会员与官网共用")

    def selected_python(self):
        value = self.python.get().strip()
        if not value or not inspect_python(value):
            raise ValueError("请选择原策略使用的 python.exe，而不是 QMT 或软件本身")
        return value

    def save(self, python):
        self.settings["python_executable"] = python
        path = settings_path()
        temp = path.with_suffix(".pending")
        temp.write_text(json.dumps(self.settings, ensure_ascii=False, indent=2), encoding="utf-8")
        temp.replace(path)

    def choose_python(self):
        path = filedialog.askopenfilename(title="选择原策略使用的 python.exe", filetypes=[("Python", "python.exe"), ("程序", "*.exe")])
        if path:
            self.python.set(path)

    def inspect(self):
        python = self.selected_python()
        info = probe_xtquant(python)
        self.save(python)
        self.log(("已安装 KimiQuant 兼容包" if info.get("mode") == "kimiquant" else "当前不是 KimiQuant 兼容包") + "\n加载位置：" + str(info.get("path") or "未安装"))

    def prepare(self):
        if not messagebox.askyesno("安装兼容包", "确认已停止所选 Python 的策略？将安装核心并备份、替换该环境的 xtquant；不改策略正文，不修改 QMT。"):
            return
        def work():
            self.require_license()
            python = self.selected_python()
            self.log("正在安装核心依赖，请稍候…")
            result = install_wheel(python)
            if not result.get("ok"):
                raise ValueError("安装核心未成功，请检查网络、pip及Python权限")
            result = XtquantManager().deploy(python)
            self.save(python)
            self.log("兼容包已安装；原版已备份，可用“恢复原版”回退\n加载位置：" + result["after"]["path"])
        self.task(work)

    def restore(self):
        if not messagebox.askyesno("恢复原版", "请先停止所有外部策略。恢复所选 Python 的原 xtquant？不会操作 QMT 或委托。"):
            return
        def work():
            XtquantManager().restore(self.selected_python())
            self.log("原 xtquant 已恢复，请重新启动外部策略进程")
        self.task(work)

    def start(self):
        self.require_license()
        self.bridge.start()
        self.log("本机桥接已启动，等待手动复制并运行 QMT 入口")

    def stop(self):
        if not self.preview and messagebox.askyesno("停止桥接", "请先停止外部策略。停止本机通信不会撤销柜台委托，确认停止？"):
            self.task(lambda: (self.bridge.stop(), self.log("本机桥接已停止")))

    def refresh_status(self):
        state = self.bridge.snapshot()
        self.status.set(("桥接运行中 · QMT 已连接" if state["ready"] else "桥接运行中 · 等待 QMT 运行入口") if state["running"] else "桥接未启动 · QMT 未连接")
        if not self.closed:
            self.root.after(1000, self.refresh_status)

    def copy(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(self.code)
        self.message.set("代码已复制，请整段粘贴到 QMT 新建的 Python 策略；编码选 GBK")

    def download(self):
        path = filedialog.asksaveasfilename(initialfile="KIMIQUANT_LITE.py", defaultextension=".py", filetypes=[("Python", "*.py")])
        if path:
            Path(path).write_bytes(self.code.encode("gbk"))
            self.message.set("入口已保存，文件编码 GBK")

    def close(self):
        if self.busy:
            messagebox.showinfo("正在处理", "请等待当前操作完成后退出，避免中断安装或恢复")
            return
        if self.bridge.snapshot()["running"]:
            if not messagebox.askyesno("退出软件", "退出将停止本机桥接。请先停止外部策略；柜台委托不会撤销。确认退出？"):
                return
            self.bridge.stop()
        self.closed = True
        self.root.destroy()


def main():
    if "--extreme-hub" in sys.argv:
        index = sys.argv.index("--extreme-hub")
        try:
            run_hub(sys.argv[index + 1], sys.argv[index + 2])
            return 0
        except Exception as exc:
            print("本机桥接启动失败：" + str(exc), flush=True)
            return 1
    root = tk.Tk()
    KimiQuantApp(root, preview="--preview" in sys.argv)
    root.mainloop()
    return 0
