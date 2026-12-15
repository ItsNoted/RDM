from html.parser import HTMLParser
from unittest import TestCase
from unittest.mock import patch

from test_mdm import m, signed_in


class NavHTML(HTMLParser):
    def __init__(self):
        super().__init__()
        self.selected = []
        self.current = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'a' and 'data-view' in attrs:
            if 'selected' in attrs.get('class', '').split():
                self.selected.append(attrs['data-view'])
            if attrs.get('aria-current') == 'page':
                self.current.append(attrs['data-view'])


class WorkspaceNavTests(TestCase):
    def test_first_paint_workspace_navigation(self):
        routes = {
            '/': 'discover', '/discover/123': 'discover',
            '/discover/comics/example': 'discover',
            '/admin': 'sources', '/admin/sources/new': 'sources',
            '/admin/sources/comics': 'sources',
            '/admin/sources/catalog': 'source-catalog',
            '/admin/sources/catalog/comics': 'source-catalog',
            '/indexer/remote?q=fixture': 'indexer',
            '/public-domain/search': 'public-domain',
            '/library?tab=magazines': 'library',
            '/library/12/organize': 'library',
            '/library/comics/1/read': 'library',
            '/files/comics': 'files',
            '/downloads/12': 'downloads',
            '/insights': 'insights', '/whats-new': 'whats-new',
            '/admin/settings': 'settings', '/about': 'about',
            '/issues/1': None,
        }
        with patch.object(m.initial_scanner, 'start'), patch.object(m.daily_scanner, 'start'), \
             patch.object(m.catalog_updates, 'start'), patch.object(m.curated_updates, 'start'), \
             signed_in() as client:
            for route, expected in routes.items():
                response = client.get(route)
                assert response.status_code == 200, route
                assert response.headers['Cache-Control'] == 'no-store'
                nav = NavHTML()
                nav.feed(response.text)
                assert nav.selected == nav.current == ([expected] if expected else []), route
