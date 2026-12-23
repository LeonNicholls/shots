import sys
import os
import unittest

# Add parent directory to path to locate prop_shape_classifier
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from prop_shape_classifier import classify_prop_shape

class TestPropShapeClassifier(unittest.TestCase):
    def test_container_classification(self):
        # Container should match cylinder
        self.assertEqual(classify_prop_shape("COFFEE_CUP", "generic disposable convenience-store coffee cup"), "cylinder")
        self.assertEqual(classify_prop_shape("PENNY_JAR", "small clear plastic take-a-penny jar with a few copper coins"), "cylinder")
        self.assertEqual(classify_prop_shape("WINE_BOTTLE", "dusty green wine bottle"), "cylinder")

    def test_money_and_paper_classification(self):
        # Paper items should match flat_rect
        self.assertEqual(classify_prop_shape("DOLLAR_BILL", "heavily crumpled US one-dollar bill"), "flat_rect")
        self.assertEqual(classify_prop_shape("RECEIPT", "crumpled grocery receipt"), "flat_rect")

    def test_coins_and_plates_classification(self):
        # Coins and plates should match disk
        self.assertEqual(classify_prop_shape("LOOSE_CHANGE", "handful of sticky loose coins"), "disk")
        self.assertEqual(classify_prop_shape("PENNY", "single shiny penny"), "disk")
        self.assertEqual(classify_prop_shape("DINNER_PLATE", "ceramic white dinner plate"), "disk")

    def test_books_and_folders_classification(self):
        # Books, folders, clipboards should match thin_box
        self.assertEqual(classify_prop_shape("NOTEBOOK", "leather-bound notebook with yellowed pages"), "thin_box")
        self.assertEqual(classify_prop_shape("CLIPBOARD", "wooden clipboard with a few sheets of paper"), "thin_box")

    def test_spherical_objects_classification(self):
        # Spheres, balls, apples should match sphere
        self.assertEqual(classify_prop_shape("BASEBALL", "dirty baseball with red stitching"), "sphere")
        self.assertEqual(classify_prop_shape("APPLE", "shiny red apple"), "sphere")

    def test_tall_boxes_classification(self):
        # Phones, remotes, weapons should match tall_box
        self.assertEqual(classify_prop_shape("SMARTPHONE", "black smartphone with a cracked screen"), "tall_box")
        self.assertEqual(classify_prop_shape("REMOTECONTROL", "tv remote control"), "tall_box")

    def test_wide_boxes_classification(self):
        # Large boxes, bags, cases should match wide_box
        self.assertEqual(classify_prop_shape("BRIEFCASE", "brown leather briefcase"), "wide_box")
        self.assertEqual(classify_prop_shape("BACKPACK", "heavy canvas backpack"), "wide_box")

    def test_default_fallback_classification(self):
        # Unknown object should fall back to small_object
        self.assertEqual(classify_prop_shape("XYZ_PROP", "some strange alien artifact of unknown shape"), "small_object")

if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
