# 软件架构

应用入口 `main.py` 创建 `ui.sakura.App`。`ui.main_window` 复用操作与后台通信，`ui.tools_pages` 提供虚拟从站及离线工具，`ui.scrolling` 路由每页滚轮，`ui.theme` 集中管理粉色控件。

GUI线程只处理用户输入与显示。任务通过jobs Queue进入唯一通信工作线程；工作线程调用传输与协议层，并通过events Queue上报TX/RX、进度、结果、诊断及重置屏障。UI周期性pump更新控件，线程不直接操作Tk。

`core.crc16` 实现CRC；`core.modbus_rtu`组帧、解析、限制及数据解码；`core.master`处理事务、重试、接收缓冲、具体错误、统计和迟到隔离；`core.slave`管理模拟数据区与故障注入；`core.serial_transport`提供真实串口和内存传输。

`ui.polling.PollingTasks`保存带ID的读取任务，单调时钟安排每项到期时间，串行调度避免同时争用总线。`LatestResults`按从机/功能/地址/数量缓存成功结果。`ui.frame_analysis`仅进行离线结构分析，不参与收发。

主从角色共享一个transport，改变角色需要先断开；CRC/分析页面切换不改变角色。重置通过工作队列屏障等待在途操作完成，再由UI同步清理所选模型，防止旧结果回填。

没有数据库、Web服务、Electron或外部协议服务器。界面资源由Tk和程序绘图构成，系统字体不打包为资源。
