# Proposal

## Why

接手画稿时，画师要重复查版本、裁局部、存候选。现有画布可试一稿和恢复整层，缺少同时观察几个方案、从旧稿只拿回一部分的直接路径。

## What Changes

- 观察时可在一张小图里看到全局和实际改动处，必要时切换灰度等视图。
- 从同一底稿试画多个候选，选择时保留已画好的笔迹。支持跨进程接手。
- 用旧版本还原指定笔迹或某一层的局部，保留其他编辑。默认工具清单保持精简。
- 用实际画稿和 Klad 对照，记下接手成本、误改与修复。

## Capabilities

### New Capabilities

- `painting-revisions` 画稿观察、候选选择和历史局部修订。

### Modified Capabilities

无。

## Impact

Python SDK、CLI、MCP 与画室。沿用本地工程和已有 Agent，保持旧工程可读。
