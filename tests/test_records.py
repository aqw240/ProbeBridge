import json
import tempfile
import unittest
from pathlib import Path

from probebridge.records import InputError, documents, open_pcb


class RecordTests(unittest.TestCase):
    def parse(self, *lines):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "sample.epcb2"
            path.write_text("\n".join(lines), encoding="utf-8-sig")
            return documents(path)

    def test_incremental_log(self):
        a = '{"type":"DOCHEAD"}||{"docType":"PCB","uuid":"1","client":"a"}|'
        b = a.replace('"a"', '"b"')
        rec = '{"type":"PAD","id":"t||x","ticket":4}||'
        doc = self.parse(
            b, rec + '{"num":"old"}|', a, rec + '{"num":"T||1"}|', rec.replace("4", "3") + '""|'
        )
        self.assertEqual(doc["PCB", "1"]["PAD", "t||x"].data["num"], "T||1")
        for end in ("", "|", '""|'):
            doc = self.parse(a, rec + "{}|", rec.replace("4", "5") + end)
            self.assertEqual(doc["PCB", "1"], {})

    def test_bad_records(self):
        for line in (
            '{"type":"LINE"}||{}|',
            '{"type":"DOCHEAD"}||oops|',
            '{"type":"DOCHEAD"}||{}|',
            "foo",
        ):
            with self.assertRaisesRegex(InputError, "sample.epcb2:1"):
                self.parse(line)

    def test_project(self):
        root = Path(__file__).resolve().parents[1] / "examples/base"
        file, docs, index = open_pcb(root)
        self.assertEqual(file.name, "Lamp-base.epcb2")
        self.assertEqual(index.name, "base.eprj3")
        self.assertEqual(sum(1 for k, _ in next(iter(docs.values())) if k == "PAD"), 19)
        with self.assertRaises(InputError):
            open_pcb(root, "wrong")
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory)
            (target / "pcb").mkdir()
            (target / "pcb" / file.name).write_bytes(file.read_bytes())
            (target / index.name).write_text(
                json.dumps({"profile": {"pcbs": {"bad": {}}}}), encoding="utf-8"
            )
            with self.assertRaisesRegex(InputError, "UUID"):
                open_pcb(target)
