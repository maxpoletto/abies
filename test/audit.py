"""Check a warm Controllo response and its conditional validator against history."""
import gzip
import json
from uuid import uuid4

from config import strings as S
from test.test_audit_ordering import audit


def submit(client, url, **body):
    body.setdefault('nonce', uuid4().hex)
    response = client.post(url, body, content_type='application/json')
    assert response.status_code == 200, response.content[:512]
    return response.json()


def read_log(client, *, etag=None, url='/api/controllo/data/'):
    response = client.get(url, **({'HTTP_IF_NONE_MATCH': etag} if etag else {}))
    assert response.status_code == 200
    data = json.loads(gzip.decompress(response.getvalue()))
    events = [dict(zip(data['columns'], row)) for row in data['rows']]
    by_id = {row['row_id']: row for row in events}
    assert len(by_id) == len(events)
    return response['ETag'], by_id


def changes(client, before, settings, *, table=None):
    """A real write must invalidate the old ETag and survive a fresh rebuild."""
    etag, previous = before
    _, served = read_log(client, etag=etag)
    rebuilt = {row['row_id']: row for row in audit(settings)}
    assert served == rebuilt
    return [row for key, row in served.items()
            if key not in previous and (table is None or row[S.COL_TABLE] == table)]
