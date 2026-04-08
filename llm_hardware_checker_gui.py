#!/usr/bin/env python3
"""
本地大模型硬件检测工具 - 图形界面版
"""

from __future__ import annotations

import json
import threading
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Any, Dict, List

from llm_hardware_checker import fetch_latest_open_models, generate_report_data


class HardwareCheckerGUI:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("本地大模型硬件检测工具")
        self.root.geometry("1180x760")
        self.root.minsize(980, 620)
        self.light_bg = self.root.cget("bg")
        self.cache_path = Path(__file__).with_name(".llm_checker_cache.json")

        self.report_data: Dict[str, Any] = {}
        self.dark_mode = False
        self.refresh_in_progress = False
        self.online_update_var = tk.BooleanVar(value=False)
        self.refresh_button: ttk.Button
        self.export_button: ttk.Button
        self.clear_cache_button: ttk.Button
        self.online_test_button: ttk.Button
        self.theme_button: ttk.Button
        self.status_label: ttk.Label
        self.score_label: ttk.Label
        self.sync_label: ttk.Label
        self.sync_detail_label: ttk.Label
        self.progress: ttk.Progressbar
        self.hardware_text: tk.Text
        self.recommend_text: tk.Text
        self.container: ttk.Frame
        self.notebook: ttk.Notebook
        self.style = ttk.Style()
        self._build_style()
        self._build_layout()
        if not self._load_cached_report():
            self._render_initial_placeholder()
        self.root.after(100, self.refresh_data)

    def _build_style(self) -> None:
        if "clam" in self.style.theme_names():
            self.style.theme_use("clam")
        self.style.configure("App.TFrame")
        self.style.configure("App.TNotebook")
        self.style.configure("App.TNotebook.Tab")
        self.style.configure("App.TLabelframe")
        self.style.configure("App.TLabelframe.Label", font=("Microsoft YaHei UI", 10, "bold"))
        self.style.configure("StatusCard.TLabelframe")
        self.style.configure("StatusCard.TLabelframe.Label", font=("Microsoft YaHei UI", 10, "bold"))
        self.style.configure("Title.TLabel", font=("Microsoft YaHei UI", 16, "bold"))
        self.style.configure("SubTitle.TLabel", font=("Microsoft YaHei UI", 10))
        self.style.configure("Status.TLabel", font=("Microsoft YaHei UI", 10, "bold"))
        self.style.configure("Score.TLabel", font=("Microsoft YaHei UI", 11, "bold"))
        self.style.configure("Sync.TLabel", font=("Microsoft YaHei UI", 10))
        self.style.configure("SyncDetail.TLabel", font=("Microsoft YaHei UI", 9))

    def _build_layout(self) -> None:
        self.container = ttk.Frame(self.root, padding=12, style="App.TFrame")
        self.container.pack(fill=tk.BOTH, expand=True)

        header = ttk.Frame(self.container, style="App.TFrame")
        header.pack(fill=tk.X, pady=(0, 10))

        ttk.Label(header, text="本地大模型硬件检测与配置推荐", style="Title.TLabel").pack(side=tk.LEFT)
        ttk.Label(
            header,
            text="自动检测硬件，评估可运行模型档位，并给出主流来源推荐",
            style="SubTitle.TLabel",
        ).pack(side=tk.LEFT, padx=(14, 0), pady=(6, 0))

        actions = ttk.Frame(self.container, style="App.TFrame")
        actions.pack(fill=tk.X, pady=(0, 10))
        left_actions = ttk.Frame(actions, style="App.TFrame")
        left_actions.pack(side=tk.LEFT, fill=tk.X, expand=True)
        right_status = ttk.LabelFrame(
            actions,
            text="状态面板",
            style="StatusCard.TLabelframe",
            padding=(10, 6),
        )
        right_status.pack(side=tk.RIGHT, padx=(10, 0))

        self.refresh_button = ttk.Button(left_actions, text="刷新检测", command=self.refresh_data)
        self.refresh_button.pack(side=tk.LEFT)
        self.export_button = ttk.Button(left_actions, text="导出 JSON 报告", command=self.export_json)
        self.export_button.pack(side=tk.LEFT, padx=8)
        self.clear_cache_button = ttk.Button(left_actions, text="清除缓存", command=self.clear_cache)
        self.clear_cache_button.pack(side=tk.LEFT)
        self.online_update_check = ttk.Checkbutton(
            left_actions,
            text="联网更新\n模型信息",
            variable=self.online_update_var,
        )
        self.online_update_check.pack(side=tk.LEFT, padx=(4, 0))
        self.online_test_button = ttk.Button(left_actions, text="联网测试", command=self.test_online_connection)
        self.online_test_button.pack(side=tk.LEFT, padx=(6, 0))
        self.theme_button = ttk.Button(left_actions, text="切换深色", command=self.toggle_theme)
        self.theme_button.pack(side=tk.LEFT, padx=8)
        ttk.Button(left_actions, text="退出", command=self.root.destroy).pack(side=tk.LEFT, padx=(8, 0))

        self.score_label = ttk.Label(right_status, text="硬件评分: --/100", style="Score.TLabel")
        self.score_label.pack(anchor=tk.E)
        self.sync_label = ttk.Label(
            right_status,
            text="联网状态:\n未刷新",
            style="Sync.TLabel",
            justify=tk.LEFT,
            anchor=tk.W,
        )
        self.sync_label.pack(anchor=tk.E, pady=(2, 0))
        self.sync_detail_label = ttk.Label(
            right_status,
            text="详情: 尚未执行联网查询",
            style="SyncDetail.TLabel",
            justify=tk.LEFT,
            anchor=tk.W,
            wraplength=280,
        )
        self.sync_detail_label.pack(anchor=tk.E, pady=(2, 0))

        self.status_label = ttk.Label(right_status, text="就绪", style="Status.TLabel")
        self.status_label.pack(anchor=tk.E, pady=(2, 0))
        self.progress = ttk.Progressbar(right_status, mode="indeterminate", length=180)
        self.progress.pack(anchor=tk.E, pady=(4, 0))

        hardware_group = ttk.LabelFrame(self.container, text="本机硬件信息", style="App.TLabelframe")
        hardware_group.pack(fill=tk.X, pady=(0, 10))

        self.hardware_text = tk.Text(
            hardware_group,
            height=6,
            wrap=tk.WORD,
            font=("Consolas", 10),
            bg="#fafafa",
            relief=tk.FLAT,
        )
        self.hardware_text.pack(fill=tk.X, padx=8, pady=8)
        self.hardware_text.configure(state=tk.DISABLED)

        self.notebook = ttk.Notebook(self.container, style="App.TNotebook")
        self.notebook.pack(fill=tk.BOTH, expand=True)

        assess_tab = ttk.Frame(self.notebook, padding=8, style="App.TFrame")
        source_tab = ttk.Frame(self.notebook, padding=8, style="App.TFrame")
        rec_tab = ttk.Frame(self.notebook, padding=8, style="App.TFrame")
        self.notebook.add(assess_tab, text="可运行性评估")
        self.notebook.add(source_tab, text="主流模型来源")
        self.notebook.add(rec_tab, text="当前硬件建议")

        self.assess_tree = ttk.Treeview(
            assess_tab,
            columns=("tier", "result", "reason", "models"),
            show="headings",
            height=13,
        )
        self.assess_tree.heading("tier", text="模型档位")
        self.assess_tree.heading("result", text="结论")
        self.assess_tree.heading("reason", text="原因")
        self.assess_tree.heading("models", text="典型模型")
        self.assess_tree.column("tier", width=160, anchor=tk.W)
        self.assess_tree.column("result", width=120, anchor=tk.CENTER)
        self.assess_tree.column("reason", width=420, anchor=tk.W)
        self.assess_tree.column("models", width=360, anchor=tk.W)
        self.assess_tree.tag_configure("ok", background="#e8f7e8")
        self.assess_tree.tag_configure("warn", background="#fff7e0")
        self.assess_tree.tag_configure("bad", background="#fdeaea")
        self._pack_tree_with_scrollbar(assess_tab, self.assess_tree)

        self.source_tree = ttk.Treeview(
            source_tab,
            columns=("source", "position", "hardware", "models"),
            show="headings",
            height=13,
        )
        self.source_tree.heading("source", text="来源")
        self.source_tree.heading("position", text="定位")
        self.source_tree.heading("hardware", text="硬件建议")
        self.source_tree.heading("models", text="常见模型")
        self.source_tree.column("source", width=120, anchor=tk.CENTER)
        self.source_tree.column("position", width=240, anchor=tk.W)
        self.source_tree.column("hardware", width=360, anchor=tk.W)
        self.source_tree.column("models", width=340, anchor=tk.W)
        self._pack_tree_with_scrollbar(source_tab, self.source_tree)

        self.recommend_text = tk.Text(
            rec_tab,
            wrap=tk.WORD,
            font=("Microsoft YaHei UI", 10),
            bg="#fafafa",
            relief=tk.FLAT,
        )
        self.recommend_text.pack(fill=tk.BOTH, expand=True)
        self.recommend_text.configure(state=tk.DISABLED)

        footer = ttk.Label(
            self.container,
            text="提示：评估基于常见量化推理经验值，实际结果受框架、上下文长度与并发影响。",
            style="SubTitle.TLabel",
        )
        footer.pack(anchor=tk.W, pady=(8, 0))
        self._apply_theme()

    @staticmethod
    def _pack_tree_with_scrollbar(parent: ttk.Frame, tree: ttk.Treeview) -> None:
        ybar = ttk.Scrollbar(parent, orient=tk.VERTICAL, command=tree.yview)
        xbar = ttk.Scrollbar(parent, orient=tk.HORIZONTAL, command=tree.xview)
        tree.configure(yscrollcommand=ybar.set, xscrollcommand=xbar.set)
        ybar.pack(side=tk.RIGHT, fill=tk.Y)
        xbar.pack(side=tk.BOTTOM, fill=tk.X)
        tree.pack(fill=tk.BOTH, expand=True)

    def _set_text(self, widget: tk.Text, content: str) -> None:
        widget.configure(state=tk.NORMAL)
        widget.delete("1.0", tk.END)
        widget.insert(tk.END, content)
        widget.configure(state=tk.DISABLED)

    def _clear_tree(self, tree: ttk.Treeview) -> None:
        for item in tree.get_children():
            tree.delete(item)

    def _render_hardware(self, hardware: Dict[str, Any]) -> None:
        gpu_lines: List[str] = []
        gpus = hardware.get("gpus", [])
        if gpus:
            for idx, gpu in enumerate(gpus, start=1):
                gpu_lines.append(f"  {idx}. {gpu['name']} | 显存 {gpu['vram_gb']:.2f} GB")
        else:
            gpu_lines.append("  未检测到可读取的 NVIDIA GPU（或未安装 nvidia-smi）")

        content = "\n".join(
            [
                f"操作系统: {hardware.get('os', '-')}",
                f"CPU: {hardware.get('cpu', '-')}",
                f"逻辑核心数: {hardware.get('cpu_cores_logical', '-')}",
                f"系统内存: {hardware.get('memory_gb', 0):.2f} GB",
                "GPU:",
                *gpu_lines,
            ]
        )
        self._set_text(self.hardware_text, content)

    def _render_assessment(self, assessments: List[Dict[str, str]]) -> None:
        self._clear_tree(self.assess_tree)
        for row in assessments:
            result = row.get("结论", "")
            tag = "bad"
            if result == "推荐可用":
                tag = "ok"
            elif result == "可运行（需调优）":
                tag = "warn"
            self.assess_tree.insert(
                "",
                tk.END,
                values=(row.get("档位", ""), row.get("结论", ""), row.get("原因", ""), row.get("典型模型", "")),
                tags=(tag,),
            )

    def _render_sources(self, sources: List[Dict[str, str]]) -> None:
        self._clear_tree(self.source_tree)
        for row in sources:
            self.source_tree.insert(
                "",
                tk.END,
                values=(
                    row.get("source", ""),
                    row.get("定位", ""),
                    row.get("适配硬件", ""),
                    row.get("常见模型", ""),
                ),
            )

    def _render_recommendations(self, recommendations: List[str]) -> None:
        content = "\n".join([f"{idx}. {item}" for idx, item in enumerate(recommendations, start=1)])
        self._set_text(self.recommend_text, content)

    def _render_initial_placeholder(self) -> None:
        self._set_text(
            self.hardware_text,
            "界面已加载，正在准备硬件检测...\n"
            "你可以先查看页面结构，检测结果会自动刷新。",
        )
        self._set_text(self.recommend_text, "检测尚未完成，稍后自动填充建议。")
        self.score_label.configure(text="硬件评分: --/100")
        self.sync_label.configure(text="联网状态:\n未刷新")
        self.sync_detail_label.configure(text="详情: 尚未执行联网查询")

    @staticmethod
    def _calc_score(assessments: List[Dict[str, str]]) -> int:
        if not assessments:
            return 0
        score_map = {"推荐可用": 100, "可运行（需调优）": 65, "不建议": 25}
        total = 0
        for row in assessments:
            total += score_map.get(row.get("结论", ""), 20)
        return round(total / len(assessments))

    def refresh_data(self) -> None:
        if self.refresh_in_progress:
            return
        use_online = bool(self.online_update_var.get())
        self._set_busy(True, "检测中...")
        self.refresh_in_progress = True
        worker = threading.Thread(target=self._refresh_worker, args=(use_online,), daemon=True)
        worker.start()

    def _refresh_worker(self, use_online: bool) -> None:
        try:
            report = generate_report_data(use_online_models=use_online)
            self.root.after(0, lambda: self._apply_report(report))
        except Exception as exc:
            self.root.after(0, lambda: self._handle_refresh_error(exc))

    def _apply_report(self, report: Dict[str, Any]) -> None:
        self.report_data = report
        score = self._calc_score(self.report_data.get("assessments", []))
        self.score_label.configure(text=f"硬件评分: {score}/100")
        self._update_sync_label(self.report_data.get("online_model_sync", {}))
        self._render_hardware(self.report_data.get("hardware", {}))
        self._render_assessment(self.report_data.get("assessments", []))
        self._render_sources(self.report_data.get("mainstream_sources", []))
        self._render_recommendations(self.report_data.get("source_recommendations_for_current_hardware", []))
        self._save_cached_report(self.report_data)
        self.refresh_in_progress = False
        self._set_busy(False, "检测完成")

    def _handle_refresh_error(self, exc: Exception) -> None:
        self.refresh_in_progress = False
        self._set_busy(False, "检测失败")
        messagebox.showerror("检测失败", f"硬件检测失败，请检查环境后重试。\n错误信息：{exc}")

    def test_online_connection(self) -> None:
        if self.refresh_in_progress:
            return
        self._set_busy(True, "联网测试中...")
        worker = threading.Thread(target=self._online_test_worker, daemon=True)
        worker.start()

    def _online_test_worker(self) -> None:
        try:
            sync = fetch_latest_open_models(limit_per_query=4, timeout_sec=5)
            self.root.after(0, lambda: self._apply_online_test_result(sync))
        except Exception as exc:
            self.root.after(0, lambda: self._apply_online_test_result({"status": "error", "message": str(exc)}))

    def _apply_online_test_result(self, sync: Dict[str, Any]) -> None:
        self._update_sync_label(sync)
        status = str(sync.get("status", "error"))
        if status in {"ok", "partial"}:
            self._set_busy(False, "联网测试完成")
        else:
            self._set_busy(False, "联网测试失败")

    @staticmethod
    def _is_valid_report(report: Dict[str, Any]) -> bool:
        required_keys = {
            "hardware",
            "assessments",
            "mainstream_sources",
            "source_recommendations_for_current_hardware",
        }
        return required_keys.issubset(report.keys())

    def _load_cached_report(self) -> bool:
        try:
            if not self.cache_path.exists():
                return False
            with open(self.cache_path, "r", encoding="utf-8") as f:
                cached_payload = json.load(f)
            report: Dict[str, Any]
            cache_time: str = ""
            # 兼容旧缓存格式（直接是 report）与新格式（含 meta）
            if isinstance(cached_payload, dict) and "report" in cached_payload:
                report = cached_payload.get("report", {})
                cache_time = str(cached_payload.get("saved_at", ""))
            else:
                report = cached_payload
            if not isinstance(report, dict) or not self._is_valid_report(report):
                return False
            self.report_data = report
            score = self._calc_score(self.report_data.get("assessments", []))
            self.score_label.configure(text=f"硬件评分: {score}/100")
            self._update_sync_label(self.report_data.get("online_model_sync", {}))
            self._render_hardware(self.report_data.get("hardware", {}))
            self._render_assessment(self.report_data.get("assessments", []))
            self._render_sources(self.report_data.get("mainstream_sources", []))
            self._render_recommendations(self.report_data.get("source_recommendations_for_current_hardware", []))
            if cache_time:
                self._set_busy(False, f"已加载缓存（{self._format_cache_time(cache_time)}），后台刷新中...")
            else:
                self._set_busy(False, "已加载缓存，后台刷新中...")
            return True
        except Exception:
            return False

    def _save_cached_report(self, report: Dict[str, Any]) -> None:
        try:
            cached_payload = {
                "saved_at": datetime.now().isoformat(timespec="seconds"),
                "report": report,
            }
            with open(self.cache_path, "w", encoding="utf-8") as f:
                json.dump(cached_payload, f, ensure_ascii=False, indent=2)
        except Exception:
            # 缓存失败不影响主流程
            return

    @staticmethod
    def _format_cache_time(saved_at: str) -> str:
        try:
            ts = datetime.fromisoformat(saved_at)
            now = datetime.now()
            diff = now - ts
            if diff.days >= 1:
                return f"{diff.days}天前"
            minutes = int(diff.total_seconds() // 60)
            if minutes < 1:
                return "刚刚"
            if minutes < 60:
                return f"{minutes}分钟前"
            hours = minutes // 60
            return f"{hours}小时前"
        except Exception:
            return "未知时间"

    def _update_sync_label(self, sync: Dict[str, Any]) -> None:
        if not isinstance(sync, dict):
            self.sync_label.configure(text="联网状态:\n未知")
            self.sync_detail_label.configure(text="详情: 返回数据格式异常")
            return
        status = str(sync.get("status", "unknown"))
        fetched_count = int(sync.get("fetched_count", 0) or 0)
        fetched_at = str(sync.get("fetched_at", ""))
        raw_message = str(sync.get("message", "")).strip()
        time_desc = self._format_cache_time(fetched_at) if fetched_at else "未知时间"
        if status == "disabled":
            self.sync_label.configure(text="联网状态:\n已关闭")
            self.sync_detail_label.configure(text="详情: 未启用联网更新，使用内置模型列表")
        elif status == "ok":
            self.sync_label.configure(text=f"联网状态:\n成功 {fetched_count} 个（{time_desc}）")
            self.sync_detail_label.configure(text=f"详情: {raw_message or '已从 Hugging Face 获取最新模型'}")
        elif status == "partial":
            self.sync_label.configure(text=f"联网状态:\n部分成功 {fetched_count} 个（{time_desc}）")
            self.sync_detail_label.configure(text=f"详情: {raw_message or '部分查询成功，已使用可用结果'}")
        else:
            self.sync_label.configure(text=f"联网状态:\n失败（{time_desc}）")
            self.sync_detail_label.configure(text=f"详情: {raw_message or '网络请求超时或被拦截'}")

    def _set_busy(self, busy: bool, message: str) -> None:
        self.status_label.configure(text=message)
        if busy:
            self.refresh_button.configure(state=tk.DISABLED)
            self.export_button.configure(state=tk.DISABLED)
            self.clear_cache_button.configure(state=tk.DISABLED)
            self.online_update_check.configure(state=tk.DISABLED)
            self.online_test_button.configure(state=tk.DISABLED)
            self.progress.start(12)
        else:
            self.progress.stop()
            self.refresh_button.configure(state=tk.NORMAL)
            self.export_button.configure(state=tk.NORMAL)
            self.clear_cache_button.configure(state=tk.NORMAL)
            self.online_update_check.configure(state=tk.NORMAL)
            self.online_test_button.configure(state=tk.NORMAL)

    def clear_cache(self) -> None:
        try:
            if self.cache_path.exists():
                self.cache_path.unlink()
                self._set_busy(False, "缓存已清除")
                messagebox.showinfo("清除成功", "本地缓存已删除。下次启动将直接走实时检测。")
            else:
                self._set_busy(False, "无缓存可清除")
                messagebox.showinfo("提示", "当前没有可清除的缓存文件。")
        except Exception as exc:
            messagebox.showerror("清除失败", f"缓存删除失败。\n错误信息：{exc}")

    def toggle_theme(self) -> None:
        self.dark_mode = not self.dark_mode
        self.theme_button.configure(text="切换浅色" if self.dark_mode else "切换深色")
        self._apply_theme()

    def _apply_theme(self) -> None:
        if self.dark_mode:
            bg = "#1f2329"
            panel_bg = "#252b33"
            text_bg = "#2a2f36"
            fg = "#e6edf3"
            sub_fg = "#9da7b3"
            self.root.configure(bg=bg)
            self.style.configure("App.TFrame", background=bg)
            self.style.configure("App.TLabelframe", background=bg, bordercolor="#4b5563")
            self.style.configure("App.TLabelframe.Label", background=bg, foreground=fg)
            self.style.configure("StatusCard.TLabelframe", background=bg, bordercolor="#4b5563")
            self.style.configure("StatusCard.TLabelframe.Label", background=bg, foreground="#c8d6e5")
            self.style.configure("App.TNotebook", background=bg, borderwidth=0)
            self.style.configure("App.TNotebook.Tab", background=panel_bg, foreground=fg, padding=(10, 6))
            self.style.map(
                "App.TNotebook.Tab",
                background=[("selected", "#3a414c")],
                foreground=[("selected", "#ffffff")],
            )
            self.style.configure(
                "Treeview",
                background=panel_bg,
                fieldbackground=panel_bg,
                foreground=fg,
                bordercolor="#4b5563",
            )
            self.style.configure("Treeview.Heading", background="#3a414c", foreground="#ffffff")
            self.style.map("Treeview.Heading", background=[("active", "#46505e")])
            self.style.configure("Title.TLabel", background=bg, foreground=fg)
            self.style.configure("SubTitle.TLabel", background=bg, foreground=sub_fg)
            self.style.configure("Status.TLabel", background=bg, foreground="#86d17a")
            self.style.configure("Score.TLabel", background=bg, foreground="#f2cc60")
            self.style.configure("Sync.TLabel", background=bg, foreground="#8fb3ff")
            self.style.configure("SyncDetail.TLabel", background=bg, foreground="#9da7b3")
            self.hardware_text.configure(bg=text_bg, fg=fg, insertbackground=fg)
            self.recommend_text.configure(bg=text_bg, fg=fg, insertbackground=fg)
            self.assess_tree.tag_configure("ok", background="#1e3a1f", foreground="#ccffcc")
            self.assess_tree.tag_configure("warn", background="#3a3218", foreground="#fff3bf")
            self.assess_tree.tag_configure("bad", background="#3b1f1f", foreground="#ffd6d6")
        else:
            bg = self.light_bg
            panel_bg = "#ffffff"
            self.root.configure(bg=bg)
            self.style.configure("App.TFrame", background=bg)
            self.style.configure("App.TLabelframe", background=bg, bordercolor="#c9c9c9")
            self.style.configure("App.TLabelframe.Label", background=bg, foreground="#000000")
            self.style.configure("StatusCard.TLabelframe", background=bg, bordercolor="#c9c9c9")
            self.style.configure("StatusCard.TLabelframe.Label", background=bg, foreground="#333333")
            self.style.configure("App.TNotebook", background=bg, borderwidth=0)
            self.style.configure("App.TNotebook.Tab", background="#f2f2f2", foreground="#000000", padding=(10, 6))
            self.style.map(
                "App.TNotebook.Tab",
                background=[("selected", "#ffffff")],
                foreground=[("selected", "#000000")],
            )
            self.style.configure(
                "Treeview",
                background=panel_bg,
                fieldbackground=panel_bg,
                foreground="#000000",
                bordercolor="#c9c9c9",
            )
            self.style.configure("Treeview.Heading", background="#f2f2f2", foreground="#000000")
            self.style.map("Treeview.Heading", background=[("active", "#e8e8e8")])
            self.style.configure("Title.TLabel", background=bg, foreground="#000000")
            self.style.configure("SubTitle.TLabel", background=bg, foreground="#333333")
            self.style.configure("Status.TLabel", background=bg, foreground="#146c2e")
            self.style.configure("Score.TLabel", background=bg, foreground="#8a5b00")
            self.style.configure("Sync.TLabel", background=bg, foreground="#2456a5")
            self.style.configure("SyncDetail.TLabel", background=bg, foreground="#555555")
            self.hardware_text.configure(bg="#fafafa", fg="#000000", insertbackground="#000000")
            self.recommend_text.configure(bg="#fafafa", fg="#000000", insertbackground="#000000")
            self.assess_tree.tag_configure("ok", background="#e8f7e8", foreground="#000000")
            self.assess_tree.tag_configure("warn", background="#fff7e0", foreground="#000000")
            self.assess_tree.tag_configure("bad", background="#fdeaea", foreground="#000000")

    def export_json(self) -> None:
        if not self.report_data:
            messagebox.showwarning("暂无数据", "当前没有可导出的报告数据，请先点击“刷新检测”。")
            return

        path = filedialog.asksaveasfilename(
            title="导出 JSON 报告",
            defaultextension=".json",
            filetypes=[("JSON 文件", "*.json"), ("所有文件", "*.*")],
            initialfile="report.json",
        )
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(self.report_data, f, ensure_ascii=False, indent=2)
            messagebox.showinfo("导出成功", f"报告已导出：\n{path}")
        except Exception as exc:
            messagebox.showerror("导出失败", f"无法写入文件。\n错误信息：{exc}")


def main() -> None:
    root = tk.Tk()
    app = HardwareCheckerGUI(root)
    root.mainloop()
    _ = app


if __name__ == "__main__":
    main()
