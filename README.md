# 本地大模型硬件检测工具

用于测试当前硬件是否适合运行本地大模型，并给出主流模型来源（Ollama / Hugging Face / ModelScope / LM Studio）对应的硬件建议。

## 1. 功能

- 自动检测：
  - CPU
  - 系统内存
  - NVIDIA GPU 与显存（通过 `nvidia-smi`）
- 可运行性评估：
  - 3B / 7B / 14B / 32B / 70B 档位
  - 结合显存与内存给出 `推荐可用 / 可运行（需调优）/ 不建议`
- 来源建议：
  - 总结主流来源定位、典型模型与硬件门槛
  - 根据你当前机器给出优先选择建议
- 报告导出：
  - 支持导出 JSON
- 联网更新（可选）：
  - 自动查询 Hugging Face 最新开源模型列表
  - 按参数规模归档后刷新评估中的“典型模型”

## 2. 运行方式

Python 3.9+ 即可，无额外依赖。

```bash
python llm_hardware_checker.py
```

导出 JSON 报告：

```bash
python llm_hardware_checker.py --json report.json
```

启用联网更新模型信息（CLI）：

```bash
python llm_hardware_checker.py --online
```

启动图形化界面：

```bash
python llm_hardware_checker_gui.py
```

GUI 中可勾选 `联网更新模型信息` 开关，刷新时自动联网查询最新模型。
联网结果会在顶部显示 `联网: 成功/部分成功/失败` 状态与相对更新时间。

## 3. 输出说明

- `本机硬件信息`：当前 OS / CPU / 内存 / GPU 显存
- `可运行性评估`：不同参数规模在当前硬件上的可运行等级
- `主流模型来源与硬件建议`：来源特点与建议配置
- `根据你当前硬件的优先建议`：最适合你当前机器的部署路径

## 4. 说明与边界

- 工具中的硬件门槛是基于常见量化推理经验值（尤其是 Q4）进行估算，不同框架和上下文长度会影响实际占用。
- 未检测到 `nvidia-smi` 时，会按 CPU+内存路径给出建议；如果你是 AMD/Intel GPU，可手动参考内存建议并结合实际框架验证。

## 5. 打包为 EXE（Windows）

方式一：使用一键脚本（推荐）

```powershell
powershell -ExecutionPolicy Bypass -File .\build_exe.ps1
```

说明：
- 若项目根目录存在 `app.ico`，脚本会自动使用该图标打包。
- 若不存在 `app.ico`，会使用默认图标继续打包。

方式二：手动执行

```powershell
python -m pip install -U pyinstaller
python -m PyInstaller --noconfirm --clean --onefile --windowed --name LLMHardwareChecker llm_hardware_checker_gui.py
```

打包完成后可执行文件位于：

```text
dist\LLMHardwareChecker.exe
```
