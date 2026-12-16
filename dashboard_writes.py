"""Bound RTDB writes while retaining legacy dashboard paths and array indices."""
import json
from vehicle_summary_publication import is_size_error

MAX_BYTES = 6 * 1024 * 1024


def size(value):
    # Match requests' default JSON encoding, including spaces and Unicode escapes.
    return len(json.dumps(value, ensure_ascii=True, allow_nan=False))


def write_children(ref, fields, *, limit=MAX_BYTES):
    """PATCH only the supplied children. Commit generatedAt after all data batches."""
    batch = {}
    used = 2

    def send(values):
        try:
            ref.update(values)
        except Exception as exc:
            if not is_size_error(exc):
                raise
            if len(values) == 1:
                key, value = next(iter(values.items()))
                split(key, value)
            else:
                items = list(values.items())
                mid = len(items) // 2
                send(dict(items[:mid]))
                send(dict(items[mid:]))

    def split(key, value):
        if not isinstance(value, (list, dict)) or not value:
            raise ValueError(f'Cannot split {ref.path}/{key} ({size(value)} bytes)')
        target = ref.child(key)
        # A partial PATCH must not retain removed fields or the tail of an old list.
        old = target.get(shallow=True)
        if isinstance(old, list):
            old = {str(i) for i, item in enumerate(old) if item is not None}
        elif not isinstance(old, dict):
            old = {}
        children = dict(value) if isinstance(value, dict) else {str(i): v for i, v in enumerate(value)}
        for stale in set(old).difference(children):
            children[stale] = None
        print(f'[ANALYTICS] Splitting {target.path} into bounded writes ({len(children)} children)', flush=True)
        write_children(target, children, limit=limit)

    for key, value in fields.items():
        if key == 'generatedAt':
            continue
        cost = size(key) + size(value) + 4
        if batch and used + cost > limit:
            send(batch)
            batch, used = {}, 2
        if cost + 2 > limit:
            split(key, value)
        else:
            batch[key] = value
            used += cost
    if batch:
        send(batch)
    if 'generatedAt' in fields:
        send({'generatedAt': fields['generatedAt']})
