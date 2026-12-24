# 怎样复核针桥的检查结果

[返回首页](../README.md) · [方法与边界](method.md) · [视频演示](https://aqw240.github.io/ProbeBridge/)

可以先用命令行复现功能，再按需安装编辑器交叉核对。前两节只需 Python 标准库。例子均为专门构造的测试板，不需要连接实物针床。

## 1. 逐项验收

~~~console
python -m unittest -v
python tools/acceptance.py
~~~

单元测试覆盖工程记录、配准、接触、候选选择、桌面接口、输出保护和改针表复读。小规模求解测试用固定随机种子生成 80 组问题，逐一与穷举结果比较。另一个进程从命令行执行下列验收。可直接对照 [本次记录](evidence/acceptance.json) 和本机 `build/acceptance/checks.json`。输入文件和方案摘要以 LF 行尾为准。

| 情形 | 顺序覆盖 | 联合覆盖 | 复读检查的同面针对数 | 状态 | 进程退出码 |
|---|---:|---:|---:|---|---:|
| 整板旋转和平移 | 8 | 8 | 28 | REUSE | 0 |
| 改网与移位 | 8 | 8 | 28 | MODIFY | 0 |
| 候选针距冲突 | 7 | 8 | 28 | MODIFY | 0 |
| 缺点及翻面 | 5 | 6 | 15 | BLOCKED | 2 |
| 改网但不准换线 | 6 | 6 | 15 | BLOCKED | 2 |
| 仅允许搜索一个节点 | 8 | 8 | 28 | REVIEW | 2 |

最后一行说明完整覆盖和搜索完成是两件事。脚本还会更改 P02 的网络再复验，确认错误被拒绝，并以 `--require-reuse` 验证只有能原样沿用的案例才返回成功。对应资料有 [改针表](evidence/plan.csv)、[等比例顶面核对图](evidence/fixture-top.svg) 和 [在线错网报告](https://aqw240.github.io/ProbeBridge/reports/eco.html)。

## 2. 扩大针数后再检查

~~~console
python tools/stress.py --pairs 64 --repeat 5
python tools/stress.py --pairs 512 --repeat 5
~~~

[生成脚本](../tools/stress.py) 将可独立求解的两通道冲突重复排列。每对中，先到的通道可以让出位置，后到的通道选择有限。脚本要求顺序方案只覆盖一半、联合方案全覆盖，且复读有效、搜索完成。每轮都重新读板。原始输入、规则、建议表及报告写入 `build/stress-64/` 或 `build/stress-512/`。

| 必测通道 | 顺序 → 联合 | 复验同面针对数 | 读入与准备 | 求解 | 写表与复读 | 总计 |
|---:|---:|---:|---:|---:|---:|---:|
| [128](evidence/bench128.json) | 64 → 128 | 8,128 | 13.30 ms | 2.43 ms | 13.49 ms | 29.61 ms |
| [1,024](evidence/bench1024.json) | 512 → 1,024 | 523,776 | 101.22 ms | 21.04 ms | 244.35 ms | 364.53 ms |

Windows、CPython 3.13.13，每列独立取五次运行的中位数，分项之和不一定等于总计。计时不含 Python 启动、样板构造、HTML 或 SVG 绘制。大量同网且集中冲突的板可能需要更长时间，不能把这些数字外推为所有板的速度或产线节拍。

## 3. 用嘉立创 EDA 专业版核对解析

本次交叉验证使用嘉立创 EDA 专业版 4.1.126 的桌面 CLI。只有这一步需要编辑器。使用能访问本地文件夹工程的安装环境，先确认 CLI 可用，并运行上一节的 64 对用例。若命令不在 PATH 中，给脚本加 `--exe "编辑器可执行文件完整路径"`。

~~~console
python tools/check_editor.py --capture --stress 64
~~~

[交叉验证脚本](../tools/check_editor.py) 校验 `.epcb2` 格式，把工程复制到临时目录，另开无界面会话。等待工程及 PCB 文档就绪后，读取自由焊盘与器件引脚，运行原生 PCB DRC，按需保存画布截图，最后仅关闭脚本创建的会话。复现结果写入 `build/editor/checks.json`。

- 要求 PCB UUID 与焊盘数量一致。用图元 ID 对应每个焊盘，网络与层必须一致，中心距离不超过 0.002 mm，按整周折算的角度差不超过 0.001°。遇到同 ID 的重复观测，只合并内容完全一致的记录。
- 七份自制板图均通过严格格式校验。每份为 0 个错误、0 个警告和 1 条 `REF_UNVERIFIABLE` 信息，表示单个文件存在无法单独核实的引用。原生 PCB DRC 均为 0 项。全部 423 个焊盘在上述判据内一致，最大中心偏差 0.00176782 mm。
- 这里的 DRC 和读回只验证设计文件和解析结果。不能据此推断实物电路功能、阻焊开窗、夹具接触质量或良率。

| 工程 | 自制板焊盘数 | 最大中心差（mm） | 画布 |
|---|---:|---:|---|
| base | 19 | 0.00086022 | [旧板](evidence/base.png) |
| rotate | 19 | 0.00123110 | — |
| eco | 21 | 0.00086022 | [改网版本](evidence/eco.png) |
| crowded | 20 | 0.00086022 | — |
| blocked | 18 | 0.00086022 | — |
| prev | 131 | 0.00176782 | — |
| next | 195 | 0.00175363 | [128 通道新板](evidence/next.png) |

[原始读回记录](evidence/editor.json) 还包含一份独立的外部对照，使用 [EasyEDA 官方格式仓库中的示例](https://github.com/easyeda/easyeda-eprj3-format/tree/211ebee8cb269a7c7b05950e4f9f1d443b293859/example/eprj3-example)。它没有打包进本项目，未计入上表。若需重现，取该版本，在交叉验证命令后追加 `--official "该示例文件夹完整路径"`。

该旧示例使用宽松格式校验，记录有 5 个 `SCHEMA_REQUIRED` 警告、2 条信息（`CRLF_DETECTED` 和 `REF_UNVERIFIABLE`），原生 PCB DRC 返回 2 项。编辑器两种读取方式有 24 条相同的重复观测。去重后 25 个焊盘均与解析结果相符，最大中心差 0.00164247 mm。这只说明上述字段在该例中读回一致，未修订外部示例，也未将它列为零 DRC 案例。
