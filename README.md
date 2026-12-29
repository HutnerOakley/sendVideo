# 映绘 · SendVideo 0.5

Windows x64 漫剧原创与翻拍工作台。首次拉取源码请先按下方步骤初始化。构建后双击 `dist\SendVideo\SendVideo.exe` 启动。复制到其他机器建议使用 `dist\SendVideo-0.5-win64.zip` ，需先完整解压。项目和非敏感设置默认保存在程序目录内，请确保可写。便携版未签名。

- [操作手册](使用说明.txt)
- [本地模型部署及 API 参考](docs/本地模型与接口.md)
- [第三方组件](docs/依赖与来源.txt)
- [内置模型许可与版权声明](docs/licenses/THIRD_PARTY_NOTICES.md)
- [初步方案](docs/初步方案.md) 记录早期规划，当前功能以操作手册为准。

## 开发结构

| 目录 | 内容 |
|---|---|
| src/app.py | PySide6 桌面界面、后台任务、项目编辑、自测入口 |
| src/library_ui.py | 供应商、模型库、工作流管理 |
| src/probes.py | 连接、列表、静态检查和需确认的试调用 |
| src/media.py | 本地时间线、字幕识别、转场分析、滤镜及 MP4 导出 |
| src/routing.py | 模式切换、供应商模型表、地址校验和旧配置迁移 |
| src/engines.py | Ollama、ComfyUI、百炼、方舟请求和镜头缓存 |
| workflows | 本地 ComfyUI 的 API 工作流模板 |
| models | 随包的中文识别和神经风格迁移权重 |
| examples | 原创程序化测试片和同名 SRT |
| tests | 媒体、窗口、接口协议与便携测试 |
| work | 下载暂存、打包暂存和测试日志 |
| dist | 可运行程序与干净便携压缩包 |

## 在另一台 Windows 电脑上开发

安装 Git 和 Python 3.12 x64，确认 `python` 或 `py -3.12` 至少有一个能启动 64 位 Python 3.12。用 PowerShell 打开可写的开发目录，首次使用前将下方地址替换成实际仓库地址。

~~~powershell
git clone "<远程仓库地址>" sendVideo
Set-Location -LiteralPath .\sendVideo
.\setup.ps1
.\run.ps1
~~~

如果 Windows PowerShell 提示禁止运行本地脚本，确认代码来源可信后，可用 `powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\setup.ps1` 单独运行该脚本，其他脚本同理。该参数仅影响本次进程。组织策略限制执行时应按组织要求处理。

| 命令 | 用途 |
|---|---|
| `.\setup.ps1` | 建立本机 .venv，按 requirements.txt 安装指定版本，建立 work 和 projects 并检查环境。更新依赖后重新执行 |
| `.\check-env.ps1` | 检查 Python、依赖版本和冲突、FFmpeg、示例、内置模型与工作流，不访问模型服务 |
| `.\run.ps1` | 启动源码工作台 |
| `.\run.ps1 -SelfTest` | 用内置测试片执行无界面自测，结果写到 selftest/result.txt |
| `.\test.ps1` | 依次执行媒体、窗口、首页、服务协议、设置、模型库和小说原创测试，任何一项失败即停止 |
| `.\build.ps1` | 用 PyInstaller 构建并更新 dist/SendVideo/SendVideo.exe，保留既有项目、设置和已存在的工作流 |
| `.\package.ps1` | 自动构建，在中文和空格路径解压运行自测。通过后才替换 dist/SendVideo-0.5-win64.zip |

启动、测试和构建在没有 .venv 时会自动初始化。脚本不要求提前激活虚拟环境。请勿将旧电脑的 .venv 复制到新电脑。如有不匹配的虚拟环境，先将其移出项目再初始化。默认安装需要访问 Python 软件包源。离线开发时，可先在联网的同架构 Windows 电脑用 Python 3.12 准备依赖包，再单独复制 wheelhouse 到目标电脑。

~~~powershell
# 联网电脑，在已初始化的项目中执行
.\.venv\Scripts\python.exe -m pip wheel -r requirements.txt --wheel-dir .\work\wheelhouse
# 新电脑，将上述文件夹复制到项目的 work 下后执行
.\setup.ps1 -WheelDir .\work\wheelhouse
~~~

## Git 管理和数据备份

- 提交源码、脚本、说明、测试、示例、默认工作流及当前两个内置模型资源。模型按二进制保存，新增的大型权重默认忽略。发布前核对第三方再分发许可。
- `git status --short --untracked-files=all` 可预览待提交文件。examples 仅收录测试片和同名字幕，workflows 仅收录 image.json、video.json、text_image.json、text_video.json。要发布新的示例或模板，请先移除私人素材、地址和令牌，再同步更新 .gitignore、构建与打包清单。修改现有默认文件也会进入版本管理。密钥请在应用内输入。
- Git 不同步 .venv、work、dist、projects、backups、selftest、settings.json 和本机开发工具配置。新电脑上需重新填写密钥、启动所需的外部 AI 服务并登记个人工作流。内置离线处理与测试无需付费 API。
- Git 忽略规则不能防止手动删除或清理被忽略的文件。建议将正式使用的便携包解压到仓库之外。请另行备份原视频、项目、设置及自定义工作流。不要将整个 dist 目录作为发布包。
- 构建前关闭目标目录内正在运行的 EXE。分发时请完整解压 ZIP 并保留 _internal 等配套目录，避免单独复制 EXE。

## 验证范围

- 媒体测试生成 4 秒两镜测试片、同名字幕和测试音，核验两个画幅、96 帧、音频和字幕流，另测无声长镜切段。
- 窗口测试检查导入、切换、镜头与字幕修改、配置中不包含密钥、项目重载及导出。
- 首页测试检查空页面引导、预选继承、拖放、窗口缩放、后台只读浏览、暂停与重试、单镜重做和独立合成。生成使用模拟模型响应，合成走真实本地流程。
- 设置测试使用本机临时 HTTP 服务，覆盖三个模式、旧版设置迁移、密钥隔离、协议路由和分项检测。
- 模型库测试覆盖新增供应商、自动获取、分类收藏、独立密钥、工作流登记、实际调用确认及八环节模拟生成与本地导出。
- 服务测试用模拟 HTTP 响应检查分镜识别、跨镜头素材复用、首帧、视频轮询、混合运行、重做、断点查询和两种云端视频协议。它不访问真实账户，不代表生成画质或服务可用性已验收。
- 原创测试覆盖 TXT、MD、DOCX、长篇切段、资产复用、局部重试、文生与图生视频请求、配音、混音和字幕。用模拟模型响应驱动完整 Qt 流程，有系统语音时实际合成，视频合并使用内置测试片。首次使用的模型和工作流准备见《使用说明.txt》。
- 便携测试在中文和空格目录中解压，调用打包后的程序进行真实本地媒体测试。普通话模型加载及音频推理使用的是测试音，不衡量对白准确率。
- 真实 AI 翻拍需使用已配置的外部模型服务。验收建议分别选 5～15 秒有授权的真人与漫剧片段，校对角色与台词后，先试一镜，记录模型版本、耗时、实际费用和跨镜头身份连续性。
