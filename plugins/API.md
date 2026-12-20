# 扩展接口 2

## 包结构

`.pmpack` 是 UTF-8 JSON，最多 256 KiB。最外层是 `package` 对象，内含 `manifest`，以及按需提供的 `worker` 字符串和 `techniques` 字典。社区包不带签名。不要把密钥、工程路径、模型配置或外部程序打进包里。

- 用 [manifest.schema.json](manifest.schema.json) 给编辑器提供校验和补全。[样例](live-count/manifest.json) 里的 `$schema` 仅供开发时使用，打包时移除。
- `api` 取整数 2。`id` 用至少两段小写标识，例如 `atelier.fog`，每段以字母开头，可含数字和连字符。最长 72 字符。`photomind.*` 保留给官方签名包。
- `name`、`description` 分别限 44、256 字符，均为单行。`version` 用三段数字，如 `1.2.0`。不支持预发布后缀。
- 至少提供一项画布预设、提示词、画法或视图。每类预设、提示词或画法各限 12 个。宿主最多登记 32 个插件。重复字段、未知字段、未知接口或权限会被拒绝。
- `canvases` 每项含 `name, width, height`，单边 1 至 8192 像素，总面积不超过 1600 万像素。`commands` 每项含 `name, text`，文本限 1000 字符。这两类贡献的名称限 32 字符。旧接口 1 使用平铺 JSON，最多 64 KiB，仅支持这两类贡献。旧的 `liveEditor` 标记只用于迁移已有安装。
- `techniques/*.json` 以文件名为工具名。打包时用 SDK 校验 [impasto.technique.1](../docs/KIT.md) 格式。每个工具最多 128 KiB、64 个绘画动作。安装时不执行，使用时交回已有的试画校验流程。跨 Agent 分享请用只含画法的包。

## 实时视图

`worker.js` 是一个最多 96 KiB 的普通脚本，提供同步函数 `render(state)`。输入输出的完整类型见 [api.d.ts](api.d.ts)。无需导入 PhotoMind。状态栏示例只需返回 `{text: String(state.frame.count)}`，最多 60 字符。

| 插入位置 | 权限 | 可用信息和输出 |
| --- | --- | --- |
| `live.status` | `live.read` | 连接、保存、停止、当前帧和同步状态、绘制动作数。返回纯文本 |
| `live.workspace` | `live.read`，按需增加 `live.layers` | 可请求当前图层名和最多 256 项只读图层摘要，复用编辑器的面板组件。社区视图返回 `actions: []` |
| 官方画布操作 | `live.stop`、`project.copy`、`project.open` 分开声明 | 脚本只能描述按钮。用户点击后，主程序重新核对授权、当前会话和写入状态。停止还要确认 |

进入对应观看标签后才会读取、验证并启动脚本。切换标签、停用、移除和版本替换都会结束原来的 Worker。模块内变量仅属于本次观看。界面只接受声明式数据，不能传 HTML。每个视图同时最多处理一个状态，繁忙时只保留最后一次待处理状态。输入可能跳帧，禁止依赖事件个数计算笔触数。首次响应限 3.5 秒，之后 1.5 秒，超时、抛错或无效返回会关闭该视图。

视图在独立的 Web Worker 中运行，使用不透明来源和页面的内容安全策略。传入的状态不含画布像素、文件路径、模型凭据、写入者标识或原生授权。脚本没有宿主 DOM 和桌面命令通道。隔离和超时有助于限制误操作，仍须信任脚本作者。此接口不提供对恶意代码的操作系统级资源隔离。参考 [WebView2 的消息边界建议](https://learn.microsoft.com/en-us/microsoft-edge/webview2/concepts/security) 和 [Web Worker 内容安全策略](https://developer.mozilla.org/en-US/docs/Web/API/Web_Workers_API/Using_web_workers#content_security_policy)。

## 版本和发布

- 包安装到当前用户的 `%LOCALAPPDATA%\PhotoMind\plugins`。索引记录插件清单、启用状态、来源、文件摘要和可回退版本。主体按内容摘要存储。旧的 `plugins.json` 只读迁移。损坏记录会提示，重写前备份原索引。
- 安装预览与确认共用同一份已检查的数据。用户明确检查更新时才重新读取来源。HTTPS 仅支持无账号、无查询参数、无重定向的文件直链。更新先写入新包，最后替换索引。来源或权限扩大时需重新启用。
- 普通社区包可直接分发。官方包额外提供 `signature`，宿主以固定的公钥验证 `package` 对象的原始 UTF-8 字节。不要对签名后的内容重新排版。构建机只需公钥和 PowerShell 7.2+。发布密钥由发布者自己的 Windows 帐户加密保管，默认存放在 `%LOCALAPPDATA%\PhotoMindPublisher\extension-signing.dpapi`。不要提交、打包或分享私钥。更换发布密钥需要给宿主同步可信公钥。
- 具备签名权限的维护者修改官方协作插件时，先递增版本并审核源码，再执行下列命令。最后一行只更新独立插件源。已有签名包可直接执行最后一行。安装包和插件不要求同时发版。

```powershell
python scripts/pack_plugin.py plugins/collaboration plugins/photomind.collaboration.pmpack
./scripts/sign_plugin.ps1 -Package plugins/photomind.collaboration.pmpack
python desktop/build.py --plugins-only
```

`dist/Releases/plugins/photomind.collaboration.pmpack` 可单独复制到受信任的发布目录，保留 `plugins/` 这一级。检查包时可以用 `./scripts/sign_plugin.ps1 -Package plugins/photomind.collaboration.pmpack -Verify`。插件签名只覆盖插件内容，Windows 应用签名另行处理。
