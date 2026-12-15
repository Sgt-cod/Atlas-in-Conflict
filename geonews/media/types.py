from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Candidate:
    provider: str                 # commons | openverse | pexels
    key: str                      # stable unique id, e.g. "commons:File:Foo.jpg"
    title: str
    description: str = ""
    creator: str = ""
    license_raw: str = ""
    license_version: str = ""
    license_url: str = ""
    nonfree: bool = False
    file_url: str = ""            # direct (possibly width-limited) download URL
    page_url: str = ""
    width: int = 0
    height: int = 0
    mime: str = ""
    date: str | None = None
    categories: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    restrictions: str = ""
    trusted: bool = False         # came from a Wikidata property of the requested entity itself
    origin_entity: str | None = None

    def blob(self) -> str:
        return " ".join([self.title, self.description, " ".join(self.categories), " ".join(self.tags)]).lower()
