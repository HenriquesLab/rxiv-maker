# Supplement Layout Test

Made-up manuscript for `supplement_layout: "one_per_page"`. Nothing in it was measured.

```bash
rxiv pdf tests/visual/supplement-layout/
```

The PDF has ten pages:

| Page | Content |
|---|---|
| 1 | Main text |
| 2 | Cover with the contents list: three figures, four tables, two notes |
| 3 | Heading "Supplementary Figures" and Figure S1 |
| 4 | Figure S2, which fills the page with its legend |
| 5 | Figure S3, small, in the middle of the page |
| 6 | Heading "Supplementary Tables" and Table S1, with set widths and type size |
| 7 | Table S2, written in LaTeX |
| 8 | Table S3, shrunk to fit, with its caption (the build warns) |
| 9 | Table S4, turned with its caption |
| 10 | Heading "Supplementary Notes" and both notes in two columns |

The notes come first in the Markdown file, to test the order. Remove `supplement_layout`
from `00_CONFIG.yml` to compare with the default layout.
