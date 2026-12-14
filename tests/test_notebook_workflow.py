import csv
from datetime import datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from notebook_support import notebook_namespace


class NotebookWorkflowTests(unittest.TestCase):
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
            self.assertEqual(len(rows), 54)
            self.assertEqual({row['item_id'] for row in rows}, set(namespace['CATALOG']))
            self.assertTrue(all(not row['inventory_cost_rub'] and not row['current_price_rub'] for row in rows))
            user_content = 'item_id,current_price_rub,inventory_cost_rub\nmm2:harvester:normal,700,500\n'
            template.write_text(user_content, encoding='utf-8')
            result = namespace['save_template_once'](namespace['pd'].DataFrame(), template)
            self.assertEqual(result, 'kept existing file')
            self.assertEqual(template.read_text(encoding='utf-8'), user_content)
            self.assertTrue((output / 'offers_template.csv').is_file())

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
