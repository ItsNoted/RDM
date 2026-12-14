import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path

import fitz

from catalog_previews import CatalogPreviews,render_first_page


class CatalogPreviewTest(unittest.TestCase):
    def setUp(self):
        with fitz.open() as doc:
            page=doc.new_page(width=600,height=800)
            page.draw_rect(page.rect,fill=(1,0,0),color=(1,0,0))
            page=doc.new_page(width=600,height=800)
            page.draw_rect(page.rect,fill=(0,0,1),color=(0,0,1))
            self.document=doc.tobytes()

    def test_caches_only_png_and_tries_next_pdf_if_first_is_bad(self):
        calls=[]
        good='https://publisher.example/full.pdf'
        bad='https://publisher.example/html.pdf'

        @contextmanager
        def fetch(url,timeout):
            calls.append(url)
            content=self.document if url==good else b'<html>Not a PDF</html>'
            class Response:
                headers={'Content-Length':str(len(content))}
                def iter_content(self,chunk_size):
                    yield content
            yield Response()

        with tempfile.TemporaryDirectory() as tmp:
            cache=Path(tmp)
            store=CatalogPreviews(cache,fetch,render_first_page)
            preview=store.get('public-key',(bad,good))
            self.assertEqual(calls,[bad,good])
            self.assertEqual(list(cache.iterdir()),[preview])
            self.assertEqual(preview.suffix,'.png')
            self.assertEqual(store.get('public-key',(bad,good)),preview)
            self.assertEqual(calls,[bad,good])
            img=fitz.Pixmap(str(preview))
            self.assertEqual((img.width,img.height),(192,256))
            self.assertEqual(tuple(img.pixel(100,100)),(255,0,0))

    def test_size_cap_applies_before_body(self):
        reads=[]; renders=[]
        @contextmanager
        def fetch(url,timeout):
            class Response:
                headers={'Content-Length':str(60*1024*1024)}
                def iter_content(self,chunk_size):
                    reads.append(True)
                    yield b'%PDF-'
            yield Response()
        with tempfile.TemporaryDirectory() as tmp:
            s=CatalogPreviews(tmp,fetch,lambda data: renders.append(True))
            self.assertIsNone(s.get('public-key',('https://publisher.example/huge.pdf',)))
            self.assertEqual(list(Path(tmp).iterdir()),[])
            self.assertEqual((reads,renders),([],[]))
