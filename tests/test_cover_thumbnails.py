import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

import cover_thumbnails
from test_mdm import m, signed_in


class DisplayCoverTests(unittest.TestCase):
    def test_local_derivatives_are_dpr_bounded_cacheable_and_do_not_change_original(self):
        with tempfile.TemporaryDirectory() as tmp, signed_in() as client:
            directory=Path(tmp)
            original=directory/'42.png'
            Image.new('RGB',(800,1120),'#987456').save(original)
            before=hashlib.sha256(original.read_bytes()).digest()
            with patch.multiple(m,COVERS=directory,cover_variants=cover_thumbnails.CoverThumbnails(directory/'thumbs')):
                r=client.get('/api/cover/42?thumb=192')
                self.assertEqual(r.status_code,200)
                self.assertEqual(r.headers['content-type'],'image/webp')
                self.assertEqual(Image.open(io.BytesIO(r.content)).size,(192,269))
                self.assertEqual(client.get('/api/cover/42?thumb=192',headers={'If-None-Match':r.headers['etag']}).status_code,304)
                r2=client.get('/api/cover/42?thumb=384')
                self.assertEqual(Image.open(io.BytesIO(r2.content)).size,(384,538))
                r3=client.get('/api/cover/42')
                self.assertEqual(r3.headers['content-type'],'image/png')
                self.assertEqual(hashlib.sha256(r3.content).digest(),before)
                self.assertEqual(client.get('/api/cover/42?thumb=123456').content,r3.content)
                self.assertEqual(client.get('/api/cover/41?thumb=192').status_code,404)
                Image.new('RGB',(300,450),'#abcdef').save(original)
                changed=client.get('/api/cover/42?thumb=192',headers={'If-None-Match':r.headers['etag']})
                self.assertEqual(changed.status_code,200)
                self.assertNotEqual(changed.headers['etag'],r.headers['etag'])

    def test_cache_evicts_old_variants_and_original_source_handles_bad_images(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(cover_thumbnails,'MAX_ENTRIES',2):
            root=Path(tmp)
            cache=cover_thumbnails.CoverThumbnails(root/'thumbs')
            for index in range(4):
                source=root/f'{index}.png'
                Image.new('RGB',(256,400),'red').save(source)
                self.assertIsNotNone(cache.variant(source,index,192))
            self.assertEqual(len(list((root/'thumbs').glob('*.webp'))),2)
            invalid=root/'invalid.png';invalid.write_bytes(b'broken')
            self.assertIsNone(cache.variant(invalid,98,192))

    def test_official_episode_thumbnail_keys_match_their_issue_and_preserve_original_url(self):
        with signed_in() as client:
            data=client.get('/api/comics').json()
            rows=data['issues']
            self.assertGreaterEqual(len(rows),39)
            for row in rows:
                n=row['number']
                self.assertIn(f'E{n:02d}',row['cover'])
                if n in range(1,40):
                    self.assertRegex(row['thumbnail'],rf'^https://www\.peppercarrot\.com/cache/gfx_Pepper-and-Carrot_by-David-Revoy_E{n:02d}_480x399px_89q_\d+\.jpg$')
