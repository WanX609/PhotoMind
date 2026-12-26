# Windows 视图进程实验

本目录记录 Windows x64 上的独立实验。实验只运行经审阅的固定脚本，使用与桌面共享的[启动代码](../../desktop/plugin-host/launch.h)和[脚本执行代码](../../desktop/plugin-host/engine.h)。Windows 0.21.0 候选桌面版已默认启用视图进程隔离。[桌面构建、资源限制和恢复](../../docs/PLUGIN_ISOLATION.md)以桌面实现为准。实验控制器和 Jint 不随桌面或无头包分发。

## 复现组合验证

在普通用户可写的 Windows 工作区根目录运行。使用正常完整性级别的 .NET 10 SDK、PowerShell 7.2+ 及支持 C11 原子操作的 Visual Studio C++ x64 工具。首次补齐源包后可去掉 `-Fetch` 离线复跑。

```powershell
pwsh.exe -NoProfile -File benchmarks/plugin_host/run.ps1 -Mode sandbox -Fetch -Record
```

- `sandbox` 单独启用。它验证两份现行签名包、[历史协作包 2.0.0](https://github.com/WanX609/PhotoMind/blob/267de6601926c79a9b2f58d5b7d908d4a0346586/plugins/photomind.collaboration.pmpack)和三个仓库样例，运行 96 项断言，含 100 次开关及独立的宿主退出试验。接着在相同 QuickJS 版本上明确运行仅 Job 与 Job 加受限身份两组对照。任一隔离要求失败都会中止。
- 保留完整运行日志时，`-Record` 在 `archives/studies/process-verification/results/` 生成各次测试的标准输出、诊断流与进程退出码。`sandbox` 还需 [verify.ps1](verify.ps1) 逐身份核对成功，得到同一时间戳的 `.audit.json`。省略 `-Record` 时组合验证的核对材料写入可清理缓存。
- 实验在 `archives/studies/process-verification/pending/` 下为本轮激活的视图创建独立的只读测试样本和归属记录。运行结束后各自清除。意外中断时请保留该目录和诊断流，不能按前缀批量删除系统配置。受限环境无法创建临时身份时让测试失败，无需修改系统权限。
- `-Mode test`、`-Mode cpu` 和 `-Mode bench` 保留原先的 Job 对照。开发者可单独复核签名样本、配额或两种运行时的性能。

## 资源边界

1. [控制器](ViewProcess.cs)在首次可见请求时创建一个 Windows Job。每个激活视图独占一个子进程和一条管道。实验预算为每进程 64 MiB、合计 192 MiB、最多 6 个进程。另用更小的预算做拒绝对照。限额针对[可提交的虚拟内存](https://learn.microsoft.com/en-us/windows/win32/api/winnt/ns-winnt-jobobject_extended_limit_information)。
2. [启动器](limits.c)用 [PROC_THREAD_ATTRIBUTE_JOB_LIST](https://devblogs.microsoft.com/oldnewthing/20230209-00/?p=107812) 在创建时关联 Job，主线程挂起，确认归属后才恢复。禁止再派生子进程。仅 Job 组不继承控制器句柄，环境只传 SystemRoot。组合组只传预连接的客户端句柄，另将临时目录和本地应用数据目录指向本次视图的目录。使用无控制台进程。分配失败直接拒绝。创建后即便归属核验或恢复线程失败，也把进程句柄交给控制器统一回收。
3. 每条本机管道只允许当前用户。对照组核对客户端进程号。组合组由控制器预先连接两端，管道的客户端进程号对应控制器，实际子进程还要通过身份、句柄列表、Job 和文件访问核验。帧头为 4 字节小端长度，读取正文前先限长。源码最多 96 KiB，连包装函数最多 97 KiB。状态信封最多 512 KiB。回复先按 UTF-8 字节限制到码元预算的三倍，再严格解码，按状态栏、属性面板、交互视图分别核对 1,024、8,192、196,608 个 UTF-16 码元。只接受当前序号和对象结果。每次只允许一条在途消息，版本替换直接关闭旧通道。
4. 控制器的看门狗首次 3.5 秒，后续 1.5 秒。从编码输入开始计时。超时、取消、进程提前退出、无效帧都会撤销交付。没有输入时不计时。隐藏时跳过新请求，已在执行的请求仍计时。桌面的[可见时间、最新状态合并、授权和重试策略](../../desktop/view-worker.js)仍由前端负责。
5. 停止交付时立即标记 `Retired`，确认退出后才标记 `ExitConfirmed` 并释放进程句柄。即使终止请求失败也会继续等待。只有等待后仍未确认退出，才向调用方报告失败并保留句柄，可再次等候 `DisposeAsync()`。这期间仍存活的进程受原 Job 限制。[关闭最后一个 Job 句柄](https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects)会回收整个组。进程创建与终止等待在后台线程执行。取消令牌无法打断 Windows 的同步创建和等待调用，超过响应限额后仍需单独等待清理，单次退出确认等待上限为 3 秒。这些时间不能当成 UI 响应保证。

## 单独复现原有对照

从仓库根目录在 Windows x64 上运行。需要 PowerShell 7.2+、.NET 10 SDK 和带 C11 原子支持的 Visual Studio C++ x64 工具。本机使用 SDK 10.0.405 和 MSVC 14.52。每次用独立的 `pwsh.exe -NoProfile -File` 进程，避免 VS 开发环境影响当前终端。复现脚本每次重编 QuickJS 对象，避免混用其他编译器生成的缓存。

`test` 使用仓库内的[人机协作](../../plugins/photomind.collaboration.pmpack) 2.0.1 和[快捷键](../../plugins/photomind.shortcuts.pmpack) 1.0.0。运行入口复用[桌面公钥验证](../../scripts/sign_plugin.ps1)，加载时再比对[固定样本摘要](Program.cs)。`bench` 和 `cpu` 可单独运行。不安装插件，不读用户索引，不调用绘画、停止、打开工程或改键命令。

```powershell
pwsh.exe -NoProfile -File benchmarks/plugin_host/run.ps1 -Mode test -Fetch -Record
pwsh.exe -NoProfile -File benchmarks/plugin_host/run.ps1 -Mode bench -Record
pwsh.exe -NoProfile -File benchmarks/plugin_host/run.ps1 -Mode cpu -Record
```

`-Fetch` 只补齐缺失的锁定源码和包，校验 SHA-256 后在 `.artifacts/cache/pm-host-limits/` 离线还原和构建。只构建可用 `-Mode build`。归档位置与上面的组合验证相同。旧数据仍留在原始归档中。需要允许同一账户创建 Job 和访问本机管道，不能使用时测试失败。64 位 Windows 10 以前的环境不启动视图。

## 六个视图的成本

2026-12-24，Windows 11 x64 26200，.NET 10.0.16。[基准](Measurements.cs)按 0、1、6 个可见视图各跑三轮，第二轮反转引擎顺序。一个视图使用[打印尺寸](../../plugins/print-size/worker.js)，六个使用三份打印尺寸和三份[工程属性](../../plugins/project-info/worker.js)。状态为 1800 × 2400、300 ppi、12 层、100 个历史版本。逐次更新版本，检查返回结果。

每轮启动全新子进程，首帧从调用 Render 到全部回复，包括排队、编码、启动、握手、传输、脚本和响应校验。接着连续发送 64 次，不经过 UI 节流。连续耗时先取每轮中位，再取三轮中位。暂停发送两个 1.8 秒窗口后采内存，再次发送，最后逐一等待后台回收。下表为双窗口复测的中位数。时间单位为 ms，内存为 MiB。内存只统计视图进程，未计桌面、控制器和索引。工作集直接相加，可能重复计算共享页。

|运行时|视图|首帧|连续|恢复|关闭|空闲私有提交|空闲工作集之和|Job 峰值|
|---|---:|---:|---:|---:|---:|---:|---:|---:|
|两者|0|<0.01|<0.01|<0.01|<0.01|0|0|0|
|QuickJS-NG|1|21.08|0.047|0.20|1.29|1.36|5.55|1.37|
|Jint|1|289.03|0.159|0.72|5.52|11.04|34.00|11.04|
|QuickJS-NG|6|54.72|0.144|0.40|6.00|8.25|33.45|8.25|
|Jint|6|838.99|0.352|1.12|29.63|78.13|231.02|78.25|

18 组全部确认关闭后进程数为零。零视图只测空列表分支。停用分支重复调用一万次，11 轮中位 0.322 ms。两者都未建 Job、管道或子进程，也未覆盖桌面索引、安装、分发或整机空闲成本。

先前的 .NET 9 实验也显示单独执行视图时 QuickJS-NG 的常驻成本较低。运行时和执行入口已改变，无法用两次试验的绝对耗时之差估算升级收益。

新版六个 Jint 进程在停止发送后的第一个 1.8 秒窗口内，CPU 时间合计增加 218.75 至 359.38 ms，中位 343.75 ms。后一个 1.8 秒窗口三轮均未观察到增加。QuickJS-NG 和单视图的两段计数也没有增加。这些是 Windows 进程 CPU 计数，不足以推断长期空闲消耗。

## 故障与配额

初次验证的 [67 项断言](Checks.cs) 和本轮扩充后的 69 项均在 .NET 10 下通过，覆盖两个签名包和固定故障样例。协作检查绘画中可停止、已停止可接手和 256 层。快捷键按[桌面请求](../../desktop/shortcut-editor.js)分开测筛选与改键，取撤销、重做两条命令和默认键位别名。脚本只返回建议，测试不发放或执行授权。下表为实际 UTF-8 信封字节数，不含 4 字节帧头。

|请求|输入|QuickJS-NG 回复|Jint 回复|
|---|---:|---:|---:|
|协作接手，256 层|28,567|31,027|31,283|
|筛选 Control Y|304|38|38|
|将撤销改为 Ctrl+Y，检查重做冲突|308|44|44|

控制器用固定容量流写入状态。2,048 行、每行 1 KiB 的生成器在第 526 行就停止枚举，未创建视图进程。还检查进程数上限拒绝、关闭 Job、取消、隐藏、无待答空等、版本替换、异常后重载、首帧及后续超时、错误序号、截断、异常编码及两种回复长度上限。

复测曾触发退出竞态。子进程正在退出时，[TerminateProcess](https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-terminateprocess) 可能先返回错误 5，控制器现在等待进程句柄发出信号后再判断。另两项在回收入口分别注入终止失败和等待超时异常。首次失败后两个真实进程都仍计入 Job，已退役视图拒绝回复。再次调用后目标进程确认消失，邻居继续回复。此处的失败由测试注入，未阻塞真实内核。

用[固定原生探针](worker.c)对每进程只调用一次 12 MiB 的 `VirtualAlloc(MEM_RESERVE | MEM_COMMIT)`，不触页。保持进程存活时再读私有提交量。下表的数值来自同一轮测试。

|单进程 / 总预算 MiB|结果|存活进程的私有提交 MiB|
|---|---|---|
|20 / 48|放行|12.45|
|8 / 48|拒绝，Windows 1455|0.42|
|20 / 22|第一份放行，第二份拒绝，Windows 1455|12.45 + 0.42|

第三种情形的 Job 峰值计数器为 24.89 MiB，包含失败的申请。不能据此判定实际提交超过预算。测试中后续响应的故障时限缩短到 250 ms，QuickJS-NG、Jint 分别在 251 和 256 ms 内完成回收。显式取消分别为 2 和 4 ms。这是一轮观测，无法给出最坏时延。

### CPU

`Budget` 默认不额外限速。单独的 `cpu` 探针指定 [JobObjectCpuRateControlInformation](https://learn.microsoft.com/en-us/windows/win32/api/winnt/ns-winnt-jobobject_cpu_rate_control_information)，同时设置 ENABLE 和 HARD_CAP。创建子进程前要求设置并回读同样的标志及万分比。限额由整个 Job 共享。有上级限速时，相对上级可用额度计算。没有上级限速时，相对整机计算。

在 32 个逻辑处理器上用同一个 QuickJS-NG 脚本做四次单进程对照。每次使用全新进程，完成握手和一次空调用后，从脚本开始循环计时，目标为 800 ms，另设 1,600 万次上限。以下按实际执行顺序排列。未验证多个活跃视图同时竞争 CPU 预算时的吞吐和公平性。

|额外 CPU 上限|进程 CPU 时间 ms|收发墙钟 ms|循环次数|
|---|---:|---:|---:|
|关闭|781.25|799.85|8,098,151|
|0.5%|187.50|833.87|1,989,294|
|0.5%|203.13|1,164.25|1,936,637|
|关闭|812.50|800.37|7,764,932|

限速时进程可能跨过目标时刻才再次获得调度。降低 CPU 占用会吃掉响应预算，保留独立看门狗。0.5% 只用于观察差异。四次均确认退出，非法额度 10,001 也在创建子进程前遭拒。若系统启用[远程桌面动态公平共享调度](https://learn.microsoft.com/en-us/windows/win32/api/jobapi2/nf-jobapi2-setinformationjobobject)，Windows 可能返回错误 50。配置失败或读回不符时关闭新 Job，若父级 Job 拒绝嵌套则终止此次启动。上层应报告不可用，保留数据贡献和现有其他视图。

## 早期权限探针

初版 .NET 原型只限制资源和生命周期。另用单独的本地 C 控制器试了 [AppContainer](https://learn.microsoft.com/en-us/windows/win32/secauthz/implementing-an-appcontainer)，只准备两个自有测试文件。下面两次试验没有走 .NET 控制器，也不在本目录的复现脚本中。两套结果不能相加来预估正式产品的启动时间。

|退出条件|准备 ms|首帧 ms|次帧 ms|确认退出 ms|进程私有提交字节|
|---|---:|---:|---:|---:|---:|
|管道关闭|510.892|82.020|0.370|7.743|1,519,616|
|Job 关闭|76.014|66.275|1.091|1.248|1,495,040|

两次都在恢复线程前确认受限身份、零附加能力和 Job 归属。只读样本可读，私有样本读取和只读样本写入均返回拒绝访问。两次都取得两帧，确认进程退出并删除了各自新建的临时配置。两个样本各一次，无法比较退出策略快慢。

仅派生标识时启动返回错误 2。创建临时配置但环境只给 SystemRoot 时返回 203。成功的组合同时提供了新配置、用户临时目录和本地应用数据路径。这个对照没有单独验证每个变量是否必要。部署还要考虑[完整性级别](https://learn.microsoft.com/en-us/windows/win32/secauthz/mandatory-integrity-control)、受限账户、上级 Job 和中断时临时配置的回收。

## 适用边界

- [QuickJS-NG 0.19.0](https://github.com/quickjs-ng/quickjs/releases/tag/v0.19.0) 采用 MIT 许可，嵌入式 C API 不链接命令行标准库，不注册文件、网络、模块加载器或宿主函数。另设 16 MiB 运行时内存和 512 KiB 栈预算。实测 worker.exe 为 1,278,976 字节。图层计数 12345 的本地化结果为 `12345`，与本机 Node 和 Jint 的 `12,345` 有差异。该实验未加载[桌面版 ICU 数字格式化支持](../../desktop/plugin-host/numbers.h)。
- [Jint 4.18.2](https://www.nuget.org/packages/Jint/4.18.2) 采用 BSD-2-Clause，[Acornima 1.9.1](https://www.nuget.org/packages/Acornima/1.9.1) 采用 BSD-3-Clause。禁用 CLR 互操作和模块解析，不注入对象。两份运行库合计 3,083,264 字节，另需 .NET 运行时。产品分发前要补齐各依赖的许可与版权声明。
- [组合验证](../../docs/PLUGIN_ISOLATION.md#历史实验)覆盖固定样本、实际限额、受限身份和生命周期。真实桌面授权、版本切换、升级和重启由[桌面测试](../../desktop/check_upgrade.py)另行检查。实验数据不能外推到任意第三方脚本或未经测试的环境。
