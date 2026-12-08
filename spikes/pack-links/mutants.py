"""Negative controls: one committed mutant per hazard, each with a sequence on which the checks must fail
(test_property.py `test_negative_controls`). If any mutant passes, the property run is void."""

from __future__ import annotations

from links import Pack, run
from variant_a import Store as A
from variant_b import Store as B


class RemoveNoOpB(B):
    def remove(self, material: str) -> None:
        pass


class RebuildNoBumpA(A):
    def rebuild(self, material: str) -> None:
        if self.active.pop(material, None) is not None:
            self.add(material)


class RebuildActivatesInactiveB(B):
    def rebuild(self, material: str) -> None:
        self.version[material] = self.version.get(material, 1) + 1
        self.active.pop(material, None)
        self.add(material)


class AddAlwaysV1A(A):
    def add(self, material: str) -> None:
        self.version[material] = 1
        super().add(material)


class EarlierOverlayA(A):
    """Stores each new run in the earlier-activated pack's overlay."""

    def _fill(self) -> None:
        order = self.order
        self.order = {k: -v for k, v in order.items()}
        try:
            super()._fill()
        finally:
            self.order = order


class ApproveNoFillA(A):
    def approve(self, version: int) -> None:
        self.approved = version


class IgnoresSharingB(B):
    def _fill(self) -> None:
        from links import run_version

        packs: list[Pack] = list(self.active.values())
        for i, p in enumerate(packs):
            for q in packs[i + 1:]:
                version = run_version(p, q, self.approved)
                if version not in self.overlays:
                    self.overlays[version] = run(p, q, self.approved)
                    self.built += 1


CASES = [
    (RemoveNoOpB, "B", [("add", "m0"), ("add", "m1"), ("remove", "m1")]),
    (RebuildNoBumpA, "A", [("add", "m0"), ("add", "m1"), ("rebuild", "m0")]),
    (RebuildActivatesInactiveB, "B", [("add", "m0"), ("rebuild", "m1")]),
    (AddAlwaysV1A, "A", [("add", "m0"), ("add", "m1"), ("remove", "m1"), ("rebuild", "m1"), ("add", "m1")]),
    (EarlierOverlayA, "A", [("add", "m0"), ("add", "m1")]),
    (ApproveNoFillA, "A", [("add", "m0"), ("add", "m6"), ("approve", 2)]),
    (IgnoresSharingB, "B", [("add", "m0"), ("add", "m7")]),
]
