"""A figure that fills its page before the legend is added."""

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

fig, axes = plt.subplots(6, 1, figsize=(7.2, 9.5))
for number, ax in enumerate(axes, 1):
    ax.bar(range(8), [(number * step) % 7 + 1 for step in range(8)])
    ax.set(ylabel=f"Kites in test {number}")
fig.tight_layout()
fig.savefig("SFigure__tall.pdf")
