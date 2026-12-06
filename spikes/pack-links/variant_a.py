"""Variant A (ADR-0039 B2): a pair run lives in an overlay of the later pack, one overlay per pack holding all its
pair runs. The manifest names each pack's active overlay; a link is visible when its run is current and both ends
are active (P5)."""

from __future__ import annotations

from links import Link, Pack, fresh, h, pack, run, shares

Run = tuple[str, str, int]  # (lower pack id, higher pack id, approved version)


class Store:
    def __init__(self) -> None:
        self.approved = 1
        self.version: dict[str, int] = {}  # material -> current parse version
        self.active: dict[str, Pack] = {}  # material -> active base pack
        self.overlays: dict[str, dict[Run, frozenset[Link]]] = {}  # overlay version -> runs
        self.manifest: dict[str, str] = {}  # pack id -> its active overlay version
        self.order: dict[str, int] = {}  # pack id -> activation sequence ("later")
        self.tick = 0
        self.built = 0  # overlays built
        self.rows = 0  # link rows written

    def _key(self, p: Pack, q: Pack) -> Run:
        lo, hi = sorted((p.id, q.id))
        return (lo, hi, self.approved)

    def _held(self) -> set[Run]:
        return {r for p in self.active.values() for r in self.overlays.get(self.manifest.get(p.id, ""), {})}

    def _fill(self) -> None:
        """Compute every missing current run among active pairs into the later pack's overlay."""
        held, packs = self._held(), list(self.active.values())
        todo: dict[str, dict[Run, frozenset[Link]]] = {}
        for i, p in enumerate(packs):
            for q in packs[i + 1:]:
                key = self._key(p, q)
                if key not in held and shares(p, q, self.approved):
                    later = max((p, q), key=lambda x: (self.order[x.id], x.id))
                    todo.setdefault(later.id, {})[key] = run(p, q, self.approved)
        for pid, runs in todo.items():
            old = {r: v for r, v in self.overlays.get(self.manifest.get(pid, ""), {}).items() if r[2] == self.approved}
            new = {**old, **runs}
            version = h("overlay", pid, sorted(new))[:16]
            self.overlays[version] = new
            self.manifest[pid] = version
            self.built += 1
            self.rows += sum(len(v) for v in new.values())

    def add(self, material: str) -> None:
        if material in self.active:
            return
        p = pack(material, self.version.setdefault(material, 1))
        self.active[material] = p
        self.tick += 1
        self.order[p.id] = self.tick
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
        ids = {p.id for p in self.active.values()}
        out: set[Link] = set()
        for pid in ids:
            for (lo, hi, approved), links in self.overlays.get(self.manifest.get(pid, ""), {}).items():
                if lo in ids and hi in ids and approved == self.approved:
                    out |= links
        return frozenset(out)

    def fresh(self) -> frozenset[Link]:
        return fresh(self.active, self.approved)
