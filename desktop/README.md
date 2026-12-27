# KimiQuant Desktop 0.3.1

当前安装版统一使用穿透模式：[三步使用教程](穿透模式使用说明.md)。在软件选择策略Python，复制QMT代码自行运行即可。无需填写QMT目录、端口、通道或重复填写资金账号，不自动配置QMT，不打开旧Web参数控制台。旧开源项目不变。

Windows 安装版管理程序。开源核心仍由项目根目录的 `kimiquant` 包提供，桌面端只负责：

- 手机验证码登录和本地授权缓存
- 策略 Python 环境检测
- 将随安装包附带的 wheel 定向安装到用户选择的 Python
- 原 miniQMT `xtquant` 安全备份、兼容切换和恢复
- 策略目录实际 import 来源检测
- 独立启动、停止和检查本地 Bridge

鉴权不进入行情、查询或交易调用链。退出软件会停止本窗口创建的Bridge进程，请先停止外部策略；不撤销柜台已有委托，不结束其他软件或QMT进程。

用户策略继续使用原来的 `import xtquant`，不需要转换为 `import kimiquant`。`kimiquant` 只作为兼容层的内部核心包安装。

开发运行：

```powershell
python -m desktop.kimiquant_desktop
```

构建：

```powershell
powershell -ExecutionPolicy Bypass -File desktop/build.ps1
```

最终产物写入 `desktop/dist/`。
