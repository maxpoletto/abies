"""Microsoft Graph client for unattended Microsoft 365 backup transfers."""
import hashlib
import time
from urllib.parse import quote, urlsplit
from uuid import uuid4

import requests

GRAPH = 'https://graph.microsoft.com/v1.0'
CHUNK = 10 * 1024 * 1024  # 32 × 320 KiB, the Graph upload session unit.


class DriveError(Exception):
    """Only stable error codes cross the network boundary."""


def _request(method, url, *, expected=(200,), **kwargs):
    # Neither OAuth nor preauthenticated upload/download URLs belong in logs.
    try:
        response = requests.request(method, url, allow_redirects=False, **kwargs)
    except requests.RequestException:
        raise DriveError('network') from None
    if response.status_code not in expected:
        response.close()
        raise DriveError({
            400: 'protocol', 401: 'authorization', 403: 'permission', 404: 'folder',
            409: 'verification', 412: 'verification', 429: 'throttled', 507: 'quota',
        }.get(response.status_code, 'network'))
    return response


def _json(response):
    try:
        value = response.json()
    except ValueError:
        raise DriveError('protocol') from None
    if not isinstance(value, dict):
        raise DriveError('protocol')
    return value


def _signed_url(url):
    if isinstance(url, str):
        try:
            target = urlsplit(url)
            if (target.scheme == 'https' and target.hostname and not target.username
                    and target.hostname.endswith(('.sharepoint.com', '.1drv.com', '.onedrive.com'))):
                return url
        except ValueError:
            pass
    raise DriveError('protocol')


def _id(value):
    if not isinstance(value, str) or not value or value in ('.', '..'):
        raise DriveError('protocol')
    return quote(value, safe='!')


class OneDrive:
    def __init__(self, config):
        self.config = config
        self.root = f"{GRAPH}/drives/{_id(config['drive_id'])}"
        self.expires = 0
        self.timeout = (4, 60)

    def _graph(self, method, url, **kwargs):
        if not url.startswith(GRAPH + '/'):
            raise DriveError('protocol')
        if time.monotonic() >= self.expires:
            config = self.config
            try:
                result = _json(_request('POST',
                    f"https://login.microsoftonline.com/{_id(config['tenant'])}/oauth2/v2.0/token",
                    data={'grant_type': 'client_credentials', 'scope': 'https://graph.microsoft.com/.default',
                          'client_id': config['client_id'], 'client_secret': config['client_secret']},
                    timeout=self.timeout))
            except DriveError as exc:
                if str(exc) == 'protocol':
                    raise DriveError('authorization') from None
                raise
            self.token = result.get('access_token')
            if not isinstance(self.token, str) or not self.token:
                raise DriveError('authorization')
            ttl = result.get('expires_in')
            self.expires = time.monotonic() + (ttl - 60 if isinstance(ttl, int) else 0)
        return _request(method, url, headers={'Authorization': 'Bearer ' + self.token},
                        timeout=self.timeout, **kwargs)

    def check_folder(self):
        # Keep this bounded inside the Gunicorn request. A canceled session
        # verifies write permission without publishing a test file.
        self.timeout = (2, 4)
        root = 'special/approot' if self.config['app_folder'] else 'root'
        path = quote(self.config['path'], safe='/')
        url = f'{self.root}/{root}' + (f':/{path}' if path else '')
        folder = _json(self._graph('GET', url))
        if 'folder' not in folder or 'remoteItem' in folder:
            raise DriveError('folder')
        folder_id = _id(folder.get('id'))
        upload = self._session(folder_id, f'abies-test-{uuid4().hex}.tar.gz')
        _request('DELETE', upload, timeout=self.timeout, expected=(204,))
        return folder['id']

    def inventory(self, folder):
        url = f'{self.root}/items/{_id(folder)}/children?$select=id,name,size,eTag,file'
        items = {}
        seen = set()
        while url:
            if not isinstance(url, str) or url in seen:
                raise DriveError('protocol')
            seen.add(url)
            page = _json(self._graph('GET', url))
            if not isinstance(page.get('value'), list):
                raise DriveError('protocol')
            for item in page['value']:
                if not isinstance(item, dict) or not isinstance(item.get('name'), str):
                    raise DriveError('protocol')
                if 'file' in item:
                    _id(item.get('id'))
                    if type(item.get('size')) is not int or item['name'] in items:
                        raise DriveError('protocol')
                    items[item['name']] = item
            url = page.get('@odata.nextLink')
        return items

    def _session(self, folder, name):
        url = f'{self.root}/items/{folder}:/{quote(name, safe="")}:/createUploadSession'
        options = {'item': {'@microsoft.graph.conflictBehavior': 'fail', 'name': name}}
        return _signed_url(_json(self._graph('POST', url, json=options)).get('uploadUrl'))

    def upload(self, folder, path):
        upload = self._session(_id(folder), path.name)
        size = path.stat().st_size
        with path.open('rb') as source:
            while chunk := source.read(CHUNK):
                end = source.tell()
                headers = {'Content-Range': f'bytes {end - len(chunk)}-{end - 1}/{size}'}
                # Do not forward the Graph bearer token to a signed URL.
                response = _request('PUT', upload, data=chunk, headers=headers, timeout=self.timeout,
                                    expected=(200, 201, 202))
                data = _json(response)
                if response.status_code == 202:
                    if data.get('nextExpectedRanges') != [f'{end}-']:
                        raise DriveError('protocol')
                elif end == size and data.get('name') == path.name and data.get('size') == size:
                    _id(data.get('id'))
                    return data
                else:
                    raise DriveError('verification')
        raise DriveError('protocol')

    def checksum(self, item):
        url = f"{self.root}/items/{_id(item['id'])}/content"
        response = self._graph('GET', url, expected=(200, 302), stream=True)
        if response.status_code == 302:
            response.close()
            link = _signed_url(response.headers.get('Location'))
            response = _request('GET', link, stream=True, timeout=self.timeout)
        digest = hashlib.sha256()
        try:
            for chunk in response.iter_content(chunk_size=1024 * 1024):
                digest.update(chunk)
        except requests.RequestException:
            raise DriveError('network') from None
        finally:
            response.close()
        return digest.hexdigest()
