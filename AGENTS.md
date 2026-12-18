每次改需求，先看现有操作能否复用、简化或合并。改完检查受影响的使用流程、性能和冗余，清掉被替代的路径，保留用户数据和仍在使用的接口。具体取舍见[设计标准](DESIGN.md#持续优化)。

绘画实验先读[归档指南](experiments/GUIDE.md)。新实验用 `python scripts/studies.py new <英文短名>` 建目录，脚本和临时输出放在对应的 `.artifacts/studies/<英文短名>/`。归档后更新实验索引，运行 `python scripts/studies.py check`。
