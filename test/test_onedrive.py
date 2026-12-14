"""Exercise the Graph wire protocol with no account or outgoing traffic."""
from hashlib import sha256

import pytest
import requests

from apps.base import onedrive as od

CONFIG = dict(client_id='abc', client_secret='secret', tenant='example.org',
              drive_id='b!1234', path='Forest files/Backups', app_folder=False)
GRAPH = 'https://graph.microsoft.com/v1.0/drives/b!1234'
UPLOAD = 'https://example.sharepoint.com/upload?signature=private'
DOWNLOAD = 'https://example.sharepoint.com/files?signature=private'


class Response:
    def __init__(self, status, data=None, headers=None):
        self.status_code = status
        self.data = data
        self.headers = headers or {}

    def json(self):
        return self.data

    def iter_content(self, chunk_size):
        yield self.data[:1]
        yield self.data[1:]

    def close(self):
        pass


@pytest.fixture
def http(monkeypatch):
    calls = []
    responses = [Response(200, {'access_token': 'token', 'expires_in': 3600})]

    def request(method, url, **kwargs):
        calls.append((method, url, kwargs))
        assert kwargs['allow_redirects'] is False
        assert kwargs['timeout']
        auth = kwargs.get('headers', {}).get('Authorization')
        if url.startswith('https://graph.microsoft.com/'):
            assert auth == 'Bearer token'
        else:
            assert not auth
        response = responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response

    monkeypatch.setattr(requests, 'request', request)
    return calls, responses


def test_validate_access_handles_spaces_and_checks_write_without_publishing(http):
    calls, responses = http
    responses.extend([Response(200, {'id': 'folder', 'folder': {}}),
                      Response(200, {'uploadUrl': UPLOAD}), Response(204)])
    drive = od.OneDrive(CONFIG)
    assert drive.check_folder() == 'folder'
    assert calls[0][1] == 'https://login.microsoftonline.com/example.org/oauth2/v2.0/token'
    assert calls[0][2]['data']['grant_type'] == 'client_credentials'
    assert calls[1][1] == GRAPH + '/root:/Forest%20files/Backups'
    assert calls[2][1].startswith(GRAPH + '/items/folder:/')
    assert calls[3][:2] == ('DELETE', UPLOAD)


def test_inventory_pagination_and_unsafe_link(http):
    calls, responses = http
    link = GRAPH + '/items/folder/children?$skiptoken=abc'
    item = dict(name='archive', size=2, id='item', eTag='tag', file={})
    responses.extend([Response(200, {'value': [{'name': 'ignore', 'folder': {}}], '@odata.nextLink': link}),
                      Response(200, {'value': [item]}),
                      Response(200, {'value': [], '@odata.nextLink': 'https://example.org/other'})])
    drive = od.OneDrive(CONFIG)
    assert drive.inventory('folder') == {'archive': item}
    assert calls[-1][1] == link
    with pytest.raises(od.DriveError):
        drive.inventory('folder')
    assert len(calls) == 4


def test_chunked_upload_and_sha256_readback(http, tmp_path):
    calls, responses = http
    path = tmp_path / 'archive.tar.gz'
    content = b'a' * od.CHUNK + b'end'
    path.write_bytes(content)
    result = {'id': 'file', 'name': path.name, 'size': len(content), 'eTag': 'tag'}
    responses.extend([Response(200, {'uploadUrl': UPLOAD}),
                      Response(202, {'nextExpectedRanges': [f'{od.CHUNK}-']}),
                      Response(201, result),
                      Response(302, headers={'Location': DOWNLOAD}), Response(200, content)])
    drive = od.OneDrive(CONFIG)
    assert drive.upload('folder', path) == result
    assert calls[1][2]['json']['item']['@microsoft.graph.conflictBehavior'] == 'fail'
    assert calls[2][:2] == ('PUT', UPLOAD)
    assert calls[2][2]['headers']['Content-Range'] == f'bytes 0-{od.CHUNK - 1}/{len(content)}'
    assert calls[3][2]['data'] == b'end'
    assert od.CHUNK % (320 * 1024) == 0
    assert drive.checksum(result) == sha256(content).hexdigest()
    assert calls[-1][1] == DOWNLOAD


@pytest.mark.parametrize('response,code', [
    (Response(401), 'authorization'), (Response(403), 'permission'), (Response(404), 'folder'),
    (Response(429), 'throttled'), (Response(507), 'quota'), (Response(503), 'network'),
    (requests.Timeout(UPLOAD), 'network'), (Response(200, {'uploadUrl': 'http://internal'}), 'protocol'),
])
def test_failures_never_expose_secret_urls(http, response, code, tmp_path):
    calls, responses = http
    path = tmp_path / 'file'
    path.write_bytes(b'data')
    responses.append(response)
    with pytest.raises(od.DriveError) as error:
        od.OneDrive(CONFIG).upload('folder', path)
    assert str(error.value) == code
    assert len(calls) == 2


def test_dedicated_application_folder(http):
    calls, responses = http
    config = dict(CONFIG, app_folder=True, path='')
    responses.extend([Response(200, {'id': 'folder', 'folder': {}}),
                      Response(200, {'uploadUrl': UPLOAD}), Response(204)])
    assert od.OneDrive(config).check_folder() == 'folder'
    assert calls[1][1] == GRAPH + '/special/approot'


def test_wrong_chunk_acknowledgement_does_not_skip_bytes(http, tmp_path):
    calls, responses = http
    path = tmp_path / 'archive.tar.gz'
    path.write_bytes(b'a' * (od.CHUNK + 5))
    responses.extend([Response(200, {'uploadUrl': UPLOAD}),
                      Response(202, {'nextExpectedRanges': [f'{od.CHUNK + 1}-']})])
    with pytest.raises(od.DriveError, match='protocol'):
        od.OneDrive(CONFIG).upload('folder', path)
    assert len(calls) == 3
