---
title: ADR-0055: Every page states the licence of its text
summary: The site's own text has been under CC BY 4.0 since ADR-0051, but only the repository said so. Every page now names the licence in its footer, in a rel="license" link in its head, and in its structured data, and the model-facing files name it too. One entry in site/nav.yml holds the wording.
parent: decision-log
order: 55
adr: 55
status: accepted
created: 2026-12-03
labels: adr, decision, licence, chrome, aieo
owner: Stefan Coetzee
reviewed: 2026-12-03
review_by: 2027-03-03
type: explanation
---
## Context

[ADR-0051](doc:eng/adr-0051-code-mit-content-cc-by) put the site's own text, images, and data files under CC BY 4.0 and the code under MIT. The licence was stated in three places: the files `LICENSE` and `LICENSE-CONTENT`, and a section of `README.md`. The page footer stayed unchanged, and a footer line was left to a decision of its own.

The pages themselves carried no statement. On 2026-12-03 six live pages were checked: the front page, the report of experiment 06, one of its chapters, the CTO powersuit page, the research index, and the man pages. None had a licence line, a `rel="license"` link, or a licence in its structured data, apart from the MIT licence of the powersuit's software. `llms.txt` named the licence only in the title of ADR-0051, in its list of docs.

A reader who arrives at a page cannot learn the terms from it, and neither can a model or an agent that reads the pages and never opens the repository. An agent that built a derived work from the pages in December 2026 named the licence of the experiment data, which the experiment's page and data folder state, and assumed no licence for the rest of the prose. The site is written to be read and reused by models ([AIEO](/aieo/)). A licence stated only in the repository does not reach those readers.

## Decision

**A licence line in the footer of every page.** `scripts/site_chrome.py` writes it into the managed footer block: the licence of the text, images, and data files with a link to the deed that carries `rel="license"`, the attribution form, a sentence on what the licence cannot cover, and the licence of the code with a link to `LICENSE`. That sentence names two things: quotations from other works, which keep their authors' rights, and model output, which keeps any terms its provider sets. The second follows the data folder of experiment 06, whose README says that 46 records made through a hosted API carry the provider's limit on training competing models and that CC BY 4.0 cannot remove it. The wording comes from one place, the entry `licence` under `site` in `site/nav.yml`.

**The same licence for machines.** The managed head block of every page carries `<link rel="license">` with the URL of the deed. The JSON-LD of every page names it as `license` on the page and on the site. A page about a piece of software keeps the software's own licence on its SoftwareSourceCode node.

**The model-facing files.** `llms.txt` has a section named Licence near its top. `llms-full.txt` names the licence in its opening lines, and each markdown twin names it in its front matter. `scripts/build_llms_full.py` reads the same entry of `site/nav.yml` as the footer. `llms.txt` is written by hand, so its section is a copy; the test of `scripts/build_llms_full.py` checks that the section carries the name, the URL, the attribution form, and the sentence on quotations of that entry. The passage index is unchanged.

**The licence file names the same limit.** The paragraph of `LICENSE-CONTENT` that lists what is not covered, and the Licence section of `README.md`, gain the sentence on a provider's terms, so the footer says nothing that the licence file leaves out. The test checks both files.

**What stays as it is.** The licence and the attribution form are those of ADR-0051, and `LICENSE-CONTENT` holds them. Quotations from other works stay under the rights of their authors, and a provider's terms on model output stay attached to that output; the footer line says so and relicenses neither. The data folder of experiment 06 keeps its own attribution form, which adds the experiment's name and applies to the files of that folder.

## Consequences

Every page states its terms where a reader, a crawler, and a model look for them. The footer grows by one line, so this change touches every page file once. A page generated outside this repository gets the line when the deploy job applies the chrome. A change of the licence or of the attribution form is one edit in `site/nav.yml`, the same edit in the section of `llms.txt`, and a rebuild; the test fails when the two disagree.

## What this changes in ADR-0051

The sentence of ADR-0051 that leaves the page footer unchanged no longer holds, and its list of what the licence does not cover gains the provider's terms on model output. Its decision on the two licences stands.
