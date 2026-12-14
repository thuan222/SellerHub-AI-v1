"""Pricing regression cases execute delivered notebook cells; no external services."""
from datetime import timedelta, timezone
from decimal import Decimal
import csv
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from notebook_support import notebook_namespace


class PricingTests(unittest.TestCase):
    def setUp(self):
        context = notebook_namespace([1, 3, 5])
        self.ns = context.__enter__()
        self.addCleanup(context.__exit__, None, None, None)
        self.clock = self.ns['now']
        self.item = 'mm2:harvester:normal'
        self.shop = self.ns['pd'].DataFrame([{
            'item_id': self.item, 'current_price_rub': '900', 'inventory_cost_rub': '580',
        }])
        self.supplier = {
            'source': 'discord', 'item_id': self.item, 'title': 'Harvester', 'seller': 'Supplier fixture',
            'price': '550', 'currency': 'RUB', 'quantity': '1', 'in_stock': True, 'side': 'WTS',
            'observed_at': self.clock.isoformat(),
            'url': 'https://discord.com/channels/1125462206151143464/1581353340607004833/123456789012345678',
        }
        self.competitor = {**self.supplier, 'source': 'ggsel', 'seller': 'Competitor fixture', 'price': '800',
                           'url': 'https://ggsel.net/roblox/product/mm-2/weapon-harvester-rarity-ancient/default'}

    def build(self, records=None, shop=None, **kwargs):
        records = [self.supplier, self.competitor] if records is None else records
        offers = self.ns['pd'].DataFrame(records, columns=self.ns['OFFER_COLUMNS'])
        return self.ns['build_pricing_report'](offers, self.shop if shop is None else shop,
                                              reference_time=self.clock, **kwargs)

    def test_default_demo_preserves_prices_catalog_and_read_only_scope(self):
        self.assertEqual(len(self.ns['CATALOG']), 54)
        self.assertEqual(len(self.ns['IMPORTED_SETS']), 48)
        self.assertEqual(self.ns['OWN_SELLER'], 'TheFlash247')
        by_id = self.ns['result'].set_index('item_id')
        self.assertEqual(by_id.loc[self.item, 'suggested_price_rub'], Decimal('799'))
        self.assertEqual(by_id.loc[self.item, 'profit_at_suggested_rub'], Decimal('139.10'))
        self.assertEqual(by_id.loc['mm2:icepiercer:normal', 'suggested_price_rub'], Decimal('949'))
        self.assertEqual(by_id.loc['mm2:corrupt:normal', 'status'], 'UNKNOWN_ACTUAL_COST')
        self.assertEqual(by_id.loc['mm2:gingerscope:normal', 'status'], 'BLOCK_LOW_PROFIT')
        self.assertEqual(len(self.ns['valid']), 10)
        self.assertEqual([row['reason'] for row in self.ns['rejected']], ['own shop'])
        self.assertTrue(self.ns['result']['mode'].eq('REVIEW_ONLY').all())
        self.assertFalse(self.ns['result']['write_enabled'].any())
        self.assertTrue(self.ns['result']['data_scope'].eq('DEMO').all())

    def test_real_data_does_not_use_demo_policy_until_inputs_are_confirmed(self):
        self.ns['DEMO'] = False
        self.ns['PRICING_CONFIG_CONFIRMED'] = False
        result, valid, rejected = self.build()
        row = result.iloc[0]
        self.assertEqual(len(valid), 2)
        self.assertFalse(rejected)
        self.assertEqual(row.status, 'UNCONFIRMED_PRICING_POLICY')
        self.assertEqual(row.policy_status, 'NOT_CONFIRMED')
        self.assertEqual(row.ggsel_min_rub, Decimal('800'))
        self.assertEqual(row.inventory_cost_rub, Decimal('580'))
        for field in ('market_target_rub', 'safe_floor_rub', 'suggested_price_rub',
                      'profit_at_suggested_rub', 'estimated_restock_profit_rub', 'change_pct'):
            self.assertIsNone(row[field], field)
        self.ns['PRICING_CONFIG_CONFIRMED'] = True
        confirmed, _, _ = self.build()
        self.assertEqual(confirmed.iloc[0].suggested_price_rub, Decimal('799'))
        self.assertEqual(confirmed.iloc[0].policy_status, 'USER_CONFIRMED_INPUT')
        self.assertFalse(confirmed.iloc[0].write_enabled)

    def test_invalid_configurations_fail_explicitly_before_calculation(self):
        cases = [
            {'FEE': Decimal('NaN')}, {'FEE': Decimal('Infinity')}, {'FEE': '1'}, {'FEE': True},
            {'FIXED_FEE': '-1'}, {'MIN_PROFIT': Decimal('-Infinity')}, {'TICK': '0'},
            {'TICK': Decimal('1e-10000000')}, {'MAX_MONEY_RUB': Decimal('1e-10000000')},
            {'MAX_MONEY_RUB': '0'}, {'MAX_MONEY_RUB': '1000000000001'},
            {'MAX_CHANGE_PCT': '0'}, {'MAX_CHANGE_PCT': '101'}, {'MAX_CHANGE_PCT': float('nan')},
            {'MAX_AGE_HOURS': float('inf')}, {'MAX_AGE_HOURS': 0}, {'MAX_AGE_HOURS': 169},
            {'MAX_AGE_HOURS': Decimal('1e-10000000')}, {'MAX_INPUT_ROWS': True},
            {'PRICING_CONFIG_CONFIRMED': 'True'}, {'PRICING_CONFIG_CONFIRMED': 1},
            {'PRICING_CONFIG_CONFIRMED': None}, {'DEMO': 'False'}, {'OWN_SELLER': ''}, {'OWN_SELLER': None},
            {'FX_TO_RUB': {'RUB': Decimal('2')}}, {'FX_TO_RUB': {'RUB': True}},
            {'FX_TO_RUB': {'RUB': Decimal('1'), 'USD': Decimal('NaN')}},
            {'FX_TO_RUB': {'RUB': Decimal('1'), 'USD': 0}},
            {'FX_TO_RUB': {'RUB': Decimal('1'), 'usd': '90', 'USD': '95'}},
            {'VERIFIED_SET_IDS': {'mm2:set:unknown:normal'}},
        ]
        for changes in cases:
            with self.subTest(changes=changes), patch.dict(self.ns, changes):
                with self.assertRaises(ValueError):
                    self.build()
        parse = self.ns['_price_number']
        limit = Decimal('1000000000000')
        self.assertIsNone(parse(Decimal('1e-10000000'), limit))
        self.assertEqual(parse(Decimal('0e-10000000'), limit, allow_zero=True), Decimal('0'))
        self.assertEqual(parse(Decimal('0e+10000000'), limit, allow_zero=True), Decimal('0'))
        self.assertEqual(parse(Decimal('1.0000000000000000'), limit), Decimal('1'))

    def test_malformed_numeric_rows_are_rejected_without_losing_good_quotes(self):
        changes = ([{'price': value} for value in (True, 'NaN', 'Infinity', '-1', '0', '1000000000000',
                                                    '0.000000001', Decimal('1e-10000000'), ['1'])] +
                   [{'quantity': value} for value in (True, '0', '2', '0.5')] +
                   [{'item_id': ['unhashable']}, {'in_stock': False}, {'side': 'WTB'},
                    {'source': 'USER_SAMPLE_NOT_LIVE'}, {'seller': None}, {'title': None}])
        records = [self.supplier, self.competitor] + [dict(self.competitor, **change) for change in changes]
        result, valid, rejected = self.build(records)
        self.assertEqual(len(valid), 2)
        self.assertEqual(len(rejected), len(changes))
        self.assertEqual(result.iloc[0].suggested_price_rub, Decimal('799'))
        self.assertTrue(all(row['input_row'] >= 4 for row in rejected))

    def test_timezone_is_required_and_freshness_uses_current_run(self):
        invalid_times = [self.clock.replace(tzinfo=None).isoformat(), '', None,
                         (self.clock - timedelta(hours=25)).isoformat(),
                         (self.clock + timedelta(seconds=1)).isoformat(), '0001-01-01T00:00:00+14:00']
        records = [self.supplier, self.competitor] + [dict(self.competitor, price='1', observed_at=value) for value in invalid_times]
        result, valid, rejected = self.build(records)
        self.assertEqual(len(valid), 2)
        self.assertTrue(all(row['reason'] == 'stale or invalid timestamp' for row in rejected))
        self.assertEqual(result.iloc[0].ggsel_min_rub, Decimal('800'))
        local_stamp = self.clock.astimezone(timezone(timedelta(hours=7))).isoformat()
        result, valid, _ = self.build([self.supplier, dict(self.competitor, observed_at=local_stamp)])
        self.assertEqual(len(valid), 2)
        with self.assertRaises(ValueError):
            self.ns['build_pricing_report'](self.ns['offers'], self.ns['shop'], reference_time=self.clock.replace(tzinfo=None))
        self.ns['now'] = self.clock - timedelta(days=3)
        result, valid, _ = self.ns['build_pricing_report'](self.ns['offers'], self.ns['shop'])
        self.assertEqual(len(valid), 10)
        self.assertEqual(result.set_index('item_id').loc[self.item, 'suggested_price_rub'], Decimal('799'))

    def test_real_mode_checks_source_paths_and_does_not_export_invalid_citations(self):
        invalid_urls = [
            'http://ggsel.net/roblox/product/mm-2/weapon-harvester/default',
            'https://ggsel.net.example.org/roblox/product/mm-2/weapon-harvester/default',
            'https://ggsel.net/roblox/product/mm-2/',
            'https://ggsel.net/roblox/product/mm-2/../other',
            'https://ggsel.net/roblox/product/mm-2/%2e%2e/other',
            'https://ggsel.net/roblox/product/mm-2/%252e%252e/other',
            'https://ggsel.net/roblox/product/mm-2/item%2fdefault',
            'https://fixture-secret@ggsel.net/roblox/product/mm-2/item/default',
            'https://ggsel.net:443/roblox/product/mm-2/item/default',
            'https://ggsel.net/roblox/product/mm-2/item/default?token=fixture-secret',
            'https://ggsel.net/roblox/product/mm-2/item/default#fragment',
            'https://[broken/roblox/product/mm-2/item/default',
            self.supplier['url'],
        ]
        self.ns['DEMO'] = False
        self.ns['PRICING_CONFIG_CONFIRMED'] = True
        result, valid, rejected = self.build([self.supplier, self.competitor] +
            [dict(self.competitor, price='1', url=url) for url in invalid_urls])
        self.assertEqual(len(valid), 2)
        self.assertEqual(len(rejected), len(invalid_urls))
        self.assertTrue(all(row['reason'] == 'invalid source URL' and row['url'] == '' for row in rejected))
        self.assertNotIn('fixture-secret', str(rejected))
        self.assertEqual(result.iloc[0].suggested_price_rub, Decimal('799'))
        check = self.ns['pricing_source_url']
        self.assertTrue(check('ggsel', self.competitor['url'] + '?currency=RUB'))
        self.assertTrue(check('discord', self.supplier['url']))
        for url in ('https://discord.com/channels/1/2', 'https://discord.com/channels/@me/1/2',
                    'https://discord.com/channels/1/2/3?token=fixture-secret', self.competitor['url']):
            self.assertFalse(check('discord', url))

    def test_own_shop_and_unconfirmed_set_rows_cannot_be_used_as_competitors(self):
        self.ns['DEMO'] = False
        self.ns['PRICING_CONFIG_CONFIRMED'] = True
        records = [self.supplier, self.competitor,
                   dict(self.competitor, price='1', seller='  theflash247  '),
                   dict(self.competitor, price='2', seller='ＴｈｅＦｌａｓｈ２４７')]
        set_id = 'mm2:set:elderwood_set:normal'
        records.append(dict(self.competitor, item_id=set_id, title='Elderwood Set',
                            url='https://ggsel.net/roblox/product/mm-2/set-elderwood-set-rarity-godly/default'))
        result, valid, rejected = self.build(records)
        self.assertEqual(len(valid), 2)
        self.assertEqual([row['reason'] for row in rejected], ['own shop', 'own shop', 'bundle composition not verified'])
        self.assertEqual(result.iloc[0].ggsel_min_rub, Decimal('800'))
        self.ns['VERIFIED_SET_IDS'] = {set_id}
        result, _, rejected = self.build(records)
        self.assertEqual(result.set_index('item_id').loc[set_id, 'status'], 'RESTOCK_REVIEW')
        self.assertFalse(result['write_enabled'].any())

    def test_fx_is_explicit_and_converted_money_has_a_bound(self):
        supplier = dict(self.supplier, currency='USD', price='5.5')
        result, valid, rejected = self.build([supplier, self.competitor])
        self.assertEqual(rejected[0]['reason'], 'missing verified FX')
        self.assertIsNone(result.iloc[0].discord_min_rub)
        self.ns['FX_TO_RUB'] = {'RUB': Decimal('1'), 'USD': '100'}
        result, valid, rejected = self.build([supplier, self.competitor])
        self.assertEqual(result.iloc[0].discord_min_rub, Decimal('550.0'))
        self.assertFalse(rejected)
        self.ns['FX_TO_RUB']['USD'] = '1000000000'
        _, valid, rejected = self.build([dict(supplier, price='1000'), self.competitor])
        self.assertEqual(len(valid), 1)
        self.assertEqual(rejected[0]['reason'], 'converted price outside limit')

    def test_actual_inventory_cost_is_never_replaced_with_supplier_quote(self):
        for value in (None, '', 'NaN', '0', '-1', True, Decimal('1e-10000000')):
            with self.subTest(cost=value):
                shop = self.shop.copy()
                shop.loc[0, 'inventory_cost_rub'] = value
                result, _, _ = self.build(shop=shop)
                row = result.iloc[0]
                self.assertEqual(row.discord_min_rub, Decimal('550'))
                self.assertEqual(row.status, 'UNKNOWN_ACTUAL_COST')
                self.assertIsNone(row.suggested_price_rub)
        shop = self.shop.copy()
        shop.loc[0, 'current_price_rub'] = '-1'
        self.assertEqual(self.build(shop=shop)[0].iloc[0].status, 'UNKNOWN_CURRENT_PRICE')

    def test_large_moves_block_and_exact_limit_is_allowed(self):
        self.ns['TICK'] = Decimal('.01')
        shop = self.shop.copy()
        shop.loc[0, 'current_price_rub'] = '100'
        shop.loc[0, 'inventory_cost_rub'] = '50'
        result, _, _ = self.build([dict(self.competitor, price='130.01')], shop=shop)
        self.assertEqual(result.iloc[0].status, 'INCREASE')
        self.assertEqual(result.iloc[0].change_pct, Decimal('30.00'))
        self.assertEqual(result.iloc[0].suggested_price_rub, Decimal('130.00'))
        result, _, _ = self.build([dict(self.competitor, price='130.02')], shop=shop)
        self.assertEqual(result.iloc[0].status, 'BLOCK_LARGE_CHANGE')
        self.assertIsNone(result.iloc[0].suggested_price_rub)
        self.assertEqual(result.iloc[0].change_pct, Decimal('30.01'))

    def test_small_ticks_and_decimal_margins_keep_precision(self):
        with patch.dict(self.ns, {'MIN_PROFIT': Decimal('0'), 'TICK': Decimal('.00000001'), 'MAX_CHANGE_PCT': Decimal('100')}):
            shop = self.shop.copy()
            shop.loc[0, 'current_price_rub'] = '.00000003'
            shop.loc[0, 'inventory_cost_rub'] = '.00000001'
            result, _, _ = self.build([dict(self.competitor, price='.00000003')], shop=shop)
            row = result.iloc[0]
            self.assertEqual(row.suggested_price_rub, Decimal('.00000002'))
            self.assertEqual(row.safe_floor_rub, Decimal('.00000002'))
            self.assertEqual(row.profit_at_suggested_rub, Decimal('.000000008'))

    def test_table_validation_and_missing_quotes_are_visible(self):
        for change in ('duplicate', 'unknown'):
            shop = self.ns['pd'].concat([self.shop, self.shop], ignore_index=True)
            if change == 'unknown':
                shop.loc[1, 'item_id'] = 'unknown:item'
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.build(shop=shop)
        with patch.dict(self.ns, {'MAX_INPUT_ROWS': 1}), self.assertRaises(ValueError):
            self.build()
        result, valid, rejected = self.build([])
        self.assertEqual(result.iloc[0].status, 'NO_COMPARABLE_MARKET')
        self.assertIsNone(result.iloc[0].suggested_price_rub)
        self.assertFalse(valid)
        self.assertFalse(rejected)
        offers = self.ns['offers'].copy(deep=True)
        shop = self.ns['shop'].copy(deep=True)
        self.ns['build_pricing_report'](offers, shop, reference_time=self.clock)
        self.ns['pd'].testing.assert_frame_equal(offers, self.ns['offers'])
        self.ns['pd'].testing.assert_frame_equal(shop, self.ns['shop'])

    def test_exports_are_complete_exact_and_atomic(self):
        with notebook_namespace([1, 3, 5, 6]) as ns:
            output = ns['OUT']
            records = json.loads((output / 'demo_pricing.json').read_text(encoding='utf-8'))
            row = next(record for record in records if record['item_id'] == self.item)
            self.assertEqual(row['suggested_price_rub'], '799')
            self.assertEqual(row['profit_at_suggested_rub'], '139.10')
            self.assertFalse(row['write_enabled'])
            with (output / 'demo_rejected.csv').open(encoding='utf-8', newline='') as stream:
                self.assertIn('input_row', next(csv.reader(stream)))
            destination = Path(output) / 'keep.csv'
            destination.write_text('previous user file', encoding='utf-8')
            with patch.object(ns['os'], 'replace', side_effect=OSError('test interrupted write')):
                with self.assertRaises(OSError):
                    ns['safe_csv_export'](ns['result'], destination)
            self.assertEqual(destination.read_text(encoding='utf-8'), 'previous user file')
            self.assertFalse(list(output.glob('.keep.csv.*')))


if __name__ == '__main__':
    unittest.main()
