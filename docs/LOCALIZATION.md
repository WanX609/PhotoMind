# PhotoMind 界面语言

Windows 0.18 起，在「设置 → 外观 → 显示语言」选择跟随系统、简体中文或 English。日语和韩语来自独立的 [PhotoMind Languages](https://github.com/WanX609/PhotoMind-Languages)。在「插件」安装、启用，再点「显示语言」。保存工作并重新打开应用后生效。当前画布、回放和正在运行的任务不会被强制重载。

默认用系统界面语言，从完整标签逐级查找。安装对应插件后，`ja-JP` 和 `ko-KR` 可以分别匹配 `ja` 和 `ko`。找不到时，中文回落到简体中文，其余回落到 English。手动选择的语言包失效时保留偏好，临时使用英语。可以在插件中修复或回退。Windows 文件选择器的系统按钮仍由操作系统显示。

| 入口 | 资源与生命周期 |
|---|---|
| Windows | 简体中文使用源文，英文随主程序提供。只在启动时准备一次界面文本，与 WebView 初始化并行。 |
| macOS 预览版 | 系统设置 → 通用 → 语言与地区 → 应用程序。构建时从相同词表提取 SwiftUI 用到的内容到四份原生 `.lproj`，不需要 Windows 插件宿主。 |
| 离线网页原型 | 内置中文、英文，偏好存在当前浏览器，刷新生效。 |
| CLI、SDK、MCP | 不读取桌面偏好或语言包。命令、动作 ID、JSON 字段和文件布局保持稳定。 |

## 添加界面文字

1. 在实际显示的位置标记完整句子。共用 [英文词表](../prototypes/studio/locales/en.json)。用有意义的上下文区分同形词。例如设置分组 `settings:应用` 对应 Application，确认按钮 `应用` 对应 Apply。
2. 用编号参数表达可重排的动态内容。保留每个参数的出现次数。界面展示层仍须对传入 HTML 的用户数据做转义。文本只替换一轮，文件名中的 `{1}` 不会再次展开。
3. 用户给作品、图层、笔刷和版本取的名字，已有历史内容、提示词、文件名与快捷键标识原样保留。新建图层可按当前语言取默认名称。交给模型的脚本示例和操作约定由宿主提供，插件不参与组装指令。

```js
button.textContent = tr('保存')
label.textContent = tr('{0} 个图层', layers.length)
title.textContent = tr.context('settings', '应用')
```

```csharp
dialog.Title = UiText.T("重新定位 {0}", Path.GetFileName(file));
```

英文数量词用第一个参数和 `Intl.PluralRules` 选择可选的 `#one` 变体。新增其他复数规则时应先扩充分支与测试。当前未验证从右到左的排版。Mac 静态界面用 SwiftUI 字符串，构造的标签和 AppKit 对话框用 `localized`。在 [strings.json](../macos/strings.json) 里把 Mac 键映射到同一条源文。

## 独立语言包

[API 2](../plugins/API.md) 的 `languages` 是语言标签列表。官方包在 `package.translations` 中按标签提供键值表。界面包可以改变本机确认对话框的措辞，因此必须由发布方签名。社区开发者可直接在语言仓库提交译文，普通插件也可用只读的 `state.locale` 翻译自己的视图。

- 包只包含文本，不注册脚本、画布、快捷操作、工具或权限。上限 256 KiB。新包按语言独立发布，分别为 `photomind.languages.ja` 和 `photomind.languages.ko`。已有 `photomind.languages` 合包的用户可以分步升级。单语言包优先，未替换的语言继续由合包提供。单语言包损坏或停用时优先回到可用的合包。只有宿主目录明确登记的替换关系可以并存。
- 安装时校验全部内容，启动时核对摘要、签名和清单，只构造选中语言的字典。缺少的词条沿用内置英文，未知键忽略。应用运行期间不轮询文件、不扫描 DOM，也不为翻译启动绘画进程。
- 偏好单独存放于 `%LOCALAPPDATA%\PhotoMind\language.json`。只存 `locale`，不把语言包或设置写进任何工程。升级或停用在下次打开时生效。

## 只翻译改动的词条

在主程序仓库运行下列命令。示例假定主程序和语言包仓库在同一目录下。

```sh
python scripts/check_locales.py --catalog ../PhotoMind-Languages/plugins/languages-ja/languages/ja.json
```

返回的 UTF-8 JSON 包含已匹配数 `translated`、待翻译的源文和英文参考 `missing`、待核对的旧键 `obsolete`。把 `ja.json` 换成 `ko.json` 即可检查韩文。起草新语言时可以传入只含 `{}` 的 JSON 文件，得到完整待译清单。工具只读文件，保留译者的修改，不需要桌面、模型或签名密钥。英文专用的 `#one` 不进入待译清单。请人工复核旧键与用词，键名一致只能说明条目存在。

单个草稿加 `--complete` 后，缺项或多余的键都会使检查失败。Windows 可继续使用旧语言包，Mac 构建时遇到缺项则沿用 SwiftUI 的英文原文。占位符错误、重复键、无效文本会单独报错。

## 检查

```sh
python scripts/check_locales.py --complete
python -m pytest -q tests/test_localization.py tests/test_plugin_authoring.py tests/test_editor_interaction.py
```

第一条仅用标准库，核对显式键、桌面错误、笔刷标签、插件元数据和 Mac 资源。`--complete` 还要求当前随仓库验证的日语、韩语资源和英文主词表逐键一致。外部旧语言包可以缺少新词。动态生成的标签仍需在实际界面检查。

Windows 先按 [构建说明](../desktop/README.md) 编译，再运行 `python desktop/check_language.py`。设置环境变量 `PHOTOMIND_TEST_COMPACT=1` 可重复窄窗口流程。测试使用临时用户资料，检查跨语言重开、安装与停用、损坏恢复、真实落笔、撤销、重做和导出。输出包含语言准备时间、WebView 就绪时是否还在等待、传入脚本的字符数和进程组私有工作集。完整回归还需运行 `python desktop/check_runtime.py --all --video` 和 `python desktop/check_headless.py`。

独立包和合包的并存、停用、损坏与回退由 `desktop/check_language.py` 验证。要附加验证旧合包独立升级，可用 `python desktop/check_language.py --previous 路径/旧版.pmpack`。测试先安装旧签名包，在使用日语时升级、回退并重新升级，再用新包继续切换语言和打开同一工程。各语言界面显示的导出路径必须与实际文件夹一致。

### 0.18.0 实测

Windows x64 便携版搭配 1.0.0 和 1.0.1 两个签名包。13 次启动包含启用、更新、回退、停用、损坏及非法偏好。WebView 就绪时 13 次均已准备好语言，进入首页前未启动绘画进程。下表取四种语言在常规测试阶段各自首次启动时的脚本数据量。数值是序列化后的字符数，不能直接当成进程内存或启动耗时。

| 当前界面 | 字符数 | 实际使用的语言资源 |
|---|---:|---|
| 简体中文 | 93 | 源文，不发词表 |
| English | 68,478 | 内置英文 |
| 日本語 | 49,130 | 日文，缺词用英文 |
| 한국어 | 49,668 | 韩文，缺词用英文 |

另用 `python desktop/check_runtime.py --resize` 交替测试 0.17.0、0.18.0，各三轮。测试桌面工作区为 2560 × 1528，144 DPI。每轮在工程网格和画布上各做三组最大化与还原，共计十二次切换。下表的切换延迟从发出原生窗口请求开始，计至 WebView 收到尺寸变更后的首个动画帧回调，不含显示器扫描时间。

| 桌面版 | 200 项网格连续拖动时帧间隔 P95，三轮，毫秒 | 切换延迟超过 300 毫秒 | 最慢切换，毫秒 | 同组原生窗口调用最大耗时，毫秒 |
|---|---|---:|---:|---:|
| 0.17.0 | 6.8 / 6.6 / 6.5 | 4 / 36 | 424.5 | 414.9 |
| 0.18.0 | 6.5 / 6.6 / 6.5 | 3 / 36 | 421.7 | 409.6 |

0.18.0 最慢的一组发生在画布上，该组六次切换时 WebView 合计布局 3.2 毫秒，原生窗口调用最长 409.6 毫秒。后续应优先跟踪原生窗口调用和 WebView 同步。单机样本不能确定阻塞根因，也不能把两版之间一次的差异当作性能提升。
