"""Paper-ready figure style for IS355 projects.

Use the same style for every figure so the figures can go straight into a
conference paper (IEEE / Springer LNCS / ACM two-column or one-column layouts).

    from paper_style import setup, save, COLORS, MARKERS, LINES
    fig, ax = setup("single")          # 3.5 in wide = one IEEE column
    ax.plot(x, y, color=COLORS[0], marker=MARKERS[0], linestyle=LINES[0], label="Ours")
    save(fig, "Fig_T1-01_main_comparison")   # -> results/figures/*.pdf + *.png

Rules applied here (see the Week 5 requirements, Part 4):
  * vector PDF for the paper + PNG at 300 dpi for slides;
  * width fits one column (3.5 in) or two columns (7.16 in); text >= 8 pt;
  * colour-blind-safe Okabe-Ito colours, always paired with a marker or a line
    style so the figure still reads in greyscale;
  * no title inside the figure (the caption carries the message).
"""
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

# Okabe-Ito order, checked for colour-vision deficiency on a white background.
# Assign colours to methods in a fixed order and keep that order in every figure
# (e.g. baseline is always COLORS[0], your method always COLORS[1]).
COLORS = ["#0072B2", "#D55E00", "#009E73", "#E69F00", "#CC79A7", "#56B4E9"]
MARKERS = ["o", "s", "^", "D", "v", "P"]
LINES = ["-", "--", "-.", ":", (0, (5, 1)), (0, (3, 1, 1, 1))]
GREY = "#6B7280"

WIDTHS_IN = {"single": 3.5, "double": 7.16, "slide": 6.5}

FIG_DIR = Path(__file__).resolve().parents[2] / "results" / "figures"


def setup(width="single", height_ratio=0.68, nrows=1, ncols=1, **kw):
    """Create a figure sized for a paper column. Returns (fig, ax or axes)."""
    plt.rcParams.update({
        "font.family": "serif",
        "font.serif": ["Times New Roman", "Times", "Liberation Serif", "DejaVu Serif"],
        "font.size": 8,
        "axes.labelsize": 8,
        "axes.titlesize": 8,
        "legend.fontsize": 7,
        "xtick.labelsize": 7,
        "ytick.labelsize": 7,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": True,
        "grid.color": "#E5E7EB",
        "grid.linewidth": 0.5,
        "axes.axisbelow": True,
        "lines.linewidth": 1.2,
        "lines.markersize": 4,
        "legend.frameon": False,
        "pdf.fonttype": 42,   # embed TrueType fonts (required by IEEE PDF eXpress)
        "ps.fonttype": 42,
        "savefig.bbox": "tight",
        "savefig.pad_inches": 0.02,
    })
    w = WIDTHS_IN[width] if isinstance(width, str) else float(width)
    return plt.subplots(nrows, ncols, figsize=(w, w * height_ratio), **kw)


def save(fig, name, out_dir=FIG_DIR):
    """Save <name>.pdf (for the paper) and <name>.png at 300 dpi (for slides)."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    pdf, png = out_dir / f"{name}.pdf", out_dir / f"{name}.png"
    fig.savefig(pdf)
    fig.savefig(png, dpi=300)
    plt.close(fig)
    print(f"saved {pdf.name} and .png")
    return pdf
