import unittest
from types import SimpleNamespace
import detector as d
import numpy as np


class Tests(unittest.TestCase):
    def setUp(self):
        img = np.full((280, 410, 3), 250, dtype=np.uint8)
        rng = np.random.default_rng(41)
        a = rng.integers(0, 250, (36, 36, 3))
        n = rng.integers(0, 250, (13, 38, 3))
        for top in (0, 78, 210):
            img[top + 8 : top + 44, 20:56] = a
            img[top + 11 : top + 24, 69:107] = n
        self.f = SimpleNamespace(
            img=img,
            group="sample",
            dpi=96,
            rows=[(0, 0, 410, 78), (0, 78, 410, 210), (0, 210, 410, 380)],
        )
        self.rule = d.calibrate(self.f, (20, 8, 36, 36), (69, 11, 38, 13))

    def hits(self):
        return d.detect(self.f, self.rule)

    def test_consecutive_clip(self):
        self.assertEqual(self.hits(), self.f.rows[:2] + [(0, 210, 410, 280)])

    def test_other_name(self):
        self.f.img[89:102, 69:107] = 123
        self.assertEqual([b[1] for b in self.hits()], [0, 210])

    def test_avatar(self):
        self.f.img[8:44, 20:56] = 190
        self.assertEqual([b[1] for b in self.hits()], [78, 210])

    def test_group(self):
        self.f.group = "different"
        self.assertFalse(self.hits())

    def test_dpi(self):
        self.f.dpi = 120
        self.assertRaises(ValueError, self.hits)

    def test_overlap(self):
        self.f.rows[1] = (0, 77, 410, 210)
        self.assertRaises(ValueError, self.hits)

    def test_scroll(self):
        self.f.img = self.f.img[32:]
        self.f.rows = [(l, t - 32, r, b - 32) for l, t, r, b in self.f.rows]
        self.assertEqual(self.hits(), [(0, 46, 410, 178), (0, 178, 410, 248)])

    def clip(self, changed=False):
        tracker = d.Tracker()
        self.f.ids = (1, 2, 3)
        self.f.img[33:70, 90:160] = 35
        tracker.detect(self.f, self.rule)
        self.f.img = self.f.img[50:]
        if changed:
            self.f.img[:19, 90:160] = 65
        self.f.rows = [(l, t - 50, r, b - 50) for l, t, r, b in self.f.rows]
        return tracker.detect(self.f, self.rule)

    def test_keep_visible_tail(self):
        self.assertEqual(self.clip()[0], (0, 0, 410, 28))

    def test_recycled_id(self):
        self.assertEqual(self.clip(True)[0], (0, 28, 410, 160))

    def test_enter_bottom(self):
        self.f.img = self.f.img[:240]
        self.assertEqual(self.hits()[-1], (0, 210, 410, 240))

    def test_moving_up_and_down(self):
        self.f.ids = (1, 2, 3)
        self.f.img[8:44] = 250
        self.f.img[218:254] = 250
        for delta in (-22, -14, 14, 22):
            self.f.rows = [
                (0, 0, 410, 78 + delta),
                (0, 78 + delta, 410, 210 + delta),
                (0, 210 + delta, 410, 380 + delta),
            ]
            self.f.before = {2: (78 - delta, 210 - delta)}
            self.assertEqual(self.hits(), [(0, 78 + delta, 410, 210 + delta)])


if __name__ == "__main__":
    unittest.main()
