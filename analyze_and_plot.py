#!/usr/bin/env python3
"""
Анализ результатов симуляции и генерация графиков для отчёта по ЛР2 (вариант 62: CAN vs Ping-Pong).
"""

import json
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "font.size": 10,
    "axes.titlesize": 11.5,
    "axes.titleweight": "bold",
    "axes.labelsize": 10,
    "axes.grid": True,
    "grid.alpha": 0.28,
    "grid.linestyle": "--",
    "figure.facecolor": "white",
    "axes.facecolor": "#FAFBFD",
})

C_CAN = "#1D4ED8"     # Насыщенный синий — CAN
C_PP = "#DC2626"      # Насыщенный красный — Ping-Pong
C_CAN_L = "#93C5FD"
C_PP_L = "#FCA5A5"

BASE_DIR = Path(__file__).resolve().parent
RES_PATH = BASE_DIR / "results" / "simulation_results.json"
CHARTS_DIR = BASE_DIR / "charts"
CHARTS_DIR.mkdir(exist_ok=True)


def main():
    data = json.loads(RES_PATH.read_text(encoding="utf-8"))

    # -------------------------------------------------------------------------
    # Рисунок 1: Эксперимент 1 (Стабильная сеть) — 4 метрики
    # -------------------------------------------------------------------------
    fig, axes = plt.subplots(2, 2, figsize=(11.5, 8.2), dpi=220)
    e1_can = data["exp1_stable"]["CAN"]
    e1_pp = data["exp1_stable"]["Ping-Pong"]

    # 1a: Распределение Hop Count
    ax = axes[0, 0]
    all_hops = [
        h for h in sorted(
            set(int(k) for k in e1_can["hop_distribution"]) | set(int(k) for k in e1_pp["hop_distribution"])
        )
        if h <= 14
    ]
    can_tot = sum(e1_can["hop_distribution"].values())
    pp_tot = sum(e1_pp["hop_distribution"].values())
    can_p = [100.0 * e1_can["hop_distribution"].get(str(h), 0) / can_tot for h in all_hops]
    pp_p = [100.0 * e1_pp["hop_distribution"].get(str(h), 0) / pp_tot for h in all_hops]
    x = np.arange(len(all_hops))
    w = 0.38
    ax.bar(x - w / 2, can_p, width=w, color=C_CAN, label=f"CAN (ср. {e1_can['hop_count']['mean']:.2f})")
    ax.bar(x + w / 2, pp_p, width=w, color=C_PP, label=f"Ping-Pong (ср. {e1_pp['hop_count']['mean']:.2f})")
    ax.set_xticks(x)
    ax.set_xticklabels([str(h) for h in all_hops])
    ax.set_xlabel("Количество хопов (пересылок)")
    ax.set_ylabel("Доля запросов, %")
    ax.set_title("Распределение количества хопов (Hop Count)")
    ax.legend(frameon=True)

    # 1b: Boxplot Lookup Latency
    ax = axes[0, 1]
    bp = ax.boxplot(
        [e1_can["samples"]["latency_ms"], e1_pp["samples"]["latency_ms"]],
        tick_labels=["CAN (d=4)", "Ping-Pong (TTL=5)"],
        patch_artist=True,
        showfliers=False,
        medianprops={"color": "#111827", "linewidth": 2},
    )
    for patch, col in zip(bp["boxes"], [C_CAN_L, C_PP_L]):
        patch.set_facecolor(col)
        patch.set_edgecolor("#1F2937")
    ax.set_ylabel("Задержка поиска, мс")
    ax.set_title("Задержка поиска (Lookup Latency)")
    ax.text(
        1, e1_can["lookup_latency_ms"]["mean"],
        f" ср: {e1_can['lookup_latency_ms']['mean']:.1f} мс",
        va="bottom", ha="center", fontsize=9, fontweight="bold", color=C_CAN,
    )
    ax.text(
        2, e1_pp["lookup_latency_ms"]["mean"],
        f" ср: {e1_pp['lookup_latency_ms']['mean']:.1f} мс",
        va="bottom", ha="center", fontsize=9, fontweight="bold", color=C_PP,
    )

    # 1c: Boxplot State Size
    ax = axes[1, 0]
    bp = ax.boxplot(
        [e1_can["samples"]["state_size"], e1_pp["samples"]["state_size"]],
        tick_labels=["CAN (d=4)", "Ping-Pong (k=6)"],
        patch_artist=True,
        showfliers=False,
        medianprops={"color": "#111827", "linewidth": 2},
    )
    for patch, col in zip(bp["boxes"], [C_CAN_L, C_PP_L]):
        patch.set_facecolor(col)
        patch.set_edgecolor("#1F2937")
    ax.set_ylabel("Записей в таблице маршрутизации на узел")
    ax.set_title("Размер таблицы маршрутизации (State Size)")
    ax.axhline(8.0, color=C_CAN, linestyle=":", alpha=0.7, label="Теория CAN (2d = 8)")
    ax.legend(frameon=True, fontsize=8.5)

    # 1d: Messages per Lookup (лог-шкала)
    ax = axes[1, 1]
    vals = [e1_can["messages_per_lookup"]["mean"], e1_pp["messages_per_lookup"]["mean"]]
    bars = ax.bar(["CAN (d=4)", "Ping-Pong (TTL=5)"], vals, color=[C_CAN, C_PP], width=0.5)
    ax.set_yscale("log")
    ax.set_ylabel("Сообщений на 1 поиск (лог. шкала)")
    ax.set_title("Трафик на поиск (Messages per Lookup)")
    for b, v in zip(bars, vals):
        ax.text(b.get_x() + b.get_width() / 2, v * 1.25, f"{v:.1f}", ha="center", va="bottom", fontweight="bold")
    ax.set_ylim(1, max(vals) * 4.0)

    fig.suptitle("Эксперимент 1: Стабильная сеть (N = 1200 узлов, 15 400 запросов)", fontsize=13, fontweight="bold")
    fig.tight_layout(rect=[0, 0, 1, 0.96])
    fig.savefig(CHARTS_DIR / "fig1_exp1_stable_overview.png")
    plt.close(fig)

    # -------------------------------------------------------------------------
    # Рисунок 2: Сводное сравнение по 3 экспериментам (6 метрик)
    # -------------------------------------------------------------------------
    exps = ["exp1_stable", "exp2_churn", "exp3_mass_failure"]
    exp_labels = ["Эксп. 1\nСтабильная", "Эксп. 2\nChurn 7%", "Эксп. 3\nМасс. отказ 7%"]
    x = np.arange(len(exps))
    w = 0.35

    fig, axes = plt.subplots(2, 3, figsize=(13.0, 8.0), dpi=220)

    # 2.1 Hop Count
    ax = axes[0, 0]
    c_m = [data[e]["CAN"]["hop_count"]["mean"] for e in exps]
    c_s = [data[e]["CAN"]["hop_count"]["std"] for e in exps]
    p_m = [data[e]["Ping-Pong"]["hop_count"]["mean"] for e in exps]
    p_s = [data[e]["Ping-Pong"]["hop_count"]["std"] for e in exps]
    ax.bar(x - w / 2, c_m, w, yerr=c_s, capsize=3, color=C_CAN, label="CAN")
    ax.bar(x + w / 2, p_m, w, yerr=p_s, capsize=3, color=C_PP, label="Ping-Pong")
    ax.set_xticks(x); ax.set_xticklabels(exp_labels)
    ax.set_ylabel("Хопов"); ax.set_title("Среднее число хопов (±σ)")
    ax.legend(fontsize=8.5)

    # 2.2 Lookup Latency
    ax = axes[0, 1]
    c_m = [data[e]["CAN"]["lookup_latency_ms"]["mean"] for e in exps]
    p_m = [data[e]["Ping-Pong"]["lookup_latency_ms"]["mean"] for e in exps]
    b1 = ax.bar(x - w / 2, c_m, w, color=C_CAN, label="CAN")
    b2 = ax.bar(x + w / 2, p_m, w, color=C_PP, label="Ping-Pong")
    for bars in (b1, b2):
        for b in bars:
            h = b.get_height()
            ax.text(b.get_x() + b.get_width() / 2, h + 8, f"{h:.0f}", ha="center", va="bottom", fontsize=8)
    ax.set_xticks(x); ax.set_xticklabels(exp_labels)
    ax.set_ylabel("Задержка, мс"); ax.set_title("Средняя задержка поиска (Latency)")
    ax.set_ylim(0, max(c_m + p_m) * 1.18)

    # 2.3 Messages per Lookup (log)
    ax = axes[0, 2]
    c_m = [data[e]["CAN"]["messages_per_lookup"]["mean"] for e in exps]
    p_m = [data[e]["Ping-Pong"]["messages_per_lookup"]["mean"] for e in exps]
    b1 = ax.bar(x - w / 2, c_m, w, color=C_CAN, label="CAN")
    b2 = ax.bar(x + w / 2, p_m, w, color=C_PP, label="Ping-Pong")
    ax.set_yscale("log")
    for bars in (b1, b2):
        for b in bars:
            h = b.get_height()
            ax.text(b.get_x() + b.get_width() / 2, h * 1.2, f"{h:.1f}" if h < 50 else f"{h:.0f}", ha="center", va="bottom", fontsize=8)
    ax.set_xticks(x); ax.set_xticklabels(exp_labels)
    ax.set_ylabel("Сообщений (лог. шкала)"); ax.set_title("Трафик на поиск (Msgs/Lookup)")
    ax.set_ylim(1, max(p_m) * 5.0)

    # 2.4 Success Rate
    ax = axes[1, 0]
    c_m = [data[e]["CAN"]["success_rate_pct"] for e in exps]
    p_m = [data[e]["Ping-Pong"]["success_rate_pct"] for e in exps]
    b1 = ax.bar(x - w / 2, c_m, w, color=C_CAN, label="CAN")
    b2 = ax.bar(x + w / 2, p_m, w, color=C_PP, label="Ping-Pong")
    for bars in (b1, b2):
        for b in bars:
            h = b.get_height()
            ax.text(b.get_x() + b.get_width() / 2, h + 0.4, f"{h:.1f}%", ha="center", va="bottom", fontsize=8)
    ax.set_xticks(x); ax.set_xticklabels(exp_labels)
    ax.set_ylabel("Успешность, %"); ax.set_title("Доля успешных поисков (Success Rate)")
    ax.set_ylim(max(0, min(c_m + p_m) - 8), 103.5)

    # 2.5 Maintenance Overhead
    ax = axes[1, 1]
    c_m = [data[e]["CAN"]["maintenance_overhead_msgs_per_node_min"]["mean"] for e in exps]
    p_m = [data[e]["Ping-Pong"]["maintenance_overhead_msgs_per_node_min"]["mean"] for e in exps]
    b1 = ax.bar(x - w / 2, c_m, w, color=C_CAN, label="CAN")
    b2 = ax.bar(x + w / 2, p_m, w, color=C_PP, label="Ping-Pong")
    for bars in (b1, b2):
        for b in bars:
            h = b.get_height()
            ax.text(b.get_x() + b.get_width() / 2, h + 4, f"{h:.0f}", ha="center", va="bottom", fontsize=8)
    ax.set_xticks(x); ax.set_xticklabels(exp_labels)
    ax.set_ylabel("Служебных сообщ. / узел / мин"); ax.set_title("Стоимость поддержки (Maintenance)")
    ax.set_ylim(0, max(c_m + p_m) * 1.18)

    # 2.6 Recovery Time (Exp 2 & Exp 3)
    ax = axes[1, 2]
    exps_r = ["exp2_churn", "exp3_mass_failure"]
    xr = np.arange(len(exps_r))
    c_r = [data[e]["CAN"]["recovery_time_sec"] for e in exps_r]
    p_r = [data[e]["Ping-Pong"]["recovery_time_sec"] for e in exps_r]
    b1 = ax.bar(xr - w / 2, c_r, w, color=C_CAN, label="CAN")
    b2 = ax.bar(xr + w / 2, p_r, w, color=C_PP, label="Ping-Pong")
    for bars in (b1, b2):
        for b in bars:
            h = b.get_height()
            ax.text(b.get_x() + b.get_width() / 2, h + 1.5, f"{h:.0f} с", ha="center", va="bottom", fontsize=8.5, fontweight="bold")
    ax.set_xticks(xr); ax.set_xticklabels(["Эксп. 2\n(волна 7%)", "Эксп. 3\n(масс. отказ 7%)"])
    ax.set_ylabel("Время восстановления, с"); ax.set_title("Время восстановления (Recovery Time)")
    ax.set_ylim(0, max(c_r + p_r + [10]) * 1.25)

    fig.suptitle("Сравнение алгоритмов CAN и Ping-Pong по всем трём экспериментам", fontsize=13, fontweight="bold")
    fig.tight_layout(rect=[0, 0, 1, 0.96])
    fig.savefig(CHARTS_DIR / "fig2_metrics_comparison_3exp.png")
    plt.close(fig)

    # -------------------------------------------------------------------------
    # Рисунок 3 и 4: Временные ряды (Эксп. 2 и Эксп. 3)
    # -------------------------------------------------------------------------
    def plot_timeseries(exp_key: str, title: str, out_name: str, vline_t: float, vline_label: str):
        can_r = data[exp_key]["CAN"]
        pp_r = data[exp_key]["Ping-Pong"]
        t = can_r["time_buckets_sec"]

        fig, axes = plt.subplots(2, 2, figsize=(12.0, 8.0), dpi=220)
        panels = [
            ("success_rate_pct", "Доля успешных поисков, %", "Success Rate во времени"),
            ("lookup_latency_ms", "Средняя задержка, мс", "Lookup Latency во времени"),
            ("hop_count", "Среднее число хопов", "Hop Count во времени"),
            ("maint_per_node_min", "Служебных сообщ. / узел / мин", "Maintenance Overhead во времени"),
        ]
        for ax, (field, ylabel, ptitle) in zip(axes.flat, panels):
            ax.plot(t, can_r["series"][field], "-o", markersize=3.8, linewidth=2.0, color=C_CAN, label="CAN (d=4)")
            ax.plot(t, pp_r["series"][field], "-s", markersize=3.5, linewidth=2.0, color=C_PP, label="Ping-Pong (TTL=5)")
            ax.axvline(vline_t, color="#111827", linestyle="--", linewidth=1.3, alpha=0.75, label=vline_label)
            ax.set_xlabel("Время симуляции, с")
            ax.set_ylabel(ylabel)
            ax.set_title(ptitle)
            ax.legend(fontsize=8.2, frameon=True)
            if field == "success_rate_pct":
                all_sr = [v for v in (can_r["series"][field] + pp_r["series"][field]) if v is not None]
                ax.set_ylim(max(0, min(all_sr) - 6), 102)

        fig.suptitle(title, fontsize=13, fontweight="bold")
        fig.tight_layout(rect=[0, 0, 1, 0.96])
        fig.savefig(CHARTS_DIR / out_name)
        plt.close(fig)

    plot_timeseries(
        "exp2_churn",
        "Эксперимент 2: Динамика метрик в сети с непрерывным churn 7% и волной отказов (t = 240 с)",
        "fig3_exp2_churn_timeseries.png",
        240.0,
        "Волна отказов 7% (t=240 с)",
    )
    plot_timeseries(
        "exp3_mass_failure",
        "Эксперимент 3: Массовый отказ 7% узлов (84 узла) в середине моделирования (t = 300 с)",
        "fig4_exp3_mass_failure_timeseries.png",
        300.0,
        "Массовый отказ 7% (t=300 с)",
    )

    # -------------------------------------------------------------------------
    # Рисунок 5: Boxplot-распределения по всем 3 экспериментам
    # -------------------------------------------------------------------------
    fig, axes = plt.subplots(1, 3, figsize=(13.2, 4.7), dpi=220)
    labels6 = ["Э1\nCAN", "Э1\nPP", "Э2\nCAN", "Э2\nPP", "Э3\nCAN", "Э3\nPP"]
    colors6 = [C_CAN_L, C_PP_L] * 3

    for ax, sample_key, ylabel, title, use_log in [
        (axes[0], "hops", "Количество хопов", "Распределение Hop Count", False),
        (axes[1], "latency_ms", "Задержка, мс", "Распределение Lookup Latency", False),
        (axes[2], "messages", "Сообщений (лог. шкала)", "Распределение Messages/Lookup", True),
    ]:
        arrs = []
        for e in exps:
            arrs.append(data[e]["CAN"]["samples"][sample_key])
            arrs.append(data[e]["Ping-Pong"]["samples"][sample_key])
        bp = ax.boxplot(arrs, tick_labels=labels6, patch_artist=True, showfliers=False,
                        medianprops={"color": "#111827", "linewidth": 1.8})
        for patch, col in zip(bp["boxes"], colors6):
            patch.set_facecolor(col)
            patch.set_edgecolor("#1F2937")
        if use_log:
            ax.set_yscale("log")
        ax.set_ylabel(ylabel)
        ax.set_title(title)

    fig.suptitle("Сравнение распределений (boxplot) CAN vs Ping-Pong в экспериментах 1–3", fontsize=12.5, fontweight="bold")
    fig.tight_layout(rect=[0, 0, 1, 0.94])
    fig.savefig(CHARTS_DIR / "fig5_boxplots_all_experiments.png")
    plt.close(fig)

    print("Сгенерировано 5 графиков в", CHARTS_DIR)


if __name__ == "__main__":
    main()
