"""Cut a markdown document into chunks: the rows that search ranks and Claude cites (week 2, S2).

Three strategies, so recall@5 can show what each choice is worth:
    paragraph         one chunk per paragraph, nothing else
    paragraph_prefix  one chunk per paragraph, with "Doc title › Heading" on top
    section_prefix    one chunk per "## " section, with "Doc title › Heading" on top
"""

from dataclasses import dataclass

STRATEGIES = ("paragraph", "paragraph_prefix", "section_prefix")


@dataclass(frozen=True)
class Chunk:
    id: str  # "harbour-card#3": stable only within one strategy, so labels use quotes, never ids
    doc_id: str
    heading: str
    text: str  # what search ranks and Claude reads


def _sections(markdown: str) -> tuple[str, list[tuple[str, list[str]]]]:
    """'# Title' / '## Heading' / paragraphs split by blank lines -> (title, [(heading, [paragraph, ...])])."""
    title, sections, lines = "", [], []

    def end_paragraph():
        if lines:
            if not sections:
                sections.append(("", []))  # text before the first heading
            sections[-1][1].append(" ".join(lines))
            lines.clear()

    for line in markdown.splitlines():
        line = line.strip()
        if line.startswith("## "):
            end_paragraph()
            sections.append((line[3:].strip(), []))
        elif line.startswith("# "):
            end_paragraph()
            title = line[2:].strip()
        elif not line:
            end_paragraph()
        else:
            lines.append(line)
    end_paragraph()
    return title, sections


def chunk(doc_id: str, markdown: str, strategy: str) -> list[Chunk]:
    if strategy not in STRATEGIES:
        raise ValueError(f"unknown strategy {strategy!r}; pick one of {STRATEGIES}")
    title, sections = _sections(markdown)
    pieces = []
    for heading, paragraphs in sections:
        groups = [paragraphs] if strategy == "section_prefix" else [[p] for p in paragraphs]
        prefix = " › ".join(part for part in (title, heading) if part)
        for group in groups:
            body = "\n".join(group)
            text = f"{prefix}\n{body}" if prefix and strategy != "paragraph" else body
            pieces.append((heading, text))
    return [Chunk(f"{doc_id}#{i}", doc_id, heading, text) for i, (heading, text) in enumerate(pieces)]
