import os, sys, tempfile, unittest

sys.path[:0] = [os.path.join(os.path.dirname(__file__), "..", ".."), os.path.join(os.path.dirname(__file__), "..", "..", "core")]
from core import imageread as ir
from PIL import Image


class Ctl:
    pending_attachments = []


class TestImageRead(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        ir.reset()

    def tearDown(self):
        ir.reset()

    def _img(self, name, fmt, size=(2000, 1000), mode="RGB"):
        p = os.path.join(self.d, name)
        Image.new(mode, size, (200, 30, 30) if mode == "RGB" else None).save(p, fmt)
        return p

    def test_formats_detected_by_header(self):
        for n, f in (("a.png", "PNG"), ("b.jpg", "JPEG"), ("c.webp", "WEBP"), ("d.gif", "GIF"), ("e.bmp", "BMP")):
            self.assertTrue(ir.looks_like_image(self._img(n, f, (50, 50))), n)

    def test_fake_extension_and_text(self):
        t = os.path.join(self.d, "fake.png")
        open(t, "w").write("hello")
        self.assertFalse(ir.looks_like_image(t))
        self.assertFalse(ir.looks_like_image(os.path.join(self.d, "missing.png")))
        real = self._img("real.dat", "PNG", (20, 20))
        self.assertTrue(ir.looks_like_image(real))

    def test_attach_shrinks_and_queues(self):
        c = Ctl()
        r = ir.attach(self._img("big.png", "PNG"), c)
        self.assertIn("Image attached", r)
        self.assertEqual(len(c.pending_attachments), 1)
        with Image.open(c.pending_attachments[0]) as im:
            self.assertEqual(max(im.size), 1024)

    def test_alpha_png(self):
        p = os.path.join(self.d, "al.png")
        Image.new("RGBA", (64, 64), (0, 0, 0, 0)).save(p)
        c = Ctl()
        self.assertIn("Image attached", ir.attach(p, c))

    def test_cap_of_three(self):
        c = Ctl()
        p = self._img("x.png", "PNG", (40, 40))
        for _ in range(3):
            self.assertIn("Image attached", ir.attach(p, c))
        self.assertIn("limit reached", ir.attach(p, c))
        ir.reset()
        self.assertIn("Image attached", ir.attach(p, c))

    def test_corrupt_file_no_crash(self):
        p = os.path.join(self.d, "bad.png")
        open(p, "wb").write(b"\x89PNG\r\n\x1a\n" + b"junk" * 10)
        c = Ctl()
        r = ir.attach(p, c)
        self.assertTrue(r.startswith("ERROR"))
        self.assertEqual(c.pending_attachments, [])

    def test_no_controller(self):
        self.assertTrue(ir.attach(self._img("n.png", "PNG", (10, 10)), None).startswith("ERROR"))

    def test_too_large(self):
        old = ir.MAX_BYTES
        ir.MAX_BYTES = 10
        try:
            self.assertIn("too large", ir.attach(self._img("l.png", "PNG", (100, 100)), Ctl()))
        finally:
            ir.MAX_BYTES = old


if __name__ == "__main__":
    unittest.main()
