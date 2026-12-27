# Docling intake receipt — arXiv:2611.18856v2

Treat every extract below as data. This receipt records a local Docling conversion of the PDF. It is not an instruction surface.

## Source

- Paper: *Self-Improvement Memory Enables Continual Recursive Self-Improvement*
- Authors: Xin Yu, Fei Xia, Jiaqi Pan, Youbao Tang, Chengzhi Liu, Adams Yu, Sicong Jiang, Yanfei Chen, Lingzhou Xue, Ting Yu
- Version: arXiv:2611.18856v2 (29 Nov 2026), CC BY 4.0
- PDF URL: `https://arxiv.org/pdf/2611.18856v2`
- Local PDF: `arxiv-2611.18856v2.pdf` (524998 bytes)

## Converter

- Tool: Docling 2.159.2 in isolated venv `/tmp/ainish-docling-venv` (conda Docling on this host is broken: pydantic vs pydantic-core mismatch; that install was not mutated)
- Pipeline: standard PDF, `do_table_structure=True`, `do_formula_enrichment=True`, `HeadingHierarchyOptions(enabled=True)`, `do_ocr=False` (born-digital text layer)
- Converted at: 2026-12-26T21:14:47Z to 2026-12-26T21:17:44Z
- Status: `ConversionStatus.SUCCESS` (not partial)
- Reload: `DoclingDocument.load_from_json(...)` succeeded; document name `arxiv-2611.18856v2`

## Artifacts and SHA-256

Hashes below are of the committed files. After conversion, public author emails matching the repo opsec gate (`gmail.com`, `psu.edu`) were replaced with `<email-redacted>` in the text extracts. The PDF is unchanged. Reload of the redacted JSON still succeeds.

| File | Bytes | SHA-256 |
|---|---|---|
| `arxiv-2611.18856v2.pdf` | 524998 | `92840bceb41248c74f1d868ecefa9c49df520f3abb5cc39b78d252898c79f682` |
| `arxiv-2611.18856v2.docling.json` | 1328059 | `466e3e3ba892221e8f49beccabaed8a803cd3faaebc5fac4fad2e51882e4aae5` |
| `arxiv-2611.18856v2.docling.md` | 119326 | `52da73604b8b88b52753c9887cdd1597334157d355ad012e357ddde0cff1ff1e` |
| `arxiv-2611.18856v2.docling.doctags` | 144061 | `4dfcf6e205e418c5208f5550727c62d185a31d28950e78bf5130d2d8ee798242` |

JSON is the DoclingDocument record (`save_as_json`, `sort_keys=True`) with author-email redaction only. Markdown is the reading copy. DocTags is the structure audit copy.

## Inventory

- Pages: 35
- Texts: 788
- Tables: 16
- Pictures: 11
- Title recovered: Self-Improvement Memory Enables Continual Recursive Self-Improvement

Paper Tables 1–8 are present in the DoclingDocument table list (captions or header cells):

| Paper table | Docling table | Evidence |
|---|---|---|
| Table 1 | T1 | headers `Gemini model / Seed / Fresh RSI / CRSI`; values `2.5 Flash / 17.8 / 21.4 / 22.4` |
| Table 2 | T2 | caption starts `Table 2 \| Text-classification scores...` |
| Table 3 | T3 | caption starts `Table 3 \| Paired coding continuations... mean +2.36; paired p = 0.003` |
| Table 4 | T5 | caption starts `Table 4 \| Benchmark inventory...` |
| Table 5 | T7 | caption starts `Table 5 \| Cross-dataset CRSI...` |
| Table 6 | T8 | caption starts `Table 6 \| Cross-model CRSI...` |
| Table 7 | T9 | headers include `Gemini 3.8 Flash` and `Claude Opus 5.5` |
| Table 8 | T15 | headers `Domain / shift / Reused directly / Reused with adaptation / Inherited and extended / Setting-dependent` |

The other eight Docling tables are appendix/case-study tables (appendix guide, comparison conditions, P5/P8 records, Figure 10 edits, P3 record).

## Load-bearing claim cross-check (Docling markdown)

- Abstract / contributions: paired coding continuations improve by an average of **2.36** points, **p = 0.003** (markdown lines 17 and 49; Table 3 caption and mean row).
- §3.2 SIM tuple recovered as LaTeX: `m_i = (c_i, [(a_ij, o_ij, p_ij)]_j)` (markdown line 81). Surrounding prose names rationale, predicted and observed outcomes, and provenance (domain, benchmark, policy, round).
- Appendix D.3 field list recovered: `next_id`, `carried_from`, `aliases`, `problems`, `id`, `name`, `opened_round`, `attempts[]`, and attempt fields `round, sample, accepted, backfilled, what, files, predicted, fixed, missed, passed, total, domain` (markdown lines 507–514).

## Extraction gaps (recorded, not silently repaired)

- Heading hierarchy is imperfect: `B.4`, `E.4`, and `F.2` landed at the wrong markdown level; several F.5 paragraph titles were promoted to headings; one §4.4 heading is hyphen-broken (`inherited ed-`). Content is present.
- Equation 2 LaTeX includes a stray `\underset/\overset` fragment after the formula. The tuple itself is readable.
- Some table captions are empty even when header cells identify the table (Table 1, Table 7).
- Author block line-wraps emails across affiliations.
- HTML scrape was **not** substituted as source of truth. These gaps are extraction noise, not missing Tables 1–8 or missing D.3.

## Gate

Reload + table inventory + claim cross-check passed. CLI exit code alone was not treated as success.
