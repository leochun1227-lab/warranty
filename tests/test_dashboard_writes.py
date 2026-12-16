import unittest
from dashboard_writes import size, write_children


class Reference:
    def __init__(self, root, path='', calls=None, maximum=200):
        self.root = root
        self.path = path
        self.calls = [] if calls is None else calls
        self.maximum = maximum

    def child(self, key):
        return Reference(self.root.setdefault(key, {}), self.path+'/'+key, self.calls, self.maximum)

    def get(self, shallow):
        assert shallow
        return dict.fromkeys(self.root, True)

    def update(self, patch):
        if size(patch) > self.maximum:
            raise ValueError('Data to write exceeds the maximum size that can be modified with a single request.')
        self.calls.append((self.path, patch))
        for key, value in patch.items():
            if value is None:
                self.root.pop(key, None)
            else:
                self.root[key] = value


class DashboardWrites(unittest.TestCase):
    def test_splits_legacy_and_nested_lists_and_prunes_old_indices(self):
        rows = [{'label': '部件' * 3, 'index': i} for i in range(20)]
        for limit in (180, 10000):  # proactive size cap and server-side rejection
            ref = Reference({'other': 1, 'employee': {'removed': True, 'generatedAt': 'old',
                             'views': {'all': {'detailRows': {'99': 'stale'}}}}})
            write_children(ref, {'employee': {'generatedAt': 'new', 'detailRows': rows,
                'views': {'all': {'detailRows': rows}}}}, limit=limit)
            employee = ref.root['employee']
            self.assertNotIn('removed', employee)
            self.assertEqual(ref.root['other'], 1)
            for actual in (employee['detailRows'], employee['views']['all']['detailRows']):
                self.assertEqual(actual, {str(i): row for i,row in enumerate(rows)})
            self.assertEqual(ref.calls[-1], ('/employee', {'generatedAt': 'new'}))
            self.assertTrue(all(size(patch) <= min(limit, ref.maximum) for _,patch in ref.calls))

    def test_failed_write_does_not_advance_version(self):
        ref = Reference({'generatedAt': 'old'})
        with self.assertRaisesRegex(ValueError, 'Cannot split'):
            write_children(ref, {'generatedAt': 'new', 'data': 'x'*500}, limit=180)
        self.assertEqual(ref.root['generatedAt'], 'old')

    def test_does_not_retry_unrelated_errors(self):
        ref = Reference({})
        def denied(patch):
            ref.calls.append(patch)
            raise PermissionError('denied')
        ref.update = denied
        with self.assertRaises(PermissionError):
            write_children(ref, {'one': 1, 'two': 2})
        self.assertEqual(len(ref.calls), 1)
