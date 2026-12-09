import tempfile
import unittest
import zipfile
from pathlib import Path

from loaders.statements import taxonomy


class ConceptsTest(unittest.TestCase):
    def test_repo_file_covers_known_versions(self):
        f = taxonomy.concepts_file()
        self.assertEqual(f["versions"], ["2019-10-01", "2022-12-01", "2024-06-30", "2026-01-31"])
        c = taxonomy.concepts()
        self.assertEqual(c["ifrs-full_Assets"]["period"], "instant")
        self.assertEqual(c["ifrs-full_Assets"]["vtype"], "number")
        self.assertTrue(c["ifrs-full_Assets"]["labels"]["ko"])

    def test_versions_in_reads_schema_references(self):
        d = Path(tempfile.mkdtemp())
        z = d / "20260814001092_11012.zip"
        with zipfile.ZipFile(z, "w") as f:
            f.writestr("entity.xsd", '<import schemaLocation="http://dart.fss.or.kr/Resource/Taxonomy/ifrs/2027-03-31/dart_2027-03-31.xsd"/>'
                                     '<import schemaLocation="https://dart.fss.or.kr/Resource/Taxonomy/ifrs/2026-01-31/full_ifrs/x.xsd"/>')
            f.writestr("lab.xml", "dart.fss.or.kr/Resource/Taxonomy/ifrs/2018-01-01/")
        self.assertEqual(taxonomy.versions_in([z]), {"2027-03-31", "2026-01-31"})


if __name__ == "__main__":
    unittest.main()
