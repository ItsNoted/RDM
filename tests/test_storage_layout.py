import sqlite3
import tempfile
from pathlib import Path
from threading import Event
from unittest import TestCase
from unittest.mock import patch
import fitz
import storage_layout as layout
from test_mdm import m, signed_in

class StorageLayout(TestCase):
    def test_optional_extra_uses_publication_extras_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            extra={'publication':'ShopNotes','title':'Optional extra: Issue #25','date':'1996-01'}
            self.assertEqual(layout.desired_path(root,root,extra),root/'ShopNotes'/'Extras'/'ShopNotes - 1996-01 - Issue #25.pdf')
            self.assertEqual(layout.desired_path(root,root,dict(extra,title='Issue #26')).parent,root/'ShopNotes'/'1996')
            (root/'ShopNotes').mkdir()
            (root/'ShopNotes'/'Extras').symlink_to(root,target_is_directory=True)
            with self.assertRaises(ValueError):
                layout.desired_path(root,root,extra)

    def test_names_and_safe_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            tests=[
              ('Issue 130','2023-06','2023','The MagPi - 2023-06 - Issue 130.pdf'),
              ('Spring–Summer 2026','2026','2026','The MagPi - Spring–Summer 2026.pdf'),
              ('January/February 2024','2024-02','2024','The MagPi - January–February 2024.pdf'),
              ('September/October','2023-10','2023','The MagPi - September–October 2023.pdf'),
              ('Fall 2024','','2024','The MagPi - Fall 2024.pdf'),
              ('Issue 3','','Unknown year','The MagPi - Issue 3.pdf')]
            for title,date,year,name in tests:
                rec=dict(publication='The MagPi',title=title,date=date)
                self.assertEqual(layout.desired_path(root,root,rec),root/'The MagPi'/year/name)
            with self.assertRaises(ValueError):
                layout.desired_path(root,root/'..',rec)
            target=root/'other';target.mkdir()
            (root/'The MagPi').symlink_to(target)
            with self.assertRaises(ValueError):
                layout.desired_path(root,root,rec)

    def test_offline_migration_keeps_bytes_and_never_overwrites(self):
        with tempfile.TemporaryDirectory() as tmp, sqlite3.connect(':memory:') as db:
            root=Path(tmp)
            old=root/'Custom'/'Magazine'/'old.pdf';old.parent.mkdir(parents=True);old.write_bytes(b'%PDF-original')
            collision=old.parent/'2026'/'Magazine - Winter 2026.pdf'
            collision.parent.mkdir();collision.write_bytes(b'%PDF-protected')
            db.executescript('CREATE TABLE issues(id INTEGER PRIMARY KEY,publication,title,date,local_path); CREATE TABLE jobs(id INTEGER PRIMARY KEY,issue_id,status,destination);')
            db.execute('INSERT INTO issues VALUES(1,?,?,?,?)',('Magazine','Winter 2026','2026',str(old)))
            db.execute('INSERT INTO jobs VALUES(1,1,"complete",?)',(str(root/'Custom'),));db.commit()
            result=layout.migrate(db,root)
            self.assertEqual(result,{'moved':1,'missing':0,'retained_old_links':0})
            new=Path(db.execute('SELECT local_path FROM issues').fetchone()[0])
            self.assertEqual(new.parent,collision.parent);self.assertNotEqual(new,collision)
            self.assertEqual(new.read_bytes(),b'%PDF-original')
            self.assertEqual(collision.read_bytes(),b'%PDF-protected')
            self.assertFalse(old.exists())
            self.assertEqual(layout.migrate(db,root)['moved'],0)

    def test_real_worker_saves_pdf_and_reader_opens(self):
        item=m.issue(None,'Layout Fixture','Spring/Summer 2026','2026','https://example.com/layout-fixture.pdf')
        jid=m.sql('INSERT INTO jobs(issue_id,status,destination) VALUES(?,?,?)',(item,'queued',str(m.ROOT)))
        with fitz.open() as doc:
            pg=doc.new_page();pg.insert_text((60,60),'Seasonal fixture text');blob=doc.tobytes()
        class Response:
            headers={'Content-Type':'application/pdf','Content-Length':str(len(blob))}
            def __enter__(self):return self
            def __exit__(self,*args):return None
            def iter_content(self,*args):yield blob
        with patch.object(m,'fetch',return_value=Response()):
            m.download(jid,item,str(m.ROOT),Event())
        row=m.sql('SELECT local_path FROM issues WHERE id=?',(item,),True)
        self.assertEqual(Path(row['local_path']).relative_to(m.ROOT),Path('Layout Fixture/2026/Layout Fixture - Spring–Summer 2026.pdf'))
        with signed_in() as client:
            self.assertEqual(client.get('/files').status_code,200)
            self.assertEqual(client.get(f'/api/read/{item}').content,blob)
