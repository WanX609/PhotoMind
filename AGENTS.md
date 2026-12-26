每次改需求，先看现有操作能否复用、简化或合并。改完检查受影响的使用流程、性能和冗余，清掉被替代的路径，保留用户数据和仍在使用的接口。具体取舍见[设计标准](DESIGN.md#持续优化)。

每次完成修改后，除非用户另有要求，验证后只提交本次相关改动，推送到 GitHub 并核对远端提交。交付时分别说明测试范围、本地 Git 提交状态和 GitHub 推送状态，附提交编号或链接。未完成的步骤说明原因。

普通创作保留 SDK 默认的本机实时发现，用户可在绘画过程中加入观看。不主动打开窗口，也不要为无窗口运行设置 `IMPASTO_LIVE=0`。尊重用户的离线选择，批处理和性能测试可在各自进程中关闭实时连接。

用户要实时看新画时，确定标题和尺寸后优先用一条命令建稿并打开观看页，等待期间可准备绘画脚本。示例 `.\.venv\Scripts\python.exe -m impasto new "雨后" 1800 2400 --watch .\dist\PhotoMind-Portable\PhotoMind.exe`。按运行环境要求申请桌面启动和目标目录写入权限，无需先逐项探测环境。收到 `watch=ready` 后在同一用户环境用 `Canvas.open(返回的 project 路径)` 落笔、`save()` 续存。已有工程或已返回路径时不要再 new。受限目录、连接失败和接力方式见[实时开画](docs/INTEGRATION.md#实时开画)。

绘画实验先读[归档指南](experiments/GUIDE.md)。新实验用 `python scripts/studies.py new <英文短名>` 建目录，脚本和临时输出放在对应的 `.artifacts/studies/<英文短名>/`。归档后更新实验索引，运行 `python scripts/studies.py check`。

正式交付与临时文件分开。按[保留与清理](experiments/GUIDE.md#保留与清理)归档，独有的工程、脚本、实测记录和备份不能只留在缓存里。可重复生成的临时输出写入 `.artifacts/cache/`。日常清理只用 `scripts/clean-cache.ps1` 的白名单，不整删 `.artifacts`、`dist` 或归档目录。

Windows 后台验收尽量使用独立桌面，避免抢前台或弹出系统错误框。这个工作区的低完整性 `.venv\Scripts\ruff.exe` 曾反复触发 `0xc0000142`。遇到这类环境时，使用普通用户独立安装的同版工具或 CI。逐条核对退出码，启动失败后停止该组命令，不反复重试或修改系统安全策略。
