"""End-to-end status and independent-module failure regressions."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from notebook_support import NOTEBOOK, notebook_namespace


def code_cells():
    notebook = json.loads(NOTEBOOK.read_text(encoding='utf-8'))
    return [index for index, cell in enumerate(notebook['cells']) if cell['cell_type'] == 'code']


class RunStatusTests(unittest.TestCase):
    def test_default_run_labels_discord_input_and_market_history_without_live_access(self):
        with notebook_namespace(code_cells()) as namespace:
            report = json.loads((namespace['OUT'] / 'run_status.json').read_text())
            self.assertEqual(report['status'], 'DEMO_REVIEW_ONLY')
            self.assertEqual(report['policy_status'], 'DEMO_POLICY')
            self.assertFalse(report['write_enabled'])
            self.assertFalse(report['live_connection_verified'])
            self.assertEqual(report['seller_scan_error_count'], 0)
            self.assertEqual(report['sections'][1]['source'], 'UNVERIFIED_INPUT')
            self.assertEqual(report['sections'][1]['rows'], 57)
            self.assertEqual(report['sections'][3]['source'], 'INDEXED_HISTORICAL_SNAPSHOT')
            self.assertEqual(report['sections'][3]['rows'], 8)
            self.assertTrue(any('PRICING_CONFIG_CONFIRMED' in step for step in report['next_steps']))

    def test_bad_discord_json_does_not_load_samples_or_stop_ggsel(self):
        with TemporaryDirectory(prefix='sellerhub-discord-input-') as folder:
            source = Path(folder) / 'messages.json'
            original = '{"private_field":"fixture-private-value", invalid JSON}'
            source.write_text(original, encoding='utf-8')
            with notebook_namespace(code_cells(), overrides={'DISCORD_MESSAGES_JSON': str(source)}) as namespace:
                report = namespace['run_status']
                self.assertEqual(report['status'], 'INCOMPLETE_INPUT')
                self.assertEqual(namespace['rows'], [])
                self.assertFalse(namespace['using_samples'])
                self.assertEqual(len(namespace['detail_rows']), 8)
                self.assertEqual(report['sections'][1]['status'], 'INPUT_ERROR')
                self.assertTrue(any(issue['code'] == 'DISCORD_INPUT_ERROR' for issue in report['input_issues']))
                output = (namespace['OUT'] / 'run_status.json').read_text()
                output += (namespace['OUT'] / 'discord_skipped.csv').read_text()
                self.assertNotIn('fixture-private-value', output)
            self.assertEqual(source.read_text(), original)

    def test_unknown_shop_identity_is_reported_without_stopping_independent_scanners(self):
        with TemporaryDirectory(prefix='sellerhub-partial-workflow-') as folder:
            root = Path(folder)
            offers = root / 'offers.csv'
            shop = root / 'shop.csv'
            offers.write_text('source,item_id,title,seller,price,currency,quantity,in_stock,side,observed_at,url\n', encoding='utf-8')
            shop.write_text('item_id,current_price_rub,inventory_cost_rub\nunknown:identity,900,580\n', encoding='utf-8')
            with notebook_namespace(code_cells(), overrides={
                'DEMO': False, 'PRICING_CONFIG_CONFIRMED': True,
                'OFFERS_CSV': str(offers), 'SHOP_CSV': str(shop),
            }) as namespace:
                self.assertTrue(namespace['result'].empty)
                self.assertEqual(json.loads((namespace['OUT'] / 'dry_run_pricing.json').read_text()), [])
                self.assertEqual(namespace['run_status']['status'], 'INCOMPLETE_INPUT')
                self.assertTrue(any(issue['code'] == 'PRICING_INPUT_ERROR' for issue in namespace['INPUT_ISSUES']))
                self.assertEqual(len(namespace['detail_rows']), 8)
                self.assertEqual(len(namespace['rows']), 57)

    def test_http_provenance_is_kept_unverified_in_summary(self):
        with notebook_namespace(code_cells()) as namespace:
            fetched = [dict(row, data_scope='HTTP_FETCH_UNVERIFIED') for row in namespace['detail_rows']]
            report = namespace['build_run_status'](
                demo=True, policy_confirmed=False, pricing=namespace['result'],
                rejected_offers=[], supplier_rows=[], catalog_rows=[],
                seller_rows=fetched, seller_errors=[],
            )
            self.assertEqual(report['sections'][3]['source'], 'HTTP_FETCH_UNVERIFIED')
            self.assertFalse(report['live_connection_verified'])
            self.assertFalse(report['write_enabled'])
            self.assertEqual(report['mode'], 'REVIEW_ONLY')

    def test_invalid_discord_age_does_not_fail_later_ranking_or_ggsel(self):
        with notebook_namespace(code_cells(), overrides={'DISCORD_QUOTE_MAX_AGE_HOURS': 0}) as namespace:
            self.assertTrue(namespace['DISCORD_INPUT_ISSUES'])
            self.assertEqual(namespace['ranked'], [])
            self.assertEqual(namespace['best_quotes'], [])
            self.assertEqual(namespace['comparison'], [])
            self.assertEqual(len(namespace['detail_rows']), 8)
            self.assertEqual(namespace['run_status']['status'], 'INCOMPLETE_INPUT')

    def test_invalid_optional_margin_config_preserves_quotes_and_other_sections(self):
        with notebook_namespace(code_cells(), overrides={'PREVIEW_FX_RUB_PER_USD': 'invalid'}) as namespace:
            self.assertEqual(len(namespace['rows']), 57)
            self.assertTrue(namespace['best_quotes'])
            self.assertEqual(namespace['comparison'], [])
            self.assertEqual(len(namespace['detail_rows']), 8)
            self.assertTrue(any(issue['code'] == 'COMPARISON_CONFIG_ERROR'
                                for issue in namespace['run_status']['input_issues']))

    def test_unpaired_unicode_in_json_is_reported_before_csv_export(self):
        with TemporaryDirectory(prefix='sellerhub-unicode-input-') as folder:
            source = Path(folder) / 'messages.json'
            source.write_text(json.dumps([{'text': 'Selling MM2\n1x \ud800 $1/1'}]), encoding='utf-8')
            with notebook_namespace(code_cells(), overrides={'DISCORD_MESSAGES_JSON': str(source)}) as namespace:
                self.assertEqual(namespace['rows'], [])
                self.assertTrue(namespace['DISCORD_INPUT_ISSUES'])
                self.assertEqual(len(namespace['detail_rows']), 8)
                self.assertEqual(namespace['run_status']['status'], 'INCOMPLETE_INPUT')
                (namespace['OUT'] / 'run_status.json').read_text(encoding='utf-8')

    def test_summary_does_not_count_unknown_sellers_as_own_shop(self):
        with notebook_namespace(code_cells()) as namespace:
            namespace['OWN_SELLER'] = ''
            report = namespace['build_run_status'](
                demo=True, policy_confirmed=False, pricing=namespace['result'],
                rejected_offers=[], supplier_rows=namespace['rows'], catalog_rows=[],
                seller_rows=namespace['detail_rows'], seller_errors=[],
            )
            self.assertEqual(report['own_supplier_rows_excluded_from_ranking'], 0)


if __name__ == '__main__':
    unittest.main()
