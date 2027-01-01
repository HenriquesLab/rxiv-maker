"""Made-up heights of three kites."""

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

fig, axes = plt.subplots(1, 2, figsize=(7.2, 2.6))
for ax, letter, wind in zip(axes, "ab", (1, 2), strict=True):
    for shape in (1, 2, 3):
        ax.plot(range(10), [wind * shape * t for t in range(10)], label=f"Kite {shape}")
    ax.set(title=f"{letter})", xlabel="Time (min)", ylabel="Height (m)")
axes[0].legend(frameon=False)
fig.tight_layout()
fig.savefig("SFigure__shapes.pdf")
