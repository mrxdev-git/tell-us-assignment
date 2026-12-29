import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

PORT = 8799
URL = f'http://127.0.0.1:{PORT}/api'


class OrderTest(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.database = Path(self.directory.name) / 'test.sqlite3'
        self.start()
        self.addCleanup(self.stop)

    def start(self) -> None:
        environment = {**os.environ, 'DEMO_DB': str(self.database), 'PORT': str(PORT)}
        self.server = subprocess.Popen(
            [sys.executable, str(Path(__file__).with_name('server.py'))],
            env=environment, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        for _ in range(100):
            if self.server.poll() is not None:
                self.fail('Server exited during startup')
            try:
                urllib.request.urlopen(f'{URL}/products').close()
                return
            except urllib.error.URLError:
                time.sleep(0.05)
        self.fail('Server did not start')

    def stop(self) -> None:
        self.server.terminate()
        self.server.wait()

    def order(self, request_id: str = 'a', quantity: int = 1, mode: str = 'delivery', **extra: object) -> tuple[int, dict]:
        items = [{'product_id': 'mix', 'quantity': quantity}]
        body = json.dumps({'mode': mode, 'request_id': request_id, 'items': items, **extra}).encode()
        try:
            with urllib.request.urlopen(f'{URL}/orders', body) as response:
                return response.status, json.load(response)
        except urllib.error.HTTPError as error:
            with error:
                return error.code, json.load(error)

    def sql(self, query: str) -> list[tuple]:
        connection = sqlite3.connect(self.database)
        try:
            with connection:
                return connection.execute(query).fetchall()
        finally:
            connection.close()

    def assert_order_count(self, expected: int) -> None:
        for table in ('orders', 'order_lines', 'order_requests'):
            self.assertEqual(self.sql(f'SELECT COUNT(*) FROM {table}'), [(expected,)], table)

    def test_normal_order(self) -> None:
        status, order = self.order(expected_total=399)
        self.assertEqual((status, order['total']), (201, 399))
        self.assert_order_count(1)

    def test_invalid_quantity_creates_nothing(self) -> None:
        self.assertEqual(self.order(quantity=0)[0], 400)
        self.assert_order_count(0)

    def test_retry_returns_same_order(self) -> None:
        first = self.order()
        self.assertEqual(self.order(), (200, first[1]))
        self.assert_order_count(1)

    def test_simultaneous_retries_create_one_order(self) -> None:
        with ThreadPoolExecutor(20) as pool:
            results = list(pool.map(lambda _: self.order(), range(20)))
        self.assertEqual(sorted(status for status, _ in results), [200] * 19 + [201])
        self.assertEqual(len({order['id'] for _, order in results}), 1)
        self.assert_order_count(1)

    def test_same_key_with_different_data_is_rejected(self) -> None:
        self.order()
        self.assertEqual(self.order(quantity=2)[0], 422)
        self.assertEqual(self.order(mode='pickup')[0], 422)
        self.assert_order_count(1)

    def test_retry_after_price_change_keeps_original_total(self) -> None:
        first = self.order(expected_total=399)
        self.sql("UPDATE products SET price=399 WHERE id='mix'")
        self.assertEqual(self.order(expected_total=399), (200, first[1]))
        self.assertEqual(self.order('b', expected_total=399)[0], 409)
        self.assert_order_count(1)

    def test_retry_after_restart(self) -> None:
        first = self.order()
        self.stop()
        self.start()
        self.assertEqual(self.order(), (200, first[1]))

    def test_pickup_discount_is_returned_and_saved(self) -> None:
        status, order = self.order(mode='pickup', expected_total=314.1)
        self.assertEqual((status, order['subtotal'], order['discount'], order['fee'], order['total']), (201, 349, 34.9, 0, 314.1))
        self.assertEqual(self.sql('SELECT subtotal, discount, fee, total FROM orders'), [(349, 34.9, 0, 314.1)])
        self.assertEqual(self.order(mode='pickup', expected_total=314.1), (200, order))

    def test_delivery_minimum(self) -> None:
        self.sql("UPDATE products SET price=299.99 WHERE id='mix'")
        self.assertEqual(self.order()[0], 400)
        self.assert_order_count(0)
        self.assertEqual(self.order(mode='pickup')[0], 201)
        self.sql("UPDATE products SET price=300 WHERE id='mix'")
        status, order = self.order('b')
        self.assertEqual((status, order['total']), (201, 350))

    def test_free_delivery_starts_at_1000(self) -> None:
        self.sql("UPDATE products SET price=999.99 WHERE id='mix'")
        order = self.order()[1]
        self.assertEqual((order['fee'], order['total']), (50, 1049.99))
        self.sql("UPDATE products SET price=1000 WHERE id='mix'")
        order = self.order('b')[1]
        self.assertEqual((order['fee'], order['total']), (0, 1000))

    def test_delivery_has_no_discount(self) -> None:
        order = self.order()[1]
        self.assertEqual((order['discount'], order['total']), (0, 399))

    def test_discount_is_rounded_to_bani(self) -> None:
        self.sql("UPDATE products SET price=149.55 WHERE id='mix'")
        order = self.order(mode='pickup')[1]
        self.assertEqual((order['discount'], order['total']), (14.96, 134.59))

    def test_pickup_total_without_discount_is_rejected(self) -> None:
        self.assertEqual(self.order(mode='pickup', expected_total=349)[0], 409)
        self.assert_order_count(0)

    def test_unavailable_product_creates_nothing(self) -> None:
        self.sql("UPDATE products SET available=0 WHERE id='mix'")
        status, response = self.order()
        self.assertEqual(status, 409)
        self.assertIn('Nishiki Mix', response['error'])
        self.assert_order_count(0)

    def test_retry_after_product_becomes_unavailable(self) -> None:
        first = self.order()
        self.sql("UPDATE products SET available=0 WHERE id='mix'")
        self.assertEqual(self.order(), (200, first[1]))
        self.assertEqual(self.order('b')[0], 409)
        self.assert_order_count(1)

    def test_new_key_creates_new_order(self) -> None:
        self.assertNotEqual(self.order()[1]['id'], self.order('b')[1]['id'])
        self.assert_order_count(2)


if __name__ == '__main__':
    unittest.main()
