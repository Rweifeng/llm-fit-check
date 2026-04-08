#!/usr/bin/env python3
"""
本地大模型硬件检测与可运行性评估工具

功能：
1. 自动检测 CPU / 内存 / GPU / 显存
2. 判断当前硬件可运行的本地模型规模（按量化类型估算）
3. 给出主流模型来源建议及典型硬件要求

说明：
- 显存优先通过 nvidia-smi 获取（NVIDIA）
- 若无独显或无法读取显存，仍可进行 CPU + 内存模式评估
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
import shutil
import subprocess
import sys
from datetime import datetime
from dataclasses import dataclass
from urllib.parse import quote_plus
from urllib.request import Request, urlopen
from typing import Any, Dict, List, Tuple


@dataclass
class GPUInfo:
    name: str
    vram_gb: float


@dataclass
class HardwareInfo:
    os_name: str
    cpu_name: str
    cpu_cores_logical: int
    memory_gb: float
    gpus: List[GPUInfo]


@dataclass
class ModelTier:
    label: str
    params_b: float
    typical_models: List[str]
    min_vram_q4_gb: float
    rec_vram_q4_gb: float
    min_ram_cpu_gb: float
    rec_ram_cpu_gb: float
    notes: str


MODEL_TIERS: List[ModelTier] = [
    ModelTier(
        label="小型模型",
        params_b=3,
        typical_models=["Qwen2.5-3B-Instruct", "Llama-3.2-3B-Instruct", "Phi-3-mini"],
        min_vram_q4_gb=4,
        rec_vram_q4_gb=6,
        min_ram_cpu_gb=8,
        rec_ram_cpu_gb=16,
        notes="适合轻量问答/代码补全，速度较快。",
    ),
    ModelTier(
        label="中小模型",
        params_b=7,
        typical_models=["Qwen2.5-7B-Instruct", "Mistral-7B-Instruct", "Llama-3.1-8B-Instruct"],
        min_vram_q4_gb=6,
        rec_vram_q4_gb=10,
        min_ram_cpu_gb=16,
        rec_ram_cpu_gb=32,
        notes="当前本地部署主力档位，效果与速度平衡较好。",
    ),
    ModelTier(
        label="中型模型",
        params_b=14,
        typical_models=["Qwen2.5-14B-Instruct", "DeepSeek-R1-Distill-Qwen-14B"],
        min_vram_q4_gb=12,
        rec_vram_q4_gb=16,
        min_ram_cpu_gb=32,
        rec_ram_cpu_gb=48,
        notes="推理质量明显提升，对显存和内存要求更高。",
    ),
    ModelTier(
        label="大型模型",
        params_b=32,
        typical_models=["Qwen2.5-32B-Instruct", "DeepSeek-R1-Distill-Qwen-32B"],
        min_vram_q4_gb=20,
        rec_vram_q4_gb=24,
        min_ram_cpu_gb=64,
        rec_ram_cpu_gb=96,
        notes="适合高质量复杂任务，通常需要高端单卡或多卡。",
    ),
    ModelTier(
        label="超大型模型",
        params_b=70,
        typical_models=["Llama-3.1-70B-Instruct", "Qwen2.5-72B-Instruct"],
        min_vram_q4_gb=40,
        rec_vram_q4_gb=48,
        min_ram_cpu_gb=128,
        rec_ram_cpu_gb=192,
        notes="多卡或企业级硬件更合适，家用环境门槛较高。",
    ),
]


MAINSTREAM_SOURCES: List[Dict[str, str]] = [
    {
        "source": "Ollama",
        "定位": "开箱即用，本地部署最友好",
        "适配硬件": "8GB 内存起步；推荐 16GB+ 内存，NVIDIA 6GB+ 显存可跑 7B Q4",
        "常见模型": "llama3.1:8b / qwen2.5:7b / mistral:7b",
        "备注": "命令简单，适合快速验证与日常本地助手。",
    },
    {
        "source": "Hugging Face",
        "定位": "模型最全，生态最丰富",
        "适配硬件": "依模型而异；7B Q4 通常 6-10GB 显存，14B Q4 常见 12-16GB",
        "常见模型": "Qwen / Llama / Mistral / Gemma / DeepSeek 系列",
        "备注": "适合研究与精细控制，常配合 transformers/vLLM/llama.cpp。",
    },
    {
        "source": "ModelScope",
        "定位": "中文生态友好，国内访问体验好",
        "适配硬件": "与 HF 类似；建议 16GB 内存起，GPU 显存越大越稳定",
        "常见模型": "Qwen / DeepSeek / 中文垂类模型",
        "备注": "国内下载速度和可用性通常更好。",
    },
    {
        "source": "LM Studio",
        "定位": "GUI 本地推理，零代码体验",
        "适配硬件": "建议 16GB 内存；7B 量化模型建议 6GB+ 显存",
        "常见模型": "GGUF 量化模型（Llama/Qwen/Mistral 等）",
        "备注": "适合非开发者快速试模型与调参数。",
    },
]

HF_MODEL_QUERIES: List[str] = [
    "Qwen Instruct",
    "Llama Instruct",
    "DeepSeek R1 Distill",
    "Mistral Instruct",
    "Gemma Instruct",
]


def run_cmd(command: List[str]) -> Tuple[int, str]:
    try:
        kwargs: Dict[str, Any] = {
            "capture_output": True,
            "text": True,
            "check": False,
        }
        if sys.platform.startswith("win"):
            startupinfo = subprocess.STARTUPINFO()
            startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            kwargs["startupinfo"] = startupinfo
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)

        proc = subprocess.run(command, **kwargs)
        output = (proc.stdout or "") + (proc.stderr or "")
        return proc.returncode, output.strip()
    except Exception:
        return 1, ""


def get_memory_gb() -> float:
    if sys.platform.startswith("win"):
        code, out = run_cmd(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                "[math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory/1GB,2)",
            ]
        )
        if code == 0:
            try:
                return float(out.splitlines()[-1].strip())
            except Exception:
                pass

    try:
        pages = os.sysconf("SC_PHYS_PAGES")
        page_size = os.sysconf("SC_PAGE_SIZE")
        return round((pages * page_size) / (1024**3), 2)
    except Exception:
        return 0.0


def get_cpu_name() -> str:
    if sys.platform.startswith("win"):
        code, out = run_cmd(["powershell", "-NoProfile", "-Command", "(Get-CimInstance Win32_Processor).Name"])
        if code == 0 and out:
            line = out.splitlines()[0].strip()
            if line:
                return line
    cpu = platform.processor().strip()
    return cpu or "Unknown CPU"


def parse_nvidia_smi() -> List[GPUInfo]:
    if shutil.which("nvidia-smi") is None:
        return []
    code, out = run_cmd(
        [
            "nvidia-smi",
            "--query-gpu=name,memory.total",
            "--format=csv,noheader,nounits",
        ]
    )
    if code != 0 or not out:
        return []
    gpus: List[GPUInfo] = []
    for line in out.splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) != 2:
            continue
        name, mem_mb = parts
        try:
            vram_gb = round(float(mem_mb) / 1024.0, 2)
        except ValueError:
            continue
        gpus.append(GPUInfo(name=name, vram_gb=vram_gb))
    return gpus


def get_hardware_info() -> HardwareInfo:
    return HardwareInfo(
        os_name=f"{platform.system()} {platform.release()}",
        cpu_name=get_cpu_name(),
        cpu_cores_logical=os.cpu_count() or 0,
        memory_gb=get_memory_gb(),
        gpus=parse_nvidia_smi(),
    )


def assess_tier(hw: HardwareInfo, tier: ModelTier) -> Dict[str, str]:
    max_vram = max((g.vram_gb for g in hw.gpus), default=0.0)
    total_ram = hw.memory_gb

    gpu_ok = max_vram >= tier.min_vram_q4_gb
    gpu_good = max_vram >= tier.rec_vram_q4_gb
    cpu_ok = total_ram >= tier.min_ram_cpu_gb
    cpu_good = total_ram >= tier.rec_ram_cpu_gb

    if gpu_ok or cpu_ok:
        if gpu_good or cpu_good:
            result = "推荐可用"
        else:
            result = "可运行（需调优）"
    else:
        result = "不建议"

    reason_parts = []
    reason_parts.append(f"显存: {max_vram:.1f}GB (最低 {tier.min_vram_q4_gb}GB, 推荐 {tier.rec_vram_q4_gb}GB)")
    reason_parts.append(f"内存: {total_ram:.1f}GB (最低 {tier.min_ram_cpu_gb}GB, 推荐 {tier.rec_ram_cpu_gb}GB)")
    reason = "；".join(reason_parts)

    return {
        "档位": f"{tier.label}（约 {int(tier.params_b)}B）",
        "结论": result,
        "原因": reason,
        "典型模型": ", ".join(tier.typical_models),
        "备注": tier.notes,
    }


def recommend_sources(hw: HardwareInfo) -> List[str]:
    max_vram = max((g.vram_gb for g in hw.gpus), default=0.0)
    ram = hw.memory_gb
    recs = []
    if max_vram >= 10 and ram >= 32:
        recs.append("优先：Hugging Face + vLLM/llama.cpp（可探索 14B 及以上量化模型）")
    if max_vram >= 6 and ram >= 16:
        recs.append("优先：Ollama（7B/8B 量化模型上手最快）")
        recs.append("可选：LM Studio（图形界面调参方便）")
    if ram >= 16 and max_vram < 6:
        recs.append("优先：Ollama / LM Studio 的小模型量化版本（走 CPU 或低显存模式）")
    if ram < 16:
        recs.append("建议先升级内存到 16GB，再尝试 7B 本地模型。")
    recs.append("国内网络环境建议加上 ModelScope 作为模型下载来源。")
    return recs


def _extract_params_b(model_name: str) -> float:
    match = re.search(r"(\d+(?:\.\d+)?)\s*[bB](?!it)", model_name)
    if not match:
        return 0.0
    try:
        return float(match.group(1))
    except ValueError:
        return 0.0


def _tier_label_for_params(params_b: float) -> str:
    if params_b <= 4:
        return "小型模型"
    if params_b <= 9:
        return "中小模型"
    if params_b <= 20:
        return "中型模型"
    if params_b <= 40:
        return "大型模型"
    return "超大型模型"


def fetch_latest_open_models(limit_per_query: int = 8, timeout_sec: int = 6) -> Dict[str, Any]:
    tier_models: Dict[str, List[str]] = {tier.label: [] for tier in MODEL_TIERS}
    seen = set()
    headers = {"User-Agent": "llm-hardware-checker/1.0"}
    query_success = 0
    query_errors: List[str] = []

    for query in HF_MODEL_QUERIES:
        try:
            url = (
                "https://huggingface.co/api/models"
                f"?search={quote_plus(query)}&sort=downloads&direction=-1&limit={limit_per_query}"
            )
            req = Request(url, headers=headers)
            with urlopen(req, timeout=timeout_sec) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
            if not isinstance(payload, list):
                query_errors.append(f"{query}: 返回格式异常")
                continue

            query_success += 1
            for item in payload:
                model_id = str(item.get("modelId", "")).strip()
                if not model_id or model_id in seen:
                    continue
                seen.add(model_id)
                params_b = _extract_params_b(model_id)
                if params_b <= 0:
                    continue
                label = _tier_label_for_params(params_b)
                arr = tier_models.get(label, [])
                if len(arr) < 6:
                    arr.append(model_id)
                    tier_models[label] = arr
        except Exception as exc:
            query_errors.append(f"{query}: {exc}")

    fetched_count = sum(len(v) for v in tier_models.values())
    if fetched_count > 0:
        status = "ok" if not query_errors else "partial"
        message = (
            f"联网模型信息已更新（{fetched_count} 个模型，"
            f"成功 {query_success}/{len(HF_MODEL_QUERIES)} 个查询）"
        )
    else:
        status = "error"
        short_error = query_errors[0] if query_errors else "未知错误"
        message = f"联网更新失败，已回退内置模型列表：{short_error}"

    return {
        "enabled": True,
        "source": "Hugging Face API",
        "fetched_at": datetime.now().isoformat(timespec="seconds"),
        "status": status,
        "message": message,
        "fetched_count": fetched_count,
        "query_success": query_success,
        "query_total": len(HF_MODEL_QUERIES),
        "query_errors": query_errors,
        "tier_models": tier_models,
    }


def print_hardware(hw: HardwareInfo) -> None:
    print("=== 本机硬件信息 ===")
    print(f"操作系统: {hw.os_name}")
    print(f"CPU: {hw.cpu_name}")
    print(f"逻辑核心数: {hw.cpu_cores_logical}")
    print(f"系统内存: {hw.memory_gb:.2f} GB")
    if hw.gpus:
        print("GPU:")
        for idx, gpu in enumerate(hw.gpus, start=1):
            print(f"  {idx}. {gpu.name} | 显存 {gpu.vram_gb:.2f} GB")
    else:
        print("GPU: 未检测到可读取的 NVIDIA GPU（或未安装 nvidia-smi）")
    print()


def print_assessment(hw: HardwareInfo) -> List[Dict[str, str]]:
    print("=== 可运行性评估（基于量化推理经验值）===")
    results: List[Dict[str, str]] = []
    for tier in MODEL_TIERS:
        r = assess_tier(hw, tier)
        results.append(r)
        print(f"- {r['档位']}: {r['结论']}")
        print(f"  原因: {r['原因']}")
        print(f"  典型模型: {r['典型模型']}")
        print(f"  备注: {r['备注']}")
    print()
    return results


def print_source_recommendations(hw: HardwareInfo) -> None:
    print("=== 主流模型来源与硬件建议 ===")
    for row in MAINSTREAM_SOURCES:
        print(f"- 来源: {row['source']}")
        print(f"  定位: {row['定位']}")
        print(f"  适配硬件: {row['适配硬件']}")
        print(f"  常见模型: {row['常见模型']}")
        print(f"  备注: {row['备注']}")
    print()

    print("=== 根据你当前硬件的优先建议 ===")
    for rec in recommend_sources(hw):
        print(f"- {rec}")
    print()


def hardware_to_dict(hw: HardwareInfo) -> Dict[str, Any]:
    return {
        "os": hw.os_name,
        "cpu": hw.cpu_name,
        "cpu_cores_logical": hw.cpu_cores_logical,
        "memory_gb": hw.memory_gb,
        "gpus": [{"name": g.name, "vram_gb": g.vram_gb} for g in hw.gpus],
    }


def generate_report_data(use_online_models: bool = False) -> Dict[str, Any]:
    hw = get_hardware_info()
    online_sync: Dict[str, Any] = {
        "enabled": False,
        "source": "disabled",
        "fetched_at": datetime.now().isoformat(timespec="seconds"),
        "status": "disabled",
        "message": "未启用联网更新，使用内置模型列表。",
        "fetched_count": 0,
        "tier_models": {},
    }
    if use_online_models:
        online_sync = fetch_latest_open_models()

    tier_models = online_sync.get("tier_models", {})
    assessments: List[Dict[str, str]] = []
    for tier in MODEL_TIERS:
        row = assess_tier(hw, tier)
        dynamic_models = tier_models.get(tier.label, []) if isinstance(tier_models, dict) else []
        if dynamic_models:
            row["典型模型"] = ", ".join(dynamic_models)
        assessments.append(row)

    return {
        "hardware": hardware_to_dict(hw),
        "assessments": assessments,
        "mainstream_sources": MAINSTREAM_SOURCES,
        "source_recommendations_for_current_hardware": recommend_sources(hw),
        "online_model_sync": online_sync,
    }


def save_json_report(
    output_path: str, hw: HardwareInfo, assessments: List[Dict[str, str]]
) -> None:
    payload = {
        "hardware": hardware_to_dict(hw),
        "assessments": assessments,
        "mainstream_sources": MAINSTREAM_SOURCES,
        "source_recommendations_for_current_hardware": recommend_sources(hw),
    }
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="检测本机是否适合运行本地大模型，并输出硬件推荐。"
    )
    parser.add_argument(
        "--json",
        dest="json_path",
        default="",
        help="将报告输出为 JSON 文件，例如: report.json",
    )
    parser.add_argument(
        "--online",
        action="store_true",
        help="联网查询开源模型最新信息，并用于刷新典型模型列表。",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    hw = get_hardware_info()
    print_hardware(hw)
    online_sync: Dict[str, Any] = {
        "enabled": False,
        "status": "disabled",
        "message": "未启用联网更新，使用内置模型列表。",
        "tier_models": {},
    }
    if args.online:
        online_sync = fetch_latest_open_models()

    assessments: List[Dict[str, str]] = []
    for tier in MODEL_TIERS:
        row = assess_tier(hw, tier)
        dynamic_models = online_sync.get("tier_models", {}).get(tier.label, [])
        if dynamic_models:
            row["典型模型"] = ", ".join(dynamic_models)
        assessments.append(row)

    print("=== 可运行性评估（基于量化推理经验值）===")
    for r in assessments:
        print(f"- {r['档位']}: {r['结论']}")
        print(f"  原因: {r['原因']}")
        print(f"  典型模型: {r['典型模型']}")
        print(f"  备注: {r['备注']}")
    print()
    print(f"联网模型同步: {online_sync.get('message', '未知状态')}")
    print()

    print_source_recommendations(hw)
    if args.json_path:
        save_json_report(args.json_path, hw, assessments)
        print(f"JSON 报告已保存: {args.json_path}")


if __name__ == "__main__":
    main()
