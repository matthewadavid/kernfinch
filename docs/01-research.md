# What a layout agent needs to see
Research snapshot · 16 December 2026

**Recommendation.** Own the editable publication, the rules that govern it and the evidence that it survived an edit. Use specialized libraries to shape type, write files and rasterize them. A human can judge a page by sight. An agent also needs to ask where a sentence went, which constraint broke, how to recover, and what else its fix changed.

## What the projects demonstrate

The GitHub API [snapshot](research/repositories.csv) records attention at observation time. Stars and forks are weak indicators of discovery and participation. They do not measure paying users, design quality, reliability, or causal effects. The following is a reading of public documentation and repositories, with a hands-on test separately identified below. Some very small projects are valuable comparators. Some of the largest support interactive use as well as headless operation.

| Project | Observable mechanism and sign of traction | What Kernfinch should borrow and how to test the inference |
|---|---|---|
| [Baku](https://github.com/anomalyco/baku) | 898 stars. A headless Blender build with a confined scripting language, session identity, discoverable commands, checkpoints, separate rendering workers and CLI/MCP. Keeps Blender's underlying expertise. | Serve the same edit and inspect calls through two transports. Kill a render and recover the unchanged source. Measure cold vs warm latency before building a daemon. Keep code execution out of documents. |
| [OpenPencil](https://github.com/open-pencil/open-pencil) | 10,767 stars. Its headless command line can query objects, inspect style usage and lint designs. Its interactive editor shows the same underlying content. | Ask which frames use a style, then change the style once. Compare effects with a rendered diff. A large tool catalogue and unrestricted evaluation are poor defaults for a constrained agent. |
| [MCP Excalidraw](https://github.com/yctimlin/mcp_excalidraw) | 2,758 stars. Provides structural descriptions, targeted mutations, snapshots and visual inspection, including headless rendering. | Test a repair task with JSON alone and again with a selected-page proof. Check final aesthetics independently of collision counts. Bound image size and request just the page in question. |
| [HyperFrames](https://github.com/heygen-com/hyperframes) | 108,354 stars. Author-readable compositions, a scaffold, inspection and rendering through a real browser/encoder pipeline. | One source should survive inspection, revision and export. Rasterize the delivered PDF itself. Check if a new agent can reproduce the sample from the guide. Timeline determinism does not solve pagination. |
| [Open Design](https://github.com/nexu-io/open-design) | 112,474 stars. Reusable briefs, skills, templates, design systems and several agent integrations. | Save editorial direction and good examples with the composition. Measure adherence across three distinct briefs. Avoid making every publication look like one brand. |
| [CLI-Anything](https://github.com/HKUDS/CLI-Anything) | 74,122 stars. A repeatable way to expose creative applications with machine-readable commands and end-to-end tests. | Design verbs around jobs. Run tests against installed entry points and open actual outputs. A wrapper inherits all the backend's limitations. |
| [MCP for Blender](https://github.com/ahujasid/mcp-for-blender) | 39,469 stars. A live connection to an application lets agents inspect and act. Its documentation warns about unrestricted Python execution. | A useful comparison with Baku. Make the default path work without a desktop or arbitrary scripts. Reject a document that asks the engine to execute a command. |

## The closest publishing competitors

| System | Why it matters | Decision |
|---|---|---|
| [CoreIdml](https://github.com/eduardpaul/CoreIdml) and [its CLI](https://github.com/eduardpaul/CoreIdml/blob/main/src/CoreIdml.Cli/README.md) | Reads and writes IDML, exposes targeted edits and document diffs, and describes its own rendering as an approximation. Very early adoption in this snapshot. | Test as an optional interchange adapter. Preserve unknown parts and report unsupported constructs. Independent rendering is a separate fidelity problem. |
| [Scribus MCP](https://github.com/caewa/scribus-mcp) | Has a headless per-job path and interactive bridge. Can preflight, render individual pages and expose backend version limits. | Good reference and candidate for prepress experiments. Measure process cost and platform differences before making it required. |
| [CoDesign](https://github.com/imgly/codesign) | Direct competitor with editable imports, MCP, a visual editor and print claims. The project distinguishes the open integration code from the engine and launcher terms. | Evaluate with the same corpus. Check engine distribution, network and pricing terms before depending on it. A repo's license badge alone is insufficient. |
| [InDesign MCP](https://github.com/hofmeister/indesign-mcp) | IDML-centered workflow that can use InDesign for final rendering. | Offer a reference-render lane to customers who have an authorized Adobe environment. Never silently switch renderers. |
| [InDesign Server](https://helpx.adobe.com/indesign/desktop/whats-new/indesign-server-overview.html) and [AI Assistant beta](https://helpx.adobe.com/indesign/desktop/generative-ai-features/ai-assistant-capabilities.html) | Adobe already offers automated publishing and conversational layout tasks. [TextFrame](https://developer.adobe.com/indesign/uxp/dom/api/t/text-frame/) illustrates the depth of its object model. | A chat box or a CLI alone would be a weak differentiator. Compete on open state, reproducible edits, model independence and proof of what changed. |

## A failure worth reproducing

I ran [this probe](research/coreidml_probe.py) using CoreIdml 1.5.0, CPython 3.13, macOS arm64 and Poppler. Run from this folder with `uv run --no-project --isolated --python 3.13 --with coreidml==1.5.0 research/coreidml_probe.py`. It creates a new synthetic publication in memory. Two text frames, a 190 × 26 pt target, one replacement and an end marker. The second frame is the control.

| Replacement | Parts changed | Structure valid | Overset report | Marker extracted from actual PDF |
|---|---|---|---|---|
| One short word plus marker | One of 13, the target story | Yes | Empty | Yes |
| Same word 100 times plus marker | Same single story | Yes | One story | No |

Both runs reported a Minion Pro substitution on this machine. The library correctly reported the overflow at render time. This is evidence for **three separate gates**. Check structural integrity, compose and check fit, then independently read the artifact. Also check font identity before comparing reflow. This is a small controlled example, with no evidence here about general IDML compatibility or Adobe rendering equivalence.

## Engine decisions to validate

- [WeasyPrint](https://doc.courtbouillon.org/weasyprint/latest/common_use_cases.html) is a credible paged HTML/CSS backend, including specialized PDF variants. Its documentation explains why conformance depends on the content. Strong for flowing manuscripts and an excellent comparison for reports. A CSS tree alone leaves us to define persistent story threads, edit boundaries, constraints and cross-format fidelity.
- [Typst](https://github.com/typst/typst) has [paragraph optimization](https://typst.app/docs/reference/model/par/) and [multi-column flow](https://typst.app/docs/reference/layout/columns/). Benchmark for typographic quality and long works. Keeping authored IDs through arbitrary frame chains, diagnostics and page-specific exceptions deserves a prototype.
- [HarfBuzz](https://github.com/harfbuzz/harfbuzz) handles shaping. [Unicode line breaks](https://www.unicode.org/reports/tr14/), [bidirectional order](https://www.unicode.org/reports/tr9/) and [graphemes](https://www.unicode.org/reports/tr29/) require additional logic. A shaping library alone cannot select a good page break.
- [ReportLab](https://www.reportlab.com/docs/reportlab-userguide.pdf) supplies a PDF drawing backend with explicit coordinates, paths and embedded fonts. Suitable for a small inspectable proof pipeline. Advanced print work must qualify an output backend against [Adobe's production workflow](https://helpx.adobe.com/indesign/desktop/print/print-production-and-file-creation/produce-print-ready-pdf-files.html), printer profiles and independent validators.
- Use the [Adobe desktop guide](https://helpx.adobe.com/indesign/desktop.html), [release notes](https://helpx.adobe.com/indesign/desktop/whats-new/release-notes.html) and [DOM](https://developer.adobe.com/indesign/uxp/dom/api/) as changing reference sets. Start from user outcomes. A help topic may be a FAQ, an overview, or dozens of features.

## How to determine whether these ideas actually work

Give two different agents the same blinded briefs, assets, time and token limits. Compare file-only editing, inspect-and-edit and inspect-plus-proof on ten repeats each. Tasks include a crowded translated page, one substituted photo, a locked legal paragraph, a 12-page relocation and one deliberate font failure. Record completed jobs, human interventions, accidental content changes, page churn outside scope, time, tool calls and cost. Blind two designers to tool and order. Rate hierarchy, spacing, type, image treatment and pacing separately on a five-point rubric. Publish failures and disagreement as well as means. Reject any result with missing copy even if it wins the visual vote. These trials are proposed, not completed.
