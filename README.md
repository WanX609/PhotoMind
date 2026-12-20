# PhotoMind

让 Agent 逐笔画画，人可以实时看、从保存的版本接手，换个会话也能继续改。Windows 桌面版和 Python、CLI、MCP 共用 **Impasto** 绘画引擎。

[桌面版使用说明](desktop/README.md) · [安装引擎](docs/START.md#安装和打开) · [Codex、Claude Code 和 DSH 插件](https://github.com/WanX609/PhotoMind-Integrations#readme) · [接入 Agent](docs/INTEGRATION.md) · [绘画速查](docs/QUICK_PAINT.md) · [改稿速查](docs/QUICK_EDIT.md)

| 雾里的晚祷 | 苔痕之间 | 春日湖畔 |
|:---:|:---:|:---:|
| [![雾里的晚祷](experiments/finals/dusk-bend/雾里的晚祷.png)](experiments/finals/dusk-bend/雾里的晚祷.png) | [![苔痕之间](experiments/finals/moss-ruins/苔痕之间.png)](experiments/finals/moss-ruins/苔痕之间.png) | [![春日湖畔](experiments/finals/spring-lake/春日湖畔.png)](experiments/finals/spring-lake/春日湖畔.png) |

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

## PhotoMind 和 Klad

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
