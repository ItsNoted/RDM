import io
import json
import tempfile
import zipfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from PIL import Image

import comic_catalog
import comic_pdf
import comic_cbr


class CuratedCbrTests(TestCase):
    def test_publisher_runs_and_legacy_feed_stay_separate(self):
        rows=comic_catalog.read(comic_catalog.CBR_BUNDLE,cbr=True)
        self.assertEqual({s.get('catalog_id'):len(s['issues']) for s in rows},{901:7,902:8})
        self.assertEqual(sum(i['url'].split('?')[0].endswith('.cbr') for s in rows for i in s['issues']),6)
        for s in rows:
            self.assertTrue((comic_catalog.BUNDLE.parent/s['cover'].lstrip('/')).is_file())
        with self.assertRaises(ValueError):
            comic_catalog.parse(json.dumps({'version':1,'series':rows}))

    def test_mixed_series_saves_and_reads_cbz_without_touching_pdfs(self):
        with tempfile.TemporaryDirectory() as scratch:
            root=Path(scratch)
            data=root/'data';data.mkdir()
            series=next(s for s in comic_pdf.collection(root/'comics',data) if s.get('catalog_id')==901)
            self.assertFalse(series['added'])
            comic_catalog.enable(data,series['slug'])
            series=next(s for s in comic_pdf.collection(root/'comics',data) if s.get('catalog_id')==901)
            self.assertTrue(series['added'])
            a,b=series['issues'][0],series['issues'][4]
            self.assertEqual((a['format'],a['dest'].suffix,b['format'],b['dest'].suffix),('PDF','.pdf','CBZ','.cbz'))
            body=comic_cbr.MAGIC[0]+b'synthetic'
            class Response:
                headers={'Content-Length':str(len(body))}
                def __enter__(self):return self
                def __exit__(self,*args):pass
                def iter_content(self,size):yield body
            def convert(src,dst,count):
                self.assertEqual(src.read_bytes(),body)
                self.assertEqual(count,b['pages'])
                with io.BytesIO() as out:
                    Image.new('RGB',(8,8),'navy').save(out,format='PNG')
                    with zipfile.ZipFile(dst,'x') as z:
                        for i in range(1,count+1):z.writestr(f'{i:04d}.png',out.getvalue())
            with patch.object(comic_cbr,'convert',convert):
                comic_pdf.save(b,lambda *args,**kwargs:Response(),lambda n:None)
            self.assertFalse(a['dest'].exists())
            self.assertEqual(comic_pdf.reader(b)['pages'],80)
            self.assertEqual(comic_pdf.page(b,80).media_type,'image/png')
            self.assertEqual(comic_pdf.file(b).media_type,'application/vnd.comicbook+zip')
            self.assertEqual(list(b['dest'].parent.iterdir()),[b['dest']])

    def test_invalid_input_does_not_publish_a_file(self):
        with tempfile.TemporaryDirectory() as scratch:
            root=Path(scratch)
            source=root/'wrong.cbr';source.write_bytes(b'Not a RAR')
            with self.assertRaises(ValueError):comic_cbr._convert(source,root/'out.cbz',2)
            self.assertFalse((root/'out.cbz').exists())
