# Supplement Layout and Table Settings

## One figure, video or table per page

Add this line to `00_CONFIG.yml`:

```yaml
supplement_layout: "one_per_page"   # default: "flow"
```

The PDF of `02_SUPPLEMENTARY_INFO.md` then has this layout:

- The cover lists the figures, videos, tables and notes, with page numbers and links.
- Figures come first, then videos, tables and notes, each group under its heading. The order
  of the sections in the file does not matter.
- Each figure, video (still and legend) and table stands centred on a page of its own, in the
  order of the file. Text above the first one stays on its page, under the heading.
- Notes are set in two columns, and each title has its own line.
- Tables have light horizontal lines, no vertical ones, and more room around the text.

With `"flow"`, the supplement keeps the layout of earlier versions. The Word export ignores
the option.

### Titles in the contents list

The title is the bold start of the caption: `**Shapes of the kites.** Words` is listed as
"Shapes of the kites". A caption without a bold start is listed by its first sentence. In a
LaTeX table, `\caption[Short title]{...}` sets the title, and `\caption[]{...}` keeps the
table out of the list.

### Headings

The headings are `## Supplementary Figures`, `## Supplementary Videos`,
`## Supplementary Tables` and `## Supplementary Notes`. With this option the singular works too, and the heading prints as
you type it.

### Figures, videos and tables in other places

A figure, video or table that has a caption and stands in a note, or before the first of these
headings, moves to the section of its kind. A table without a caption has no number and stays
where it is.

### Too large for the page

A figure, video or table that is taller than its page is shrunk until it fits, together with its
caption. Below 85% of its size, the build prints a warning with the percentage. Shorten the
table, split it, or give its long column more width.

With `"flow"`, such a table runs off the page and loses its caption and last rows. The build
now warns about that.

### LaTeX in the supplement

`{{tex: ...}}` blocks with `\begin{stable*} ... \end{stable*}` follow the layout and keep
their own columns and lines. A `longtable` keeps its own page breaks; it cannot stand in a
note, because notes have two columns.

Remove `{{tex:\clearpage}}` and `{{tex:\vspace*{\fill}}}` lines that centred videos by hand in
version 1.26 or earlier. The `\vspace*` lines now add a blank page after each video.

## Column widths and type size of a table

These settings work in every table, in the main text and the supplement, with either layout.
Put them in the line under the table:

```markdown
| **Kite** | **String** | **Remarks** |
|---|---|---|
| One | 30 m | Flew all afternoon |

{#stable:kites widths="1 50pt 3" fontsize="7.5"} **Strings of the kites.** Made-up lengths.
```

- `widths` has one entry per column. Plain numbers share the free width, so `1 3` gives the
  second column three times the width of the first. Lengths such as `50pt` or `2cm` are
  fixed. With `widths`, the table spans the full text width.
- `fontsize` is the type size in points.
- `rotate=90` turns the table, as before.

The Word export ignores `widths` and `fontsize`.
