"""Generate poster-optimized high-DPI figures and QR code from verified metrics."""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
METRICS_PATH = ROOT / "artifacts" / "repro" / "main-hmmt2026-v2-20261214-verified" / "metrics.json"
ASSETS_DIR = Path(__file__).resolve().parent / "assets"
ASSETS_DIR.mkdir(parents=True, exist_ok=True)

# CUHK-SZ Poster Palette
PURPLE = "#7030A0"
PURPLE_DARK = "#4A1D6E"
PURPLE_LIGHT = "#F3EBF9"
GOLD = "#E6A40F"
GOLD_DARK = "#B86200"
GOLD_PALE = "#F3E8AA"
BLUE = "#2563EB"
ORANGE = "#EA580C"
GREEN = "#15803D"
TEAL = "#0F766E"
SLATE = "#1E293B"
MUTED = "#475569"
GRID = "#E2E8F0"

plt.rcParams.update({
    "font.family": "sans-serif",
    "font.sans-serif": ["Segoe UI", "Arial", "DejaVu Sans"],
    "axes.edgecolor": "#CBD5E1",
    "axes.linewidth": 1.1,
    "figure.facecolor": "white",
    "axes.facecolor": "white",
})


def load_metrics() -> dict:
    with open(METRICS_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def make_fig1_regimes() -> Path:
    """Saturation vs. Candidate Pool Diversity across all evaluated regimes."""
    labels = [
        "MATH-500\nL4–5 (think)",
        "AIMO 3 Ref\n(think)",
        "MATH-500\nL5 (none)",
        "HMMT26\n(none)",
        "HMMT26\n(low)",
        "HMMT26\n(high)",
    ]
    acc = [100.0, 100.0, 100.0, 15.0, 90.0, 95.0]
    div = [1.1, 0.0, 0.0, 90.0, 30.0, 30.0]

    x = np.arange(len(labels))
    w = 0.37

    fig, ax = plt.subplots(figsize=(7.6, 2.95), dpi=350)

    # Shaded background zones
    ax.axvspan(-0.55, 2.52, color="#FEF3C7", alpha=0.38, zorder=0)
    ax.axvspan(2.52, 5.55, color="#F3EBF9", alpha=0.45, zorder=0)
    ax.axvline(2.52, color=PURPLE, linestyle="--", linewidth=1.2, alpha=0.65, zorder=1)

    b1 = ax.bar(x - w / 2, acc, width=w, color=PURPLE, edgecolor="white", linewidth=0.7,
                label="Majority-Vote Accuracy (%)", zorder=3)
    b2 = ax.bar(x + w / 2, div, width=w, color=GOLD, edgecolor="white", linewidth=0.7,
                label="Diverse Candidate Pools (%)", zorder=3)

    for rect, val in zip(b1, acc):
        ax.text(rect.get_x() + rect.get_width() / 2, val + 2.2, f"{val:.0f}%",
                ha="center", va="bottom", fontsize=9.2, fontweight="bold", color=PURPLE_DARK)
    for rect, val in zip(b2, div):
        lbl = f"{val:.1f}%" if 0 < val < 5 else f"{val:.0f}%"
        ax.text(rect.get_x() + rect.get_width() / 2, val + 2.2, lbl,
                ha="center", va="bottom", fontsize=9.2, fontweight="bold", color=GOLD_DARK)

    ax.text(1.0, 120, "Saturated Benchmarks (0–1% Diversity → Vacuous)",
            ha="center", va="center", fontsize=8.8, fontweight="bold", color=GOLD_DARK,
            bbox=dict(boxstyle="round,pad=0.25", facecolor="#FEF3C7", edgecolor=GOLD, lw=0.9))
    ax.text(4.0, 120, "Fresh 2026 Split (Testable Regime)",
            ha="center", va="center", fontsize=8.8, fontweight="bold", color=PURPLE_DARK,
            bbox=dict(boxstyle="round,pad=0.25", facecolor=PURPLE_LIGHT, edgecolor=PURPLE, lw=0.9))

    ax.set_xticks(x)
    ax.set_xticklabels(labels, fontsize=8.8, color=SLATE, fontweight="semibold")
    ax.set_ylabel("Percentage (%)", fontsize=9.5, fontweight="bold", color=SLATE)
    ax.set_ylim(0, 132)
    ax.set_xlim(-0.55, 5.55)
    ax.yaxis.grid(True, linestyle=":", color=GRID, zorder=0)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, 1.15), ncol=2, frameon=False, fontsize=9.2)

    out = ASSETS_DIR / "fig1_regimes.png"
    fig.tight_layout(pad=0.35)
    fig.savefig(out, dpi=350, bbox_inches="tight")
    plt.close(fig)
    return out


def make_fig2_pipeline() -> Path:
    """Clean vector-rendered Protocol v2 architecture diagram."""
    fig, ax = plt.subplots(figsize=(7.6, 3.05), dpi=350)
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 41)
    ax.axis("off")

    def draw_box(x, y, w, h, title, lines, fc, ec, title_color, title_fs=9.6, body_fs=7.9):
        box = FancyBboxPatch(
            (x, y), w, h,
            boxstyle="round,pad=0.35,rounding_size=1.4",
            facecolor=fc, edgecolor=ec, linewidth=1.7, zorder=2
        )
        ax.add_patch(box)
        ax.text(x + w / 2, y + h - 2.3, title, ha="center", va="top",
                fontsize=title_fs, fontweight="bold", color=title_color, zorder=3)
        body = "\n".join(lines)
        ax.text(x + w / 2, y + (h - 3.6) / 2, body, ha="center", va="center",
                fontsize=body_fs, color=SLATE, linespacing=1.32, zorder=3)

    def draw_arrow(x1, y1, x2, y2, color=MUTED):
        arr = FancyArrowPatch(
            (x1, y1), (x2, y2),
            arrowstyle="-|>,head_length=5.5,head_width=3.5",
            linewidth=1.6, color=color, zorder=4
        )
        ax.add_patch(arr)

    # Box 1: Frozen Input
    draw_box(
        1.0, 9.0, 19.5, 25.0,
        "1. Frozen Input",
        [
            "HMMT Feb 2026",
            "10 hard Qs × 2 reps",
            "SHA-256 frozen",
            "Effort e in {none,",
            "low, high}",
        ],
        fc="#EFF6FF", ec="#2563EB", title_color="#1D4ED8"
    )

    # Box 2: Shared Solver Pool
    draw_box(
        24.0, 7.2, 22.0, 28.6,
        "2. Shared Paired Pool",
        [
            "deepseek-flash API",
            "k = 3 concurrent calls",
            "No max_tokens cap",
            "Candidates c₁, c₂, c₃",
            "Logged once to JSONL",
            "(−66.7% solver spend)",
        ],
        fc="#ECFDF5", ec="#15803D", title_color="#166534"
    )

    # Box 3a, 3b, 3c: 3 Isolated Selectors
    draw_box(
        50.0, 27.2, 25.0, 11.4,
        "Majority Vote (none)",
        ["Plurality over normalized", "answers; deterministic tie-break"],
        fc="#FFFBEB", ec=GOLD, title_color=GOLD_DARK, title_fs=9.0, body_fs=7.6
    )
    draw_box(
        50.0, 15.6, 25.0, 10.6,
        "Outcome Verifier (v2)",
        ["3 isolated JSON calls", "Sees q + raw answer only"],
        fc="#FEF2F2", ec="#DC2626", title_color="#B91C1C", title_fs=9.0, body_fs=7.6
    )
    draw_box(
        50.0, 4.0, 25.0, 10.6,
        "Step Verifier (v2)",
        ["3 isolated JSON calls", "Sees q + full visible trace"],
        fc=PURPLE_LIGHT, ec=PURPLE, title_color=PURPLE_DARK, title_fs=9.0, body_fs=7.6
    )

    # Box 4: Offline Replay & Audit
    draw_box(
        78.5, 7.2, 20.5, 28.6,
        "4. Replay & Audit",
        [
            "math-verify 0.9.0",
            "10k cluster bootstrap",
            "Oracle pass@k",
            "CNY/USD & $/Correct",
            "Pareto frontier plots",
            "(0 API calls to replay)",
        ],
        fc="#F8FAFC", ec="#475569", title_color=SLATE
    )

    # Arrows
    draw_arrow(20.8, 21.5, 23.7, 21.5, color="#2563EB")
    draw_arrow(46.3, 27.0, 49.7, 32.5, color=GOLD_DARK)
    draw_arrow(46.3, 21.5, 49.7, 20.9, color="#DC2626")
    draw_arrow(46.3, 16.0, 49.7, 9.3, color=PURPLE)
    draw_arrow(75.3, 32.5, 78.2, 27.0, color=MUTED)
    draw_arrow(75.3, 20.9, 78.2, 21.5, color=MUTED)
    draw_arrow(75.3, 9.3, 78.2, 16.0, color=MUTED)

    # Bottom banner note
    ax.text(
        50.0, 1.3,
        "Strict Isolation: Verifiers never see gold labels or sibling candidates  ·  Invalid / truncated JSON = failed trial (a = 0, no silent retry)",
        ha="center", va="center", fontsize=7.9, style="italic", fontweight="semibold", color=PURPLE_DARK,
        bbox=dict(boxstyle="round,pad=0.25", facecolor="#FAF5FF", edgecolor="#D8B4FE", lw=0.9)
    )

    out = ASSETS_DIR / "fig2_pipeline.png"
    fig.subplots_adjust(left=0.01, right=0.99, top=0.99, bottom=0.01)
    fig.savefig(out, dpi=350, bbox_inches="tight")
    plt.close(fig)
    return out


def make_fig3_frontier(metrics: dict) -> Path:
    """Two-axis Quality-Cost and Quality-Latency Frontier on HMMT Feb 2026."""
    methods = metrics["methods"]
    efforts = ["none", "low", "high"]
    verifiers = [
        ("none", "Majority Vote (none)", BLUE, "o"),
        ("outcome", "Outcome Verifier", ORANGE, "s"),
        ("step", "Step Verifier", GREEN, "^"),
    ]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(7.6, 3.25), dpi=350, sharey=True)

    # Collect Pareto points for cost-accuracy
    pareto_pts = []
    for key, m in methods.items():
        if m.get("pareto_frontier"):
            pareto_pts.append((m["cost_usd_per_question"], m["accuracy"] * 100.0, key))
    pareto_pts.sort(key=lambda t: t[0])

    for v_key, v_label, color, marker in verifiers:
        xs_c = [methods[f"{e}__{v_key}"]["cost_usd_per_question"] for e in efforts]
        xs_l = [methods[f"{e}__{v_key}"]["latency_p50_seconds"] for e in efforts]
        ys = [methods[f"{e}__{v_key}"]["accuracy"] * 100.0 for e in efforts]
        err_lo = [methods[f"{e}__{v_key}"]["accuracy_ci_95_error"][0] * 100.0 for e in efforts]
        err_hi = [methods[f"{e}__{v_key}"]["accuracy_ci_95_error"][1] * 100.0 for e in efforts]

        ax1.errorbar(xs_c, ys, yerr=[err_lo, err_hi], fmt=f"-{marker}", color=color,
                     linewidth=2.0, markersize=6.5, capsize=3.2, elinewidth=1.1,
                     alpha=0.92, label=v_label, zorder=3)
        ax2.errorbar(xs_l, ys, yerr=[err_lo, err_hi], fmt=f"-{marker}", color=color,
                     linewidth=2.0, markersize=6.5, capsize=3.2, elinewidth=1.1,
                     alpha=0.92, label=v_label, zorder=3)

    # Dashed Pareto frontier on ax1
    ax1.plot([p[0] for p in pareto_pts], [p[1] for p in pareto_pts],
             linestyle="--", color=PURPLE_DARK, linewidth=2.0, zorder=4, label="Pareto Frontier")
    # Star highlight on optimal point (low__none)
    low_m = methods["low__none"]
    ax1.scatter([low_m["cost_usd_per_question"]], [low_m["accuracy"] * 100.0],
                s=130, marker="*", color=GOLD, edgecolor=PURPLE_DARK, linewidth=0.9, zorder=6)
    ax2.scatter([low_m["latency_p50_seconds"]], [low_m["accuracy"] * 100.0],
                s=130, marker="*", color=GOLD, edgecolor=PURPLE_DARK, linewidth=0.9, zorder=6)

    # Clean non-overlapping annotations on ax1
    ax1.annotate("none\n(15–20%)", xy=(0.0155, 19.5), xytext=(0.0225, 14.0),
                 fontsize=8.0, fontweight="bold", color=SLATE,
                 arrowprops=dict(arrowstyle="->", color=MUTED, lw=0.9))
    ax1.annotate("Sweet Spot: low__none\n90% acc · $0.0455/corr",
                 xy=(low_m["cost_usd_per_question"], 90.0), xytext=(0.0145, 76.0),
                 fontsize=7.9, fontweight="bold", color=PURPLE_DARK,
                 bbox=dict(boxstyle="round,pad=0.25", facecolor="#FEF3C7", edgecolor=GOLD, lw=1.0),
                 arrowprops=dict(arrowstyle="->", color=PURPLE_DARK, lw=1.1))
    ax1.annotate("high: 95%", xy=(0.0542, 95.0), xytext=(0.0465, 103.5),
                 fontsize=8.2, fontweight="bold", color=BLUE,
                 arrowprops=dict(arrowstyle="->", color=BLUE, lw=0.9))

    # Clean annotations on ax2
    ax2.annotate("none\n(18–25s)", xy=(21.0, 19.0), xytext=(30.0, 12.0),
                 fontsize=8.0, fontweight="bold", color=SLATE,
                 arrowprops=dict(arrowstyle="->", color=MUTED, lw=0.9))
    ax2.annotate("low: 67.5s\n(−47% $/corr)", xy=(67.5, 90.0), xytext=(34.0, 82.0),
                 fontsize=7.9, fontweight="bold", color=PURPLE_DARK,
                 bbox=dict(boxstyle="round,pad=0.25", facecolor=PURPLE_LIGHT, edgecolor=PURPLE, lw=0.9),
                 arrowprops=dict(arrowstyle="->", color=PURPLE_DARK, lw=1.0))
    ax2.annotate("high: 89.6s (95%)", xy=(89.6, 95.0), xytext=(59.0, 104.0),
                 fontsize=8.0, fontweight="bold", color=BLUE,
                 arrowprops=dict(arrowstyle="->", color=BLUE, lw=0.9))

    ax1.set_title("(a) Quality vs. Cost per Question", fontsize=10.0, fontweight="bold", color=SLATE, pad=6)
    ax2.set_title("(b) Quality vs. Median Latency (P50)", fontsize=10.0, fontweight="bold", color=SLATE, pad=6)
    ax1.set_xlabel("Cost per Question (USD, peak rates)", fontsize=9.0, fontweight="bold", color=SLATE)
    ax2.set_xlabel("Median End-to-End Latency (s / Q)", fontsize=9.0, fontweight="bold", color=SLATE)
    ax1.set_ylabel("Selected Accuracy (%)", fontsize=9.2, fontweight="bold", color=SLATE)

    for ax in (ax1, ax2):
        ax.set_ylim(-4, 113)
        ax.grid(True, linestyle=":", color=GRID, zorder=0)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.tick_params(labelsize=8.4)

    ax1.set_xlim(0.010, 0.060)
    ax2.set_xlim(12, 105)

    handles, labels = ax1.get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper center", bbox_to_anchor=(0.5, 1.07),
               ncol=4, frameon=False, fontsize=8.4, columnspacing=1.1, handletextpad=0.45)

    out = ASSETS_DIR / "fig3_frontier.png"
    fig.tight_layout(pad=0.35, w_pad=0.8)
    fig.savefig(out, dpi=350, bbox_inches="tight")
    plt.close(fig)
    return out


def make_fig4_passk_and_efficiency(metrics: dict) -> Path:
    """Compact two-panel diagnostic: (a) Oracle pass@k vs Selection, (b) Cost per Correct Answer."""
    methods = metrics["methods"]
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(7.6, 2.55), dpi=350,
                                   gridspec_kw={"width_ratios": [1.05, 1.05]})

    # Panel (a): Oracle pass@k vs Selected Accuracy
    ks = [1, 2, 3]
    p_none = [methods["none__none"]["pass_at_k"][str(k)] * 100 for k in ks]
    p_low = [methods["low__none"]["pass_at_k"][str(k)] * 100 for k in ks]
    p_high = [methods["high__none"]["pass_at_k"][str(k)] * 100 for k in ks]

    ax1.plot(ks, p_high, "-s", color=GREEN, lw=2.0, ms=6, label="Oracle pass@k (high)")
    ax1.plot(ks, p_low, "-o", color=BLUE, lw=2.0, ms=6, label="Oracle pass@k (low)")
    ax1.plot(ks, p_none, "-^", color="#DC2626", lw=2.0, ms=6.5, label="Oracle pass@k (none)")

    # Selected accuracy markers at k=3
    ax1.scatter([3.08], [20.0], marker="D", s=58, color=PURPLE, zorder=5, label="none__step (20%)")
    ax1.scatter([3.08], [15.0], marker="x", s=58, color="#991B1B", linewidths=2.0, zorder=5, label="none__vote/out (15%)")

    ax1.text(2.96, 33.5, "Oracle 30%", ha="right", fontsize=7.8, fontweight="bold", color="#DC2626")
    ax1.text(2.96, 20.5, "Step 20%", ha="right", fontsize=7.8, fontweight="bold", color=PURPLE_DARK)
    ax1.text(2.96, 8.0, "Vote 15%", ha="right", fontsize=7.8, fontweight="bold", color="#991B1B")
    ax1.text(2.58, 67.0, "Vote already hits\noracle pass@3!", ha="center", fontsize=7.5,
             color=BLUE, fontweight="bold",
             bbox=dict(boxstyle="round,pad=0.22", facecolor="#EFF6FF", edgecolor="#93C5FD", lw=0.8))

    ax1.set_title("(a) Oracle pass@k vs. Selection", fontsize=9.5, fontweight="bold", color=SLATE, pad=5)
    ax1.set_xlabel("Candidate Budget k", fontsize=8.6, fontweight="bold", color=SLATE)
    ax1.set_ylabel("Accuracy / pass@k (%)", fontsize=8.6, fontweight="bold", color=SLATE)
    ax1.set_xticks([1, 2, 3])
    ax1.set_xlim(0.85, 3.28)
    ax1.set_ylim(0, 108)
    ax1.grid(True, linestyle=":", color=GRID)
    ax1.spines["top"].set_visible(False)
    ax1.spines["right"].set_visible(False)
    ax1.legend(loc="center left", bbox_to_anchor=(0.01, 0.56), fontsize=6.9, frameon=True,
               facecolor="white", edgecolor="#E2E8F0", borderpad=0.3)
    ax1.tick_params(labelsize=8.2)

    # Panel (b): Cost per Correct Answer ($/Correct)
    conds = [
        ("none__none", "none\nvote*", "#94A3B8"),
        ("none__step", "none\nstep*", "#CBD5E1"),
        ("low__none", "low\nvote* (best)", PURPLE),
        ("low__step", "low\nstep", "#A855F7"),
        ("high__none", "high\nvote*", BLUE),
    ]
    vals = [methods[c[0]]["cost_usd_per_correct"] for c in conds]
    x = np.arange(len(conds))
    bars = ax2.bar(x, vals, width=0.58, color=[c[2] for c in conds], edgecolor="white", linewidth=0.8, zorder=3)

    for rect, val, (cid, _, _) in zip(bars, vals, conds):
        fw = "bold" if cid == "low__none" else "semibold"
        col = PURPLE_DARK if cid == "low__none" else SLATE
        ax2.text(rect.get_x() + rect.get_width() / 2, val + 0.0025, f"${val:.4f}",
                 ha="center", va="bottom", fontsize=7.8, fontweight=fw, color=col)

    ax2.annotate("−46.8% vs none!", xy=(2, vals[2] + 0.0115), xytext=(2.85, 0.088),
                 ha="center", fontsize=8.0, fontweight="bold", color=PURPLE_DARK,
                 bbox=dict(boxstyle="round,pad=0.22", facecolor="#FEF3C7", edgecolor=GOLD, lw=0.9),
                 arrowprops=dict(arrowstyle="->", color=PURPLE_DARK, lw=1.1))

    ax2.set_title("(b) Cost per Correct Answer (Lower = Better)", fontsize=9.5, fontweight="bold", color=SLATE, pad=5)
    ax2.set_xticks(x)
    ax2.set_xticklabels([c[1] for c in conds], fontsize=8.0, fontweight="semibold", color=SLATE)
    ax2.set_ylabel("USD / Correct Answer", fontsize=8.6, fontweight="bold", color=SLATE)
    ax2.set_ylim(0, 0.105)
    ax2.grid(True, axis="y", linestyle=":", color=GRID, zorder=0)
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_visible(False)
    ax2.tick_params(labelsize=8.2)

    out = ASSETS_DIR / "fig4_passk_efficiency.png"
    fig.tight_layout(pad=0.35, w_pad=0.9)
    fig.savefig(out, dpi=350, bbox_inches="tight")
    plt.close(fig)
    return out


# ---------------------------------------------------------------------------
# Pure-Python ISO/IEC 18004 QR Code Generator (Version 4-M, 33x33, Byte Mode)
# ---------------------------------------------------------------------------
def _gf_mul(a: int, b: int) -> int:
    res = 0
    while b:
        if b & 1:
            res ^= a
        a <<= 1
        if a & 0x100:
            a ^= 0x11D
        b >>= 1
    return res


def _rs_generator(degree: int) -> list[int]:
    poly = [1]
    root = 1
    for _ in range(degree):
        nxt = [0] * (len(poly) + 1)
        for i, c in enumerate(poly):
            nxt[i] ^= c
            nxt[i + 1] ^= _gf_mul(c, root)
        poly = nxt
        root = _gf_mul(root, 2)
    return poly


def _rs_encode(data: list[int], ec_len: int) -> list[int]:
    gen = _rs_generator(ec_len)
    rem = list(data) + [0] * ec_len
    for i in range(len(data)):
        coef = rem[i]
        if coef != 0:
            for j in range(1, len(gen)):
                rem[i + j] ^= _gf_mul(gen[j], coef)
    return rem[len(data):]


def _format_bits(ec_level_bits: int, mask: int) -> int:
    data = (ec_level_bits << 3) | mask
    rem = data << 10
    for i in range(14, 9, -1):
        if (rem >> i) & 1:
            rem ^= 0x537 << (i - 10)
    return ((data << 10) | rem) ^ 0x5412


def make_qr_code_v4m(text: str, out_path: Path, fg=(74, 29, 110), bg=(255, 255, 255)) -> Path:
    """Generate a genuine ISO/IEC 18004 Version 4-M QR code (max 62 bytes)."""
    payload = text.encode("utf-8")
    assert len(payload) <= 62, "Payload too long for QR Version 4-M"

    # Bit stream: 0100 (byte mode) + 8-bit len + bytes + terminator + pad
    bits: list[int] = []
    def push(val: int, nbits: int):
        for i in range(nbits - 1, -1, -1):
            bits.append((val >> i) & 1)

    push(0b0100, 4)
    push(len(payload), 8)
    for b in payload:
        push(b, 8)
    # Up to 4 terminator bits
    rem_cap = 64 * 8 - len(bits)
    push(0, min(4, rem_cap))
    while len(bits) % 8 != 0:
        bits.append(0)
    data_cw = [sum(bits[i + j] << (7 - j) for j in range(8)) for i in range(0, len(bits), 8)]
    pad_bytes = [0xEC, 0x11]
    idx = 0
    while len(data_cw) < 64:
        data_cw.append(pad_bytes[idx % 2])
        idx += 1

    # Version 4-M: 2 blocks of 32 data + 18 EC each
    b0, b1 = data_cw[:32], data_cw[32:]
    e0, e1 = _rs_encode(b0, 18), _rs_encode(b1, 18)

    interleaved: list[int] = []
    for i in range(32):
        interleaved.append(b0[i])
        interleaved.append(b1[i])
    for i in range(18):
        interleaved.append(e0[i])
        interleaved.append(e1[i])

    stream: list[int] = []
    for cw in interleaved:
        for j in range(7, -1, -1):
            stream.append((cw >> j) & 1)
    stream.extend([0] * 7)  # Version 4 has 7 remainder bits

    size = 33
    mat = [[None] * size for _ in range(size)]
    is_func = [[False] * size for _ in range(size)]

    def set_func(r: int, c: int, val: int):
        if 0 <= r < size and 0 <= c < size:
            mat[r][c] = val
            is_func[r][c] = True

    # Finder patterns + separators
    for fr, fc in [(0, 0), (0, size - 7), (size - 7, 0)]:
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r, c = fr + dr, fc + dc
                if not (0 <= r < size and 0 <= c < size):
                    continue
                if 0 <= dr <= 6 and 0 <= dc <= 6:
                    dark = (dr in (0, 6) or dc in (0, 6) or (2 <= dr <= 4 and 2 <= dc <= 4))
                    set_func(r, c, 1 if dark else 0)
                else:
                    set_func(r, c, 0)

    # Alignment pattern at (26, 26)
    for dr in range(-2, 3):
        for dc in range(-2, 3):
            dark = max(abs(dr), abs(dc)) != 1
            set_func(26 + dr, 26 + dc, 1 if dark else 0)

    # Timing patterns
    for i in range(8, size - 8):
        val = 1 if i % 2 == 0 else 0
        set_func(6, i, val)
        set_func(i, 6, val)

    # Dark module + reserve format areas
    set_func(4 * 4 + 9, 8, 1)  # (25, 8)
    for i in range(9):
        if not is_func[8][i]:
            set_func(8, i, 0)
        if not is_func[i][8]:
            set_func(i, 8, 0)
    for i in range(8):
        set_func(8, size - 1 - i, 0)
        set_func(size - 1 - i, 8, 0)

    # Place data bits in upward/downward zigzag
    bit_i = 0
    upward = True
    col = size - 1
    while col > 0:
        if col == 6:
            col -= 1
        rows = range(size - 1, -1, -1) if upward else range(size)
        for r in rows:
            for c in (col, col - 1):
                if not is_func[r][c]:
                    mat[r][c] = stream[bit_i]
                    bit_i += 1
        upward = not upward
        col -= 2
    assert bit_i == len(stream), f"Expected {len(stream)} bits placed, got {bit_i}"

    # Evaluate all 8 masks and pick lowest penalty
    mask_fns = [
        lambda r, c: (r + c) % 2 == 0,
        lambda r, c: r % 2 == 0,
        lambda r, c: c % 3 == 0,
        lambda r, c: (r + c) % 3 == 0,
        lambda r, c: ((r // 2) + (c // 3)) % 2 == 0,
        lambda r, c: ((r * c) % 2) + ((r * c) % 3) == 0,
        lambda r, c: (((r * c) % 2) + ((r * c) % 3)) % 2 == 0,
        lambda r, c: (((r + c) % 2) + ((r * c) % 3)) % 2 == 0,
    ]

    def apply_mask_and_format(m_idx: int) -> list[list[int]]:
        grid = [[mat[r][c] for c in range(size)] for r in range(size)]
        fn = mask_fns[m_idx]
        for r in range(size):
            for c in range(size):
                if not is_func[r][c] and fn(r, c):
                    grid[r][c] ^= 1
        fb = _format_bits(0b00, m_idx)  # Level M = 00
        # Place format info (bit 14 = MSB, bit 0 = LSB)
        coords1 = [(8, 0), (8, 1), (8, 2), (8, 3), (8, 4), (8, 5), (8, 7), (8, 8),
                   (7, 8), (5, 8), (4, 8), (3, 8), (2, 8), (1, 8), (0, 8)]
        coords2 = [(size - 1, 8), (size - 2, 8), (size - 3, 8), (size - 4, 8),
                   (size - 5, 8), (size - 6, 8), (size - 7, 8),
                   (8, size - 8), (8, size - 7), (8, size - 6), (8, size - 5),
                   (8, size - 4), (8, size - 3), (8, size - 2), (8, size - 1)]
        for i in range(15):
            bit = (fb >> (14 - i)) & 1
            r1, c1 = coords1[i]
            r2, c2 = coords2[i]
            grid[r1][c1] = bit
            grid[r2][c2] = bit
        return grid

    def penalty(g: list[list[int]]) -> int:
        score = 0
        for r in range(size):
            run = 1
            for c in range(1, size):
                if g[r][c] == g[r][c - 1]:
                    run += 1
                    if run == 5:
                        score += 3
                    elif run > 5:
                        score += 1
                else:
                    run = 1
        for c in range(size):
            run = 1
            for r in range(1, size):
                if g[r][c] == g[r - 1][c]:
                    run += 1
                    if run == 5:
                        score += 3
                    elif run > 5:
                        score += 1
                else:
                    run = 1
        for r in range(size - 1):
            for c in range(size - 1):
                if g[r][c] == g[r][c + 1] == g[r + 1][c] == g[r + 1][c + 1]:
                    score += 3
        dark = sum(sum(row) for row in g)
        k = abs(dark * 20 - size * size * 10) // (size * size)
        score += k * 10
        return score

    best_grid = min((apply_mask_and_format(m) for m in range(8)), key=penalty)

    quiet = 3
    scale = 14
    img_sz = (size + 2 * quiet) * scale
    img = Image.new("RGB", (img_sz, img_sz), bg)
    px = img.load()
    for r in range(size):
        for c in range(size):
            if best_grid[r][c]:
                for dy in range(scale):
                    for dx in range(scale):
                        px[(c + quiet) * scale + dx, (r + quiet) * scale + dy] = fg
    img.save(out_path)
    return out_path


def main():
    metrics = load_metrics()
    f1 = make_fig1_regimes()
    f2 = make_fig2_pipeline()
    f3 = make_fig3_frontier(metrics)
    f4 = make_fig4_passk_and_efficiency(metrics)
    qr = make_qr_code_v4m("https://github.com/LowInBee/CUHK-NLP-26Fall-A6", ASSETS_DIR / "github_qr.png")
    for p in (f1, f2, f3, f4, qr):
        print("Generated:", p.relative_to(ROOT))


if __name__ == "__main__":
    main()
