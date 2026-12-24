# ai-auto-gauss-DFT

**简体中文** | [English](README.en.md)

AI 对话驱动的 Gaussian 量化计算与分子信息学全流程 Web 平台：**分子建模 → 2D/3D 编辑 → 生成 `.gjf` → 提交任务（本地 / SSH）→ 主客体 xTB 筛选 → 光谱分析（UV-Vis / 荧光 / CD / CPL）→ 分子描述符提取（RDKit + DFT）→ 结果作图（Multiwfn / VMD）**。支持顶栏一键切换 **中文 / EN** 界面，并在网页内自由切换主流 AI 模型与自定义 API。

<p align="center">
  <img src="docs/demo.gif" alt="ai-auto-gauss-DFT 功能演示" width="800" />
</p>

---

## 功能概览

| 模块 | 核心能力 |
|------|----------|
| **1 分子建模** | **对话直接建模**：说「帮我计算乙醇的优化」，AI 自动识别分子名 → 检索 SMILES（PubChem / CIR）→ 生成 3D 构象并刷新视图；另支持 2D 绘制、SMILES、CAS 登录号（自动校验位检查）、中英文名称、拖拽上传 `.mol / .sdf / .mol2 / .gjf / .out / .log / .cdxml / 图片`；3Dmol.js 交互查看，自动推断电荷与多重度 |
| **2 2D/3D 编辑** | Ketcher 2D 画板 + 3Dmol 3D 视图**双向同步**；一键插入常见官能团（`-OH / -NH₂ / -COOH / -CHO / -CN / -NO₂ / -OMe / -Ac / -Ph / -SH / -SO₃H / -N₂⁺ / 卤素`），原地更新构象不产生重复分子 |
| **3 生成 gjf** | 规则推荐器 + AI 对话双轨推荐泛函 / 基组 / 色散 / SCRF 溶剂模型；实时校验 Gaussian 内置基组（自动规范化如 `def2-TZVP → Def2TZVP`）；支持从对话代码块一键「载入到编辑器」并手动编辑 |
| **4 提交任务** | **本地执行**（原生 Windows G09W/G16W、WSL2 Interop、Linux `g16` 全支持；自动探测 CPU/RAM 推荐 `%nproc`/`%mem`，32 位 G09W 自动限 4 核 / 1500MB 与 link0 崩溃自动降配重试）+ **SSH 远程一键提交**（自动展开 `$HOME`、`nohup` + 轮询 + 远程 `formchk` + 回传 `.log`/`.fchk`）；完成后自动解析能量 / 能隙 / 偶极矩 / 虚频摘要，失败提取可读报错 |
| **5 主客体计算 (xTB)** | **自动生成多套主客体猜测构型**（腔体轴向头进/尾进、极性氢键引导、端口/表面、均匀 SO(3) 采样 + RDKit 客体柔性构象），同步产出 `.xyz`、Gaussian `.gjf`（支持 `counterpoise=2` BSSE 分片段）与批处理脚本；内置 **L-Arg / D-Arg** 等手性客体快捷预设；支持 **GFN2-xTB / GFN1-xTB / GFN-FF + ALPB 溶剂**（本地 / WSL2 / SSH）、内置 RDKit 力场预筛、外部 xTB 输出导入解析，自动按能量排序、计算 $\Delta E$ / Boltzmann 权重 / 结合能 $\Delta E_{\text{bind}}$、**对映体对比 $\Delta\Delta E$** 并一键提取最优构型送入 DFT |
| **6 光谱分析与输入推荐** | **读取并绘制 Gaussian TD-DFT 光谱**：直接上传/拖入 `.log/.out` 或选择已完成任务，一键切换 **紫外-可见 (UV-Vis)**、**荧光 (Fluorescence)**、**圆二色 (CD/ECD)** 与 **圆偏振发光 (CPL)**；实时调节半峰宽 FWHM、Gaussian/Lorentzian 线型、横坐标（`nm / eV / cm⁻¹`）、能量校准平移 $\Delta E$、速度/长度规范 `R(velocity)/R(length)` 与发射态；自动提取 $\lambda_{\max}$、$\varepsilon$、Stokes 位移、辐射速率 $k_r$ / 寿命 $\tau_0$、$|\boldsymbol{\mu}|$、$|\mathbf{m}|$、夹角 $\theta_{\mu,m}$、发光不对称因子 $g_{\text{lum}}$ 及轨道跃迁归属，支持导出 **SVG / PNG / CSV**；同时支持**按所需光谱推荐并一键生成 `.gjf`**（自动加 `#p` 与可选两步 `--Link1--` 流程） |
| **7 分子描述符** | **RDKit 2D/3D 结构描述符**（基本信息、理化/类药性、拓扑指数、3D 形状 Rg/PMI/NPR/PBF/vdW 体积 + 全量 ~217 项 2D）+ **Gaussian DFT 量化描述符**（SCF 能量、HOMO/LUMO/能隙、概念 DFT 反应性指数 $I, A, \chi, \mu, \eta, S, \omega, \omega^-, \omega^+$、偶极矩、极化率、热力学 ZPE/H/G/TS、虚频、TD-DFT 激发态、Mulliken/APT/Hirshfeld/CM5/NPA 原子电荷表）；支持**直接拖入 `.log/.out` 解析**及多分子/任务/SMILES **批量提取导出 CSV / JSON**（适合 Excel / QSAR / 机器学习） |
| **8 结果作图** | HOMO/LUMO、ESP 等值面、NCI / IRI / IGM / IGMH；优先从 `.fchk` 头文件读取精确电子数与原子数；目录沙箱限制，驱动 Multiwfn + VMD 出图 |
| **9 双语与模型自由** | 顶栏一键切换 **中文 / EN**（对话语言同步跟随）；内置 OpenAI / Anthropic / DeepSeek / 豆包 Ark / 本地 vLLM·Ollama / 自定义 OpenAI 兼容 / Mock 演示模式 |

---

## 环境要求与依赖清单

### 1. 基础运行环境（必装）

| 软件 | 版本要求 | 安装方式 |
|------|----------|----------|
| **Python** | **3.10 – 3.13**（推荐 3.11 / 3.12 / 3.13） | [python.org](https://www.python.org/downloads/)（Windows 安装时勾选 **Add Python to PATH**）或 `winget install Python.Python.3.12` |
| **Node.js** | **≥ 18**（推荐 20 / 22 LTS，自带 `npm`） | [nodejs.org](https://nodejs.org/) 或 `winget install OpenJS.NodeJS.LTS` |
| **Git** | 任意现代版本（可选，也可直接下载源码 ZIP） | [git-scm.com](https://git-scm.com/) |

- **后端 Python 依赖**（[backend/requirements.txt](backend/requirements.txt)，自动安装）：`fastapi`、`uvicorn[standard]`、`pydantic`、`rdkit`、`numpy`、`psutil`、`paramiko`、`httpx`、`openai`、`anthropic`、`python-multipart`、`sse-starlette`、`lxml`、`Pillow`。
- **前端 Node 依赖**（[frontend/package.json](frontend/package.json)，自动安装）：`react`、`vite`、`typescript`、`zustand`、`ketcher-react`、`ketcher-standalone`、`raphael`（3Dmol.js 运行时按需加载）。

### 2. 可选外部计算软件（未装也能体验建模、编辑、描述符、光谱读取与 `.gjf` 生成）

| 软件 | 用途 | 安装 / 配置说明 |
|------|------|-----------------|
| **Gaussian**（`g16`/`g09`/`G09W`/`G16W`） | 本地提交 DFT 计算（也可通过 SSH 连接远程超算） | 在网页左侧 **「⚙️ 设置」** 填入可执行文件路径（如 `D:\gauss\G09W\g09w.exe` 或 `/opt/g16/g16`） |
| **xTB**（GFN2-xTB / GFN1-xTB / GFN-FF） | 主客体多构型批量优化筛选（未装时可用内置 RDKit 力场预筛） | Linux / macOS / WSL2：`conda create -n xtb -c conda-forge xtb -y`<br>Windows 通过 WSL2 调用时，在 **「⚙️ 设置」** 的 xTB 路径填入 `wsl:/home/<用户名>/miniconda3/envs/xtb/bin/xtb`（或 `wsl:xtb`） |
| **Multiwfn 3.8(dev) + VMD** | 波函数可视化作图（HOMO/LUMO/ESP/IGMH 等） | 在 **「⚙️ 设置」** 分别填入 Multiwfn 与 VMD 路径 |

---

## 一键自动配置与启动（推荐 · 换电脑即开即用）

无需手动敲虚拟环境与端口命令，脚本会自动检测环境、创建 `.venv`、安装前后端依赖、自动避让被占用端口并启动服务：

### Windows（双击一键配置并启动）

1. 克隆仓库或下载 ZIP 解压到**任意目录**（支持含空格或中文路径）：
   ```powershell
   git clone https://github.com/8lampard8/ai-auto-gauss-DFT.git
   ```
2. **直接双击根目录下的 [`start.bat`](start.bat)**：
   - 首次在新电脑运行时，会自动调用 [`setup.bat`](setup.bat) 完成 Python 虚拟环境创建、后端依赖安装（`backend/requirements.txt`）与前端依赖安装（`frontend/node_modules`），并进行核心模块导入自检；
   - 自动避让已占用端口（后端自动在 `8000–8010` 中择优，前端自动在 `5173–5185` 中择优），就绪后自动打开浏览器；
   - **国内网络加速**：如希望直接使用国内清华 PyPI 与淘宝 npmmirror 镜像源，首次可在 CMD / PowerShell 中先运行：
     ```bat
     setup.bat --cn
     ```
     配置完成后日常只需双击 `start.bat` 即可启动。

### Linux / macOS / WSL2（一行命令自动配置并启动）

```bash
git clone https://github.com/8lampard8/ai-auto-gauss-DFT.git
cd ai-auto-gauss-DFT

# 方式 A：直接一键启动（首次自动运行 setup.sh 安装依赖，自动选空闲端口）
bash dev.sh

# 方式 B：国内网络建议先用国内镜像源完成自动配置，再启动
bash setup.sh --cn
./dev.sh
```

启动后按终端打印的 `Frontend` 地址（默认 **http://localhost:5173**）打开浏览器即可。

---

## 手动安装与启动（自定义环境参考）

### Windows PowerShell
```powershell
git clone https://github.com/8lampard8/ai-auto-gauss-DFT.git
cd ai-auto-gauss-DFT

# 1. 创建虚拟环境并安装后端依赖（国内可加 -i https://pypi.tuna.tsinghua.edu.cn/simple）
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt

# 2. 安装前端依赖（国内可加 --registry=https://registry.npmmirror.com）
cd frontend
npm install
cd ..

# 3. 终端 1：启动后端（若 8000 端口被占用，改用 --port 8001）
cd backend
..\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

# 4. 终端 2：启动前端（若后端改了 8001，先执行 $env:VITE_API_TARGET='http://127.0.0.1:8001'）
cd frontend
npm run dev
```

### Windows CMD（命令提示符）
> 注意：CMD 切换盘符需使用 `cd /d`，设置环境变量需使用 `set`（而非 PowerShell 的 `$env:`）。
```bat
:: 窗口 1（后端）
cd /d D:\ai-auto-gauss-DFT\backend
..\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8001

:: 窗口 2（前端）
cd /d D:\ai-auto-gauss-DFT\frontend
set VITE_API_TARGET=http://127.0.0.1:8001
npm run dev -- --port 5173 --strictPort
```

### Linux / macOS / WSL2 手动安装
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
(cd frontend && npm install)
./dev.sh
```
> 若偏好 **Conda**（例如部分 Linux/macOS 环境下想直接用 conda-forge 安装 `rdkit`）：
> ```bash
> conda create -n aagd python=3.12 rdkit -c conda-forge -y
> conda activate aagd
> pip install -r backend/requirements.txt
> (cd frontend && npm install)
> ```

### 生产单端口部署（前后端合并为一个端口）
```bash
(cd frontend && npm run build)             # 构建产出至 frontend/dist
cd backend
../.venv/bin/python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
# Windows 用 ..\.venv\Scripts\python.exe；FastAPI 自动托管前端，直接访问 http://localhost:8000
```

> **提示**：无 API Key、未配置 Gaussian / xTB / Multiwfn 时，系统默认以 **Mock 演示模式**运行，可直接体验分子建模、2D/3D 编辑、光谱读取绘图、描述符提取、`.gjf` 生成与 RDKit 主客体预筛等全部界面。

### 安装与启动常见问题（FAQ）
- **Windows 提示找不到 Python 或弹出微软商店**：请从 [python.org](https://www.python.org/downloads/) 安装 Python 3.11–3.13 并勾选 `Add Python to PATH`（`setup.bat` 会自动跳过微软商店占位 `python.exe` 并依次检测 `python` / `py -3`）。
- **Debian / Ubuntu 报错 `python3 -m venv` 失败**：先执行 `sudo apt update && sudo apt install -y python3-venv`。
- **国内下载 pip / npm 依赖慢或超时**：运行 `setup.bat --cn`（Windows）或 `bash setup.sh --cn`（Linux/macOS/WSL2）；不加 `--cn` 时脚本也会在默认源失败后自动切换国内镜像重试。
- **端口被占用（`Address already in use`）**：推荐使用 `start.bat` / `./dev.sh`，会自动跳过被占用端口并同步配置代理；手动启动时请确保前端 `VITE_API_TARGET` 与后端 `--port` 一致。

---

## 如何使用（完整工作流）

### 1. 切换语言与配置 AI / 工具路径
- **中英文切换**：点击右上角顶栏的 **`中文 | EN`** 胶囊按钮，整个界面与描述符名称实时切换并自动记住偏好；切换为 `EN` 后 AI 对话也会自动使用英文回复。
- **配置 AI 模型**：进入左侧 **「⚙️ 设置」** → 选择预设（OpenAI / Anthropic / DeepSeek / 豆包 Ark / 本地 Ollama·vLLM）或手动填写 Base URL、API Key 与模型列表 → 点击「测试」确认连通 → 「设为活跃」，即可在顶栏下拉随时切换模型。
- **配置本地软件路径**：在「设置」页面底部填入 Gaussian（如 `D:\gauss\G09W\g09w.exe` 或 `/opt/g16/g16`）、Multiwfn、VMD 路径并保存。

### 2. 导入与建模分子（🧪 建模 / ✏️ 编辑）
- **对话自动建模**：在 **「💬 对话」** 直接输入「帮我优化阿司匹林结构」或给出 SMILES，系统自动检索 SMILES（PubChem / CIR）并生成 3D 结构，在对话顶栏显示当前分子快捷入口。
- **手动导入**：在 **「🧪 建模」** 右侧卡片切换标签，支持：
  - **绘制分子**：打开 Ketcher 2D 画板手绘结构导入；
  - **SMILES**：直接粘贴如 `CCO`、`c1ccccc1`；
  - **CAS 号**：输入如 `64-17-5`（自动校验格式与校验位）；
  - **按名称**：中英文名称检索（支持富勒烯 C60 精确几何生成）；
  - **文件拖拽**：点击或直接拖入 `.mol / .sdf / .mol2 / .gjf / .out / .log / .cdxml / .png / .jpg`。
- **2D/3D 协同编辑**：点击左侧 **「✏️ 编辑」**，在左侧 Ketcher 2D 画板点击工具栏一键插入官能团并连键，开启「实时同步到 3D」即可在右侧 3Dmol 视图中实时预览构象变化。

### 3. 生成 `.gjf` 与提交计算（🧪 建模 → 🧮 任务）
1. 在 **「🧪 建模」** 右下角「gjf 输入生成」卡片中选择计算类型（OPT / FREQ / OPT+FREQ / SP / 过渡态 TS / QST2 / TD-DFT / IRC / Scan / NMR）、溶剂（气相或 PCM/SMD 常用溶剂）与精度档位（快速 / 标准 / 高精度）。
2. 点击 **「推荐方法」** 自动填充泛函、基组、色散与溶剂参数（切换分子时电荷与多重度自动同步；基组输入框实时校验合法性）。
3. 点击 **「生成 gjf」** 后可在编辑框自由修改（或在「💬 对话」中让 AI 生成后点击代码块上的 **「载入到编辑器」**）。
4. 点击 **「提交任务」**：
   - **本地执行**：自动探测本机 CPU/RAM 推荐 `%nprocshared` 与 `%mem`，G09W 自动应用 32 位内存/核数保护；
   - **SSH 远程**：新增或选择远程节点（支持 SSH 密钥或密码），自动上传并 `nohup` 运行，完成后自动执行 `formchk` 并回传 `.log` / `.fchk`。
5. 在 **「🧮 任务」** 页面可实时查看运行日志、下载 `.gjf` / `.log`，成功任务卡片自动展示 `E`、`Gap`、`μ`、`G`、`虚频` 摘要标签。

### 4. 提取分子描述符与批量导出（🧬 描述符）
点击左侧 **「🧬 描述符」**（或在 3D 查看器、任务卡片、对话顶栏点击「🧬 描述符」直达）：

- **单分子 / 任务提取**：
  - **已保存分子** → 点击「提取结构」获取 RDKit 2D/3D 描述符（含基本信息、理化/类药性、拓扑指数、3D 形状）。
  - **含日志的计算任务** → 点击「提取量化+结构」同时解析 Gaussian DFT 量化描述符与优化后几何的 RDKit 描述符。
  - **直接上传 `.log` / `.out`** → 将已有 Gaussian 输出文件点击或拖入「上传/拖入 .log/.out 直接解析」，无需新建任务即可立即提取全部量子化学描述符、原子电荷分布表（正负电荷红蓝着色）与 TD-DFT 激发态表。
  - 勾选 **「包含全部 RDKit 2D (~217 项)」** 可展开全部 217 维 RDKit 特征；支持顶部关键词实时搜索筛选、点击任意行一键复制、以及导出 **CSV / JSON**。
- **批量提取与导出（QSAR / 机器学习）**：
  - 切换到 **「批量提取与导出 (QSAR/ML)」** 标签。
  - 自由组合勾选多个「已保存分子」、多个「含日志的计算任务」，并在文本框批量粘贴 SMILES（每行一条，支持 `CCO,乙醇`、`c1ccccc1,苯`、`ethanol CCO` 等格式）。
  - 点击 **「批量提取预览」** 检查表格，或一键 **「导出 CSV (Excel/ML)」**（带 UTF-8 BOM，Excel 直接打开不乱码）/ **「导出 JSON」**。

#### 描述符 REST API 速查（可用于脚本调用）
```bash
# 单分子 RDKit 描述符（full=true 包含全部 ~217 项 2D）
curl "http://127.0.0.1:8000/api/descriptors/molecule/<molecule_id>?full=true"

# 计算任务 DFT + RDKit 描述符
curl "http://127.0.0.1:8000/api/descriptors/job/<job_id>"

# 批量提取并直接导出 CSV
curl -X POST http://127.0.0.1:8000/api/descriptors/export \
  -H "Content-Type: application/json" \
  -d '{"smiles_list":["CCO,ethanol","c1ccccc1,benzene"],"include_all_rdkit":false,"format":"csv"}' \
  -o descriptors.csv
```

### 5. 主客体络合计算与 xTB 构型筛选（🤝 主客体）
适合超分子识别与手性识别体系（例如 **S-TM + L-Arg** vs **S-TM + D-Arg**）：
1. 在左侧 **「🤝 主客体」** 中选择主体分子（Host）与客体分子（Guest，可直接点击工具栏快捷导入 `L-Arg` / `D-Arg` 中性、两性离子或 +1 生理质子化构型）。
2. 设置猜测构型数 `N`（默认 12）、初始摆放模式（自动融合腔体包结、极性氢键接触、端口表面与均匀 SO(3) 旋转）、客体柔性构象数与 xTB 参数（`GFN2-xTB` / `GFN1-xTB` / `GFN-FF` + `ALPB` 隐式溶剂）。
3. 支持四种工作方式：
   - **本地 / WSL2 一键运行 xTB**：在「⚙️ 设置」配置 `xtb` 路径（Windows 调用 WSL2 填 `wsl:xtb`）后自动逐构型优化并实时更新排名；
   - **SSH 远程集群运行 xTB**：选择已配置的 SSH 节点自动上传并拉回 `xtbopt.xyz` / `xtb.out`；
   - **内置 RDKit 力场快速预筛（MMFF94s/UFF）**：无需安装 xTB 即可离线完成预优化与排序；
   - **下载 ZIP 脚本包 + 导入外部 xTB 输出**：下载全部 `.xyz` / `.gjf` 与 `run_xtb_all.sh` 在超算跑完后，多选上传 `xtbopt.xyz` / `xtb.out` 自动解析排序。
4. 自动按能量排序、去重、计算相对能 $\Delta E$、Boltzmann 分布与结合能 $\Delta E_{\text{bind}}$，点击 **「⭐ 提取最优构型去建模/gjf」** 直接将最优构型送入 Gaussian DFT 优化或 IGMH 作图。
5. 切换到 **「手性对映体 / 体系对比 (ΔΔE)」** 标签，选择两组筛选结果（如 `S-TM + L-Arg` 与 `S-TM + D-Arg`），一键计算结合能差 $\Delta\Delta E$ 与 298 K 理论手性选择性比值。

### 6. 光谱读取绘图与按需推荐 `.gjf`（🌈 光谱）
- **读取与绘制光谱**：在左侧 **「🌈 光谱」** 上传/拖入 Gaussian `.log/.out`（或在「🧮 任务」卡片直接点击「🌈 光谱」），可一键切换查看 **UV-Vis**、**荧光 (Fluorescence)**、**CD (ECD)** 与 **CPL** 光谱：
  - 默认对齐 **GaussView 6 展宽标准（HWHM = 0.333 eV / σ = 0.400 eV）**，支持一键切换「GaussView 默认」与「高分辨 / Multiwfn (FWHM = 0.35 eV)」，实时调节线型、横坐标（`nm / eV / cm⁻¹`）、能量平移校准 $\Delta E$、速度/长度规范 `R(velocity)/R(length)` 与发射态；
  - 左右双纵轴定量展示（左轴 $\varepsilon$ / $\Delta\varepsilon$，右轴 `R_vel` / 振子强度 $f$），支持**自由调整谱图尺寸（宽×高输入、论文比例预设、右下角 ↘ 拖拽缩放）与出版级字体样式（字体、字号、字重、线条粗细）**；
  - 自动展示对应核心指标（如荧光 Stokes 位移 / $k_r$ / $\tau_0$、CD 正负 Cotton 峰 / $\max|g_{\text{abs}}|$、CPL 信号符号 / $g_{\text{lum}}$ / $|\boldsymbol{\mu}|$ / $|\mathbf{m}|$ / $\theta_{\mu,m}$）及完整激发态轨道跃迁表（如 `H→L (96%)`），一键导出 **SVG / 2× PNG / 曲线 CSV / 跃迁表 CSV**。
- **按需推荐光谱 `.gjf`**：切换到 **「按需推荐光谱 .gjf」** 标签（或在「🧪 建模」页 `.gjf` 编辑器中直接点击 `UV-Vis / 荧光 / CD / CPL` 快捷胶囊）：
  - 自动按目标光谱推荐最佳泛函、基组、激发态数 `nstates`、`root` 与 `#p` 输出前缀（确保打印完整电/磁跃迁偶极矩与旋光强度）；
  - 支持开启 **两步连算 (`--Link1--`)**（如荧光 / CPL 先以 `Def2SVP` 优化 $S_1$ 构型，再以 `Def2TZVP` 读取 `geom=check guess=read` 做高精度垂直发射），一键载入建模编辑器、下载或直接提交任务。

### 7. 波函数可视化作图（📊 作图）
进入左侧 **「📊 作图」** → 选择作图类型（HOMO / LUMO / ESP / NCI / IRI / IGM / IGMH）与带 `.fchk` 的成功任务 → 可按需微调 Multiwfn 命令序列与 VMD 渲染脚本 → 点击 **「运行作图」**，结果图片与完整日志将直接显示在页面中。

---

## 架构概览

```text
ai-auto-gauss-DFT/
├── backend/                     Python 3.13 + FastAPI
│   ├── app/
│   │   ├── main.py              FastAPI 入口（CORS + 生命周期孤儿任务回收 + 静态前端挂载）
│   │   ├── config.py            路径与默认配置
│   │   ├── schemas.py           Pydantic 数据模型
│   │   ├── settings_store.py    设置持久化（0600，密钥掩码）
│   │   ├── molecules_store.py   分子 JSON 原子持久化（路径穿越防护）
│   │   ├── jobs_store.py        SQLite WAL 线程安全任务台账
│   │   ├── security.py          路径沙箱 + 密钥掩码
│   │   ├── routers/             system / models / chat / molecules / descriptors / host_guest / spectra / gjf / jobs / visualize
│   │   ├── chemistry/           importer / name_resolver / descriptors / gaussian_parser / spectra / host_guest / gjf_writer / method_recommender / basis_sets / plot_recipes / knowledge
│   │   ├── ai/                  provider / openai / anthropic / mock / router / prompts / web_search
│   │   └── exec/                local_runner / ssh_runner / xtb_runner / multiwfn_runner / vmd_runner / wsl
│   └── tests/                   pytest 单元测试与接口集成测试
├── frontend/                    React + Vite + TypeScript + 3Dmol.js + Zustand + Ketcher
│   └── src/
│       ├── i18n.ts              中英双语映射（UI + 描述符标签/提示）
│       ├── store.ts             全局状态管理
│       ├── types.ts             TypeScript 类型定义
│       ├── api/client.ts        REST / SSE 流式 / 文件导出客户端
│       └── components/          Modeling / MoleculeEditor / Chat / Jobs / HostGuest / Spectra / Descriptors / Plot / Settings
├── data/                        上传分子 / 任务工作目录 / 主客体筛选 / 作图输出 / app.db / settings.json（git 忽略）
├── setup.bat / start.bat        Windows 一键自动配置与启动脚本
└── setup.sh / dev.sh            Linux / macOS / WSL2 一键自动配置与启动脚本
```

---

## 运行测试

```bash
cd backend
python -m pytest -v
```

```bash
cd frontend
npx tsc --noEmit && npm run build
```

---

## 安全说明

- `data/settings.json` 权限 `0600`（git 已忽略）；API Key 与 SSH 密码在接口返回时自动**掩码**，不写入日志。
- 作图与清理操作严格受目录沙箱限制（拒绝 `..` 与越界路径）。
- 本地 Gaussian 与 SSH 远端命令均避免未转义拼接（SSH 使用 `shlex.quote`），防止命令注入。

---

## 路线图

- [x] Phase 1–7：基础骨架、AI 对话、分子建模、`.gjf` 生成、本地/SSH 提交、Multiwfn/VMD 作图
- [x] 2D/3D 双向同步编辑器（Ketcher + 官能团快捷插入）与 CAS 号导入
- [x] 分子描述符提取（RDKit 2D/3D + Gaussian DFT 解析 + 批量 QSAR/ML CSV/JSON 导出）
- [x] 顶栏一键中英双语切换（`中文 | EN`）与原生 Windows / WSL2 / Linux 统一支持
- [x] 主客体多构型生成与 xTB 批量筛选（含手性对映体 $\Delta\Delta E$ 对比）
- [x] UV-Vis / 荧光 / CD (ECD) / CPL 光谱读取绘图（Origin 论文风、双纵轴、可调尺寸与字体）与 `.gjf` 按需推荐
- [x] 跨平台一键自动配置与启动脚本（`setup.bat` / `start.bat` / `setup.sh` / `dev.sh`）
- [ ] SLURM / PBS 作业队列集成
- [ ] 批量参数扫描、IRC 自动接续与 NMR 谱图绘制

## 许可证

MIT © 2026 8lampard8
