# PbModbus Studio v1.2.0

轻量级、开源的 Modbus RTU 工业通信调试工具，提供主站、多虚拟从站、故障注入、CRC16 计算及报文分析。

**A lightweight Modbus RTU debugging tool featuring master/slave simulation, multi-device polling, fault injection, CRC16 calculation and frame analysis.**

本项目起源于 STM32 + FreeRTOS + RS485 温湿度通信开发需求，定位为通用调试工具，不是工业采集终端。项目使用 AI 辅助编写和迭代，并通过自动化软件测试验证；这不等于真实硬件验收。

## 实际界面

截图为当前程序实际运行界面。所有演示数据均来自**内存模拟**，不代表已连接或实测物理设备。

![主站页面](docs/screenshots/master.png)
![多从机轮询（内存模拟）](docs/screenshots/polling.png)
![虚拟从机管理](docs/screenshots/slave.png)
![CRC16计算](docs/screenshots/crc16.png)
![报文分析](docs/screenshots/frame-analysis.png)

## 功能

- 自行实现 CRC16/Modbus 与 RTU 请求/响应处理，不使用 pymodbus 代替协议核心。
- 支持 `01 / 02 / 03 / 04 / 05 / 06 / 0F / 10` 八种功能码；所有 UI 写操作需要确认。
- 多从机读取任务、独立周期、任务编辑及去重；缓存各从机最近有效结果。
- 可配置超时及重试，默认重试 `0`；报告具体 CRC、地址、功能码、格式、异常或串口错误，不使用固定离线状态机。
- 多个虚拟从机，独立四类数据区、允许/禁止响应、延迟、CRC错误、错误地址/功能、截断、异常及概率丢弃。
- HEX、UINT16、INT16、二进制、UINT32、INT32、FLOAT32；字节/字序、倍率、单位及0～8位小数显示。
- 原始 HEX 监视、错误说明、请求尝试与事务统计、响应耗时及实际轮询周期；TXT / CSV 导出。
- CRC16卡片、完整帧生成、请求/响应分析及日志右键传入；这些离线工具不发送串口数据。
- 真实串口与内存模拟明确区分；Sakura Pink 浅粉主题、中文界面、后台线程与 Queue 更新。

## 技术栈与架构

Python 3.12、Tkinter/ttk、pyserial、threading、Queue、unittest、PyInstaller。

```text
main.py             应用入口
core/               CRC、RTU、主站、从站、串口及内存传输
ui/                 界面、主题、滚动、轮询模型及离线工具
configs/            公开设备配置模板
tests/              软件与模拟传输测试（不连接真实设备）
docs/               架构、使用说明、协议、硬件与测试说明
```

详见[架构文档](docs/architecture.md)及[协议说明](docs/modbus-rtu.md)。

## 安装与运行

### Windows EXE

从[GitHub Releases](https://github.com/G37pb/PbModbusStudio/releases/latest)下载 `PbModbusStudio-Windows-x64.zip`，核对同时提供的 `SHA256SUMS.txt` 后解压并运行 `PbModbusStudio.exe`。无需安装 Python。发布包附带第三方许可文本，请一并保留。

开发快照不等同已发布版本；本文不虚构下载量、星标或已通过的云端 CI 结果。

### 源码

安装 Python 3.12（含 Tcl/Tk），在克隆后的项目根目录运行：

```powershell
git clone https://github.com/G37pb/PbModbusStudio.git
cd PbModbusStudio
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe main.py
```

也可双击 `start.bat`。脚本相对自身目录查找环境，不依赖固定盘符。Linux/macOS 可尝试 Python + Tk，但本项目的发行和桌面验收目标是 Windows，其他系统未作发布验收。

### 测试和打包

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -v
build.bat
```

v1.1.0: all 38 automated software/simulated-endpoint tests passed locally. Check the release PR for GitHub Actions results; historical v1.0.0 CI does not cover v1.1.0.

## 基本使用

### 主站与多从机轮询

选择 COM、波特率、数据位、校验和停止位后连接。`内存模拟`只访问手动创建的虚拟设备，启动时设备列表为空。

输入从机ID、十进制功能码、**零基地址**和数量，单次执行不会自动加入轮询。加入轮询表可配置多个读取任务；允许同ID不同地址/功能，完全重复配置会被拒绝。空表开始轮询会添加当前合法读取任务。自动轮询仅支持读取。

协议地址 `0` 对应保持寄存器显示编号 `40001` 或输入寄存器 `30001`；发送时始终使用零基地址。失败保留旧数据并标注历史数据，从未成功读取的从机不会生成数据。

### 从站模拟与故障注入

先在从站页面手动添加ID1～247的虚拟设备，选择设备和数据区后编辑。`允许响应`只是配置，不代表已通信。故障注入默认关闭，勾选并点击“应用数据 / 状态”才生效。

要响应真实主站，请断开现有角色，再在从站页连接串口；确认总线上没有同地址的物理从机。单纯切页不改变已打开串口的角色。一个COM不能同时由主站与从站占用。

### CRC16与分析

CRC输入不含CRC，支持空格、换行或连续HEX；低字节先发送。分析页面输入含CRC的完整帧，选择请求、响应或自动识别；05/06等回显无法可靠区分时需手动选择。日志右键可以传入两个工具，不会自动发送。

### RS485与EID041示例

USB-RS485转换器A/B分别接传感器A/B，电源按设备额定要求独立连接，切勿把12V接入MCU信号脚。总线终端与参考地按转换器/设备手册配置，接线和供电须先核对。

EID041-G01官方资料确认的默认参数为地址1、9600、8N1；04读取零基0000起2个寄存器，温度INT16补码、湿度UINT16，倍率0.1。启用设备预设后附加℃/%RH单位，普通设备仍按用户倍率和单位显示。

例如只读请求 `01 04 00 00 00 02 71 CB`。这只是协议示例，**本项目尚未完成真实USB-RS485传感器验收**。多个默认地址相同的传感器不要同时进行地址配置。设备地址写入必须单独确认，不自动写入。

官方[产品资料](https://www.ebyte.com/product/2430.html)与[手册入口](https://www.ebyte.com/downpdf/2431.html)；厂家PDF和驱动不随源码再分发。

## 限制与计划

- Windows USB缓冲/线程调度时间不是总线硬件时序；分析硬件间隔请使用逻辑分析仪。
- RTU没有事务号，超时隔离仍无法完全辨别任意迟到的相同响应。
- 四类虚拟数据区均支持零基地址 0～65535，采用稀疏存储，未设置地址读作 0；支持起始地址跳转及每页 16/32/64/128/256 项显示。广播写入、配置持久化、趋势图、TCP尚未实现。
- 故障响应延迟采用串行处理，不是硬件级并行仿真器。
- 不完整/严重损坏帧的边界只能尽力恢复；保留实际字节不等于能唯一推断原帧。
- 计划：真实硬件验收、配置持久化、更多格式化能力及持续兼容性测试；以上均为计划。

完整操作见[用户指南](docs/user-guide.md)，硬件验收见[硬件测试说明](docs/hardware-test.md)。

## 许可证与第三方资源

项目自身源码采用[MIT许可证](LICENSE)。第三方组件适用各自许可，见[第三方声明](THIRD_PARTY_NOTICES.md)。界面图形由程序绘制，系统字体仅引用名称、不分发字体文件。厂家资料仅链接，不包含PDF或驱动。

## v1.1.0

- 四类虚拟数据区支持完整零基地址0～65535，采用稀疏存储，未设置地址读作0。
- 支持地址跳转、上一页/下一页及每页16/32/64/128/256项显示。
- 支持高地址读写，保留主站、从站、响应开关、日志、故障注入、CRC16及报文分析功能。
- 已知问题：主站功能码输入`03`可能触发整数解析错误，当前请输入`3`规避；本次不修改解析逻辑。
- 使用`python -m pip install -r requirements-lock.txt`恢复锁定构建依赖，再执行`build.bat`。
## v1.2.0 Monitor 被动总线监听

新增独立Modbus RTU Monitor被动监听页面，不发送请求或从站应答。日志操作栏位于筛选栏下、通讯事务列表上方，完整品牌区域及粉色主题保留。USB分段接收容差默认60ms，可自定义；观测应答等待默认100ms。正式Windows x64 ZIP包含EXE、用户指南、发行说明及完整第三方许可证。

主站功能码输入`03`的问题在v1.2.0已修复，兼容`3`、`03`和`0x03`。下方v1.1.0节保留的是历史版本说明。监听使用上位机时间戳、有限缓存和保守方向判断，详见架构文档和用户指南。未开发历史曲线或离线回放，本次发布构建未访问真实串口；自动化仅使用模拟端点与通用合成报文。

响应耗时仅为上位机接收批次观测值：请求和应答同批交付或接收批次重叠时显示“无法准确测量”，不填0.00ms，也不纳入平均/最小/最大统计。可分离批次仍受USB缓冲和系统调度影响，不能当作硬件总线周转时间。

正式打包：运行 `python tools/build_release.py`；先执行禁止真实串口打开的完整测试，再构建独立EXE、含许可证的ZIP及SHA256SUMS.txt，不覆盖历史版本。
