# FTP Explorer 项目架构说明

本文说明当前代码的真实职责边界、主要调用关系、线程模型和关键业务流程。阅读顺序建议：先看入口，再看主控制器，随后看 FTP 服务、主题/设置/更新服务，最后看测试和 CI。

## 1. 总体结构

项目采用 Python 的 `src` 布局，桌面界面使用 Tkinter/ttk。整体不是严格的多进程/微服务架构，而是一个单进程桌面应用，按职责拆分为界面协调层、协议服务层、横切服务层和表现层。

```text
用户
 │
 ▼
launcher.py / python -m ftp_explorer
 │
 ▼
src/ftp_explorer/__main__.py
 │ 创建 Tk 根窗口
 ▼
app.py  ────────────────┬────────────────────┐
 │                      │                    │
 │ 用户操作              │ 设置/文案           │ 更新操作
 ▼                      ▼                    ▼
ftp_client.py       preferences.py       update_checker.py
 │                      │                    │
 ▼                      ▼                    ▼
FTP / FTPS 服务器    本地 settings.json    GitHub Releases / 本地更新文件
 │
 ▼
远程目录与文件数据

app.py ──► sorting.py                 文件列表排序
app.py ──► i18n.py                    中英文文案
app.py ──► presentation/theme_loader  主题加载
                       │
                       ▼
             presentation/themes/minimal
```

## 2. 入口和启动过程

### `launcher.py`
Windows PyInstaller 的打包入口。正常启动时将执行权交给包入口；更新器自检参数则只验证冻结环境能否重新启动 Python、导入 Tkinter 和主界面模块。它不负责创建主窗口或处理 FTP 业务。

### `src/ftp_explorer/__main__.py`
Python 包入口（`python -m ftp_explorer`）。创建 `tk.Tk()` 根窗口，定位并设置应用图标，构造 `FTPExplorerApp`，最后进入 Tk 的 `mainloop()` 事件循环。

### `src/ftp_explorer/__init__.py`
包级元数据，当前主要提供 `__version__`。版本号也被打包/发布流程读取，因此版本更新时要与 `pyproject.toml` 同步。

## 3. 核心界面协调层：`app.py`

`FTPExplorerApp` 是应用控制器，也是界面和服务之间的协调点。它负责：
- 创建主窗口、连接栏、远程路径栏、文件表格、工具栏、下载管理器和设置窗口。
- 读取用户输入并调用 FTP 服务；维护当前路径、连接状态、忙碌状态和文件列表。
- 将耗时网络/文件任务放入后台线程，避免 Tk 主线程被阻塞。
- 消费后台线程投递的事件，更新控件、状态提示、进度和日志。
- 管理下载队列、暂停/取消信号和逐项调度。
- 发起更新检查、展示更新提示，并调用更新服务完成下载/安装。
- 把文件排序委托给 `sorting.py`，把文案委托给 `i18n.py`，把外观委托给主题包。

重要边界：`app.py` 可以决定“何时调用 FTP 操作”，但不应该实现 FTP 命令、TLS 握手、LIST 解析或下载文件提交算法；这些属于 `ftp_client.py`。界面代码也不应自己拼装更新下载和校验逻辑。

## 4. FTP/FTPS 协议服务：`ftp_client.py`

这是与远程服务器交互的核心服务模块，刻意不依赖 Tkinter。主要职责：
- 解析 FTP/FTPS URL，拆分主机、端口、用户名、密码和远程路径。
- 建立 FTP 或显式 FTPS 会话，执行 TLS、证书验证和登录。
- 设置被动/主动数据连接模式。
- 获取远程目录列表：优先使用结构化的 MLSD，必要时解析传统 LIST 输出。
- 切换远程工作目录、读取文件大小和传输文件。
- 下载时使用二进制模式和分块读取；数据通道 EOF 后先 flush/fsync 临时文件，再等待 FTP 控制通道最终响应。最终响应阶段单独将控制 socket 的读取超时临时延长至 300 秒，成功后恢复普通命令的原始超时；数据通道 inactivity timeout 不随之改变。
- 将数据通道结束与服务端最终确认分开记录；最终响应失败时关闭状态不确定的控制连接，并保留已落盘的 `.part` 文件。
- 校验服务器声明大小、实际接收字节数和磁盘文件大小；只有收到有效最终响应且本地完整性检查通过后才提交目标文件。
- 处理取消、超时、服务器错误、文件占用重试和诊断日志。客户端没有独立的 FTP 会话空闲寿命计时器，也没有在长时间 RETR 期间发送 FTP NOOP 保活；服务器端是否设置控制连接空闲超时取决于服务器配置。

### 下载提交为什么要单独理解
下载不是“收到最后一个数据块就算完成”。数据通道 EOF 只说明文件数据流结束；程序先将临时文件 flush/fsync 到磁盘，再等待 FTP 控制连接的最终响应，最后检查文件长度并原子替换目标文件。若最终响应超时或失败，程序明确报告“数据通道已结束，但服务端完成响应未确认”，关闭状态不确定的控制连接，并保留临时文件供用户验证；不会把它误报为成功。若 Windows/杀毒软件暂时占用目标文件，会有限重试；真正失败时保留完整的 `.part` 供诊断，并尽量不破坏原目标文件。取消与普通失败的临时文件清理策略不同。

## 5. 后台线程与 Tk 事件队列

Tkinter 控件只能由主线程安全访问。本项目遵循以下模型：
1. 用户在主线程点击连接、刷新或下载。
2. `app.py` 启动后台 worker 执行网络/文件操作。
3. worker 不直接修改 Tk 控件，而是向 `queue.Queue` 投递进度、日志、阶段、完成或错误事件。
4. 主线程通过 `root.after(...)` 周期调用事件泵，取出事件并更新 UI。
5. FTP 操作被串行化，避免多个 worker 同时操作同一个 FTP 会话；更新检查/更新下载是独立后台任务，不应错误地改变 FTP 的 busy 状态。

因此，排查界面卡顿时要区分“后台任务没有返回”和“主线程没有及时消费事件”；排查状态错乱时则要检查事件类型和状态归属。

## 6. 横切服务

### `preferences.py`
本地设置存储。负责确定用户数据目录、读取 JSON、合并设置并通过临时文件 + `os.replace` 写回。它不依赖 Tkinter 或 FTP，因此可以单独测试。当前存储的典型项目包括语言、被动模式、开发者模式、列宽和更新提醒时间。FTP 凭据不应写入该设置文件。

### `i18n.py`
集中维护英文和简体中文界面文案。调用方使用稳定的文案 key，不在 UI 代码中散落重复的中英文字符串。格式化参数由 `translate()` 处理。

### `sorting.py`
处理目录列表排序。将文件大小、修改时间等文本元数据转换为可比较值，再按名称、类型、大小或时间排序。它不访问 UI 控件，也不向 FTP 服务器发命令。

### `update_checker.py`
负责 GitHub Releases 查询、版本比较、更新记录读取、发行文件下载和完整性验证，以及启动替换程序的更新过程。界面只负责触发操作和展示状态；更新服务不负责 Tk 控件布局。更新链路与 FTP 下载链路相互独立。

## 7. 表现层与主题扩展

### `presentation/theme_loader.py`
校验主题 ID，维护主题注册表，并按主题 ID 加载主题实现。主题不存在或加载失败时回退到默认 `minimal` 主题。

### `presentation/themes/minimal/theme.py`
当前默认主题。负责颜色语义令牌、字体、ttk 样式、自绘按钮、滚动条、复选框图像、卡片和 Treeview 外观。它不应导入 FTP、更新或偏好设置服务。

### 主题扩展约定
新主题应作为 `presentation/themes/<theme_id>/theme.py` 包存在，并提供 `ThemePack`。主题至少要实现 `apply(root)`、`configure_tree(tree)`，并提供供表现层使用的 `palette`。主题 ID 使用小写包安全名称。不要把主题特例塞进 FTP 服务或下载逻辑。

## 8. 构建、安装和发布

- `scripts/generate_icon.py`：把 `assets/source/` 中批准的原始图标逐字节复制到构建使用位置，并检查内容完全一致；不重新绘制图标。
- `assets/source/`：原始 PNG/ICO 设计资源。它们是二进制文件，不适合写代码注释。
- `installer/FTPExplorer.iss`：Inno Setup 安装器定义，指定产品身份、安装目录、主程序、快捷方式和卸载行为。
- `.github/workflows/build-windows.yml`：Windows CI。负责准备图标、运行单元测试、构建/启动 smoke test、嵌入运行库、构建便携版和安装包、测试安装卸载、生成 SHA-256 清单并发布 GitHub Release。
- `pyproject.toml`：Python 包元数据、构建后端和命令入口。
- `requirements.txt`：运行时依赖说明；当前应用运行逻辑使用 Python 标准库，打包依赖由 CI 单独安装。

## 9. 测试目录

- `test_app_events.py`：界面事件协调和状态隔离。
- `test_ftp_client.py`：URL/目录解析、连接行为、下载数据、完整性、超时、取消和文件提交。
- `test_preferences.py`：本地设置默认值与保存行为。
- `test_sorting.py`：不同字段及方向的排序结果。
- `test_theme_geometry.py`：主题几何计算边界。
- `test_update_checker.py`：版本检查和更新服务行为。

测试通过 mock/stub 模拟网络和文件系统边界，不要求真实 FTP 账号。单元测试通过并不等于已经在真实远程服务器上完成端到端大文件下载。

## 10. 建议阅读顺序

1. `launcher.py` 与 `src/ftp_explorer/__main__.py`：先弄清程序怎样启动。
2. `app.py` 的 `FTPExplorerApp.__init__`、`_build_ui`、`connect`、`_run_async`、`_process_events`：理解 UI 和后台任务如何衔接。
3. `ftp_client.py` 的 URL 解析、`connect`、`list_directory`、`download_file`：理解真正的网络和下载行为。
4. `preferences.py`、`i18n.py`、`sorting.py`：理解辅助服务如何被主控制器调用。
5. `update_checker.py`：单独追踪软件更新链路。
6. `presentation/theme_loader.py` 与默认主题：理解外观怎样独立替换。
7. `tests/` 与 workflow：看每个行为由什么测试保护，以及最终 EXE/安装包怎样产生。

## 11. 维护边界

- UI 层只协调，不把协议实现搬进 `app.py`。
- FTP 层不导入 Tkinter，不操作窗口或变量。
- 更新层不复用 FTP 下载器；两个下载流程的安全目标和协议不同。
- 主题层只控制外观，不决定业务行为。
- 设置层保持独立、可测试，不存储 FTP 密码。
- 修改下载、TLS、更新替换或线程事件规则时，必须同时检查相应回归测试。
- 本次注释工作只解释现有实现，不改变上述任何运行规则。
