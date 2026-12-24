import json
import unittest
from unittest.mock import Mock, patch

from tools.atlas import inventory


class InventoryTests(unittest.TestCase):
    def test_pyramid(self):
        self.assertEqual(inventory.tile_count(1, 1, 254), 1)
        self.assertEqual(inventory.tile_count(10956, 10732, 254), 2555)

    @patch.object(inventory.time, "sleep")
    def test_ihc_exports_only_unique_sample_images(self, sleep):
        client = Mock()
        client.get.return_value.content = b"""
        <proteinAtlas><entry><name>Test</name><antibody>
          <tissueExpression technology="IHC" assayType="tissue">
            <data><tissue>Liver</tissue><patient><patientId>private</patientId>
            <assayImage>
              <image imageType="sampleImage"><imageUrl>one</imageUrl></image>
              <image imageType="sampleImage"><imageUrl>one</imageUrl></image>
              <image imageType="other"><imageUrl>two</imageUrl></image>
            </assayImage></patient></data>
          </tissueExpression>
        </antibody></entry></proteinAtlas>"""
        rows = list(inventory.ihc(client, ["ENSG00000111640"]))
        self.assertEqual([r["image"] for r in rows], ["one"])
        self.assertNotIn("private", str(rows))

    @patch.object(inventory, "metadata")
    def test_mouse_pagination_and_supplements(self, metadata):
        def page(plate):
            attrs = dict(
                titles=[dict(title="eHistology Kaufman Atlas Plate " + plate)],
                rightsList=[],
            )
            return json.dumps(
                dict(
                    meta=dict(totalPages=2, total=2),
                    data=[dict(id=plate, attributes=attrs)],
                )
            )

        metadata.side_effect = [page("s1"), page("02")]
        rows = list(inventory.mouse(None))
        self.assertEqual([r["source"] for r in rows], ["https://doi.org/02"])
