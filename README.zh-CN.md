# CSV Splitter：适用于 Windows、macOS 和 Linux 的开源大文件 CSV 拆分工具

CSV Splitter 是一个免费开源的桌面应用，支持 Windows、macOS 和 Linux，可以把大型 CSV、TXT、XML 和日志文件拆分成更小的文件，方便在 Excel 和其他工具中打开、检查和分享。

[CNB 主仓库](https://cnb.cool/CodeAnt-2026/CSV-Splitter) | [GitHub 备份](https://github.com/mobilEKG/CSV-Splitter) | [English README](README.md)

[下载最新版本（CNB 主仓库）](https://cnb.cool/CodeAnt-2026/CSV-Splitter/-/releases/latest) 或使用 Python 从源代码运行。CNB 是主仓库，GitHub 仅作为备份。

## 为什么需要 CSV Splitter

Microsoft Excel 工作表最多支持 1,048,576 行。如果源文件超过这个限制，CSV Splitter 可以让你设置合适的行数，并生成带编号的输出文件。

适合以下场景：

- 在大型 CSV 文件超过 Excel 的 1,048,576 行限制前进行拆分。
- 把大型文本导出文件拆成多个带编号的小文件。
- 在每个输出文件的开头保留原始表头。
- 在 Windows、macOS 或 Linux 上使用简单的桌面界面，不必编写命令行脚本。

## 截图

![CSV Splitter 主窗口，显示文件选择、行数设置、表头选项和拆分控制](images/Screenshot.png)

## 功能

- 将 CSV、TXT、XML、日志和其他文本文件拆分成带编号的多个部分。
- 设置每个输出文件包含的数据行数。
- 选择是否将源文件表头复制到每个输出文件。
- 防止意外覆盖已有的输出文件。
- 取消耗时的行数统计或文件拆分任务。
- 使用 PyInstaller 构建适用于 Windows、macOS 和 Linux 的独立安装包。

## Windows 下载

1. 打开 [CNB 最新版本](https://cnb.cool/CodeAnt-2026/CSV-Splitter/-/releases/latest)。
2. 下载 `CSV_Splitter_windows.exe`。
3. 运行程序并选择要拆分的文件。

## macOS 下载

当前 macOS 版本仅支持 Apple Silicon Mac。

1. 打开 [CNB 最新版本](https://cnb.cool/CodeAnt-2026/CSV-Splitter/-/releases/latest)。
2. 下载 `CSV_Splitter_macos.zip`。
3. 打开 ZIP，然后双击 `CSV Splitter.app`。
4. 如果 macOS 显示安全提示，请按住 Control 键点击应用，选择“打开”，然后确认。

必须使用 ZIP，因为直接下载裸可执行文件可能会丢失 macOS 的执行权限。

## Linux 下载

Linux 安装包支持 x86_64 架构。

1. 打开 [CNB 最新版本](https://cnb.cool/CodeAnt-2026/CSV-Splitter/-/releases/latest)。
2. 下载 `CSV_Splitter_linux.zip`。
3. 解压 ZIP，然后在解压目录中运行 `./CSV_Splitter_linux`。

安装包基于 Debian 12 构建，以兼容较旧的 glibc Linux 系统。

## 从源代码运行

安装 Python 3.11 或更高版本，然后安装依赖：

```bash
pip install -r requirements.txt
```

启动图形界面：

```bash
python csv-splitter.py
```

将“每个文件的行数”设置为低于目标行数上限的值。启用“在每个部分中包含表头”后，表头会额外写入每个输出文件，不计入设置的数据行数。

对于 `.csv` 文件，包含换行的带引号字段会保留在同一个输出文件中，并按一行记录计数。其他文件类型按物理行拆分。

## 限制

- 支持的编码：UTF-8（带或不带 BOM）、Windows-1252、GB18030 和 GBK、Big5、Shift_JIS 以及 ISO-8859-1。请在 Encoding 中选择编码。输出文件使用相同的编码。只有源文件带 BOM 时，UTF-8 输出文件才带 BOM。
- 输出文件保留源文件的换行符（CRLF 或 LF）。
- 对于 `.csv` 文件，未加引号的字段中出现双引号（例如 `1,12" ruler`）不符合 CSV 规范。拆分工具会像 Excel 一样把它当作普通文本，不会导致多行被合并。如果文件结束时引号仍未闭合，拆分会停止，并提示引号开始的行号。
- 从源代码运行需要 Python 3.11 或更高版本。发布版本使用 Python 3.11 构建。
- macOS 安装包仅支持 Apple Silicon，Linux 安装包仅支持 x86_64。

## 构建 Windows 可执行文件

```bash
pyinstaller csv-splitter.py --clean --noupx --noconsole --noconfirm --onefile --windowed --icon=app_icon.ico --add-data "app_icon.ico;."
```

## 构建 macOS 安装包

请在安装好 Python 和项目依赖的 Apple Silicon Mac 上运行：

```bash
sh scripts/package_macos.sh
```

脚本会生成 `dist/CSV_Splitter_macos.zip`。CNB 托管的 Linux 构建节点不能交叉构建 macOS 程序。

## 构建 Linux 安装包

请在安装好 Python 和项目依赖的 x86_64 Linux 系统上运行：

```bash
sh scripts/package_linux.sh
```

脚本会生成 `dist/CSV_Splitter_linux.zip`。

## 测试

安装 pytest，然后运行测试套件：

```bash
pip install pytest
pytest -q
```

## 许可证

本项目使用 MIT 许可证发布。
