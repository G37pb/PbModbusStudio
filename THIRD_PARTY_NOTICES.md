# Third-party notices

项目自身源码采用MIT；以下第三方内容不因此改为MIT。

| 组件 | 用途 | 许可 |
|---|---|---|
| Python 3.12 / 标准库 | 运行时，EXE内嵌部分 | PSF及随附第三方声明 |
| Tcl/Tk | GUI运行时 | Tcl/Tk permissive license |
| pyserial 3.5 | 串口 | BSD-3-Clause |
| PyInstaller 6.22.3 | 构建工具/bootloader | GPL-2.0-or-later with bootloader exception；部分文件Apache-2.0 |
| altgraph / pefile / setuptools | 构建依赖 | MIT（各组件另有原声明） |
| packaging | 构建依赖 | Apache-2.0 OR BSD-2-Clause |
| pywin32-ctypes | 构建依赖 | BSD-3-Clause |
| pyinstaller-hooks-contrib | 构建钩子 | 见随附原始许可 |
| libffi | Python外部函数支持 | MIT，见Python-LICENSE.txt |
| zlib | Tcl/Tk压缩运行时 | zlib license |
| Microsoft Distributable Code | CPython Windows运行时 | 见Python-LICENSE.txt中的分发约束，仅适用于该代码 |
| OpenSSL | Python运行时加密组件 | Apache-2.0；以对应发行原文为准 |

许可文本位于 `docs/licenses/`，来源及SHA256记录在manifest.json。构建工具不等于全部被链接进应用；为便于审核，直接构建依赖的许可也列入。

PyInstaller的bootloader例外允许将其构建产物按所构建程序自己的许可分发，但不把PyInstaller本身改成MIT。保留第三方声明与运行时许可文本。

Logo、波浪和控件图形由本项目程序绘制，未从商业软件提取。截图来自本项目实际运行；系统字体只引用Microsoft YaHei UI / Segoe UI / Consolas名称，不分发字体文件。没有外部图片或字体素材包。

厂家PDF、驱动及设备工具没有明确再分发授权，不纳入仓库或Release；仅保留官方资料链接。依赖作者姓名和版权声明属于必要第三方法律通知，不属于用户私人信息。

Windows运行库受相应微软组件许可约束，不宣称MIT覆盖所有运行时二进制。仓库所有者已确认项目自身源码采用MIT。

Python-LICENSE.txt包含Microsoft Distributable Code的分发约束。该部分不得移除版权、暗示微软背书、用于恶意/欺骗/违法软件或分发到非微软平台；后续分发者须保留相同保护要求。这些限制仅适用于该第三方代码，不适用于本项目自身MIT源码。

本次Windows构建使用CPython 3.12.16；Python及Tk许可已同步为实际运行时随附文本。docs/licenses/bundled/保留锁定构建依赖随发行包提供的许可；pyserial 3.5的wheel未附许可文件，沿用清单中已核验的官方上游BSD许可。
