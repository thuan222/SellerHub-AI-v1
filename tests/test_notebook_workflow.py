import csv
from datetime import datetime, timezone
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from notebook_support import notebook_namespace


class NotebookWorkflowTests(unittest.TestCase):
    @staticmethod
    def csv_text(columns, rows):
        stream = io.StringIO(newline='')
        writer = csv.writer(stream)
        writer.writerow(columns)
        writer.writerows(rows)
        return stream.getvalue()

    @staticmethod
    def offers_text():
        return ('source,item_id,title,seller,price,currency,quantity,in_stock,side,observed_at,url\n'
                'ggsel,mm2:harvester:normal,Harvester,Fixture seller,800.00000001,RUB,1,true,WTS,'
                + datetime.now(timezone.utc).isoformat()
                + ',https://ggsel.net/roblox/product/mm-2/weapon-harvester-rarity-ancient/default\n')

    def test_real_csv_path_runs_through_input_engine_and_exact_export(self):
        with TemporaryDirectory(prefix='sellerhub-real-csv-test-') as directory:
            root = Path(directory)
            offers = root / 'offers.csv'
            shop = root / 'shop.csv'
            stamp = datetime.now(timezone.utc).isoformat()
            offers.write_text('source,item_id,title,seller,price,currency,quantity,in_stock,side,observed_at,url\n'
                f'ggsel,mm2:harvester:normal,Harvester,Fixture seller,800.00000001,RUB,1,true,WTS,{stamp},'
                'https://ggsel.net/roblox/product/mm-2/weapon-harvester-rarity-ancient/default\n'
                f'ggsel,mm2:harvester:normal,Harvester,Unusable fixture,1,RUB,1,true,WTS,{stamp},'
                'https://ggsel.net/roblox/product/mm-2/weapon-harvester-rarity-ancient/default?token=fixture-private-value\n', encoding='utf-8')
            shop.write_text('item_id,current_price_rub,inventory_cost_rub\nmm2:harvester:normal,900,580\n', encoding='utf-8')
            original = offers.read_bytes(), shop.read_bytes()
            displays = []
            with notebook_namespace([1, 3, 5, 6], overrides={
                'DEMO': False, 'OFFERS_CSV': str(offers), 'SHOP_CSV': str(shop),
                'PRICING_CONFIG_CONFIRMED': True,
                'display': lambda frame: displays.append(frame.to_json(orient='records')),
            }) as namespace:
                self.assertEqual(namespace['offers'].iloc[0]['price'], '800.00000001')
                report = json.loads((namespace['OUT'] / 'dry_run_pricing.json').read_text())
                self.assertEqual(report[0]['suggested_price_rub'], '799')
                self.assertEqual(report[0]['ggsel_min_rub'], '800.00000001')
                self.assertEqual(report[0]['mode'], 'REVIEW_ONLY')
                self.assertFalse(report[0]['write_enabled'])
                self.assertEqual(len(namespace['rejected']), 1)
                self.assertEqual(namespace['rejected'][0]['url'], '')
                self.assertNotIn('fixture-private-value', '\n'.join(displays))
            self.assertEqual(original, (offers.read_bytes(), shop.read_bytes()))

    def test_default_matching_needs_no_install_or_model_and_preserves_variants(self):
        with patch('subprocess.run', side_effect=AssertionError('Default must not install packages')):
            with notebook_namespace([1, 3, 8, 9]) as namespace:
                self.assertFalse(namespace['ENABLE_AI_MATCHING'])
                self.assertIsNone(namespace['model'])
                suggest = namespace['suggest_items']
                self.assertEqual(suggest('Харвестер MM2')[0]['candidate'], 'Harvester')
                for query in ['Chroma Bringer Set', 'Bringer Set', 'Full Elderwood Set', 'Elderwood Set']:
                    self.assertTrue(all(namespace['flags'](row['candidate']) == namespace['flags'](query)
                                        for row in suggest(query)))
                self.assertTrue(all(row['decision'] == 'REVIEW_REQUIRED' for row in suggest('Harvester')))

    def test_real_csv_keeps_data_but_cannot_use_unconfirmed_demo_pricing_policy(self):
        with TemporaryDirectory(prefix='sellerhub-unconfirmed-policy-') as directory:
            root = Path(directory)
            offers, shop = root / 'offers.csv', root / 'shop.csv'
            offers.write_text(self.offers_text(), encoding='utf-8')
            shop.write_text('item_id,current_price_rub,inventory_cost_rub\nmm2:harvester:normal,900,580\n', encoding='utf-8')
            originals = offers.read_bytes(), shop.read_bytes()
            with notebook_namespace([1, 3, 5, 6], overrides={
                'DEMO': False, 'OFFERS_CSV': str(offers), 'SHOP_CSV': str(shop),
                'PRICING_CONFIG_CONFIRMED': False,
            }) as namespace:
                self.assertEqual(namespace['INPUT_ISSUES'], [])
                self.assertEqual(len(namespace['offers']), 1)
                self.assertEqual(len(namespace['shop']), 1)
                report = json.loads((namespace['OUT'] / 'dry_run_pricing.json').read_text())
                self.assertEqual(report[0]['status'], 'UNCONFIRMED_PRICING_POLICY')
                for field in ('market_target_rub', 'safe_floor_rub', 'suggested_price_rub',
                              'profit_at_suggested_rub', 'estimated_restock_profit_rub'):
                    self.assertIsNone(report[0][field], field)
                self.assertFalse(report[0]['write_enabled'])
            self.assertEqual((offers.read_bytes(), shop.read_bytes()), originals)

    def test_matching_validates_titles_and_result_limits(self):
        with notebook_namespace([1, 3, 8, 9]) as namespace:
            suggest = namespace['suggest_items']
            for title in ['', None, 42, 'x' * 2001]:
                with self.subTest(title_type=type(title).__name__), self.assertRaises(ValueError):
                    suggest(title)
            for limit in [0, -1, True, 1.5, 21]:
                with self.subTest(limit=limit), self.assertRaises(ValueError):
                    suggest('Harvester', limit)

    def test_templates_keep_user_edits_and_cover_existing_catalog(self):
        with notebook_namespace([1, 3, 11]) as namespace:
            output = namespace['OUT']
            template = output / 'shop_template.csv'
            with template.open(encoding='utf-8', newline='') as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual(len(rows), 83)
            self.assertEqual({row['item_id'] for row in rows}, set(namespace['CATALOG']))
            self.assertTrue(all(not row['inventory_cost_rub'] and not row['current_price_rub'] for row in rows))
            user_content = 'item_id,current_price_rub,inventory_cost_rub\nmm2:harvester:normal,700,500\n'
            template.write_text(user_content, encoding='utf-8')
            result = namespace['save_template_once'](namespace['pd'].DataFrame(), template)
            self.assertEqual(result, 'kept existing file')
            self.assertEqual(template.read_text(encoding='utf-8'), user_content)
            self.assertTrue((output / 'offers_template.csv').is_file())

    def test_csv_reader_checks_original_duplicate_missing_and_extra_headers(self):
        cases = [
            ('item_id,current_price_rub,inventory_cost_rub,current_price_rub\n', 'DUPLICATE_HEADER'),
            ('item_id,current_price_rub, current_price_rub\n', 'DUPLICATE_HEADER'),
            ('item_id,current_price_rub\n', 'MISSING_COLUMNS'),
            ('item_id,current_price_rub,inventory_cost_rub,notes\n', 'UNEXPECTED_COLUMNS'),
            ('item_id,current_price_rub,inventory_cost_rub,https://private.invalid/?token=fixture-private-value\n', 'UNEXPECTED_COLUMNS'),
            ('item_id,current_price_rub,\n', 'EMPTY_HEADER'),
            ('', 'EMPTY_FILE'),
        ]
        with notebook_namespace([1]) as namespace:
            reader = namespace['read_pricing_csv']
            path = namespace['OUT'] / 'input.csv'
            for text, code in cases:
                with self.subTest(code=code, size=len(text)):
                    path.write_text(text, encoding='utf-8')
                    original = path.read_bytes()
                    with self.assertRaises(ValueError) as caught:
                        reader(path, 'shop')
                    self.assertEqual(caught.exception.code, code)
                    self.assertIn('CSV shop:', str(caught.exception))
                    self.assertIn('shop_template.csv', str(caught.exception))
                    self.assertNotIn('fixture-private-value', str(caught.exception))
                    self.assertEqual(path.read_bytes(), original)

    def test_csv_reader_rejects_ragged_rows_and_malformed_quotes_without_partial_data(self):
        header = 'item_id,current_price_rub,inventory_cost_rub\n'
        cases = [
            ('mm2:harvester:normal,900\n', 'RAGGED_ROW'),
            ('mm2:harvester:normal,900,580,extra\n', 'RAGGED_ROW'),
            ('\n', 'RAGGED_ROW'),
            ('"mm2:harvester:normal",900,"https://private.invalid/?token=fixture-private-value\n', 'MALFORMED_CSV'),
            ('"mm2:harvester:normal"extra,900,580\n', 'MALFORMED_CSV'),
        ]
        with notebook_namespace([1]) as namespace:
            path = namespace['OUT'] / 'input.csv'
            for body, code in cases:
                with self.subTest(code=code, size=len(body)):
                    path.write_text(header + 'mm2:corrupt:normal,100,50\n' + body, encoding='utf-8')
                    original = path.read_bytes()
                    previous_limit = csv.field_size_limit()
                    with self.assertRaises(ValueError) as caught:
                        namespace['read_pricing_csv'](path, 'shop')
                    self.assertEqual(caught.exception.code, code)
                    self.assertNotIn('fixture-private-value', str(caught.exception))
                    self.assertEqual(csv.field_size_limit(), previous_limit)
                    self.assertEqual(path.read_bytes(), original)

    def test_csv_reader_preserves_bom_unicode_ids_prices_and_explicit_empty_cells(self):
        with notebook_namespace([1]) as namespace:
            columns = namespace['CSV_INPUT_COLUMNS']['offers']
            record = ['ggsel', '00000000000000000042', 'Harvester, tiếng Việt\nDòng hai', 'NA',
                      '000800.00000001', 'RUB', '01', 'true', 'WTS', '2026-12-15T12:00:00+07:00', '']
            path = namespace['OUT'] / 'offers.csv'
            path.write_text(self.csv_text(columns, [record]), encoding='utf-8-sig', newline='')
            original = path.read_bytes()
            frame = namespace['read_pricing_csv'](path, 'offers')
            self.assertEqual(frame.iloc[0].tolist(), record)
            self.assertTrue(all(isinstance(value, str) for value in frame.iloc[0]))
            self.assertEqual(path.read_bytes(), original)

    def test_csv_reader_enforces_row_byte_and_field_limits(self):
        with notebook_namespace([1]) as namespace:
            path = namespace['OUT'] / 'shop.csv'
            text = 'item_id,current_price_rub,inventory_cost_rub\nmm2:harvester:normal,900,580\nmm2:corrupt:normal,1200,800\n'
            path.write_text(text, encoding='utf-8')
            original = path.read_bytes()
            for kwargs, code in [({'max_rows': 1}, 'ROW_LIMIT'), ({'max_bytes': len(original) - 1}, 'SIZE_LIMIT')]:
                with self.subTest(kwargs=kwargs), self.assertRaises(ValueError) as caught:
                    namespace['read_pricing_csv'](path, 'shop', **kwargs)
                self.assertEqual(caught.exception.code, code)
                self.assertEqual(path.read_bytes(), original)
            long_field = 'x' * 40000 + '\n' + 'y' * 40000
            path.write_text(self.csv_text(namespace['CSV_INPUT_COLUMNS']['shop'], [[long_field, '900', '580']]), encoding='utf-8')
            previous_limit = csv.field_size_limit()
            with self.assertRaises(ValueError) as caught:
                namespace['read_pricing_csv'](path, 'shop')
            self.assertEqual(caught.exception.code, 'MALFORMED_CSV')
            self.assertEqual(csv.field_size_limit(), previous_limit)

    def test_csv_reader_masks_paths_and_decode_errors(self):
        with notebook_namespace([1]) as namespace:
            reader = namespace['read_pricing_csv']
            with self.assertRaises(ValueError) as caught:
                reader('https://private.invalid/input.csv?token=fixture-private-value', 'offers')
            self.assertEqual(caught.exception.code, 'FILE_NOT_FOUND')
            self.assertNotIn('fixture-private-value', str(caught.exception))
            self.assertTrue(caught.exception.__suppress_context__)
            path = namespace['OUT'] / 'invalid.csv'
            for raw, code in [
                (b'item_id,current_price_rub,inventory_cost_rub\nfixture-private-value,\xff,580\n', 'INVALID_ENCODING'),
                (b'item_id,current_price_rub,inventory_cost_rub\nfixture-private-value\x00,900,580\n', 'INVALID_TEXT'),
            ]:
                path.write_bytes(raw)
                with self.subTest(code=code), self.assertRaises(ValueError) as caught:
                    reader(path, 'shop')
                self.assertEqual(caught.exception.code, code)
                self.assertNotIn('fixture-private-value', str(caught.exception))
                self.assertEqual(path.read_bytes(), raw)

    def test_missing_real_inputs_leave_empty_frames_and_prepare_templates(self):
        with notebook_namespace([1, 3, 5, 6, 11], overrides={
            'DEMO': False, 'OFFERS_CSV': '', 'SHOP_CSV': '', 'PRICING_CONFIG_CONFIRMED': True,
        }) as namespace:
            self.assertTrue(namespace['offers'].empty)
            self.assertTrue(namespace['shop'].empty)
            self.assertTrue(namespace['result'].empty)
            self.assertEqual({issue['input'] for issue in namespace['INPUT_ISSUES']}, {'offers', 'shop'})
            self.assertEqual({issue['code'] for issue in namespace['INPUT_ISSUES']}, {'MISSING_PATH'})
            self.assertEqual(list(namespace['offers'].columns), namespace['CSV_INPUT_COLUMNS']['offers'])
            self.assertEqual(list(namespace['shop'].columns), namespace['CSV_INPUT_COLUMNS']['shop'])
            for name in ('offers_template.csv', 'shop_template.csv'):
                self.assertTrue((namespace['OUT'] / name).is_file())
            self.assertEqual(json.loads((namespace['OUT'] / 'dry_run_pricing.json').read_text()), [])

    def test_bad_csv_does_not_discard_the_other_valid_input_or_leak_raw_rows(self):
        with TemporaryDirectory(prefix='sellerhub-partial-csv-') as directory:
            root = Path(directory)
            offers, shop = root / 'offers.csv', root / 'shop.csv'
            for broken in ('offers', 'shop'):
                offers.write_text(self.offers_text(), encoding='utf-8')
                shop.write_text('item_id,current_price_rub,inventory_cost_rub\nmm2:harvester:normal,900,580\n', encoding='utf-8')
                bad = offers if broken == 'offers' else shop
                bad.write_text('item_id,current_price_rub,inventory_cost_rub,current_price_rub\n'
                               'fixture-private-value,900,580,1\n', encoding='utf-8')
                originals = offers.read_bytes(), shop.read_bytes()
                displays = []
                with self.subTest(broken=broken), notebook_namespace([1, 3, 5, 6], overrides={
                    'DEMO': False, 'OFFERS_CSV': str(offers), 'SHOP_CSV': str(shop),
                    'PRICING_CONFIG_CONFIRMED': True,
                    'display': lambda frame: displays.append(frame.to_json(orient='records')),
                }) as namespace:
                    other = 'shop' if broken == 'offers' else 'offers'
                    self.assertTrue(namespace[broken].empty)
                    self.assertEqual(len(namespace[other]), 1)
                    self.assertEqual(len(namespace['INPUT_ISSUES']), 1)
                    self.assertEqual(namespace['INPUT_ISSUES'][0]['input'], broken)
                    self.assertEqual(namespace['INPUT_ISSUES'][0]['code'], 'DUPLICATE_HEADER')
                    self.assertTrue(namespace['result']['suggested_price_rub'].isna().all())
                    self.assertNotIn('fixture-private-value', '\n'.join(displays))
                    self.assertTrue((namespace['OUT'] / 'offers_template.csv').is_file())
                    self.assertTrue((namespace['OUT'] / 'shop_template.csv').is_file())
                self.assertEqual((offers.read_bytes(), shop.read_bytes()), originals)

    def test_header_only_real_files_stay_empty_without_demo_fallback(self):
        with TemporaryDirectory(prefix='sellerhub-empty-csv-') as directory:
            root = Path(directory)
            offers, shop = root / 'offers.csv', root / 'shop.csv'
            offers.write_text(self.offers_text().splitlines()[0] + '\n', encoding='utf-8-sig')
            shop.write_text('item_id,current_price_rub,inventory_cost_rub\n', encoding='utf-8-sig')
            originals = offers.read_bytes(), shop.read_bytes()
            with notebook_namespace([1, 3, 5, 6], overrides={
                'DEMO': False, 'OFFERS_CSV': str(offers), 'SHOP_CSV': str(shop), 'PRICING_CONFIG_CONFIRMED': True,
            }) as namespace:
                self.assertTrue(namespace['offers'].empty and namespace['shop'].empty)
                self.assertTrue(namespace['result'].empty)
                self.assertEqual({issue['code'] for issue in namespace['INPUT_ISSUES']}, {'EMPTY_DATA'})
            self.assertEqual((offers.read_bytes(), shop.read_bytes()), originals)

    def test_safe_export_preserves_numbers_but_neutralizes_external_formulas(self):
        with notebook_namespace([1]) as namespace:
            frame = namespace['pd'].DataFrame({'seller': ['=1+1', '+SUM(A1)', 'Normal Seller'],
                                               'profit': [-1.25, 10, 0]})
            destination = Path(namespace['OUT']) / 'review.csv'
            namespace['safe_csv_export'](frame, destination)
            with destination.open(encoding='utf-8-sig', newline='') as handle:
                rows = list(csv.DictReader(handle))
            self.assertTrue(rows[0]['seller'].startswith("'"))
            self.assertTrue(rows[1]['seller'].startswith("'"))
            self.assertEqual(rows[2]['seller'], 'Normal Seller')
            self.assertEqual(float(rows[0]['profit']), -1.25)


if __name__ == '__main__':
    unittest.main()
