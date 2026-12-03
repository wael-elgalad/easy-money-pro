"""Severity distribution chart for the Easy Money Pro review report (Arabic labels)."""
import matplotlib

matplotlib.use("Agg")
import matplotlib.font_manager as fm

fm.fontManager.addfont("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
import matplotlib.pyplot as plt
import arabic_reshaper
from bidi.algorithm import get_display

plt.rcParams["font.sans-serif"] = ["DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False


def ar(text: str) -> str:
    return get_display(arabic_reshaper.reshape(text))


labels = [ar("عالية الخطورة"), ar("متوسطة"), ar("بسيطة")]
counts = [5, 8, 10]
colors = ["#B87472", "#C49B72", "#7BA68A"]

fig, ax = plt.subplots(figsize=(10, 6), constrained_layout=True)
bars = ax.bar(labels, counts, color=colors, width=0.55, zorder=3)
for b, v in zip(bars, counts):
    ax.text(b.get_x() + b.get_width() / 2, v + 0.15, str(v),
            ha="center", va="bottom", fontsize=16, fontweight="bold", color="#303030")
ax.set_ylabel(ar("عدد النتائج"), fontsize=13)
ax.set_title(ar("توزيع نتائج مراجعة تطبيق Easy Money Pro حسب الخطورة"), fontsize=15, pad=14)
ax.set_ylim(0, 12)
ax.grid(True, axis="y", alpha=0.3, zorder=0)
ax.spines[["top", "right"]].set_visible(False)
ax.tick_params(axis="x", labelsize=13)

out = "/home/z/my-project/scripts/severity_chart.png"
fig.savefig(out, dpi=200)
print("saved", out)

from PIL import Image
im = Image.open(out).convert("L")
h = im.histogram()
print(im.size, "non-white ratio:", round(1 - h[255] / sum(h), 4))
