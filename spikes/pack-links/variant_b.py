"""Variant B (ADR-0039 B2): one overlay per pair run. A pair overlay is built once per run version and reused when
both ends are active again; a link is visible when its run is current and both ends are active (P5)."""

from __future__ import annotations

from links import Link, Pack, fresh, pack, run, run_version, shares


class Store:
    def __init__(self) -> None:
        self.approved = 1
        self.version: dict[str, int] = {}  # material -> current parse version
        self.active: dict[str, Pack] = {}  # material -> active base pack
        self.overlays: dict[str, frozenset[Link]] = {}  # run version -> links
        self.built = 0  # overlays built
        self.rows = 0  # link rows written

    def _fill(self) -> None:
        packs = list(self.active.values())
        for i, p in enumerate(packs):
            for q in packs[i + 1:]:
                version = run_version(p, q, self.approved)
                if version not in self.overlays and shares(p, q, self.approved):
                    self.overlays[version] = run(p, q, self.approved)
                    self.built += 1
                    self.rows += len(self.overlays[version])

    def add(self, material: str) -> None:
        if material not in self.active:
            self.active[material] = pack(material, self.version.setdefault(material, 1))
            self._fill()

    def remove(self, material: str) -> None:
        self.active.pop(material, None)

    def rebuild(self, material: str) -> None:
        self.version[material] = self.version.get(material, 0) + 1
        if self.active.pop(material, None) is not None:
            self.add(material)

    def approve(self, version: int) -> None:
        self.approved = version
        self._fill()

    def links(self) -> frozenset[Link]:
        packs = list(self.active.values())
        out: set[Link] = set()
        for i, p in enumerate(packs):
            for q in packs[i + 1:]:
                out |= self.overlays.get(run_version(p, q, self.approved), frozenset())
        return frozenset(out)

    def fresh(self) -> frozenset[Link]:
        return fresh(self.active, self.approved)
