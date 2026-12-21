"""Tests for the board model, worklist, and interconnect checks."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import board_model
import dump_design_context as ddc
import worklist

MULTI = {
    "name": "kiosk",
    "layout": "kikit",
    "boards": [
        {
            "id": "shield",
            "sheet": "shield.kicad_sch",
            "kikitRef": "B1",
            "blocks": [
                {"id": "shield.power", "ics": ["LM5060", {"mpn": "SMBJ15A", "research": False}]},
                {"id": "shield.mcu", "ics": ["TCA9548A"]},
            ],
        },
        {
            "id": "ui",
            "sheet": "UI",
            "kikitRef": "B2",
            "blocks": [{"id": "ui.leds", "ics": ["IS31FL3236A", "TCA9548A"]}],
        },
    ],
    "interconnects": [
        {
            "id": "ic-ui",
            "from": {"board": "shield", "connector": "J1", "mpn": "B4B-PH-K-S"},
            "to": {"board": "ui", "connector": "J20"},
            "pins": [
                {"pin": 1, "net": "V5V"},
                {"pin": 2, "net": "GND"},
                {"pin": 3, "net": "SDA", "toPin": 4},
            ],
        }
    ],
}


class BoardModelTests(unittest.TestCase):
    def testLegacyDesignBecomesOneBoard(self) -> None:
        model = board_model.modelFromDict({"name": "gadget", "blocks": [{"id": "power", "ics": ["TPS63802"]}]})
        self.assertTrue(model.legacy)
        self.assertEqual(model.layout, "single")
        self.assertEqual(model.boardIds(), ["gadget"])
        intents = board_model.partIntents(model)
        self.assertEqual([(i.mpn, i.board, i.source) for i in intents], [("TPS63802", "gadget", "power")])
        self.assertEqual(board_model.validate(model), [])

    def testMultiBoardIntentsCoverEveryBoard(self) -> None:
        model = board_model.modelFromDict(MULTI)
        self.assertEqual(model.boardIds(), ["shield", "ui"])
        boardsByMpn: dict[str, set[str]] = {}
        for intent in board_model.partIntents(model):
            boardsByMpn.setdefault(intent.mpn, set()).add(intent.board)
        self.assertEqual(boardsByMpn["TCA9548A"], {"shield", "ui"})
        self.assertEqual(boardsByMpn["IS31FL3236A"], {"ui"})
        self.assertEqual(boardsByMpn["B4B-PH-K-S"], {"shield"})
        self.assertEqual(board_model.unchosenInterconnectEnds(model), [("ic-ui", "to", "ui")])

    def testLayoutDefaults(self) -> None:
        raw = {"boards": [{"id": "a"}, {"id": "b"}]}
        self.assertEqual(board_model.modelFromDict(raw).layout, "kikit")
        raw = {"boards": [{"id": "a", "projectDir": "a"}, {"id": "b", "projectDir": "b"}]}
        self.assertEqual(board_model.modelFromDict(raw).layout, "projects")
        self.assertEqual(board_model.modelFromDict({"boards": [{"id": "a"}]}).layout, "single")

    def testValidateCatchesProblems(self) -> None:
        raw = {
            "layout": "kikit",
            "boards": [
                {"id": "a", "blocks": [{"id": "power"}]},
                {"id": "b", "blocks": [{"id": "power"}]},
            ],
            "interconnects": [{"id": "x", "from": {"board": "a"}, "to": {"board": "c"}}],
        }
        problems = board_model.validate(board_model.modelFromDict(raw))
        joined = "\n".join(problems)
        self.assertIn("block id 'power'", joined)
        self.assertIn("no kikitRef", joined)
        self.assertIn("to.board 'c'", joined)

    def testPartBoardsResolution(self) -> None:
        model = board_model.modelFromDict(MULTI)
        self.assertEqual(board_model.partBoards({"boards": ["shield", {"board": "ui", "qty": 2}]}, model), ["shield", "ui"])
        self.assertEqual(board_model.partBoards({"block": "ui.leds"}, model), ["ui"])
        self.assertEqual(board_model.partBoards({"board": "shield"}, model), ["shield"])
        self.assertEqual(board_model.partBoards({}, model), [])
        single = board_model.modelFromDict({"name": "solo"})
        self.assertEqual(board_model.partBoards({}, single), ["solo"])

    def testNamesMatch(self) -> None:
        self.assertTrue(board_model.namesMatch("bq25895", "BQ25895RTWR"))
        self.assertTrue(board_model.namesMatch("ESP32-S3-WROOM-1(N8R8)", "ESP32-S3-WROOM-1-N8R8"))
        self.assertFalse(board_model.namesMatch("LM50", "LM5060"))
        self.assertTrue(board_model.namesMatch("74AHCT1G125", "SN74AHCT1G125DBVR"))
        self.assertFalse(board_model.namesMatch("AHCT1G", "SN74AHCT1G125DBVR"))

    def testKicadTargetsForProjectsLayout(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "boards" / "a").mkdir(parents=True)
            (root / "boards" / "b").mkdir(parents=True)
            model = board_model.modelFromDict(
                {"boards": [{"id": "a", "projectDir": "boards/a"}, {"id": "b", "projectDir": "boards/b"}]}
            )
            targets = board_model.kicadProjectTargets(root, model)
            self.assertEqual([t[0] for t in targets], ["a", "b"])
            self.assertEqual(board_model.kicadProjectTargets(root, model, "b")[0][1], (root / "boards" / "b").resolve())
            with self.assertRaises(ValueError):
                board_model.kicadProjectTargets(root, model, "zzz")
            kikit = board_model.modelFromDict(MULTI)
            self.assertEqual(board_model.kicadProjectTargets(root, kikit), [(None, root)])


class WorklistTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "design.yaml").write_text(yaml.safe_dump(MULTI), encoding="utf-8")
        bom = {
            "parts": [
                {"symbol": "LM5060", "mpn": "LM5060", "lcsc": "C1", "boards": ["shield"], "status": "ic-locked"},
                {"symbol": "TCA9548A", "mpn": "TCA9548A", "lcsc": "C2", "boards": ["shield", "ui"], "status": "ic-locked"},
                {"symbol": "SMBJ15A", "mpn": "SMBJ15A", "lcsc": "C3", "board": "shield", "status": "ic-locked"},
            ]
        }
        (self.root / "bom-targets.yaml").write_text(yaml.safe_dump(bom), encoding="utf-8")
        datasheets = self.root / "datasheets"
        (datasheets / "extracted" / "lm5060").mkdir(parents=True)
        (datasheets / "lm5060.pdf").write_bytes(b"%PDF")
        (datasheets / "extracted" / "lm5060" / "manifest.yaml").write_text("sha256: x\n", encoding="utf-8")
        (datasheets / "TCA9548A.pdf").write_bytes(b"%PDF")
        research = self.root / "research" / "LM5060"
        research.mkdir(parents=True)
        (research / "overview.md").write_text("# LM5060 — overview\n", encoding="utf-8")
        (research / "pins.md").write_text("# <MPN> — pins\n", encoding="utf-8")

    def tearDown(self) -> None:
        self.temp.cleanup()

    def items(self) -> dict[str, worklist.WorkItem]:
        _, items = worklist.buildWorklist(self.root)
        return {item.mpn: item for item in items}

    def testPhasesAcrossBoards(self) -> None:
        items = self.items()
        self.assertEqual(items["IS31FL3236A"].phase, "ic")
        self.assertEqual(items["IS31FL3236A"].boards, ["ui"])
        self.assertEqual(items["TCA9548A"].phase, "datasheet")
        self.assertEqual(items["TCA9548A"].boards, ["shield", "ui"])
        self.assertEqual(items["LM5060"].phase, "research")
        self.assertEqual(items["LM5060"].researchState, "partial")
        self.assertEqual(items["LM5060"].missingResearch, ["pins.md", "passives-required.md"])

    def testResearchOptOutAndConnectors(self) -> None:
        items = self.items()
        self.assertEqual(items["SMBJ15A"].researchState, "n/a")
        self.assertEqual(items["SMBJ15A"].phase, "datasheet")
        self.assertEqual(items["B4B-PH-K-S"].kind, "connector")
        self.assertFalse(items["B4B-PH-K-S"].research)

    def testFilterAndRender(self) -> None:
        model, items = worklist.buildWorklist(self.root)
        uiOnly = worklist.filterItems(items, "ui", None)
        self.assertEqual({item.mpn for item in uiOnly}, {"IS31FL3236A", "TCA9548A"})
        research = worklist.filterItems(items, None, "research")
        self.assertEqual([item.mpn for item in research], ["LM5060"])
        text = worklist.renderTable(model, items, [], board_model.unchosenInterconnectEnds(model))
        self.assertIn("ic-ui to (ui)", text)
        self.assertIn("shield:", text)
        self.assertIn("ui:", text)
        loaded = yaml.safe_load(worklist.renderYaml(model, items, [], []))
        self.assertEqual(loaded["layout"], "kikit")

    def testIntentShorthandMergesWithLockedMpn(self) -> None:
        (self.root / "design.yaml").write_text(
            yaml.safe_dump({"name": "solo", "blocks": [{"id": "io", "ics": ["74AHCT1G125"]}]}), encoding="utf-8"
        )
        bom = {"parts": [{"mpn": "SN74AHCT1G125DBVR", "lcsc": "C7484", "status": "ic-locked"},
                         {"mpn": "B2B-PH-K-S", "role": "JST header", "status": "ic-locked"}]}
        (self.root / "bom-targets.yaml").write_text(yaml.safe_dump(bom), encoding="utf-8")
        _, items = worklist.buildWorklist(self.root)
        byMpn = {item.mpn: item for item in items}
        self.assertEqual(set(byMpn), {"SN74AHCT1G125DBVR", "B2B-PH-K-S"})
        self.assertTrue(byMpn["SN74AHCT1G125DBVR"].locked)
        self.assertEqual(byMpn["B2B-PH-K-S"].kind, "connector")
        self.assertFalse(byMpn["B2B-PH-K-S"].research)

    def testLegacySingleBoardProject(self) -> None:
        (self.root / "design.yaml").write_text(
            yaml.safe_dump({"name": "solo", "blocks": [{"id": "power", "ics": ["LM5060"]}]}), encoding="utf-8"
        )
        model, items = worklist.buildWorklist(self.root)
        byMpn = {item.mpn: item for item in items}
        self.assertEqual(model.boardIds(), ["solo"])
        self.assertIn("solo", byMpn["LM5060"].boards)
        # Locked parts that design.yaml no longer lists still show up.
        self.assertIn("TCA9548A", byMpn)


def comp(ref: str, sheet: str) -> dict:
    return {"reference": ref, "sheet": sheet, "isMajorIc": ref.startswith("U"), "value": "", "lcsc": "", "libId": ""}


def net(name: str, *nodes: tuple[str, str]) -> dict:
    return {"name": name, "nodes": [{"reference": r, "pin": p} for r, p in nodes]}


class InterconnectCheckTests(unittest.TestCase):
    def model(self) -> board_model.DesignModel:
        raw = dict(MULTI)
        raw["interconnects"] = [
            {
                "id": "ic-ui",
                "from": {"board": "shield", "connector": "J1"},
                "to": {"board": "ui", "connector": "J20"},
                "pins": [
                    {"pin": 1, "net": "V5V"},
                    {"pin": 2, "net": "GND"},
                    {"pin": 3, "net": "SDA", "toPin": 4},
                ],
            }
        ]
        return board_model.modelFromDict(raw)

    def parsed(self) -> dict:
        return {
            "components": [comp("J1", "/shield/"), comp("U1", "/shield/power/"), comp("J20", "/UI/"), comp("U5", "/UI/")],
            "nets": [
                net("/V5V", ("J1", "1"), ("J20", "1"), ("U1", "3")),
                net("/shield/GND", ("J1", "2"), ("U1", "4")),
                net("/UI/GND", ("J20", "2"), ("U5", "7")),
                net("/SDA", ("J1", "3"), ("J20", "3")),
                net("/UI/SCL", ("J20", "4"), ("U5", "1")),
                net("/LEAK", ("U1", "9"), ("U5", "9")),
            ],
        }

    def testAssignBoardsBySheetNameOrFile(self) -> None:
        parsed = self.parsed()
        hierarchy = [{"name": "shield", "file": "shield.kicad_sch"}, {"name": "UI", "file": "ui.kicad_sch"}]
        ddc.assignBoards(parsed, hierarchy, self.model())
        self.assertEqual({c["reference"]: c["board"] for c in parsed["components"]}, {"J1": "shield", "U1": "shield", "J20": "ui", "U5": "ui"})

    def testPinVerdicts(self) -> None:
        parsed = self.parsed()
        ddc.assignBoards(parsed, [{"name": "shield", "file": "shield.kicad_sch"}, {"name": "UI", "file": "ui.kicad_sch"}], self.model())
        rows = ddc.checkInterconnects(self.model(), {"shield": parsed, "ui": parsed})
        verdicts = {row["pin"]: row["verdict"] for row in rows}
        self.assertEqual(verdicts["J1.1 → J20.1"], "ok")
        self.assertEqual(verdicts["J1.2 → J20.2"], "warning")   # GND names match but not joined at root
        self.assertEqual(verdicts["J1.3 → J20.4"], "blocker")   # J20.4 carries SCL, not the SDA from J1.3

    def testMissingConnectorIsBlocker(self) -> None:
        parsed = self.parsed()
        parsed["components"] = [c for c in parsed["components"] if c["reference"] != "J20"]
        ddc.assignBoards(parsed, [{"name": "shield", "file": "shield.kicad_sch"}, {"name": "UI", "file": "ui.kicad_sch"}], self.model())
        rows = ddc.checkInterconnects(self.model(), {"shield": parsed, "ui": parsed})
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["verdict"], "blocker")
        self.assertIn("J20 not found", rows[0]["detail"])

    def testSeparateProjectsCompareByName(self) -> None:
        self.assertEqual(ddc.pinVerdict("/V5V", "/V5V", "V5V", "V5V", wired=False), ("ok", ""))
        self.assertEqual(ddc.pinVerdict("/V5V", "/GND", "V5V", "V5V", wired=False)[0], "blocker")
        self.assertEqual(ddc.pinVerdict("", "/GND", "GND", "GND", wired=False)[0], "blocker")
        # Per-end names: shield port 2 feeds a satellite drawn once.
        self.assertEqual(ddc.pinVerdict("/shield/UI2_SDA", "/UI/SDA", "UI2_SDA", "SDA", wired=False), ("ok", ""))

    def testWiredAtRootFalseComparesByName(self) -> None:
        raw = dict(MULTI)
        raw["interconnects"] = [
            {
                "id": "ic-ui-2",
                "wiredAtRoot": False,
                "from": {"board": "shield", "connector": "J1"},
                "to": {"board": "ui", "connector": "J20"},
                "pins": [{"pin": 2, "fromNet": "GND", "toNet": "GND"}],
            }
        ]
        model = board_model.modelFromDict(raw)
        parsed = self.parsed()
        ddc.assignBoards(parsed, [{"name": "shield", "file": "shield.kicad_sch"}, {"name": "UI", "file": "ui.kicad_sch"}], model)
        rows = ddc.checkInterconnects(model, {"shield": parsed, "ui": parsed})
        self.assertEqual(rows[0]["verdict"], "ok")

    def testCrossBoardNetOutsideInterconnect(self) -> None:
        parsed = self.parsed()
        ddc.assignBoards(parsed, [{"name": "shield", "file": "shield.kicad_sch"}, {"name": "UI", "file": "ui.kicad_sch"}], self.model())
        rows = ddc.crossBoardNets(parsed, self.model())
        self.assertEqual([row["net"] for row in rows], ["/LEAK"])


if __name__ == "__main__":
    unittest.main()
