# PhotoMind

简体中文 · [English](README.md)　|　[使用手册](https://wanx609.github.io/PhotoMind/guide/zh.html) · [仓库版](docs/MANUAL.md) · [Agent 命令行](docs/CLI.md) · [三款绘画工具实测](https://wanx609.github.io/PhotoMind/) · [研究计划](research/ROADMAP.md)

**给 Agent 用的分层绘画软件。** 让它画一片山，再试两种光线，最后只挪动两笔高光。Agent 可以直接按笔触编号改稿，你可以实时观看、保留候选版本，或者把分层 PSD 交给画师。桌面和命令行共用 Impasto 引擎。

| 想怎么用 | 下载 |
|---|---|
| Windows x64 | [安装版](https://github.com/WanX609/PhotoMind/releases/download/v0.19.0/PhotoMind.Studio-win-Setup.exe) · [便携版](https://github.com/WanX609/PhotoMind/releases/download/v0.19.0/PhotoMind.Studio-win-Portable.zip) · [校验](https://github.com/WanX609/PhotoMind/releases/tag/v0.19.0) |
| macOS 15 及以上 | [Apple 芯片](https://github.com/WanX609/PhotoMind/releases/download/v0.19.0-mac.3/PhotoMind-macOS-arm64.zip) · [Intel](https://github.com/WanX609/PhotoMind/releases/download/v0.19.0-mac.3/PhotoMind-macOS-x86_64.zip) · [预览范围及安装限制](https://github.com/WanX609/PhotoMind/releases/tag/v0.19.0-mac.3) |
| 无窗口创作 | [自带 Python 的 Headless 版](docs/CLI.md#选择启动方式) · [独立 Python 包与 CLI](docs/CLI.md) · [运行示例](docs/examples/) |
| 离线阅读 | [中英文 Markdown 手册与命令行示例（ZIP）](https://github.com/WanX609/PhotoMind/releases/download/v0.19.0/PhotoMind-Manuals.zip) |

**界面语言**　Windows 内置简体中文和英语。日语、韩语可在「插件」安装并启用 [PhotoMind Languages](https://github.com/WanX609/PhotoMind-Languages/releases/latest)。在「设置 → 外观 → 显示语言」选择后重新打开程序。Mac 预览版内置四种语言。[语言包开发与维护](docs/LOCALIZATION.md)

Mac 预览版支持分层绘画、保存、撤销和导出。未经过 Apple 公证，系统可能阻止打开。实时观看和插件管理暂限 Windows。[各版本下载与渲染核验](docs/RELEASE_CHECKS.md)

[桌面版使用说明](desktop/README.md) · [安装引擎](docs/START.md#安装和打开) · [Codex、Claude Code 和 DSH 插件](https://github.com/WanX609/PhotoMind-Integrations#readme) · [接入 Agent](docs/INTEGRATION.md) · [绘画速查](docs/QUICK_PAINT.md) · [改稿速查](docs/QUICK_EDIT.md)

| 雾里的晚祷 | 苔痕之间 | 春日湖畔 |
|:---:|:---:|:---:|
| [![雾里的晚祷](experiments/finals/dusk-bend/雾里的晚祷.png)](experiments/finals/dusk-bend/雾里的晚祷.png) | [![苔痕之间](experiments/finals/moss-ruins/苔痕之间.png)](experiments/finals/moss-ruins/苔痕之间.png) | [![春日湖畔](experiments/finals/spring-lake/春日湖畔.png)](experiments/finals/spring-lake/春日湖畔.png) |
| [下载原稿 · 26 层](https://github.com/WanX609/PhotoMind/releases/download/v0.17.0/dusk-bend.photomind) | [下载原稿 · 15 层](https://github.com/WanX609/PhotoMind/releases/download/v0.17.0/moss-ruins.photomind) | [下载原稿 · 20 层](https://github.com/WanX609/PhotoMind/releases/download/v0.17.0/spring-lake.photomind) |

### 《雾里的晚祷》创作过程

| 第 2 轮 · 天光与远山 | 第 4 轮 · 钟楼与倒影 | 第 8 轮 · 岸树与芦苇 |
|:---:|:---:|:---:|
| ![天光与远山](experiments/evidence/dusk-bend/02.png) | ![钟楼与倒影](experiments/evidence/dusk-bend/04.png) | ![岸树与芦苇](experiments/evidence/dusk-bend/08.png) |

[查看完整的十轮绘制记录](experiments/reports/DUSK_BEND.md) · 26 个图层 · 47,577 笔

[看十幅风景和创作过程](experiments/gallery.html#landscapes) · [全部实验](experiments/README.md)

## 怎么用

外部 Agent 默认在后台画画。希望从第一笔开始看时，告诉 Agent「打开 PhotoMind 实时绘画，等观看页就绪再落笔」。已有窗口会复用。[实时开画命令](docs/INTEGRATION.md#实时开画)

- **安装和更新**　Windows x64 下载[安装程序](https://github.com/WanX609/PhotoMind/releases/latest/download/PhotoMind.Studio-win-Setup.exe)或[便携包](https://github.com/WanX609/PhotoMind/releases/latest/download/PhotoMind.Studio-win-Portable.zip)。在「设置 → 软件更新」选择自动提醒、自动下载或手动检查。安装前由你确认重启。[旧版升级和校验](desktop/README.md#安装和更新)
- **看 Agent 画画**　打开 PhotoMind，点右上角「实时绘画」。可先等下一幅画，也可以中途加入。密集笔触会按落笔顺序展开。打开保存版后，[逐笔回放](desktop/README.md#打开与回放)默认用「实录」还原停顿与成批落笔。想均匀看完可选「原速」或其他倍速。
- **接着改**　在画布上把任务交给本机 Codex，或用已有的 Agent 打开 `.photomind` 工程（兼容 `.impasto`）。能查找原笔迹、试画多个方案，再决定保留哪一稿。
- **人工接手**　点顶部「插件」或按 `Ctrl Shift X`，安装并启用[人机协作](desktop/README.md#人机协作可选)。观看中可以查看图层。等 Agent 交回保存版，或先另开副本，动笔修改后再交给 Agent。
- **改快捷键**　在「插件」中获取并启用「自定义快捷键」，打开「设置 → 快捷键」搜索操作、录入组合键或恢复默认。
- **分享工具**　Agent 可以把画法打成 `.pmpack`，用户从[插件设置](plugins/README.md)安装后在工具库里试画。其他 Agent 也能[直接导入画法](docs/KIT.md#跨工作区分享工具)。
- **防止丢稿**　桌面编辑自动保留[恢复副本](desktop/README.md#保存与恢复)。版本可以命名、比较和另存，恢复旧稿会保留后续历史。
- **保存位置**　在「设置 → 保存与导出」更改新工程位置。导出可以跟随工程，也可以集中到一个固定文件夹。更改设置不会移动已有作品。
- **导出绘画视频**　打开有历史的工程，点「导出 → 绘画过程视频…」。首次默认按实际创作总时长均匀展开笔迹，缺少有效计时则用 30 秒。支持 0.25× 至 64× 倍速、自选时长和逐步完整导出。需要本机 FFmpeg。[视频选项](docs/EXPORT.md#绘画过程视频)
- **交给 Photoshop**　点「导出 → 交付 Photoshop」，得到分层 PSD、核色 PNG 和原生工程。逐笔编辑和历史保留在原生工程里。[导出说明](docs/EXPORT.md)
- **接回画师的修改**　源码版支持 [PSD 和 ORA 双向改稿](docs/MANUAL.md#接回外部改稿)。在原工程里核对变化，采用后 Agent 可以接着画。允许取色时，可让 Agent 在[落笔时参考配色](docs/MANUAL.md#参考图校色)。完稿后也可单独预览校色效果。

## 各款工具怎么选

[先匿名看画](https://wanx609.github.io/PhotoMind/?blind=1#gallery) · [四栏放大与对照视频](https://wanx609.github.io/PhotoMind/) · [下载 36 份阶段工程与测量记录](https://github.com/WanX609/PhotoMind/releases/tag/study-teton-2026)

同一张谷仓照片，同一个视觉模型，各画三次。PhotoMind 的绘画执行时间中位数为 12.0 秒，Klad 为 40.4 秒，Arachne 为 129.0 秒。计入模型请求后三者分别用时 496、540、630 秒，模型估算费用中位数相差不到 2 美分。Klad 的工程更小，峰值内存也更低。[实测结果与边界](experiments/reports/THREE_STUDIOS.md) · [实验协议与脚本](research/three-studios/)

下表保留早期 Klad 1.0.4 的具体工作流对照，两次试验的版本不同。

| 工作环节 | PhotoMind | Klad 1.0.4 |
|---|---|---|
| 主工作区 | 绘画、观察、试稿和跨会话修改 | 绘画与动画编辑器，图层带时间轴 |
| Agent 接入 | Python、CLI，默认 8 个 MCP 工具 | CLI，默认 7 个 MCP 工具，含通用命令入口 |
| 在底稿上铺笔 | 沿形体或已有色块铺笔，保留可编辑笔迹 | `paintover` 从下方图层生成笔触 |
| 重改一组笔 | 框选或查原笔迹编号，预览差异后采用 | 按图层、套索或笔迹地址查找，批量修改 |
| 试两种光色 | 保存候选，换会话后仍可比较、切换 | 实验中用主稿和工程副本分别试色 |

对比按[同版本实测](docs/KLAD_STUDY.md)列出实际用过的路径。Klad 的命令回执更短，PhotoMind 侧重保留试稿和修改历史。[接口测量](experiments/reports/NATIVE_LOOP.md) · [同底稿铺笔](experiments/reports/BRUSHWORK.md) · [Klad 设计文档](https://github.com/klad-app/klad/blob/main/docs/DESIGN.md)

## 试着只改两笔

在仓库根目录运行。把示例画中眼睛的两笔高光移到左下方，原稿保持不变。

```python
from impasto import Canvas

c = Canvas.open("gallery/summer.impasto")
with c.edit("移动高光"):
    c.transform(c.tags()["高光·近眼"], translate=(-21, 9))
c.save("retouched.photomind")
```

[从零画一幅](docs/START.md#第一幅画) · [工具库](desktop/README.md#工具库) · [自建技法](docs/KIT.md) · [SDK](docs/SDK.md) · [设计](DESIGN.md) · [架构](ARCHITECTURE.md) · [依赖和素材](docs/DEPENDENCIES.md)

## 开源与商业授权

主程序和引擎使用 [AGPL-3.0-only](LICENSE)，允许内部使用和商业创作。需要其他授权时请看[商业授权与许可范围](LICENSING.md)。[插件开发接口](plugins/)使用 MIT。[人机协作](https://github.com/WanX609/PhotoMind-Collaboration)和[自定义快捷键](https://github.com/WanX609/PhotoMind-Shortcuts)分别用 MIT 独立发布，均可在桌面端按需安装。
