# Proposal

## Why

Agent 应能根据底色批量落笔，调整程序后只重画目标部分，再把分层作品交给人类。先确定这条流程中哪些内容会改变，哪些必须保留。

## What Changes

- 允许程序在同一视图取色、定位、绘画，按范围重跑并实时观看。
- 保存分层工程和可跨会话恢复的历史。
- 提供 PNG 与分层 PSD 导出，明确交付损失。

## Capabilities

### New Capabilities

- `canvas-programming` 画布读写、局部重跑与观看。
- `painting-document` 分层编辑、保存与历史恢复。
- `artwork-export` 成图及分层交付。

### Modified Capabilities

无。

## Impact

首次定义 Python 接口、工程模型、Viewer 和导出器共享的行为。当前项目只有设计文档，无旧工程迁移。
