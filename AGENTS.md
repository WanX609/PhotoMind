每次改需求，先看现有操作能否复用、简化或合并。改完检查受影响的使用流程、性能和冗余，清掉被替代的路径，保留用户数据和仍在使用的接口。具体取舍见[设计标准](DESIGN.md#持续优化)。

用户要实时看新画时，确定标题和尺寸后优先用一条命令建稿并打开观看页，等待期间可准备绘画脚本。示例 `.\.venv\Scripts\python.exe -m impasto new "雨后" 1800 2400 --watch .\dist\PhotoMind-Portable\PhotoMind.exe`。按运行环境要求申请桌面启动和目标目录写入权限，无需先逐项探测环境。收到 `watch=ready` 后在同一用户环境用 `Canvas.open(返回的 project 路径)` 落笔、`save()` 续存。已有工程或已返回路径时不要再 new。受限目录、连接失败和接力方式见[实时开画](docs/INTEGRATION.md#实时开画)。

绘画实验先读[归档指南](experiments/GUIDE.md)。新实验用 `python scripts/studies.py new <英文短名>` 建目录，脚本和临时输出放在对应的 `.artifacts/studies/<英文短名>/`。归档后更新实验索引，运行 `python scripts/studies.py check`。
