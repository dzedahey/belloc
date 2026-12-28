"""Дадатковыя ключы лакалізацыі з Mono і кароткія надпісы ў сцэнах."""
import struct
import unittest
from unittest import mock

from belloc import catalog, payload
from belloc.engines import unity_textasset_csv as engine
from belloc.engines.unity_textasset_csv import managed, scene_text, textasset_csv as csv


def assembly(heap):
    # Сінтэтычныя метаданыя з двума патокамі і пустым нулявым радком.
    header = b"BSJB" + bytes(12) + struct.pack("<HH", 0, 2)
    header += bytes(8) + b"#Blob\0\0\0"
    header += struct.pack("<II", 48, len(heap) + 1) + b"#US\0"
    return b"prefix__" + header + b"\0" + heap


def literal(s):
    data = s.encode("utf-16-le") + b"\x01"
    n = len(data)
    if n < 128:
        return bytes([n]) + data
    if n < 16384:
        return (n | 0x8000).to_bytes(2, "big") + data
    return (n | 0xc0000000).to_bytes(4, "big") + data


class ManagedStringsTest(unittest.TestCase):
    def test_sizes_and_padding(self):
        texts = ["слова", "я" * 64, "z" * 8192]
        data = assembly(b"".join(map(literal, texts)) + bytes(3))
        self.assertEqual(list(managed.user_strings(data)), texts)

    def test_broken_metadata(self):
        for data in (b"", b"BSJB" + bytes(14), assembly(b"\xe1"), assembly(b"\x80"),
                     assembly(b"\x04grid"), assembly(b"\x05a"), assembly(literal("ok"))[:-1]):
            with self.assertRaises(ValueError):
                list(managed.user_strings(data))

    def test_only_wanted_keys_and_exact_case(self):
        strings = ["word", "WORD", "<abc> Hello there?", "other", "unused"]
        data = assembly(b"".join(map(literal, strings)))
        rows = [(0, "t", t, {"en": t}, "") for t in ("WORD", "other")]
        config = {"scenes": {"managed_hashes": list(map(csv.key_hash, [
            "word", "WORD", "Hello there?", "other"]))}}
        with mock.patch.object(scene_text, "scan", return_value={"sign": ["object"]}), \
                mock.patch("builtins.open", mock.mock_open(read_data=data)):
            result = csv.scan_scenes(config, "en", rows, "test")
        self.assertEqual(set(result), {"sign", "word", "Hello there?"})

    def test_schema_for_managed_only(self):
        loc = mock.Mock(source_lang="en")
        loc.section.return_value = {"scenes": {}}
        self.assertNotIn("schema", engine.payload(loc))
        loc.section.return_value["scenes"]["managed_hashes"] = [csv.key_hash("word")]
        schema = engine.payload(loc)["schema"]
        entry = {"engine": engine.NAME, "payload_schema": schema}
        self.assertTrue(catalog.supported(entry))
        with mock.patch.object(payload, "SCHEMA", 7):
            self.assertFalse(catalog.supported(entry))


class SceneInputsTest(unittest.TestCase):
    def test_short_fragment_by_hash(self):
        config = {"scenes": {"include_hashes": [csv.key_hash("X---")]}}
        env = mock.Mock()
        env.objects = []
        for t in ["X---", "Y---", "A8B", "C__D", "00101", "X_1", "12\n34"]:
            obj = mock.Mock()
            obj.type.name = "TextMesh"
            obj.read.return_value.m_Text = t
            obj.read.return_value.m_GameObject.read.return_value.m_Name = "obj"
            env.objects.append(obj)
        with mock.patch.object(scene_text, "scene_files", return_value=["level1"]), \
                mock.patch.object(scene_text.UnityPy, "load", return_value=env):
            result = csv.scan_scenes(config, "en", [], "test")
        self.assertEqual(set(result), {"X---", "A8B", "C__D"})

    def test_input_in_table(self):
        text = "note,id,ENGLISH,RUSSIAN\n"
        out = scene_text.append_rows(text, ["note", "id", "ENGLISH", "RUSSIAN"],
                                     {"en": 2, "target": 3}, [("word", "слова")], csv.escape)
        self.assertEqual(out, text + ",,word,слова\n")
