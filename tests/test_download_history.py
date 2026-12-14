from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import fitz
from fastapi.testclient import TestClient

from test_mdm import m, signed_in


class DownloadHistory(TestCase):
    def test_opt_in_hides_only_completions_and_keeps_saved_pdfs(self):
        with TemporaryDirectory() as tmp, patch.object(m, 'DB', Path(tmp) / 'history.sqlite3'), \
                patch.object(m, 'ROOT', Path(tmp)), patch.object(m.initial_scanner, 'start'), \
                patch.object(m.daily_scanner, 'start'):
            m.init()
            with TestClient(m.app, base_url='http://localhost') as guest:
                self.assertEqual(guest.put('/api/jobs/auto-clear-completed', json={'enabled': True}).status_code, 401)
            with fitz.open() as doc:
                doc.new_page().insert_text((50, 50), 'Download history fixture')
                pdf = doc.tobytes()

            class Response:
                url = 'https://example.com/test.pdf'
                headers = {'Content-Type': 'application/pdf', 'Content-Length': str(len(pdf))}

                def __enter__(self):
                    return self

                def __exit__(self, *args):
                    pass

                def iter_content(self, *_):
                    yield pdf

            with signed_in() as client, patch.object(m, 'fetch', return_value=Response()), \
                    patch.object(m, 'schedule_download', side_effect=lambda jid, iid, dest:
                                 m.download(jid, iid, dest, m.threading.Event())):
                endpoint = '/api/jobs/auto-clear-completed'
                state = lambda: client.get('/api/state').json()
                self.assertFalse(state()['auto_clear_completed_downloads'])
                self.assertEqual(client.put(endpoint, json={'enabled': 'true'}).status_code, 422)

                def add(n):
                    iid = m.issue(None, 'Archive fixture', f'Issue {n}', '2026',
                                  f'https://example.com/archive-{n}.pdf')
                    result = client.post(f'/api/download/{iid}')
                    self.assertEqual(result.status_code, 200, result.text)
                    jid = result.json()['id']
                    self.assertEqual(client.get(f'/api/read/{iid}').content, pdf)
                    return jid, iid

                old, old_issue = add(1)
                failed = m.sql("INSERT INTO jobs(issue_id,status) VALUES(?,'failed')", (old_issue,))
                queued = m.sql("INSERT INTO jobs(issue_id,status) VALUES(?,'queued')", (old_issue,))
                visible = lambda: {job['id'] for job in state()['jobs']}
                self.assertEqual(visible(), {old, failed, queued})
                self.assertEqual(client.put(endpoint, json={'enabled': True}).json(), {'enabled': True})
                self.assertTrue(state()['auto_clear_completed_downloads'])
                self.assertEqual(visible(), {failed, queued})
                self.assertEqual(client.get(f'/api/read/{old_issue}').content, pdf)

            with signed_in() as client, patch.object(m, 'fetch', return_value=Response()), \
                    patch.object(m, 'schedule_download', side_effect=lambda jid, iid, dest:
                                 m.download(jid, iid, dest, m.threading.Event())):
                self.assertTrue(state()['auto_clear_completed_downloads'])
                hidden, iid = add(2)
                self.assertNotIn(hidden, visible())
                self.assertEqual(m.sql('SELECT status,history_hidden FROM jobs WHERE id=?', (hidden,), True),
                                 {'status': 'complete', 'history_hidden': 1})
                self.assertEqual(client.put(endpoint, json={'enabled': False}).json(), {'enabled': False})
                future, _ = add(3)
                self.assertEqual(visible(), {failed, queued, future})
                self.assertEqual(client.get(f'/api/read/{iid}').content, pdf)
