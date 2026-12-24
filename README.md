# 针桥 ProbeBridge｜PCB 改版针床复用与错网检查

#嘉立创EDA AI生态热身赛

**原来接电池正极的那根针，改版后会不会碰到地线？** 针桥把旧针床逐针投影到新版 PCB，核对实际网络和几何余量，再把可保留、要换线、需撤下或需新开孔的位置分开列出。适合小批量测试、夹具维护与工程变更评审。

[**观看 2 分 05 秒演示**](https://aqw240.github.io/ProbeBridge/) · [**直接操作示例报告**](https://aqw240.github.io/ProbeBridge/reports/eco.html) · [下载 MP4](https://raw.githubusercontent.com/aqw240/ProbeBridge/main/docs/demo.mp4) · [中文桌面版](#桌面版) · [目标验收表](#目标验收表)

[![演示封面：嘉立创 EDA 专业版自制基准板和针桥的检查目标](docs/poster.jpg)](https://aqw240.github.io/ProbeBridge/)

**工具生态赛道** · 只读嘉立创 EDA 专业版文件夹工程，命令行使用 Python 标准库。无需模型、账号、网络服务或编辑器常驻。另提供可选桌面界面和编辑器交叉验证脚本。运行时不会上传设计数据。

> 这些结论来自设计文件与给定约束。样板是自制的针床测试板，未做实物夹具试装。即使返回 `REUSE`，也仍要复核实际开窗、装配干涉、行程和接线导通。

## 安装与首次运行

使用 Python 3.10 或更高版本，以下命令均在仓库根目录执行。已在 Windows 上使用 CPython 3.12.11 和 3.13.13 验证。也可[下载 ZIP](https://github.com/aqw240/ProbeBridge/archive/refs/heads/main.zip) 后解压，在含 `desktop.py` 的目录打开终端，跳过前两行。

~~~console
git clone https://github.com/aqw240/ProbeBridge.git
cd ProbeBridge
python -m probebridge demo eco
~~~

直接打开 `build/eco/report.html`。点击 **P02** 查看实际命中的 GND，切到 **改针方案** 查看原孔 P03，再打开 **核对清单** 按原孔逐项核实。下载的仓库内，离线双击 `docs/index.html` 也能播放演示和浏览预生成报告。

## 桌面版

Windows 版需要可用的 Microsoft Edge WebView2 运行时。已安装 `pywebview` 时可直接运行第二条命令。

~~~console
python -m pip install pywebview==6.2.1
python desktop.py
~~~

1. **体验示例** 默认选中电池与地线换位。点「开始检查」，查看 8 根针和 28 对间距的复验。点「返回调整」，取消允许换线，再检查一次。必测覆盖从 8/8 变成 6/8，清单只列问题。
2. **我的工程** 依次选择两版 `.eprj3`。保留同级 `pcb/` 目录。多板工程可直接选其中的 `.epcb2`。程序会按旧板 TEST 焊盘生成草稿，提取同名、无网络的圆孔基准。请以真实针床的针表、孔位和接线为准。
3. 用「查焊盘 / 选点」按网络、焊盘编号或图元 ID 搜索。选至少 3 个不共线且相对关系不变的同名基准。普通焊盘只在确认两版均可接触后批准。核对测试面、针尖直径、径向误差、最小针距和孔距。
4. 导入现有 CSV 或编辑原针表，按需导入 JSON。核对后勾选确认、运行。可打开结果文件夹，或用「复验改针表」读取 `plan.csv`，按打开报告时的两版工程和约束重新检查。换了工程请重新计算。

每次桌面检查保存在单独的时间戳目录。源码启动时默认位于 `build/针桥结果/`，单文件版在程序旁的 `针桥结果/`。支持更改保存位置。勾选清单只在当前页面生效，刷新或关闭会清空。

<details><summary>在 Windows 上构建自己的单文件程序</summary>

建议使用独立的 Python 3.12 环境。构建脚本用 PyInstaller 打包源码、演示工程、图标和依赖许可。

~~~console
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r desktop-requirements.txt
.venv\Scripts\python.exe tools/package_windows.py
~~~

产物位于 `dist/ProbeBridge.exe`，可复制到有写权限的目录。运行已打包的程序无须另装 Python。

</details>

## 四个可运行案例

四组都以 [base](examples/base) 作为旧板，使用同一份[原针表](examples/fixture.csv)和[规则](examples/rules.json)。每条命令单独运行。输出目录为 `build/案例名/`，退出码 2 在异常案例中是预期行为。

| 输入与命令 | 期望结果 | 直接查看 |
|---|---|---|
| `python -m probebridge demo rotate` | `REUSE`，旋转 90°，平移 (42, 7) mm，8 根原样保留，退出 0 | [旋转对照](https://aqw240.github.io/ProbeBridge/reports/rotate.html) |
| `python -m probebridge demo eco` | `MODIFY`，2 个错网、1 个悬空、2 个余量不足。3 保留、2 换线、3 新孔，8/8，退出 0 | [原针和改针](https://aqw240.github.io/ProbeBridge/reports/eco.html) |
| `python -m probebridge demo crowded` | `MODIFY`，顺序贪心 7/8。联合选择 P01 → B1、P02 → T2，恢复 8/8，退出 0 | [针距冲突](https://aqw240.github.io/ProbeBridge/reports/crowded.html) |
| `python -m probebridge demo blocked` | `BLOCKED`，P04 无 OUT 焊盘，P08 的 STATUS 只在背面。6/8，不生成针位图，退出 2 | [未覆盖明细](https://aqw240.github.io/ProbeBridge/reports/blocked.html) |

**同板不同约束**　将规则文件复制一份，把 `allow_rewire` 改为 `false`，用下方 `check` 命令指向该副本。P02、P03 无法换用旧孔，得到 [6/8 的拦截报告](https://aqw240.github.io/ProbeBridge/reports/no-rewire.html)。一键验收也包括此变体。

## 目标验收表

| 立项目标 | 验收条件 | 本次结果与证据 |
|---|---|---|
| 读回 EDA 工程 | 用编辑器重读焊盘 ID、网络、层、中心与角度 | 7 份自制板图，423 个焊盘，0 项不匹配，最大中心差 0.00176782 mm，[原始记录](docs/evidence/editor.json) |
| 排除坐标系变化 | 旋转平移保留原孔，镜像、共线与超限残差必须拒绝 | rotate 8/8 原位保留，[几何测试](tests/test_geometry.py) |
| 发现原针风险 | 区分错网、悬空、余量不足、面别与禁入区 | eco 命中 5 个异常，P05 余量从 −0.100 到 +0.325 mm，[落点测试](tests/test_contact.py) |
| 在多点间联合决策 | 避开同面针距和焊盘冲突，优先保证必测覆盖 | crowded 从 7/8 到 8/8。固定种子的 80 组小问题与穷举对照，[求解器测试](tests/test_solver.py) |
| 导出并复读 | 复查旧孔来源、网络、坐标、余量和所有同面针距 | eco 复验 8 针、28 对，最小间距 6 mm。[改针 CSV](docs/evidence/plan.csv) · [原尺寸 SVG](docs/evidence/fixture-top.svg) |
| 如实拒绝不完整结果 | 不完整、复验失败或达到搜索上限时不得标成直接复用 | 禁换线和缺点用例被拦截。搜索上限设为 1 时，虽然覆盖 8/8，仍返回 `REVIEW`。[六种情形与输入摘要](docs/evidence/acceptance.json) |
| 操作便捷、可追溯 | 本地打开、筛选、定位到图元、按孔核对、修改后复验 | [桌面操作视频](docs/demo.mp4) · [字幕](docs/captions.vtt) · [桌面接口测试](tests/test_desktop.py) |

### 独立复现验收

~~~console
python -m unittest -v
python tools/acceptance.py
~~~

首条执行 28 项测试。第二条另开 Python 进程调用公开 CLI，逐一校验六组结果和退出码，检查篡改过网络的表被拒绝、严格复用模式区分 rotate 与 eco，并确认样例输入文件的摘要未变。结束应显示 `PASS`，机器记录写在 `build/acceptance/checks.json`。

### 用命令行检查自己的板

~~~console
python -m probebridge inspect examples/base --net VBAT
python -m probebridge check examples/base examples/eco --fixture examples/fixture.csv --rules examples/rules.json -o build/my-eco
python -m probebridge verify examples/base examples/eco --fixture examples/fixture.csv --rules examples/rules.json --plan build/my-eco/plan.csv
~~~

替换两版输入、原针表、规则和输出位置即可。工程有多个 PCB 时，可用 `--old-pcb` 和 `--new-pcb` 指定不带扩展名的文件名。`inspect` 支持 `--pcb`。若要让任何改针都阻止后续流程，给 `check` 或 `demo` 加 `--require-reuse`。

| 返回值 | 含义 |
|---|---|
| 0 | 分析得到 `REUSE` 或 `MODIFY` 的完整复验方案。后者要求先改针。`verify` 返回 0 只代表给定针表有效且覆盖必测通道，不承诺求解最优 |
| 1 | 工程、约束、原针表、文件读写或输入内容有误 |
| 2 | `BLOCKED`、`REVIEW`、严格复用模式下有改动、外部针表未通过，或命令行用法有误。请结合终端信息和 `audit.json` 判断 |

- `report.html` 含只读数据、交互针位图和逐孔核对清单。原针异常按旧针投影计算，必测覆盖按建议方案计算。
- `plan.csv` 中 `KEEP` 是原孔原线，`REWIRE` 是用 `old_socket` 指明的旧孔换线，`DRILL` 是新孔。`x_mm/y_mm` 是夹具坐标，`pcb_x_mm/pcb_y_mm` 是新版板坐标。未被占用的原孔见 `verification.retire`。
- `audit.json` 记录两版焊盘、行号、定位残差、排除原因、候选冲突、搜索统计和复验结果。`BLOCKED` 和 `REVIEW` 的表只用于诊断，禁止直接用于改针。
- 仅完整复验且搜索完成时，按测试面生成 `fixture-top.svg` 或 `fixture-bottom.svg`。两个面都按从 PCB 顶面俯视绘制。按 100% 打印并用图中 10 mm 标尺校准。文件只供复核。
- CLI 重用针桥自己标记的输出目录时会更新同名结果，移除失效的旧针位图。保留历史请分别指定输出目录。报告中含设计数据，分享前需检查保密要求。

## 数据和算法范围

[输入格式、求解方法与限制](docs/method.md) 介绍坐标方向、禁入区、普通焊盘许可、阻焊默认值、刚体配准和离散优化。请按自己的夹具设置约束，示例针距不是通用工艺标准。

[编辑器与性能验证](docs/validation.md) 列出编辑器命令、原始截图、1024 针构造压力测试，以及独立参考工程中的警告。压力用例用于比较算法，不代表工厂节拍或良率。

### 项目来源与许可

本项目为赛事期间新建的独立工具。代码与自制案例按 [MIT](LICENSE) 开源。参照 [EasyEDA 工程格式说明](https://github.com/easyeda/easyeda-eprj3-format) 和 [CLI Skill](https://github.com/easyeda/easyeda-cli-skill) 实现。开发与测试有 Codex 辅助，演示采用 Sound 合成的普通话旁白。工具自身运行不调用大模型。
