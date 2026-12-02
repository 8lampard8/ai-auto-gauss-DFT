"""Mock provider — demoable assistant without any API key.

Simulates a guided Gaussian calculation interview using keyword matching,
and can emit a sample gjf so the full UI is exercisable offline.
"""
from __future__ import annotations

import asyncio
from typing import AsyncIterator

from .provider import ChatMessage, Provider

_SAMPLE_GJF = """\
%chk=job.chk
%mem=10GB
%nprocshared=6
# opt freq b3lyp def2-svp em=gd3bj scrf=(pcm,solvent=water)

title

0 1
C                 -0.01264500    1.08593100    0.00800000
H                 -0.00884000    1.70419300   -0.88012200
H                 -0.00884000    1.70419300    0.89612200
H                 -0.87478800    0.40590100    0.00800000
H                  0.99587300    0.40590100    0.00800000

"""

_REPLIES = [
    # (keywords, reply)
    (
        {"优化", "opt", "频率", "freq"},
        "好的,几何优化 + 频率分析。对有机分子我推荐:\n"
        "• 泛函/基组:B3LYP-D3(BJ)/def2-SVP(预优化)→ def2-TZVP(最终)\n"
        "• 关键字:# opt freq\n"
        "• 色散校正:em=gd3bj\n\n"
        "下面是示例 gjf(可在右侧编辑器修改):\n\n```gjf\n" + _SAMPLE_GJF + "```",
    ),
    (
        {"过渡态", "ts", "transition"},
        "过渡态优化建议:\n"
        "• 关键字:# opt=(ts,calcfc,noeigentest) freq\n"
        "• 必须验证唯一虚频;若初猜难给可用 QST2/QST3。\n"
        "• 泛函可考虑 M06-2X 或 ωB97X-D/def2-TZVP。",
    ),
    (
        {"激发态", "tddft", "uv", "紫外", "荧光", "fluo", "ecd", "cd", "圆二色", "cpl", "圆偏振", "光谱", "spectra"},
        "电子光谱与手性光学光谱 (UV-Vis / 荧光 / CD / CPL) 已集成在左侧「🌈 光谱」页面及建模 .gjf 编辑器中:\n"
        "• UV-Vis 吸收: 在 S0 优化构型上使用 #p td(nstates=30) PBE1PBE/Def2TZVP（强 CT 体系用 CAM-B3LYP）。\n"
        "• 荧光发射: 需先优化 S1 构型 #p opt td(nstates=6,root=1) CAM-B3LYP/Def2SVP，可选 --Link1-- 再以 Def2TZVP 单点发射。\n"
        "• CD (ECD): 推荐 #p td(nstates=40) CAM-B3LYP/Def2TZVP 或 wB97XD/Def2TZVP，读取速度规范 R(velocity)。\n"
        "• CPL 圆偏振发光: 先优化 S1 构型并输出 #p 跃迁电/磁偶极矩 (|μ|, |m|, θ) 与 R(velocity)，自动计算 g_lum。\n"
        "可在「🌈 光谱」页直接上传 Gaussian .log/.out 绘图与导出 SVG/PNG/CSV，或按所需光谱一键生成推荐 .gjf。",
    ),
    (
        {"溶剂", "scrf", "smd", "solv"},
        "隐式溶剂:G16 默认即 PCM(IEFPCM),无需显式写。\n"
        "计算溶解自由能 ΔG_solv 用 SMD:scrf=(smd,solvent=water)。\n"
        "常用溶剂:water / ethanol / methanol / acetonitrile / acetone / "
        "dichloromethane / chloroform / toluene / thf / dmso 等。",
    ),
    (
        {"homolumo", "homo", "lumo", "轨道"},
        "HOMO/LUMO 作图:需先得到 .fchk。\n"
        "Multiwfn:载入 .fch → 主功能 0 → 选择 HOMO/LUMO → 导出 cube → VMD 可视化(等值面 ±0.05)。",
    ),
    (
        {"esp", "静电势", "electrostatic"},
        "ESP 着色范德华表面图:Multiwfn 载入 .fch → 主功能 5 → 定量分子表面分析,"
        "ESP 映射到 vdW 表面(BWR 配色)。详见 .A.13。",
    ),
    (
        {"主客体", "host", "guest", "xtb", "gfn2", "arg", "精氨酸", "络合", "结合能"},
        "主客体多构型筛选与 xTB 模拟已集成在左侧「🤝 主客体」页面:\n"
        "1) 选择主体(如 S-TM)与客体(内置 L-Arg / D-Arg 中性·两性离子·+1 快捷预设),自动生成多套包结/极性氢键/端口/表面猜测构型(.xyz 与 .gjf);\n"
        "2) 一键调用 xTB(GFN2-xTB / GFN1-xTB / GFN-FF + ALPB 溶剂,支持本地/WSL/SSH),或使用内置 RDKit 力场预筛,或导入集群 xTB 输出文件;\n"
        "3) 自动按能量排序、计算相对能 ΔE、Boltzmann 权重与结合能 ΔE_bind,支持两组对映体(如 S-TM+L-Arg vs S-TM+D-Arg)对比 ΔΔE,并一键提取最优构型送入 Gaussian DFT 优化或 IGMH 作图。",
    ),
    (
        {"描述符", "descriptor", "qsar", "logp", "tpsa", "概念dft", "硬度", "亲电"},
        "分子描述符提取已集成在左侧「描述符」页面:\n"
        "• 结构描述符 (RDKit): 分子式、分子量、logP、TPSA、HBD/HBA、QED、Lipinski 规则、拓扑指数、3D 形状(Rg/PMI/NPR/PBF/vdW 体积)及全部 ~217 项 2D 描述符。\n"
        "• 量化描述符 (Gaussian .log/.out): SCF 能量、HOMO/LUMO/能隙、概念 DFT 反应性指数(I/A/χ/μ/η/S/ω/ω⁻/ω⁺)、偶极矩、极化率、ZPE/H/G、虚频数、TD-DFT 激发态、Mulliken/APT/Hirshfeld/CM5/NPA 原子电荷。\n"
        "• 支持直接上传 .log/.out 解析,以及多分子/任务/SMILES 批量提取并导出 CSV/JSON 用于机器学习建模。",
    ),
    (
        {"igmh", "iri", "nci", "弱相互"},
        "弱相互作用(IGMH):Multiwfn 载入 .fch → 主功能 20 → 4(IGMH)→ 高质量网格 → "
        "导出 func1.cub/func2.cub → 与 IGMHfill.vmd 一起移入 VMD 目录 → "
        "VMD 控制台 source IGMHfill.vmd。",
    ),
]


class MockProvider(Provider):
    async def stream(
        self, messages: list[ChatMessage], model: str | None = None
    ) -> AsyncIterator[str]:
        last = next((m for m in reversed(messages) if m.role == "user"), None)
        text = (last.content if last else "").lower().replace(" ", "")
        reply = self._reply(text, any(m.role == "system" for m in messages))
        # stream word-by-word to mimic a real model
        for token in _tokenize(reply):
            yield token
            await asyncio.sleep(0.015)

    def _reply(self, text: str, has_system: bool) -> str:
        for keys, reply in _REPLIES:
            if any(k.lower() in text for k in keys):
                return reply
        # default interview
        return (
            "你好,我是 Gaussian 量化计算助手。请告诉我:\n"
            "1) 计算类型(结构优化 / 频率 / 过渡态 / 激发态 / 单点 …)\n"
            "2) 是否需要溶剂?溶剂名?\n"
            "3) 期望精度(快速预优化 / 标准 / 高精度)\n"
            "4) 电荷与多重度(如 0 1)\n\n"
            "当前为 Mock 演示模式(在「设置」中配置真实 AI 后即可获得完整智能回复)。"
            "你可以试试输入「优化+频率」「过渡态」「激发态」「溶剂」「IGMH」等关键词。"
        )


def _tokenize(s: str):
    """Yield tokens preserving whitespace/newlines for natural streaming."""
    buf = ""
    for ch in s:
        buf += ch
        if ch in " \n\t,。;；:：、()（）```" or buf.endswith("```"):
            yield buf
            buf = ""
    if buf:
        yield buf
